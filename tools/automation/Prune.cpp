// Operate on the very same post-AdaptiveFT module for both arms of a pair.
// Never remove the snapshot, scratch, vote, DMR, or delivery code.
#include "llvm/IR/CFG.h"
#include "llvm/IR/IRBuilder.h"
#include "llvm/IR/InstIterator.h"
#include "llvm/IR/Module.h"
#include "llvm/IR/Verifier.h"
#include "llvm/IRReader/IRReader.h"
#include "llvm/Support/FileSystem.h"
#include "llvm/Support/SourceMgr.h"
#include <map>
#include <set>

using namespace llvm;

namespace {
[[noreturn]] void fail(StringRef why) {
  errs() << why << "\n";
  exit(2);
}

bool known(CallInst &call) {
  auto *f = call.getCalledFunction();
  if (!f || !f->isDeclaration() || !call.getType()->isVoidTy() ||
      !call.getMetadata("atft.voter.internal") || call.hasOperandBundles())
    return false;
  auto name = f->getName();
  unsigned n = call.arg_size();
  if (name == "atft_abft_check_matrix_const") return n == 11;
  if (name == "atft_abft_post_gemm") return n == 13;
  if (name != "atft_abft_post_bilinear_gen" || n != 25) return false;
  auto *tri = dyn_cast<ConstantInt>(call.getArgOperand(20));
  return tri && tri->isZero() && isa<ConstantPointerNull>(call.getArgOperand(3)) &&
         isa<ConstantPointerNull>(call.getArgOperand(4));
}

// Jump threading can clone a single source-level check. Require identical
// argument values and exactly one visit along every path reaching a return.
bool exactlyOnce(Function &f, ArrayRef<CallInst *> group) {
  std::set<Instruction *> calls;
  for (auto *call : group) {
    auto *first = group.front();
    if (call->getCalledFunction() != first->getCalledFunction() ||
        call->arg_size() != first->arg_size()) return false;
    for (unsigned i = 0; i < call->arg_size(); ++i)
      if (call->getArgOperand(i) != first->getArgOperand(i)) return false;
    calls.insert(call);
  }
  using State = std::pair<BasicBlock *, bool>;
  SmallVector<State, 16> work{{&f.getEntryBlock(), false}};
  std::set<State> visited;
  bool returned = false;
  while (!work.empty()) {
    auto state = work.pop_back_val();
    if (!visited.insert(state).second) continue;
    auto [bb, hit] = state;
    for (auto &inst : *bb) {
      if (!calls.count(&inst)) continue;
      if (hit) return false;
      hit = true;
    }
    if (isa<ReturnInst>(bb->getTerminator())) {
      if (!hit) return false;
      returned = true;
    }
    for (auto *succ : successors(bb)) work.push_back({succ, hit});
  }
  return returned;
}

// An independent stress test on optimized SSA values. These sites are outside
// the single-store proof. Assign IDs before removal, in original IR order.
void instrument(Function &f, ArrayRef<Instruction *> sites) {
  auto &m = *f.getParent();
  if (m.getNamedValue("probe_result")) fail("probe name conflict");
  for (unsigned id = 0; id < sites.size(); ++id) {
    auto *op = sites[id];
    IRBuilder<> b(op->getNextNode());
    auto *d = b.getDoubleTy();
    auto hook = m.getOrInsertFunction("probe_result", d, d, b.getInt32Ty());
    auto *v = b.CreateCall(hook, {op, b.getInt32(id)});
    op->replaceUsesWithIf(v, [&](Use &u) { return u.getUser() != v; });
    outs() << "site\t" << id << "\t" << op->getOpcodeName() << "\n";
  }
}
} // namespace

int main(int argc, char **argv) {
  if (argc < 5) fail("input.ll entry output.ll clean|probe [eligible slots...]");
  LLVMContext context;
  SMDiagnostic diag;
  auto mod = parseIRFile(argv[1], diag, context);
  if (!mod) { diag.print(argv[0], errs()); return 1; }
  if (verifyModule(*mod, &errs())) return 1;
  auto *f = mod->getFunction(argv[2]);
  if (!f || f->isDeclaration()) fail("missing entry");
  std::set<unsigned> eligible, inputs;
  for (int i = 5; i < argc; ++i) {
    unsigned slot;
    StringRef s(argv[i]);
    bool readOnly = s.consume_front("r");
    if (s.getAsInteger(10, slot) || slot >= f->arg_size() ||
        !f->getArg(slot)->getType()->isPointerTy()) fail("bad slot");
    if (!readOnly) eligible.insert(slot);
    inputs.insert(slot);
  }
  std::map<unsigned, SmallVector<CallInst *, 2>> byBuffer;
  SmallVector<Instruction *, 32> sites;
  bool unknown = false;
  for (auto &inst : instructions(*f)) {
    if (inst.getType()->isDoubleTy() && !inst.getMetadata("atft.replica") &&
        !inst.getMetadata("atft.voter.internal") &&
        (isa<LoadInst>(inst) || inst.getOpcode() == Instruction::FMul ||
         inst.getOpcode() == Instruction::FAdd))
      sites.push_back(&inst);
    auto *call = dyn_cast<CallInst>(&inst);
    if (!call || !call->getCalledFunction()) continue;
    auto name = call->getCalledFunction()->getName();
    if (!name.startswith("atft_abft_post_") && !name.startswith("atft_abft_check_")) continue;
    auto *a = call->arg_empty() ? nullptr : dyn_cast<Argument>(call->getArgOperand(0));
    if (!a || !known(*call)) {
      unknown = true;
      outs() << "keep\t-\t" << name << "\tunknown ABI\n";
      continue;
    }
    byBuffer[a->getArgNo()].push_back(call);
  }
  if (StringRef(argv[4]) == "probe") instrument(*f, sites);
  else if (StringRef(argv[4]) != "clean") fail("invalid instrumentation mode");

  for (auto &item : byBuffer) {
    auto slot = item.first;
    auto *first = item.second.front();
    StringRef reason;
    if (unknown) reason = "unbound local check";
    else if (!eligible.count(slot)) reason = "no certificate";
    else if (!exactlyOnce(*f, item.second)) reason = "ambiguous checks";
    else {
      for (int i : {1, 2}) {
        auto *a = dyn_cast<Argument>(first->getArgOperand(i));
        if (!a || !a->getType()->isPointerTy() || !inputs.count(a->getArgNo()))
          reason = "unverified operand";
      }
    }
    outs() << (reason.empty() ? "drop" : "keep") << "\t" << slot << "\t"
           << first->getCalledFunction()->getName() << "\t"
           << (reason.empty() ? "covered" : reason) << "\n";
    for (auto *call : item.second) {
      if (StringRef(argv[4]) == "probe") {
        IRBuilder<> b(call);
        auto hook = mod->getOrInsertFunction("probe_matrix", b.getVoidTy(),
                                             f->getArg(slot)->getType(), b.getInt32Ty());
        b.CreateCall(hook, {f->getArg(slot), b.getInt32(slot)});
      }
      if (reason.empty()) call->eraseFromParent();
    }
  }
  if (verifyModule(*mod, &errs())) return 1;
  std::error_code ec;
  raw_fd_ostream out(argv[3], ec);
  if (ec) fail("cannot write module");
  mod->print(out, nullptr);
  return 0;
}
