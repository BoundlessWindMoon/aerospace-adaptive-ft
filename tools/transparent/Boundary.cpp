// Use LLVM argument positions even on stripped IR. Never classify by identifier.
#include "llvm/IR/Module.h"
#include "llvm/IR/Verifier.h"
#include "llvm/IRReader/IRReader.h"
#include "llvm/Support/JSON.h"
#include "llvm/Support/SourceMgr.h"
#include "llvm/Support/FileSystem.h"
using namespace llvm;

int main(int argc, char **argv) {
  if (argc != 3) return 1;
  LLVMContext ctx;
  SMDiagnostic error;
  auto module = parseIRFile(argv[1], error, ctx);
  if (!module) { error.print(argv[0], errs()); return 1; }
  if (verifyModule(*module, &errs())) return 1;
  json::Object entries;
  for (auto &f : *module) {
    if (f.isDeclaration() || !f.hasExternalLinkage()) continue;
    json::Array slots, names, labels;
    bool plain = !f.isVarArg() && f.getCallingConv() == CallingConv::C &&
                 f.getReturnType()->isVoidTy();
    for (auto &arg : f.args()) {
      names.push_back(arg.getName().str());
      // Argument names are only a transport for the existing explicit interface.
      arg.setName("atft_arg_" + std::to_string(arg.getArgNo()));
      labels.push_back(arg.getName().str());
      auto *ty = arg.getType();
      if (ty->isPointerTy() && !ty->getPointerAddressSpace()) {
        slots.push_back(arg.getArgNo());
        if (arg.hasByValAttr() || arg.hasStructRetAttr() || arg.hasInAllocaAttr() ||
            arg.hasByRefAttr() || arg.hasNestAttr()) plain = false;
      } else if (!ty->isIntegerTy(32) && !ty->isDoubleTy()) plain = false;
    }
    if (plain && !slots.empty())
      entries[f.getName()] = json::Object{{"pointers",std::move(slots)},
                                        {"labels",std::move(labels)},{"names",std::move(names)}};
  }
  std::error_code ec;
  raw_fd_ostream file(argv[2], ec, sys::fs::OF_Text);
  if (ec) return 1;
  module->print(file,nullptr);
  outs() << json::Value(std::move(entries)) << "\n";
}
