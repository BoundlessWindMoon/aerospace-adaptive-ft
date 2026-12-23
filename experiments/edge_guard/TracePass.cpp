// Recover a postfix program for each scalar store, including actual load and
// store addresses. Trace only arithmetic with no control-dependent operands.
#include "llvm/IR/InstIterator.h"
#include "llvm/IR/IRBuilder.h"
#include "llvm/Passes/PassBuilder.h"
#include "llvm/Passes/PassPlugin.h"
using namespace llvm;
namespace {
struct Trace : PassInfoMixin<Trace> {
  PreservedAnalyses run(Function &F,FunctionAnalysisManager &) {
    SmallVector<StoreInst *,16> writes;
    for (auto &I:instructions(F))
      if (auto *S=dyn_cast<StoreInst>(&I)) writes.push_back(S);
    IRBuilder<> B(F.getContext());
    auto obs=F.getParent()->getOrInsertFunction("memory_event",B.getVoidTy(),B.getInt32Ty(),
                                                B.getPtrTy(),B.getDoubleTy());
    auto event=[&](int code,Value *addr=nullptr,Value *value=nullptr) {
      B.CreateCall(obs,{B.getInt32(code),addr?addr:ConstantPointerNull::get(B.getPtrTy()),
                        value?value:ConstantFP::get(B.getDoubleTy(),0.)});
    };
    for (auto *S:writes) {
      B.SetInsertPoint(S);
      std::function<void(Value *)> visit=[&](Value *v) {
        if (!v->getType()->isDoubleTy()) report_fatal_error("non-FP64 store operand");
        if (isa<ConstantFP>(v) || isa<Argument>(v)) event(0,nullptr,v);
        else if (auto *L=dyn_cast<LoadInst>(v)) {
          if (L->getParent()!=S->getParent() || !L->isSimple())
            report_fatal_error("cross-block or volatile operand");
          event(1,L->getPointerOperand(),v);
        } else if (auto *O=dyn_cast<BinaryOperator>(v)) {
          bool mul=O->getOpcode()==Instruction::FMul;
          if ((!mul && O->getOpcode()!=Instruction::FAdd) || O->getFastMathFlags().any())
            report_fatal_error("expected ordered add or multiply");
          visit(O->getOperand(0));
          visit(O->getOperand(1));
          event(mul?3:2);
        } else report_fatal_error("unsupported scalar expression");
      };
      visit(S->getValueOperand());
      B.SetInsertPoint(S->getNextNode());
      event(4,S->getPointerOperand(),S->getValueOperand());
    }
    return PreservedAnalyses::none();
  }
};
}
extern "C" LLVM_ATTRIBUTE_WEAK PassPluginLibraryInfo llvmGetPassPluginInfo() {
  return {LLVM_PLUGIN_API_VERSION,"TraceStores","1",[](PassBuilder &PB) {
    PB.registerPipelineParsingCallback([](StringRef N,FunctionPassManager &PM,
                                          ArrayRef<PassBuilder::PipelineElement>) {
      if (N!="trace-stores") return false;
      PM.addPass(Trace());
      return true;
    });
  }};
}
