// Experimental lowering after the existing edge analysis. Markers from
// edge-fi describe protected operands, and are erased in the timing module.
#include "llvm/Analysis/LoopInfo.h"
#include "llvm/IR/InstIterator.h"
#include "llvm/IR/IRBuilder.h"
#include "llvm/Passes/PassBuilder.h"
#include "llvm/Passes/PassPlugin.h"
using namespace llvm;
namespace {
struct Observe : PassInfoMixin<Observe> {
  bool fi;
  explicit Observe(bool fi) : fi(fi) {}
  PreservedAnalyses run(Function &F, FunctionAnalysisManager &AM) {
    SmallVector<CallInst *,4> erase;
    SmallVector<LoadInst *,2> reads;
    for (auto &I: instructions(F)) {
      auto *C=dyn_cast<CallInst>(&I);
      if (!C || !C->getCalledFunction()) continue;
      auto N=C->getCalledFunction()->getName();
      if (N=="edge_use") {
        auto *R=dyn_cast<LoadInst>(C->getNextNode());
        if (!R || !R->getType()->isDoubleTy() || !R->isSimple() ||
            R->getPointerOperand()!=C->getArgOperand(1))
          report_fatal_error("unknown use marker");
        reads.push_back(R);
      }
      if (!fi && (N=="edge_use" || N=="edge_last")) erase.push_back(C);
    }
    if (reads.empty()) return PreservedAnalyses::all();
    auto &LI=AM.getResult<LoopAnalysis>(F);
    BasicBlock *H=reads[0]->getParent();
    Loop *L=LI.getLoopFor(H);
    if (!L || L->getLoopDepth()!=3 || L->getNumBlocks()!=1 ||
        L->getLoopLatch()!=H || !L->getLoopPreheader() || !L->getExitBlock() ||
        L->getExitBlock()->getSinglePredecessor()!=H || reads.size()>2)
      report_fatal_error("expected a single scalar reduction with dedicated exit");
    Loop *J=L->getParentLoop();
    auto *row=J->getParentLoop()->getCanonicalInductionVariable();
    auto *col=J->getCanonicalInductionVariable();
    if (!row || !col || !L->getCanonicalInductionVariable())
      report_fatal_error("expected increasing canonical indices");
    IRBuilder<> B(&*H->begin());
    auto *acc=B.CreatePHI(B.getInt64Ty(),2,"observed");
    acc->addIncoming(B.getInt64(0),L->getLoopPreheader());
    B.SetInsertPoint(H->getTerminator());
    Value *h=acc;
    for (auto *x:reads) {
      if (x->getParent()!=H) report_fatal_error("multiple use sites");
      h=B.CreateXor(h,B.CreateBitCast(x,B.getInt64Ty()));
    }
    acc->addIncoming(h,H);
    B.SetInsertPoint(&*L->getExitBlock()->getFirstInsertionPt());
    auto judge=F.getParent()->getOrInsertFunction("check_output_use",B.getVoidTy(),
                  B.getInt64Ty(),B.getInt64Ty(),B.getInt64Ty());
    B.CreateCall(judge,{B.CreateZExtOrTrunc(row,B.getInt64Ty()),
                        B.CreateZExtOrTrunc(col,B.getInt64Ty()),h});
    errs()<<"OBSERVE,"<<F.getName()<<",loads="<<reads.size()<<"\n";
    for (auto *C:erase) C->eraseFromParent();
    return PreservedAnalyses::none();
  }
};
}
extern "C" LLVM_ATTRIBUTE_WEAK PassPluginLibraryInfo llvmGetPassPluginInfo() {
  return {LLVM_PLUGIN_API_VERSION,"Observe","1",[](PassBuilder &PB) {
    PB.registerPipelineParsingCallback([](StringRef N,FunctionPassManager &PM,
                                            ArrayRef<PassBuilder::PipelineElement>) {
      if (N!="observe" && N!="observe-fi") return false;
      PM.addPass(Observe(N=="observe-fi"));
      return true;
    });
  }};
}
