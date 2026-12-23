// Experimental post-pass over AdaptiveFT's normalized FP64 contractions.
// No benchmark symbols, SSA names, dimension constants or FI outcomes in the matcher.
#include "llvm/Analysis/LoopInfo.h"
#include "llvm/Analysis/PostDominators.h"
#include "llvm/Analysis/ValueTracking.h"
#include "llvm/IR/Dominators.h"
#include "llvm/IR/InstIterator.h"
#include "llvm/IR/InlineAsm.h"
#include "llvm/IR/IRBuilder.h"
#include "llvm/IR/IntrinsicInst.h"
#include "llvm/Passes/PassBuilder.h"
#include "llvm/Passes/PassPlugin.h"
#include "llvm/Transforms/Utils/BasicBlockUtils.h"
using namespace llvm;

namespace {
StringRef calleeName(CallInst *C) {
  return C && C->getCalledFunction() ? C->getCalledFunction()->getName() : "";
}
Value *arg(CallInst *C, unsigned i) { return C->getArgOperand(i); }
bool one(Value *V) {
  auto *X = dyn_cast<ConstantFP>(V);
  return X && X->isExactlyValue(1.);
}
bool zero(Value *V) { return isa<Constant>(V) && cast<Constant>(V)->isNullValue(); }
bool unit(Value *V) { return isa<ConstantInt>(V) && cast<ConstantInt>(V)->isOne(); }
bool ordered(CallInst *P, CallInst *C, DominatorTree &DT, PostDominatorTree &PD) {
  return DT.dominates(P, C) && PD.dominates(C->getParent(), P->getParent());
}
struct EdgePass : PassInfoMixin<EdgePass> {
  bool inject;
  explicit EdgePass(bool fi) : inject(fi) {}
  bool match(Function &F, FunctionAnalysisManager &AM) {
    auto &DT = AM.getResult<DominatorTreeAnalysis>(F);
    auto &PD = AM.getResult<PostDominatorTreeAnalysis>(F);
    auto &LI = AM.getResult<LoopAnalysis>(F);
    SmallVector<CallInst *, 4> stages;
    CallInst *pre = nullptr;
    for (Instruction &I : instructions(F)) {
      auto *C = dyn_cast<CallInst>(&I);
      StringRef n = calleeName(C);
      if (n == "atft_abft_pre_bilinear_gen" || n == "atft_abft_pre_region") {
        if (pre) return false;
        pre = C;
      }
      if (n == "atft_abft_check_matrix_const" || n == "atft_abft_post_gemm" ||
          n == "atft_abft_post_bilinear_gen") {
        if (LI.getLoopFor(C->getParent())) return false;
        stages.push_back(C);
      }
    }
    if (stages.empty()) return false;
    CallInst *C = stages.pop_back_val();
    bool bil = calleeName(C) == "atft_abft_post_bilinear_gen";
    bool init = calleeName(C) == "atft_abft_check_matrix_const";
    if (!one(arg(C,bil ? 18 : 9)) || (init && !zero(arg(C,10)))) return false;
    if (!init && (!pre || !ordered(pre,C,DT,PD) || arg(pre,0) != arg(C,0) ||
                  arg(pre,1) != arg(C,bil?5:3) || arg(pre,2) != arg(C,bil?6:4) ||
                  arg(pre,3) != arg(C,bil?8:6) || arg(pre,bil?7:5) != arg(C,bil?24:12)))
      return false;
    if (bil && (calleeName(pre)!="atft_abft_pre_bilinear_gen" ||
                !zero(arg(C,3)) || !zero(arg(C,4)) || !unit(arg(C,9)) ||
                !unit(arg(C,11)) || !unit(arg(C,13)) || !one(arg(C,19)) ||
                !zero(arg(C,20)) || !zero(arg(C,21)) ||
                !unit(arg(pre,4)) || !zero(arg(pre,5)))) return false;
    if (!init && !bil && calleeName(pre)!="atft_abft_pre_region") return false;
    Value *out=arg(C,0), *x[]={arg(C,1),arg(C,2)};
    Value *m=arg(C,bil?5:3), *n=arg(C,bil?6:4), *k=arg(C,bil?7:5);
    Value *ld[]={arg(C,bil?10:7),arg(C,bil?12:8)};
    Value *rows[]={m,k}, *cols[]={k,n};
    if (x[0]==x[1] || out==x[0] || out==x[1]) return false;
    CallInst *src[]={nullptr,nullptr};
    for (auto *P : stages) {
      unsigned s = arg(P,0)==x[1];
      if (calleeName(P)!="atft_abft_check_matrix_const" || arg(P,0)!=x[s] ||
          !ordered(P,C,DT,PD) || src[s] || arg(P,3)!=rows[s] ||
          arg(P,4)!=cols[s] || arg(P,6)!=ld[s] || !zero(arg(P,10))) return false;
      src[s]=P;
    }
    // The pre hook can also seal an opaque temporary written before the
    // contraction. It cannot license replay of its producer.
    bool written[2]={};
    if (bil)
      for (auto &I : instructions(F))
        if (auto *S = dyn_cast<StoreInst>(&I))
          for (int s=0;s<2;s++)
            if (getUnderlyingObject(S->getPointerOperand())==x[s] &&
                !DT.dominates(pre,S) && !DT.dominates(C,S)) written[s]=true;
    int mask=0;
    LoadInst *read[2]={};
    for (int s=0;s<2;s++) {
      if (!src[s] && !written[s]) continue;
      CallInst *start=src[s]?src[s]:pre;
      if (LI.getLoopFor(start->getParent())) return false;
      // Require one scalar dynamic-use site in the contraction, no other
      // writer to the sealed buffer. Distinct bases are guarded at runtime.
      for (auto &I : instructions(F)) {
        if (&I==start || &I==C || !DT.dominates(start,&I) || DT.dominates(C,&I)) continue;
        if (auto *L=dyn_cast<LoadInst>(&I)) {
          if (getUnderlyingObject(L->getPointerOperand())!=x[s]) continue;
          if (read[s] || !L->isSimple() || !L->getType()->isDoubleTy() ||
              !LI.getLoopFor(L->getParent())) return false;
          read[s]=L;
        }
        if (!I.mayWriteToMemory()) continue;
        Value *dst=nullptr;
        if (auto *S=dyn_cast<StoreInst>(&I)) dst=getUnderlyingObject(S->getPointerOperand());
        else if (auto *M=dyn_cast<MemSetInst>(&I)) dst=getUnderlyingObject(M->getDest());
        else if (auto *T=dyn_cast<CallInst>(&I)) {
          if (T==pre || T==src[1-s] || calleeName(T)=="atft_abft_scratch") continue;
          if (T->isInlineAsm() && cast<InlineAsm>(T->getCalledOperand())->getAsmString().empty())
            continue; // AdaptiveFT pointer barrier.
        }
        if (!dst || (dst!=out && !(src[1-s] && dst==x[1-s]))) return false;
      }
      if (!read[s]) return false;
      mask|=1<<s;
    }
    if (!mask) return false;
    // Check that the use feeds a scalar multiply/add stored back to C.
    for (int s=0;s<2;s++) if (read[s]) {
      bool found=false;
      for (auto *u:read[s]->users()) if (auto *mul=dyn_cast<BinaryOperator>(u))
        if (mul->getOpcode()==Instruction::FMul && !mul->getFastMathFlags().any())
          for (auto *v:mul->users()) if (auto *add=dyn_cast<BinaryOperator>(v))
            if (add->getOpcode()==Instruction::FAdd && !add->getFastMathFlags().any())
              for (auto *w:add->users()) if (auto *st=dyn_cast<StoreInst>(w))
                found |= getUnderlyingObject(st->getPointerOperand())==out;
      if (!found) return false;
    }
    Module *M=F.getParent();
    IRBuilder<> B(C);
    Value *null=ConstantPointerNull::get(B.getPtrTy());
    auto call=[&](StringRef N, Type *R, ArrayRef<Value *> args) {
      SmallVector<Type *,16> tys;
      for (auto *a:args) tys.push_back(a->getType());
      return B.CreateCall(M->getOrInsertFunction(N,FunctionType::get(R,tys,false)),args);
    };
    for (int s=0;s<2;s++) if (read[s]) {
      auto *P=src[s];
      auto *start=P?P:pre;
      B.SetInsertPoint(start->getNextNode());
      call("edge_open", B.getVoidTy(), {B.getInt32(s),x[s],rows[s],cols[s],ld[s],
           P?arg(P,1):null,P?arg(P,2):null,P?arg(P,5):B.getInt32(0),
           P?arg(P,7):B.getInt64(0),P?arg(P,8):B.getInt64(0),
           P?arg(P,9):ConstantFP::get(B.getDoubleTy(),1.)});
      if (inject) {
        B.SetInsertPoint(read[s]);
        call("edge_use",B.getVoidTy(),{B.getInt32(s),read[s]->getPointerOperand()});
      }
      errs()<<"EDGE,"<<F.getName()<<","<<(s?"right":"left")<<","
            <<(P?"replay":"opaque")<<","<<(s?"column":"row")
            <<",depth="<<LI.getLoopDepth(read[s]->getParent())<<"\n";
    }
    B.SetInsertPoint(C);
    if (inject) call("edge_last",B.getVoidTy(),{out});
    Value *status=call("edge_close",B.getInt32Ty(),{B.getInt32(mask),out,x[0],x[1],m,n,k,
                arg(C,bil?8:6),ld[0],ld[1],init?ConstantFP::get(B.getDoubleTy(),0.):arg(C,bil?19:10),
                init?null:arg(C,bil?24:12),B.getInt32(!init)});
    // A certified tolerance decision or a reject must not be overwritten
    // by the legacy row repair. Exact replays still pass through ABFT.
    Value *normal=B.CreateICmpEQ(status,B.getInt32(0));
    auto *term=SplitBlockAndInsertIfThen(normal,C,false);
    C->moveBefore(term);
    C->setTailCallKind(CallInst::TCK_None);
    return true;
  }
  PreservedAnalyses run(Function &F, FunctionAnalysisManager &AM) {
    return match(F,AM)?PreservedAnalyses::none():PreservedAnalyses::all();
  }
};
}
extern "C" LLVM_ATTRIBUTE_WEAK PassPluginLibraryInfo llvmGetPassPluginInfo() {
  return {LLVM_PLUGIN_API_VERSION,"EdgeGuard","1",[](PassBuilder &PB) {
    PB.registerPipelineParsingCallback([](StringRef N, FunctionPassManager &PM,
                                          ArrayRef<PassBuilder::PipelineElement>) {
      if (N!="edge-guard" && N!="edge-fi") return false;
      PM.addPass(EdgePass(N=="edge-fi"));
      return true;
    });
  }};
}
