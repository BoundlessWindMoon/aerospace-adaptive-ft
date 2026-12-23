#include "Access.h"

int main(int argc, char **argv) {
  if (argc<3) return 1;
  LLVMContext ctx;
  SMDiagnostic err;
  auto M=parseIRFile(argv[1],err,ctx);
  if (!M) { err.print(argv[0],errs()); return 1; }
  for (int n=2;n<argc;++n) {
    if (StringRef(argv[n]) == "--expressions") continue;
    auto *f=M->getFunction(argv[n]);
    if (!f || f->isDeclaration()) reject("missing function");
    outs() << "function\t" << f->getName();
    for (auto &a : f->args())
      if (a.getType()->isIntegerTy(32)) outs() << "\tp" << a.getArgNo();
    outs() << "\n";
    Scan scan(*f);
    scan.emitExpression = StringRef(argv[2]) == "--expressions";
    if (scan.emitExpression) {
      if (!f->getReturnType()->isVoidTy() || f->isVarArg()) reject("function type");
      outs() << "signature";
      for (auto &a : f->args()) {
        Type *t = a.getType();
        if (t->isIntegerTy(32)) outs() << "\tint";
        else if (t->isDoubleTy()) outs() << "\tdouble";
        else if (t->isPointerTy() && t->getPointerAddressSpace() == 0) outs() << "\tptr";
        else reject("argument type");
      }
      outs() << "\n";
    }
    scan.walk(&f->getEntryBlock(),nullptr);
    if (scan.visited.size()!=f->size()) reject("unvisited blocks");
    for (auto &s : scan.strides)
      outs() << "stride\t" << s.first << "\t" << s.second << "\n";
  }
}
