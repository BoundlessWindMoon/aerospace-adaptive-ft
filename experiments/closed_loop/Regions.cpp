// Analyse the unoptimized LLVM program once. Rebind its buffer roles to the
// corresponding arguments of the protected module, never to printed SSA IDs.
#include "../coimpact/Access.h"
#include "llvm/Analysis/ValueTracking.h"
#include "llvm/IR/IRBuilder.h"
#include "llvm/IR/InstIterator.h"
#include "llvm/IR/Verifier.h"
#include "llvm/Support/JSON.h"
#include "llvm/Support/MemoryBuffer.h"
#include "llvm/Support/FileSystem.h"
#include <algorithm>

namespace {
using Slots = std::set<unsigned>;

unsigned slot(Value *v) {
  auto *a = dyn_cast<Argument>(getUnderlyingObject(v));
  if (!a || !a->getType()->isPointerTy() || a->getType()->getPointerAddressSpace())
    reject("expected direct buffer argument");
  return a->getArgNo();
}

struct Stage {
  Loop *loop;
  Slots reads, writes;
  bool activation = false;
};

// Only accept a sequence of completed producers. A conditional path around
// an entire loop, multiple exits or an opaque write invalidates this model.
std::vector<Stage> stages(Function &f, Scan &scan) {
  std::vector<Stage> result;
  std::set<BasicBlock *> seen;
  auto *bb = &f.getEntryBlock();
  for (;;) {
    if (seen.count(bb)) reject("unstructured top-level control");
    Loop *l = scan.LI.getLoopFor(bb);
    if (l) {
      if (l->getParentLoop() || l->getHeader()!=bb || !l->getLoopPreheader() ||
          !l->getExitBlock() || l->getExitingBlock()!=bb ||
          !l->getExitBlock()->getSinglePredecessor())
        reject("ambiguous producer exit");
      Stage s{l, {}, {}};
      for (auto *block : l->blocks()) {
        seen.insert(block);
        for (auto &i : *block) {
          if (auto *r=dyn_cast<LoadInst>(&i)) {
            if (!r->isSimple()) reject("non-simple load");
            s.reads.insert(slot(r->getPointerOperand()));
          } else if (auto *w=dyn_cast<StoreInst>(&i)) {
            if (!w->isSimple() || !w->getValueOperand()->getType()->isDoubleTy())
              reject("non-simple store");
            s.writes.insert(slot(w->getPointerOperand()));
          } else if (isa<FCmpInst>(i)) {
            s.activation=true;
          } else if (!i.isTerminator() && (i.mayHaveSideEffects() || i.mayReadFromMemory())) {
            reject("opaque operation inside stage");
          }
        }
      }
      if (s.writes.empty()) reject("no stage output");
      result.push_back(s);
      bb=l->getExitBlock();
    } else {
      seen.insert(bb);
      for (auto &i : *bb)
        if (!i.isTerminator() && (i.mayHaveSideEffects() || i.mayReadFromMemory()))
          reject("memory effect between stages");
      if (isa<ReturnInst>(bb->getTerminator())) break;
      auto *br=dyn_cast<BranchInst>(bb->getTerminator());
      if (!br || br->isConditional()) reject("conditional stage");
      bb=br->getSuccessor(0);
    }
  }
  if (seen.size()!=f.size() || result.empty()) reject("uncovered block or empty region");
  return result;
}

FCmpInst *activation(Function &f, unsigned output) {
  FCmpInst *found=nullptr;
  for (auto &i : instructions(f)) {
    auto *c=dyn_cast<FCmpInst>(&i);
    if (!c || c->getMetadata("atft.replica") || c->getMetadata("atft.voter.internal")) continue;
    auto *ld=dyn_cast<LoadInst>(c->getOperand(0));
    auto *z=dyn_cast<ConstantFP>(c->getOperand(1));
    if (!ld || !ld->isSimple() || !z || !z->isZero() || c->getPredicate()!=FCmpInst::FCMP_OLT ||
        getUnderlyingObject(ld->getPointerOperand())!=f.getArg(output)) continue;
    if (found) reject("ambiguous activation predicate");
    found=c;
  }
  if (!found) reject("missing activation predicate");
  return found;
}

Value *extent(Loop *l) {
  auto *br=dyn_cast<BranchInst>(l->getHeader()->getTerminator());
  if (!br || !br->isConditional()) reject("missing loop comparison");
  auto *cmp=dyn_cast<ICmpInst>(br->getCondition());
  if (!cmp || cmp->getPredicate()!=CmpInst::ICMP_SLT) reject("expected exclusive loop bound");
  return cmp->getOperand(1);
}

// The compact checker interface uses (rows, columns, depth, weights, patch, out).
// The actual loop bounds, strides, operands and expressions come from this IR.
struct Slice {
  unsigned weight;
  Value *m, *n, *k;
};

// Only a pointwise clamp at zero is covered by the downstream Lipschitz bound.
void checkActivation(Loop *loop, FCmpInst *cmp, const Slice &s, Argument *out) {
  auto *bound=dyn_cast<BinaryOperator>(extent(loop));
  auto *test=dyn_cast<BranchInst>(cmp->getParent()->getTerminator());
  if (!bound || bound->getOpcode()!=Instruction::Mul || !bound->hasNoSignedWrap() ||
      !((bound->getOperand(0)==s.m && bound->getOperand(1)==s.n) ||
        (bound->getOperand(1)==s.m && bound->getOperand(0)==s.n)) ||
      !test || !test->isConditional() || test->getCondition()!=cmp ||
      !loop->getSubLoops().empty() || !loop->getLoopLatch())
    reject("unexpected activation extent or predicate");
  auto *head=cast<BranchInst>(loop->getHeader()->getTerminator());
  auto *iv=dyn_cast<PHINode>(cast<ICmpInst>(head->getCondition())->getOperand(0));
  if (!iv || iv->getParent()!=loop->getHeader() || iv->getNumIncomingValues()!=2 ||
      head->getSuccessor(0)!=cmp->getParent()) reject("unexpected activation loop");
  auto *zero=dyn_cast<ConstantInt>(iv->getIncomingValueForBlock(loop->getLoopPreheader()));
  auto *step=dyn_cast<BinaryOperator>(iv->getIncomingValueForBlock(loop->getLoopLatch()));
  if (!zero || !zero->isZero() || !step || step->getOpcode()!=Instruction::Add ||
      step->getOperand(0)!=iv || !isa<ConstantInt>(step->getOperand(1)) ||
      !cast<ConstantInt>(step->getOperand(1))->isOne()) reject("activation induction");
  auto indexed=[&](Value *ptr) {
    auto *gep=dyn_cast<GetElementPtrInst>(ptr);
    if (!gep || gep->getPointerOperand()!=out || gep->getNumIndices()!=1 ||
        !gep->getSourceElementType()->isDoubleTy()) return false;
    auto *index=dyn_cast<SExtInst>(gep->getOperand(1));
    return index && index->getOperand(0)==iv;
  };
  auto *arm=test->getSuccessor(0), *join=test->getSuccessor(1);
  if (arm->getSinglePredecessor()!=test->getParent() || arm->getSingleSuccessor()!=join ||
      !indexed(cast<LoadInst>(cmp->getOperand(0))->getPointerOperand()))
    reject("unexpected activation branch");
  unsigned count=0;
  for (auto *block:loop->blocks()) {
    if (block!=loop->getHeader() && block!=cmp->getParent() && !block->getSingleSuccessor())
      reject("unexpected activation control flow");
    for (auto &i:*block) {
      if (auto *store=dyn_cast<StoreInst>(&i)) {
        auto *v=dyn_cast<ConstantFP>(store->getValueOperand());
        if (block!=arm || !v || !v->isZero() || !indexed(store->getPointerOperand()))
          reject("unexpected activation store");
        ++count;
      }
    }
  }
  if (count!=1) reject("activation store count");
}

Slice contraction(const std::vector<Stage> &st, unsigned src, unsigned dst, Scan &scan) {
  if (st.size()<4) reject("incomplete contraction");
  auto &init=st[st.size()-3], &dot=st[st.size()-2], &relu=st.back();
  if (init.writes!=Slots{dst} || !init.reads.empty() || init.activation ||
      dot.writes!=Slots{dst} || dot.activation || !dot.reads.count(src) ||
      !dot.reads.count(dst) || dot.reads.size()!=3 ||
      relu.reads!=Slots{dst} || relu.writes!=Slots{dst} || !relu.activation)
    reject("expected initialization, contraction and in-place activation");
  auto inputs=dot.reads;
  inputs.erase(src); inputs.erase(dst);
  unsigned w=*inputs.begin();
  for (size_t i=0;i+3<st.size();i++)
    if (st[i].writes.count(w) || st[i].writes.count(dst)) reject("overwritten contraction input");
  auto child=[](Loop *l) {
    if (l->getSubLoops().size()!=1) reject("expected perfect inner nest");
    return l->getSubLoops().front();
  };
  auto *r=dot.loop, *c=child(r), *d=child(c);
  Slice s{w,extent(r),extent(c),extent(d)};
  if (extent(init.loop)!=s.m || extent(child(init.loop))!=s.n ||
      !d->getSubLoops().empty()) reject("mismatched initialization shape");
  for (auto *v : {s.m,s.n,s.k}) {
    if (!v->getType()->isIntegerTy(32) || scan.extents.count(v) ||
        !scan.DT.dominates(v,init.loop->getLoopPreheader()->getTerminator()))
      reject("expected distinct invariant extents");
    scan.extents.emplace(v,"p"+to_string(scan.extents.size()));
  }
  scan.bindings={{w,3},{src,4},{dst,5}};
  return s;
}

Parts argumentTypes(Function &f) {
  if (!f.getReturnType()->isVoidTy() || f.isVarArg() ||
      f.getCallingConv()!=CallingConv::C) reject("invalid kernel ABI");
  Parts signature;
  for (auto &a : f.args()) {
    auto *ty=a.getType();
    if (ty->isIntegerTy(32)) signature.push_back("int");
    else if (ty->isDoubleTy()) signature.push_back("double");
    else if (ty->isPointerTy() && !ty->getPointerAddressSpace()) signature.push_back("ptr");
    else reject("unsupported argument type");
  }
  return signature;
}

void analyse(Function &f, StringRef delivery) {
  Parts signature=argumentTypes(f);
  Scan scan(f);
  scan.emitExpression=scan.allowFlat=true;
  auto st=stages(f,scan);
  Slots written, consumed;
  std::vector<unsigned> sources;
  std::map<unsigned,unsigned> last;
  bool activated=st.back().activation;
  unsigned end=st.size()-activated;
  for (unsigned i=0;i<end;i++) {
    auto &s=st[i];
    if (s.activation) reject("interior predicate");
    for (unsigned a:s.reads) {
      if (written.count(a) && !s.writes.count(a)) consumed.insert(a);
    }
    for (unsigned a:s.writes) {
      if (consumed.count(a)) reject("buffer rewritten after consumption");
      written.insert(a); last[a]=i;
    }
  }
  Slots sinks=written;
  for (unsigned a:consumed) sinks.erase(a);
  if (!delivery.empty()) {
    auto it=std::find_if(sinks.begin(),sinks.end(),[&](unsigned a) {
      return f.getArg(a)->getName()==delivery;
    });
    if (it==sinks.end()) reject("delivery buffer differs from contract");
    sinks=Slots{*it};
  }
  if (sinks.size()!=1) reject("expected one delivered buffer");
  unsigned dst=*sinks.begin();
  for (unsigned i=0;i<end;i++)
    for (unsigned a:st[i].writes)
      if (consumed.count(a) && last[a]==i) sources.push_back(a);
  json::Array params, mids;
  for (auto &a : f.args()) params.push_back(a.getName().str());
  for (unsigned a:sources) mids.push_back(a);
  json::Object info;
  info["params"]=std::move(params);
  info["function"]=f.getName().str();
  info["sources"]=std::move(mids);
  info["output"]=dst;
  info["activation"]=activated;
  info["signature"]=join(signature,",");
  auto *start=&f.getEntryBlock();
  BasicBlock *until=nullptr;
  if (activated) {
    if (sources.size()!=1) reject("expected one produced contraction operand");
    auto *cmp=activation(f,dst);
    if (!st.back().loop->contains(cmp)) reject("misplaced activation");
    auto s=contraction(st,sources.front(),dst,scan);
    checkActivation(st.back().loop,cmp,s,f.getArg(dst));
    info["weight"]=s.weight;
    signature={"int","int","int","ptr","ptr","ptr"};
    start=st[end-2].loop->getHeader();
    until=st[end-1].loop->getExitBlock();
  }
  outs()<<json::Value(std::move(info))<<"\n";
  outs()<<"function\t"<<f.getName();
  for (unsigned i=0;i<signature.size();i++) if (signature[i]=="int") outs()<<"\tp"<<i;
  outs()<<"\nsignature\t"<<join(signature,"\t")<<"\n";
  scan.walk(start,until);
  if (!activated && scan.visited.size()!=f.size()) reject("unvisited blocks");
  for (auto &s:scan.strides) outs()<<"stride\t"<<s.first<<"\t"<<s.second<<"\n";
}


CallInst *anchor(Function &f, unsigned index, std::initializer_list<StringRef> names) {
  CallInst *result=nullptr;
  for (auto &i:instructions(f)) {
    auto *call=dyn_cast<CallInst>(&i);
    if (!call || !call->getCalledFunction() || call->arg_empty()) continue;
    auto n=call->getCalledFunction()->getName();
    if (std::find(names.begin(),names.end(),n)==names.end()) continue;
    if (getUnderlyingObject(call->getArgOperand(0))!=f.getArg(index)) continue;
    if (result) reject("ambiguous local check");
    result=call;
  }
  if (!result) reject("no local check for buffer");
  return result;
}

void emit(Instruction *where, StringRef name, ArrayRef<Value*> args) {
  IRBuilder<> b(where);
  SmallVector<Type*,8> types;
  for (auto *v:args) types.push_back(v->getType());
  auto *type=FunctionType::get(b.getVoidTy(),types,false);
  if (auto *f=where->getModule()->getFunction(name))
    if (f->getFunctionType()!=type) reject("callback signature conflict");
  b.CreateCall(where->getModule()->getOrInsertFunction(name,type),args);
}

void splitProducts(Module &m) {
  SmallVector<CallInst*,32> calls;
  for (auto &f:m)
    for (auto &i:instructions(f))
      if (auto *op=dyn_cast<IntrinsicInst>(&i))
        if (op->getIntrinsicID()==Intrinsic::fmuladd && op->getType()->isDoubleTy())
          calls.push_back(op);
  for (auto *op:calls) {
    IRBuilder<> b(op);
    auto *v=b.CreateFMul(op->getArgOperand(0),op->getArgOperand(1));
    op->replaceAllUsesWith(b.CreateFAdd(v,op->getArgOperand(2)));
    op->eraseFromParent();
  }
}

int number(const json::Object &o, StringRef key) {
  auto n=o.getInteger(key);
  if (!n || *n<0 || *n>INT32_MAX) reject("invalid region index");
  return *n;
}

void weave(Function &f, const json::Object &o, StringRef mode, bool fi) {
  auto signature=o.getString("signature");
  if (!signature || *signature!=join(argumentTypes(f),",")) reject("changed kernel ABI");
  bool local=mode=="local" || mode=="hy" || mode=="abft";
  bool generated=mode=="hy" || mode=="gen";
  bool active=o.getBoolean("activation").value_or(false);
  unsigned dst=number(o,"output");
  auto arg=[&](unsigned id) {
    if (id>=f.arg_size() || !f.getArg(id)->getType()->isPointerTy()) reject("buffer ABI changed");
    return f.getArg(id);
  };
  auto *out=arg(dst);
  auto *sources=o.getArray("sources"), *ids=o.getArray("events");
  if (!sources || !ids || sources->size()!=ids->size()) reject("invalid event map");
  auto flip=[&](Instruction *where,Value *buffer,unsigned event) {
    if (fi) emit(where,"fault",{buffer,ConstantInt::get(Type::getInt32Ty(f.getContext()),event)});
  };

  Scan scan(f);
  std::vector<Stage> st;
  if (!local) st=stages(f,scan);
  if (auto *entry=o.getArray("entry_inputs")) {
    auto *where=&*f.getEntryBlock().getFirstInsertionPt();
    unsigned event=number(o,"delivery_event")+1;
    for (auto &x:*entry) flip(where,arg(x.getAsInteger().value_or(-1)),event++);
  }
  if (active) {
    if (sources->size()!=1) reject("ambiguous activation operand");
    unsigned src=(*sources)[0].getAsInteger().value_or(-1), weight=number(o,"weight");
    auto *x=arg(src), *w=arg(weight);
    auto *cmp=activation(f,dst);
    Instruction *before=nullptr,*after=nullptr;
    Value *m=nullptr,*n=nullptr,*k=nullptr;
    CallInst *pre=nullptr,*post=nullptr;
    if (local) {
      pre=anchor(f,dst,{"atft_abft_pre_bilinear_gen"});
      post=anchor(f,dst,{"atft_abft_post_bilinear_gen"});
      if (post->arg_size()!=25 || pre->arg_size()!=8 ||
          post->getArgOperand(1)!=w || post->getArgOperand(2)!=x ||
          !isa<ConstantPointerNull>(post->getArgOperand(3)) ||
          !isa<ConstantPointerNull>(post->getArgOperand(4)) ||
          !scan.DT.dominates(pre,post) || !scan.DT.dominates(post,cmp))
        reject("inconsistent bilinear operands or ordering");
      m=post->getArgOperand(5); n=post->getArgOperand(6); k=post->getArgOperand(7);
      auto constant=[&](unsigned i, int value) {
        auto *v=post->getArgOperand(i);
        if (auto *fp=dyn_cast<ConstantFP>(v)) return fp->isExactlyValue(value);
        auto *integer=dyn_cast<ConstantInt>(v);
        return integer && integer->equalsInt(value);
      };
      auto stride=[&](unsigned i, Value *bound) {
        auto *wide=dyn_cast<SExtInst>(post->getArgOperand(i));
        auto *limit=dyn_cast<IntrinsicInst>(bound);
        return wide && limit && limit->getIntrinsicID()==Intrinsic::smax &&
               limit->getArgOperand(0)==wide->getOperand(0) &&
               isa<ConstantInt>(limit->getArgOperand(1)) &&
               cast<ConstantInt>(limit->getArgOperand(1))->isZero();
      };
      if (!stride(8,n) || !stride(10,k) || !stride(12,n) ||
          !constant(9,1) || !constant(11,1) || !constant(13,1) ||
          !constant(18,1) || !constant(19,1) || !constant(20,0) ||
          !constant(21,0) || !constant(22,0))
        reject("incompatible contraction layout or coefficients");
      if (pre->getArgOperand(1)!=m || pre->getArgOperand(2)!=n ||
          !scan.DT.dominates(k,pre)) reject("inconsistent bilinear bounds");
      before=pre; after=post;
    } else {
      auto s=contraction(st,src,dst,scan);
      if (s.weight!=weight) reject("unexpected input role");
      m=s.m; n=s.n; k=s.k;
      before=st[st.size()-3].loop->getLoopPreheader()->getTerminator();
      after=st[st.size()-2].loop->getExitBlock()->getTerminator();
    }
    if (generated) emit(before,"save_patch",{x,n,k});
    flip(pre ? pre->getNextNode():before,x,(*ids)[0].getAsInteger().value_or(-1));
    flip(after,out,number(o,"delivery_event"));
    if (generated) {
      emit(after,"check_patch",{w,out,m,n,k});
      if (pre) { pre->eraseFromParent(); post->eraseFromParent(); }
    }
    if (fi) {
      IRBuilder<> b(cmp->getNextNode());
      auto i1=b.getInt1Ty();
      auto gate=f.getParent()->getOrInsertFunction("gate",i1,i1);
      auto *v=b.CreateCall(gate,{cmp});
      cmp->replaceUsesWithIf(v,[&](Use &u){return u.getUser()!=v;});
    }
    return;
  }
  std::vector<CallInst*> drop;
  for (unsigned j=0;j<sources->size();j++) {
    unsigned src=(*sources)[j].getAsInteger().value_or(-1);
    auto *x=arg(src);
    auto id=(*ids)[j].getAsInteger().value_or(-1);
    if (local) {
      auto *check=anchor(f,src,{"atft_abft_check_matrix_const","atft_abft_post_gemm"});
      flip(check->getNextNode(),x,id);
      drop.push_back(check);
    } else {
      Loop *producer=nullptr;
      for (auto &s:st) if (s.writes.count(src)) producer=s.loop;
      if (!producer) reject("missing intermediate producer");
      flip(&*producer->getExitBlock()->getFirstInsertionPt(),x,id);
    }
  }
  if (local) {
    auto *check=anchor(f,dst,{"atft_abft_check_matrix_const","atft_abft_post_gemm"});
    for (auto *q:drop) if (!scan.DT.dominates(q,check)) reject("unordered local checks");
    flip(check,out,number(o,"delivery_event"));
    drop.push_back(check);
    if (generated) {
      if (o.getBoolean("save_output").value_or(false)) {
        auto *save=anchor(f,dst,{"atft_abft_pre_region"});
        if (!scan.DT.dominates(save,check)) reject("late snapshot");
        save->setCalledFunction(f.getParent()->getOrInsertFunction("save_y",save->getFunctionType()));
      }
      for (auto *q:drop) q->eraseFromParent();
    }
  } else {
    ReturnInst *ret=nullptr;
    for (auto &bb:f) if (auto *r=dyn_cast<ReturnInst>(bb.getTerminator())) {
      if (ret) reject("multiple delivery points");
      ret=r;
    }
    if (!ret) reject("no delivery point");
    flip(ret,out,number(o,"delivery_event"));
  }
}

Function &lookup(Module &m,StringRef name) {
  auto *f=m.getFunction(name);
  if (!f || f->isDeclaration()) reject("unknown entry point");
  return *f;
}
} // namespace

int main(int argc,char **argv) {
  if (argc<4) return 1;
  LLVMContext ctx;
  SMDiagnostic diag;
  auto mod=parseIRFile(argv[2],diag,ctx);
  if (!mod) { diag.print(argv[0],errs()); return 1; }
  if (verifyModule(*mod,&errs())) return 1;
  if (StringRef(argv[1])=="analyse" && (argc==4 || argc==5)) {
    analyse(lookup(*mod,argv[3]),argc==5 ? argv[4] : "");
    return 0;
  }
  if (StringRef(argv[1])!="weave" || argc!=7) return 1;
  auto buffer=MemoryBuffer::getFile(argv[3]);
  if (!buffer) reject("region plan not found");
  auto plans=json::parse(buffer.get()->getBuffer());
  if (!plans) { consumeError(plans.takeError()); reject("invalid region plan"); }
  if (!plans->getAsArray()) reject("expected region plan array");
  for (auto &row:*plans->getAsArray()) {
    auto *o=row.getAsObject();
    if (!o || !o->getString("function")) reject("unknown target");
    auto &f=lookup(*mod,*o->getString("function"));
    weave(f,*o,argv[4],StringRef(argv[5])=="fi");
    if (StringRef(argv[4])=="replay") f.setName("replay_"+f.getName());
  }
  splitProducts(*mod);
  if (verifyModule(*mod,&errs())) return 1;
  std::error_code ec;
  raw_fd_ostream out(argv[6],ec);
  if (ec) return 1;
  mod->print(out,nullptr);
  return 0;
}

