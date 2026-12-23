// Instrument optimized LLVM values in the entire project call graph of work().
// The driver, the comparison oracle and the target selector live in separate objects.
#include "llvm/IR/IRBuilder.h"
#include "llvm/IR/InstIterator.h"
#include "llvm/IR/Module.h"
#include "llvm/IR/Verifier.h"
#include "llvm/IRReader/IRReader.h"
#include "llvm/Support/SourceMgr.h"
#include "llvm/Support/FileSystem.h"
#include "llvm/Bitcode/BitcodeWriter.h"
#include <set>
using namespace llvm;

static StringRef category(Instruction &I) {
    auto *T = I.getType()->getScalarType();
    if (isa<LoadInst>(I) && (T->isIntegerTy() || T->isFloatingPointTy())) return "load";
    if (isa<CmpInst>(I)) return "cmp";
    if (T->isDoubleTy() && (I.isBinaryOp() || I.getOpcode()==Instruction::FNeg))
        return "fp64";
    if (T->isDoubleTy()) if (auto *call = dyn_cast<CallBase>(&I)) {
        auto *f = call->getCalledFunction();
        if (f && (f->getIntrinsicID()==Intrinsic::fma ||
                  f->getIntrinsicID()==Intrinsic::fmuladd)) return "fp64";
    }
    return "";
}

int main(int argc, char **argv) {
    if (argc!=3) return 2;
    LLVMContext C;
    SMDiagnostic err;
    auto M=parseIRFile(argv[1],err,C);
    if (!M) { err.print(argv[0],errs()); return 2; }
    std::set<Function*> scope;
    std::vector<Function*> todo{M->getFunction("work")};
    while (!todo.empty()) {
        auto *F=todo.back(); todo.pop_back();
        if (!F || !scope.insert(F).second) continue;
        for (auto &I : instructions(F)) if (auto *cb=dyn_cast<CallBase>(&I)) {
            if (cb->isInlineAsm()) continue;
            auto *callee=cb->getCalledFunction();
            if (!callee) { errs()<<"unresolved call in "<<F->getName()<<"\n"; return 3; }
            if (!callee->isDeclaration()) todo.push_back(callee);
        }
    }
    auto hook=M->getOrInsertFunction("fi_value", Type::getVoidTy(C),
        Type::getInt32Ty(C), Type::getInt32Ty(C), PointerType::getUnqual(C), Type::getInt32Ty(C));
    unsigned id=0;
    outs()<<"id,function,op,bits,category,role,pairable\n";
    for (auto &F : *M) {
        if (!scope.count(&F)) continue;
        auto fn=F.getName();
        bool kernel=fn.endswith("_pb_2mm") || fn.endswith("_pb_3mm") ||
                    fn.endswith("_cnn_conv_gemm") || fn.endswith("_cnn_readout");
        bool tagged=false;
        std::vector<Instruction*> chosen;
        for (auto &I : instructions(F)) {
            if (!category(I).empty()) chosen.push_back(&I);
            if (I.getMetadata("atft.site.key") && category(I)=="fp64") tagged=true;
        }
        IRBuilder<> start(&*F.getEntryBlock().getFirstInsertionPt());
        auto *buf=start.CreateAlloca(ArrayType::get(start.getInt8Ty(),128));
        for (auto *I : chosen) {
            auto cat=category(*I);
            unsigned bits=I->getType()->getPrimitiveSizeInBits().getFixedValue();
            if (!bits || bits>1024) return 4;
            bool internal=I->getMetadata("atft.replica") || I->getMetadata("atft.voter.internal")
                || I->getName().startswith("atft.")
                || (fn.startswith("dmr_") && tagged && cat=="fp64" && !I->getMetadata("atft.site.key"));
            auto role=kernel ? (internal ? "aux" : "kernel") :
                      (fn=="work" ? "decision" : (fn.startswith("atft_") ? "runtime" : "guard"));
            outs()<<++id<<","<<fn<<","<<I->getOpcodeName();
            if (auto *cmp=dyn_cast<CmpInst>(I))
                outs()<<"."<<cmp->getPredicateName(cmp->getPredicate())<<"."<<*I->getOperand(0)->getType();
            if (auto *cb=dyn_cast<CallBase>(I)) outs()<<"."<<cb->getCalledFunction()->getName();
            outs()<<"."<<*I->getType()<<","<<bits<<","<<cat<<","<<role<<","<<(kernel&&!internal)<<"\n";
            // Snapshot existing uses first so the hook cannot rewrite itself.
            SmallVector<Use*,16> uses;
            for (auto &U:I->uses()) uses.push_back(&U);
            IRBuilder<> b(I->getNextNode());
            auto *ty=Type::getIntNTy(C,bits);
            Value *v=b.CreateBitCast(b.CreateFreeze(I),ty);
            b.CreateAlignedStore(v,buf,Align(1));
            // Anchor comparison profiles to progress through the primary data
            // loads. Equal loop trip counts alone cannot identify a matrix stage.
            int anchor=kernel && !internal && cat=="load" &&
                       I->getType()->getScalarType()->isDoubleTy();
            b.CreateCall(hook,{b.getInt32(id), b.getInt32(bits), buf,
                               b.getInt32(cat=="cmp" ? 2 : anchor)});
            Value *out=b.CreateBitCast(b.CreateAlignedLoad(ty,buf,Align(1)),I->getType());
            for (auto *U:uses) U->set(out);
        }
    }
    if (!id || verifyModule(*M,&errs())) return 5;
    std::error_code ec;
    raw_fd_ostream out(argv[2],ec,sys::fs::OF_None);
    if (ec) return 6;
    WriteBitcodeToFile(*M,out);
    return 0;
}

