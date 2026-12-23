// Opt-in lowering for private read/write buffers. Keep the two comparisons
// and the mismatch vote inserted by AdaptiveFTPass, remove only a branch.
// Usage: predicate input.ll function private-arg-index output.ll
#include "llvm/Analysis/ValueTracking.h"
#include "llvm/IR/IRBuilder.h"
#include "llvm/IR/InlineAsm.h"
#include "llvm/IR/Module.h"
#include "llvm/IR/Verifier.h"
#include "llvm/IRReader/IRReader.h"
#include "llvm/Support/SourceMgr.h"
#include "llvm/Support/raw_ostream.h"
#include "llvm/Transforms/Utils/Local.h"

using namespace llvm;

static bool lower(BranchInst *br, Argument *buffer) {
    if (!br->isConditional()) return false;
    auto *cmp = dyn_cast<FCmpInst>(br->getCondition());
    if (!cmp || cmp->getParent() != br->getParent()) return false;
    auto *arm = br->getSuccessor(0);
    auto *join = br->getSuccessor(1);
    auto *end = dyn_cast<BranchInst>(arm->getTerminator());
    if (arm == join || arm->getSinglePredecessor() != br->getParent() ||
        arm->size() != 2 || !end || end->isConditional() ||
        end->getSuccessor(0) != join || isa<PHINode>(join->front())) return false;
    auto *st = dyn_cast<StoreInst>(&arm->front());
    if (!st || !st->isSimple() || getUnderlyingObject(st->getPointerOperand()) != buffer)
        return false;
    for (Value *v : cmp->operands()) {
        auto *ld = dyn_cast<LoadInst>(v);
        if (!ld || !ld->isSimple() || ld->getParent() != br->getParent() ||
            ld->getPointerOperand() != st->getPointerOperand() ||
            ld->getAlign() < st->getAlign()) continue;
        for (auto *i = ld->getNextNode(); i != br; i = i->getNextNode()) {
            if (!i->mayWriteToMemory()) continue;
            // AdaptiveFT's empty identity asm makes the second load independent.
            auto *call = dyn_cast<CallInst>(i);
            auto *barrier = call ? dyn_cast<InlineAsm>(call->getCalledOperand()) : nullptr;
            if (!barrier || !barrier->getAsmString().empty() ||
                barrier->getConstraintString() != "=r,0") return false;
        }
        IRBuilder<> b(br);
        auto *value = b.CreateSelect(cmp, st->getValueOperand(), ld);
        b.CreateAlignedStore(value, st->getPointerOperand(), st->getAlign());
        br->setCondition(b.getFalse());
        ConstantFoldTerminator(br->getParent(), false);
        return true;
    }
    return false;
}

int main(int argc, char **argv) {
    if (argc != 5) return 1;
    LLVMContext ctx;
    SMDiagnostic diag;
    auto mod = parseIRFile(argv[1],diag,ctx);
    if (!mod) { diag.print(argv[0],errs()); return 1; }
    auto *f = mod->getFunction(argv[2]);
    unsigned index;
    if (!f || StringRef(argv[3]).getAsInteger(10,index) || index>=f->arg_size()) return 1;
    int count = 0;
    for (auto &bb : *f)
        if (auto *br = dyn_cast<BranchInst>(bb.getTerminator()))
            count += lower(br, f->getArg(index));
    removeUnreachableBlocks(*f);
    if (verifyModule(*mod,&errs())) return 1;
    std::error_code ec;
    raw_fd_ostream out(argv[4],ec);
    if (ec) return 1;
    mod->print(out,nullptr);
    outs() << count << "\n";
}
