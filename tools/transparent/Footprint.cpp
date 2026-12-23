// Make a data-free version of a numeric entry point. Pointer arguments of the
// new function point to uint64_t counters, never to the application's buffers.
#include "llvm/IR/IRBuilder.h"
#include "llvm/IR/InstIterator.h"
#include "llvm/IR/IntrinsicInst.h"
#include "llvm/IR/Verifier.h"
#include "llvm/IRReader/IRReader.h"
#include "llvm/Support/FileSystem.h"
#include "llvm/Support/JSON.h"
#include "llvm/Support/SourceMgr.h"
#include <set>
using namespace llvm;
[[noreturn]] static void fail(StringRef s) {
  errs() << "not replayable: " << s << "\n"; exit(2);
}
struct Access {
  Instruction *inst;
  Argument *base;
  SmallVector<Value *,4> indices;
};
static Access access(Instruction &i, Value *pointer) {
  Access a{&i,nullptr,{}};
  while (auto *gep=dyn_cast<GetElementPtrInst>(pointer)) {
    if (!gep->getSourceElementType()->isDoubleTy() || gep->getNumIndices()!=1 ||
        !gep->isInBounds() || !gep->getOperand(1)->getType()->isIntegerTy() ||
        gep->getOperand(1)->getType()->getIntegerBitWidth()>64)
      fail("requires in-bounds FP64 indexing");
    a.indices.push_back(gep->getOperand(1));
    pointer=gep->getPointerOperand();
  }
  a.base=dyn_cast<Argument>(pointer);
  if (!a.base) fail("indirect, internal or global storage");
  return a;
}
static void writeIR(Module &m,const char *path) {
  if (verifyModule(m,&errs())) fail("invalid transformed IR");
  std::error_code ec;
  raw_fd_ostream file(path,ec,sys::fs::OF_Text);
  if (ec) exit(1);
  m.print(file,nullptr);
}
int main(int argc,char **argv) {
  if (argc!=5) return 1;
  LLVMContext ctx;
  SMDiagnostic error;
  auto mod=parseIRFile(argv[1],error,ctx);
  if (!mod || verifyModule(*mod,&errs())) return 1;
  auto *f=mod->getFunction(argv[2]);
  if (f && StringRef(argv[3])=="--probe") {
    auto *fp=Type::getDoubleTy(ctx);
    auto hook=mod->getOrInsertFunction("probe_arithmetic",fp,fp);
    SmallVector<Instruction*,32> sites;
    for (auto &i:instructions(f)) {
      if (i.getMetadata("atft.site.key") && i.getType()->getScalarType()==fp &&
          (isa<BinaryOperator>(i) || i.getOpcode()==Instruction::FNeg))
        sites.push_back(&i);
    }
    for (auto *i:sites) {
      SmallVector<Use*,16> refs;
      for (auto &u:i->uses()) refs.push_back(&u);
      IRBuilder<> b(i->getNextNode());
      bool vec=i->getType()->isVectorTy();
      Value *x=vec ? b.CreateExtractElement(i,b.getInt32(0)) : i;
      Value *altered=b.CreateCall(hook,{x});
      if (vec) altered=b.CreateInsertElement(i,altered,b.getInt32(0));
      for (auto *u:refs) u->set(altered);
    }
    writeIR(*mod,argv[4]);
    outs()<<sites.size()<<"\n";
    return 0;
  }
  if (!f || !f->getReturnType()->isVoidTy() || f->isVarArg() ||
      f->getCallingConv()!=CallingConv::C || mod->getDataLayout().getPointerSizeInBits()!=64)
    fail("unsupported ABI");
  if (mod->getNamedValue("atft_extent") || mod->getNamedValue("atft_replay") ||
      mod->getNamedValue("atft_body")) fail("reserved symbol collision");
  json::Array signature, writes;
  std::set<unsigned> used, written;
  for (auto &a:f->args()) {
    auto *t=a.getType();
    if (t->isIntegerTy(32)) signature.push_back("int");
    else if (t->isDoubleTy()) signature.push_back("double");
    else if (t->isPointerTy() && !t->getPointerAddressSpace()) signature.push_back("ptr");
    else fail("argument type");
    if (a.getParamAlign().valueOrOne().value()>8) fail("over-aligned argument");
  }
  SmallVector<Access,64> refs;
  SmallVector<Instruction*,16> remove;
  // No pointer comparisons, FP-to-integer conversion, data-dependent branch,
  // atomic/volatile access, external effects or untracked calls.
  for (auto &i:instructions(f)) {
    if (isa<FPMathOperator>(i) && i.getFastMathFlags().any()) fail("relaxed arithmetic");
    if (auto *r=dyn_cast<LoadInst>(&i)) {
      if (!r->isSimple() || !i.getType()->isDoubleTy() || r->getAlign().value()>8) fail("non-simple FP64 load");
      refs.push_back(access(i,r->getPointerOperand()));
    } else if (auto *w=dyn_cast<StoreInst>(&i)) {
      if (!w->isSimple() || !w->getValueOperand()->getType()->isDoubleTy() || w->getAlign().value()>8) fail("non-simple FP64 store");
      refs.push_back(access(i,w->getPointerOperand()));
      written.insert(refs.back().base->getArgNo());
    } else if (auto *ci=dyn_cast<IntrinsicInst>(&i)) {
      switch (ci->getIntrinsicID()) {
      case Intrinsic::fmuladd: case Intrinsic::fma: case Intrinsic::fabs:
      case Intrinsic::sqrt:
        if (!ci->getType()->isDoubleTy()) fail("intrinsic result");
        remove.push_back(ci); break;
      default: fail("unverified intrinsic");
      }
    } else if (auto *cmp=dyn_cast<ICmpInst>(&i)) {
      if (!cmp->getOperand(0)->getType()->isIntegerTy()) fail("address-dependent branch");
    } else if (isa<BranchInst>(i) || isa<ReturnInst>(i) || isa<GetElementPtrInst>(i) ||
               isa<SExtInst>(i) || isa<ZExtInst>(i) || isa<TruncInst>(i) ||
               isa<SIToFPInst>(i) || isa<UIToFPInst>(i) || isa<BinaryOperator>(i) ||
               i.getOpcode()==Instruction::FNeg || isa<PHINode>(i) || isa<SelectInst>(i)) {
      if (i.getType()->isPointerTy() && !isa<GetElementPtrInst>(i)) fail("pointer selection");
    } else fail(i.getOpcodeName());
    for (auto &v:i.operands()) {
      if (isa<UndefValue>(v) || isa<ConstantExpr>(v) || isa<GlobalVariable>(v))
        fail("untracked dependency");
    }
  }
  for (auto &a:refs) used.insert(a.base->getArgNo());
  for (auto &a:f->args())
    if (a.getType()->isPointerTy() && !used.count(a.getArgNo())) fail("unused pointer");
  if (written.empty()) fail("no FP64 delivery");
  for (unsigned i:written) writes.push_back(i);
  json::Object meta{{"signature",std::move(signature)},{"written",std::move(writes)}};
  f->setName("atft_replay");
  writeIR(*mod,argv[3]);
  f->setName("atft_extent");
  f->setAttributes(AttributeList{});
  for (auto &a:refs) {
    IRBuilder<> b(a.inst);
    Value *index=b.getInt64(0);
    for (auto *i:a.indices)
      index=b.CreateAdd(index,b.CreateSExtOrTrunc(i,b.getInt64Ty()));
    Value *end=b.CreateSelect(b.CreateICmpSLT(index,b.getInt64(0)),
                              b.getInt64(UINT64_MAX),b.CreateAdd(index,b.getInt64(1)));
    auto *prev=b.CreateLoad(b.getInt64Ty(),a.base);
    b.CreateStore(b.CreateSelect(b.CreateICmpUGT(end,prev),end,prev),a.base);
    if (isa<LoadInst>(a.inst)) a.inst->replaceAllUsesWith(ConstantFP::get(b.getDoubleTy(),0));
    a.inst->eraseFromParent();
  }
  for (auto *i:remove) {
    i->replaceAllUsesWith(ConstantFP::get(i->getType(),0));
    i->eraseFromParent();
  }
  writeIR(*mod,argv[4]);
  outs()<<json::Value(std::move(meta))<<"\n";
}
