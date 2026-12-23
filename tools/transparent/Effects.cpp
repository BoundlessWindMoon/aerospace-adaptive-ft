// Conservative replay for closed, deterministic numerical regions.
// First inline the reachable definitions. After CFG simplification, prove that
// memory locations, scratch sizes and control depend on integer parameters only.
#include "llvm/ADT/DenseMap.h"
#include "llvm/IR/IRBuilder.h"
#include "llvm/IR/InstIterator.h"
#include "llvm/IR/IntrinsicInst.h"
#include "llvm/IR/Verifier.h"
#include "llvm/IRReader/IRReader.h"
#include "llvm/Support/FileSystem.h"
#include "llvm/Support/JSON.h"
#include "llvm/Support/SourceMgr.h"
#include "llvm/Transforms/Utils/Cloning.h"
#include <map>
#include <set>
using namespace llvm;

[[noreturn]] static void fail(const Twine &why) {
  errs() << "not replayable: " << why << "\n";
  exit(2);
}

static void save(Module &m, const char *path) {
  if (verifyModule(m, &errs())) exit(1);
  std::error_code ec;
  raw_fd_ostream out(path, ec, sys::fs::OF_Text);
  if (ec) exit(1);
  m.print(out, nullptr);
}

static Function *target(CallInst &c) {
  auto *f = c.getCalledFunction();
  if (f && f->isVarArg()) fail("variadic call " + f->getName());
  if (!f || c.getCallingConv() != CallingConv::C ||
      c.hasOperandBundles() || c.isMustTailCall() || c.isConvergent())
    fail("indirect or unsupported call");
  return f;
}

static void inlineCalls(Function &f) {
  std::set<Function *> active, seen;
  std::function<void(Function *)> check = [&](Function *p) {
    if (active.count(p)) fail("recursive call");
    if (!seen.insert(p).second) return;
    active.insert(p);
    for (auto &i : instructions(p)) {
      if (auto *call = dyn_cast<CallInst>(&i)) {
        auto *callee = target(*call);
        if (!callee->isDeclaration()) {
          if (callee->isInterposable() || !callee->isDSOLocal())
            fail("replaceable definition");
          check(callee);
        } else if (!callee->isIntrinsic()) {
          auto name = callee->getName();
          if (name != "malloc" && name != "free" && name != "sqrt" &&
              name != "exp" && name != "pow")
            fail("unmodelled call " + name);
        }
      } else if (isa<CallBase>(i)) fail("exceptional call");
    }
    active.erase(p);
  };
  check(&f);
  unsigned budget = 64;
  for (;;) {
    CallInst *site = nullptr;
    for (auto &i : instructions(f))
      if (auto *c = dyn_cast<CallInst>(&i))
        if (!target(*c)->isDeclaration()) { site = c; break; }
    if (!site) break;
    InlineFunctionInfo info;
    if (!budget-- || !InlineFunction(*site, info).isSuccess())
      fail("cannot inline helper within expansion limit");
  }
  save(*f.getParent(), "inline.ll");
}

static void dimensionsOnly(Value *v, SmallPtrSetImpl<Value *> &seen) {
  if (!v->getType()->isIntegerTy()) fail("non-integer shape dependency");
  if (isa<ConstantInt>(v) || isa<Argument>(v) || !seen.insert(v).second) return;
  if (!(isa<BinaryOperator>(v) || isa<SExtInst>(v) || isa<ZExtInst>(v) ||
        isa<TruncInst>(v) || isa<ICmpInst>(v) || isa<SelectInst>(v) ||
        isa<PHINode>(v)))
    fail("data-dependent address, allocation or control");
  for (auto &operand : cast<Instruction>(v)->operands())
    dimensionsOnly(operand, seen);
}

struct Access {
  Instruction *site;
  unsigned slot;
  SmallVector<Value *, 4> indices;
};

// Identify the scaled part of an address (for example i * pitch + j).
// Never follow PHIs back into induction updates or a loop's control slice.
// dimensionsOnly has already excluded loads and other mutable inputs.
static bool scaledIndex(Value *v, DenseMap<Value *, bool> &scaled) {
  auto found = scaled.find(v);
  if (found != scaled.end()) return found->second;
  bool result = false;
  if (auto *cast = dyn_cast<CastInst>(v)) {
    result = scaledIndex(cast->getOperand(0), scaled);
  } else if (auto *op = dyn_cast<BinaryOperator>(v)) {
    unsigned code = op->getOpcode();
    if (code == Instruction::Mul || code == Instruction::Add || code == Instruction::Sub) {
      bool left = scaledIndex(op->getOperand(0), scaled);
      bool right = scaledIndex(op->getOperand(1), scaled);
      result = left || right || code == Instruction::Mul;
    }
  }
  scaled[v] = result;
  return result;
}

static void lower(Function &f) {
  auto &m = *f.getParent();
  auto &ctx = m.getContext();
  IRBuilder<> b(ctx);
  auto *i32 = b.getInt32Ty(), *i64 = b.getInt64Ty();
  auto *ptr = b.getPtrTy();
  auto *fp = b.getDoubleTy();
  const auto &dl = m.getDataLayout();
  if (dl.getPointerSizeInBits() != 64 || dl.getIndexSizeInBits(0) != 64 ||
      !dl.isLittleEndian()) fail("expected 64-bit little-endian layout");
  for (auto name : {"atft_workspace", "atft_extent", "atft_touch",
                    "atft_capacity", "atft_replay"})
    if (m.getNamedValue(name)) fail("reserved symbol");
  json::Array signature, types, writes, scratch, math;
  std::map<Value *, unsigned> roots;
  std::map<unsigned, Type *> elements;
  std::set<unsigned> written;
  std::set<StringRef> libs;
  SmallVector<Access, 32> refs;
  SmallVector<Instruction *, 16> erase, pure;
  SmallVector<std::pair<Instruction *, Value *>, 4> local;
  SmallPtrSet<Value *, 32> shape;
  std::map<Instruction *, CallInst *> heap;
  unsigned returns = 0;
  for (auto &a : f.args()) {
    if (a.getType() == i32) signature.push_back("int");
    else if (a.getType() == fp) signature.push_back("double");
    else if (a.getType() == ptr && !a.hasByValAttr() && !a.hasStructRetAttr() &&
             !a.hasInAllocaAttr() && a.getParamAlign().valueOrOne().value() <= 16) {
      signature.push_back("ptr");
      roots[&a] = a.getArgNo();
    } else fail("unsupported argument");
  }
  for (auto &i : instructions(f)) {
    if (isa<ReturnInst>(i)) { ++returns; continue; }
    Value *size = nullptr;
    if (auto *a = dyn_cast<AllocaInst>(&i)) {
      if (!a->isStaticAlloca() || a->getAlign().value() > 16 ||
          a->getType() != ptr || a->isArrayAllocation() ||
          !a->getAllocatedType()->isArrayTy())
        fail("unsupported stack storage");
      size = b.getInt64(dl.getTypeAllocSize(a->getAllocatedType()).getFixedValue());
      scratch.push_back("stack");
    } else if (auto *c = dyn_cast<CallInst>(&i)) {
      if (target(*c)->getName() != "malloc") continue;
      if (c->getType() != ptr || c->arg_size() != 1 ||
          c->getArgOperand(0)->getType() != i64 || c->getParent() != &f.getEntryBlock())
        fail("requires unconditional malloc(size_t)");
      size = c->getArgOperand(0);
      dimensionsOnly(size, shape);
      heap[c] = nullptr;
      scratch.push_back("heap");
    } else continue;
    roots[&i] = f.arg_size() + local.size();
    local.emplace_back(&i, size);
  }

  auto track = [&](Instruction &i, Value *p, Type *t, Align align, bool write) {
    if (!(t == fp || t->isFloatTy() || t->isIntegerTy(8) || t->isIntegerTy(16) ||
          t == i32 || t == i64) || align.value() > 16)
      fail("unsupported element type or alignment");
    Access ref{&i, 0, {}};
    while (auto *g = dyn_cast<GetElementPtrInst>(p)) {
      Type *source = g->getSourceElementType();
      if (!g->isInBounds()) fail("requires inbounds addressing");
      if (g->getNumIndices() == 2 && source->isArrayTy() &&
          isa<ConstantInt>(g->getOperand(1)) && cast<ConstantInt>(g->getOperand(1))->isZero()) source = source->getArrayElementType();
      else if (g->getNumIndices() != 1) fail("unsupported index layout");
      auto *idx = g->getOperand(g->getNumIndices());
      dimensionsOnly(idx, shape);
      if (source != t || idx->getType()->getIntegerBitWidth() > 64)
        fail("mixed element layout");
      ref.indices.push_back(idx);
      p = g->getPointerOperand();
    }
    if (!roots.count(p)) fail("untracked memory base");
    ref.slot = roots.at(p);
    auto &old = elements[ref.slot];
    if (old && old != t) fail("mixed slot type");
    old = t;
    if (write && ref.slot < f.arg_size()) written.insert(ref.slot);
    refs.push_back(ref);
  };


  for (auto &i : instructions(f)) {
    if (isa<FPMathOperator>(i) && i.getFastMathFlags().any()) fail("fast math");
    for (auto &v : i.operands())
      if (isa<UndefValue>(v) || isa<ConstantExpr>(v) || isa<GlobalVariable>(v))
        fail("untracked dependency");
    if (auto *load = dyn_cast<LoadInst>(&i)) {
      if (!load->isSimple()) fail("non-simple load");
      track(i, load->getPointerOperand(), i.getType(), load->getAlign(), false);
    } else if (auto *store = dyn_cast<StoreInst>(&i)) {
      if (!store->isSimple()) fail("non-simple store");
      track(i, store->getPointerOperand(), store->getValueOperand()->getType(),
            store->getAlign(), true);
    } else if (auto *branch = dyn_cast<BranchInst>(&i)) {
      if (branch->isConditional()) dimensionsOnly(branch->getCondition(), shape);
    } else if (auto *c = dyn_cast<CallInst>(&i)) {
      auto *callee = target(*c);
      auto name = callee->getName();
      if (!callee->isDeclaration()) fail("remaining helper");
      if (name == "malloc") continue;
      if (name == "free") {
        if (!c->getType()->isVoidTy() || c->arg_size() != 1 ||
            returns != 1 || !isa<ReturnInst>(c->getParent()->getTerminator()))
          fail("requires a single exit with matched free");
        auto *allocation = dyn_cast<Instruction>(c->getArgOperand(0));
        if (!heap.count(allocation) || heap.at(allocation)) fail("unmatched free");
        heap[allocation] = c;
        erase.push_back(c);
        continue;
      }
      switch (callee->getIntrinsicID()) {
      case Intrinsic::lifetime_start: case Intrinsic::lifetime_end:
        if (!isa<AllocaInst>(c->getArgOperand(1))) fail("unknown lifetime");
        erase.push_back(c);
        continue;
      case Intrinsic::fmuladd: case Intrinsic::fma: case Intrinsic::fabs:
      case Intrinsic::sqrt: case Intrinsic::smax: case Intrinsic::smin:
      case Intrinsic::umax: case Intrinsic::umin:
        break;
      default:
        if ((name != "exp" && name != "pow" && name != "sqrt") ||
            c->getType() != fp || c->arg_size() != (name == "pow" ? 2u : 1u))
          fail("unmodelled call " + name);
        for (auto &arg : c->args())
          if (arg->getType() != fp) fail("non-standard math argument");
        libs.insert(name);
      }
      pure.push_back(c);
    } else if (auto *op = dyn_cast<BinaryOperator>(&i)) {
      if (op->getType()->isIntegerTy()) {
        switch (op->getOpcode()) {
        case Instruction::Add: case Instruction::Sub: case Instruction::Mul:
          // Decide after collecting the entire transitive shape slice.
          break;
        case Instruction::And: case Instruction::Or: case Instruction::Xor: break;
        default: dimensionsOnly(op, shape);
        }
      }
    } else if (isa<ReturnInst>(i) || isa<AllocaInst>(i) || isa<GetElementPtrInst>(i) ||
               isa<SExtInst>(i) || isa<ZExtInst>(i) || isa<TruncInst>(i) ||
               isa<SIToFPInst>(i) || isa<UIToFPInst>(i) || isa<FCmpInst>(i) ||
               i.getOpcode() == Instruction::FNeg ||
               (isa<ICmpInst>(i) && i.getOperand(0)->getType()->isIntegerTy()) ||
               ((isa<PHINode>(i) || isa<SelectInst>(i)) && !i.getType()->isPointerTy())) {
      continue;
    } else fail(i.getOpcodeName());
  }
  for (auto &it : heap) {
    auto *release = it.second;
    if (!release) fail("missing free");
    for (auto &r : refs)
      if (r.slot == roots.at(it.first) && r.site->getParent() == release->getParent() &&
          release->comesBefore(r.site)) fail("access after free");
  }
  if (written.empty()) fail("no output");
  if (roots.size() != elements.size()) fail("unused memory root");
  for (unsigned n = 0; n < f.arg_size() + local.size(); ++n) {
    auto *t = elements[n];
    if (!t) types.push_back("");
    else if (t == fp) types.push_back("f64");
    else if (t->isFloatTy()) types.push_back("f32");
    else types.push_back("i" + std::to_string(t->getIntegerBitWidth()));
  }
  for (auto index : written) writes.push_back(index);
  for (auto name : libs) math.push_back(name);
  for (auto *i : erase) i->eraseFromParent();
  // Storage is acquired before either execution, sized by the shape pass.
  auto work = m.getOrInsertFunction("atft_workspace", ptr, i32);
  unsigned slot = f.arg_size();
  for (auto &it : local) {
    b.SetInsertPoint(it.first);
    auto *p = b.CreateCall(work, {b.getInt32(slot++)});
    it.first->replaceAllUsesWith(p);
    it.first->eraseFromParent();
    it.first = p;
  }
  f.setAttributes(AttributeList{});
  // Help LLVM hoist stride computations and keep accumulators in registers.
  // execute() checks disjoint live ranges and allocates disjoint saved
  // ranges. Limit hints to scaled accesses, leaving scalar recurrences alone.
  DenseMap<Value *, bool> scaled;
  for (const auto &r : refs) {
    if (r.slot >= f.arg_size()) continue;
    for (auto *index : r.indices)
      if (scaledIndex(index, scaled)) f.getArg(r.slot)->addAttr(Attribute::NoAlias);
  }
  // Preserve only existing flags for scaled address operations, under the
  // defined-input precondition. Data arithmetic must still wrap.
  auto clearWrap = [&](bool all) {
    for (auto &i : instructions(f)) {
      if (!all && scaled.lookup(&i)) continue;
      if (i.getOpcode() == Instruction::Add || i.getOpcode() == Instruction::Sub ||
          i.getOpcode() == Instruction::Mul) {
        auto &op = cast<BinaryOperator>(i);
        op.setHasNoSignedWrap(false);
        op.setHasNoUnsignedWrap(false);
      }
    }
  };
  clearWrap(false);
  f.setName("atft_replay");
  save(m, "replay.ll");

  // Compute all accesses on exactly the simplified CFG, without dereferencing
  // an application pointer, invoking libm, or allocating private storage.
  f.setAttributes(AttributeList{});
  clearWrap(true);
  f.setName("atft_extent");
  auto touch = m.getOrInsertFunction("atft_touch", b.getVoidTy(), i32, i64);
  auto capacity = m.getOrInsertFunction("atft_capacity", b.getVoidTy(), i32, i64);
  slot = f.arg_size();
  for (auto &it : local) {
    b.SetInsertPoint(it.first);
    b.CreateCall(capacity, {b.getInt32(slot++), it.second});
    it.first->replaceAllUsesWith(ConstantPointerNull::get(ptr));
    it.first->eraseFromParent();
  }
  // Reduce element counts in SSA. Calls on every access would prevent loop
  // optimizations and repeatedly access TLS just to update the same maximum.
  b.SetInsertPoint(&*f.getEntryBlock().getFirstInsertionPt());
  std::map<unsigned, AllocaInst *> counts;
  for (auto &it : elements) {
    if (!it.second) continue;
    counts[it.first] = b.CreateAlloca(i64);
    b.CreateStore(b.getInt64(0), counts[it.first]);
  }
  for (auto &r : refs) {
    b.SetInsertPoint(r.site);
    Value *idx = b.getInt64(0);
    for (auto *v : r.indices) idx = b.CreateAdd(idx, b.CreateSExtOrTrunc(v, i64));
    Value *end = b.CreateSelect(b.CreateICmpSLT(idx, b.getInt64(0)),
                                b.getInt64(UINT64_MAX), b.CreateAdd(idx, b.getInt64(1)));
    auto *counter = counts.at(r.slot);
    auto *old = b.CreateLoad(i64, counter);
    b.CreateStore(b.CreateSelect(b.CreateICmpUGT(end, old), end, old), counter);
    if (isa<LoadInst>(r.site))
      r.site->replaceAllUsesWith(Constant::getNullValue(r.site->getType()));
    r.site->eraseFromParent();
  }
  for (auto *i : pure) {
    i->replaceAllUsesWith(Constant::getNullValue(i->getType()));
    i->eraseFromParent();
  }
  for (auto &block : f) {
    if (!isa<ReturnInst>(block.getTerminator())) continue;
    b.SetInsertPoint(block.getTerminator());
    for (auto &it : counts)
      b.CreateCall(touch, {b.getInt32(it.first), b.CreateLoad(i64, it.second)});
  }
  save(m, "extent.ll");
  outs() << json::Value(json::Object{{"signature", std::move(signature)},
                                      {"elements", std::move(types)},
                                      {"written", std::move(writes)},
                                      {"scratch", std::move(scratch)},
                                      {"math", std::move(math)}}) << "\n";
}

int main(int argc, char **argv) {
  if (argc != 4) return 1;
  LLVMContext ctx;
  SMDiagnostic error;
  auto mod = parseIRFile(argv[1], error, ctx);
  if (!mod || verifyModule(*mod, &errs())) return 1;
  auto *f = mod->getFunction(argv[2]);
  if (!f || f->isDeclaration() || !f->getReturnType()->isVoidTy() || f->isVarArg() ||
      f->getCallingConv() != CallingConv::C) fail("unsupported ABI");
  if (StringRef(argv[3]) == "--inline") inlineCalls(*f);
  else if (StringRef(argv[3]) == "--lower") lower(*f);
  else return 1;
}

