#pragma once
// Read LLVM IR only. Accept structured counted loops and scalar FP64 stores.
// Emit lexical schedules, affine domains and logical cells. Argument numbers
// identify nonoverlapping objects in the caller's task contract.
#include "llvm/Analysis/LoopInfo.h"
#include "llvm/IR/Constants.h"
#include "llvm/IR/Dominators.h"
#include "llvm/IR/Instructions.h"
#include "llvm/IR/IntrinsicInst.h"
#include "llvm/IR/Module.h"
#include "llvm/IR/Operator.h"
#include "llvm/IRReader/IRReader.h"
#include "llvm/Support/SourceMgr.h"
#include <map>
#include <set>
#include <string>
#include <vector>

using namespace llvm;
using std::string;
using std::to_string;
using Parts = std::vector<string>;
namespace {
[[noreturn]] void reject(StringRef reason) {
  errs() << "unsupported: " << reason << "\n";
  exit(2);
}
string join(const Parts &xs, const string &delimiter) {
  string s;
  for (const string &x : xs) {
    if (!s.empty()) s += delimiter;
    s += x;
  }
  return s;
}
struct Scan {
  DominatorTree DT;
  LoopInfo LI;
  std::map<Value *, string> iv;
  // A subregion may be parameterized by derived, loop-invariant extents.
  // Its checker ABI is independent of the enclosing function's signature.
  std::map<Value *, string> extents;
  std::map<unsigned, unsigned> bindings;
  bool allowFlat = false;
  std::map<unsigned, string> strides;
  std::set<BasicBlock *> visited;
  Parts path, domain, expression;
  bool emitExpression = false;
  int pos = 0;

  Scan(Function &F) : DT(F), LI(DT) {}
  string affine(Value *v) {
    if (iv.count(v)) return iv.at(v);
    if (extents.count(v)) return extents.at(v);
    if (auto *i = dyn_cast<ConstantInt>(v))
      return to_string(i->getSExtValue());
    if (auto *a = dyn_cast<Argument>(v)) {
      if (bindings.empty() && a->getType()->isIntegerTy(32)) return "p" + to_string(a->getArgNo());
    }
    if (auto *e = dyn_cast<SExtInst>(v)) return affine(e->getOperand(0));
    if (auto *e = dyn_cast<ZExtInst>(v)) {
      if (isa<Argument>(e->getOperand(0))) return affine(e->getOperand(0));
    }
    if (auto *op = dyn_cast<BinaryOperator>(v)) {
      unsigned k = op->getOpcode();
      if ((k == Instruction::Add || k == Instruction::Sub) && op->hasNoSignedWrap())
        return "(" + affine(op->getOperand(0)) + (k == Instruction::Add ? "+" : "-") +
               affine(op->getOperand(1)) + ")";
    }
    reject("non-affine index or data-dependent bound");
  }
  Value *index(GetElementPtrInst *gep) {
    if (!gep || !gep->isInBounds() || !gep->getSourceElementType()->isDoubleTy()
        || gep->getNumIndices() != 1)
      reject("layout");
    return gep->getOperand(1);
  }
  string cell(Value *address) {
    auto *last = dyn_cast<GetElementPtrInst>(address);
    Value *offset = index(last);
    string col, row = "0", stride = "vector";
    Value *ptr = last->getPointerOperand();
    if (auto *first = dyn_cast<GetElementPtrInst>(ptr)) {
      col = affine(offset);
      auto *mul = dyn_cast<BinaryOperator>(index(first));
      if (!mul || mul->getOpcode() != Instruction::Mul || !mul->hasNoSignedWrap())
        reject("row stride");
      int which = isa<ZExtInst>(mul->getOperand(1)) ? 1 : 0;
      stride = affine(mul->getOperand(which));
      if (stride[0] != 'p') reject("expected stride parameter");
      row = affine(mul->getOperand(1-which));
      ptr = first->getPointerOperand();
    } else if (allowFlat) {
      // Normalize sext(row * ld + col). A padded, mismatched or non-affine
      // stride must not be silently interpreted as a dense matrix.
      if (auto *s = dyn_cast<SExtInst>(offset)) offset = s->getOperand(0);
      auto *add = dyn_cast<BinaryOperator>(offset);
      if (add && add->getOpcode()==Instruction::Add && add->hasNoSignedWrap()) {
        for (int side : {0,1}) {
          auto *mul = dyn_cast<BinaryOperator>(add->getOperand(side));
          if (!mul || mul->getOpcode()!=Instruction::Mul || !mul->hasNoSignedWrap()) continue;
          int i = iv.count(mul->getOperand(0)) ? 0 : 1;
          if (!iv.count(mul->getOperand(i))) reject("flat row");
          row = affine(mul->getOperand(i));
          stride = affine(mul->getOperand(1-i));
          if (stride[0]!='p') reject("flat stride");
          col = affine(add->getOperand(1-side));
          break;
        }
      }
    }
    if (col.empty()) col = affine(offset);
    auto *arg = dyn_cast<Argument>(ptr);
    if (!arg) reject("indirect address");
    unsigned slot = arg->getArgNo();
    if (!bindings.empty()) {
      if (!bindings.count(slot)) reject("undeclared region operand");
      slot = bindings.at(slot);
    }
    // A direct one-index access to row zero may coexist with 2D GEPs.
    // The domain analysis must then prove all such offsets fit one row.
    auto &known = strides[slot];
    if (known.empty() || known=="vector") known=stride;
    if (stride!="vector" && known!=stride) reject("inconsistent stride");
    return "[" + to_string(slot) + "," + row + "," + col + "]";
  }
  void inputs(Value *v, StoreInst &store, Parts &reads) {
    if (!v->getType()->isDoubleTy()) reject("unsupported result type");
    if (auto *c = dyn_cast<ConstantFP>(v)) {
      expression.push_back(c->isZero() ? "0" : "literal");
      return;
    }
    if (auto *a = dyn_cast<Argument>(v)) {
      if (!bindings.empty()) reject("region has an unbound scalar");
      expression.push_back("s" + to_string(a->getArgNo()));
      return;
    }
    if (auto *neg=dyn_cast<UnaryOperator>(v)) {
      if (neg->getOpcode()!=Instruction::FNeg) reject("unsupported unary operation");
      inputs(neg->getOperand(0),store,reads);
      expression.push_back("neg");
      return;
    }
    if (auto *call=dyn_cast<IntrinsicInst>(v)) {
      if (call->getIntrinsicID()!=Intrinsic::fmuladd && call->getIntrinsicID()!=Intrinsic::fma)
        reject("unknown intrinsic");
      inputs(call->getArgOperand(0),store,reads);
      inputs(call->getArgOperand(1),store,reads);
      expression.push_back("mul");
      inputs(call->getArgOperand(2),store,reads);
      expression.push_back("add");
      return;
    }
    if (auto *l = dyn_cast<LoadInst>(v)) {
      if (!l->isSimple() || l->getParent() != store.getParent())
        reject("load outside local expression");
      for (Instruction *i=l->getNextNode(); i!=&store; i=i->getNextNode())
        if (i->mayWriteToMemory()) reject("intervening write");
      expression.push_back("r" + to_string(reads.size()));
      reads.push_back(cell(l->getPointerOperand()));
      return;
    }
    auto *op = dyn_cast<BinaryOperator>(v);
    if (!op || (op->getOpcode()!=Instruction::FMul && op->getOpcode()!=Instruction::FAdd &&
                op->getOpcode()!=Instruction::FSub && op->getOpcode()!=Instruction::FDiv))
      reject("unsupported expression");
    inputs(op->getOperand(0),store,reads);
    inputs(op->getOperand(1),store,reads);
    expression.push_back(string(op->getOpcodeName()).substr(1));
  }
  void walk(BasicBlock *bb, BasicBlock *until) {
    while (bb != until) {
      if (!bb || !visited.insert(bb).second) reject("unstructured control");
      Loop *L = LI.getLoopFor(bb);
      const bool header = L && L->getHeader() == bb;
      for (auto &inst : *bb) {
        if (emitExpression && isa<FPMathOperator>(inst) && inst.getFastMathFlags().any())
          reject("relaxed floating-point semantics");
        if (auto *s = dyn_cast<StoreInst>(&inst)) {
          if (header || !s->isSimple()) reject("non-body store");
          Parts reads;
          expression.clear();
          inputs(s->getValueOperand(),*s,reads);
          Parts time = path;
          time.push_back(to_string(++pos));
          outs() << "store\t" << join(time,",") << "\t"
                 << (domain.empty() ? "1=1" : join(domain," and ")) << "\t"
                 << cell(s->getPointerOperand());
          for (auto &r : reads) outs() << "\t" << r;
          outs() << "\n";
          if (emitExpression) outs() << "expr\t" << join(expression, " ") << "\n";
        } else if (inst.mayHaveSideEffects() && !inst.isTerminator())
          reject("unmodelled side effect");
      }
      if (isa<ReturnInst>(bb->getTerminator()) && !until) return;
      auto *br = dyn_cast<BranchInst>(bb->getTerminator());
      if (!br) reject("terminator");
      if (!header) {
        if (!br->isUnconditional()) reject("conditional body");
        bb = br->getSuccessor(0);
        continue;
      }
      if (!br->isConditional() || !L->contains(br->getSuccessor(0)) ||
          L->contains(br->getSuccessor(1)) || !L->getLoopPreheader() || !L->getLoopLatch())
        reject("loop shape");
      auto *cmp = dyn_cast<ICmpInst>(br->getCondition());
      if (!cmp || (cmp->getPredicate()!=ICmpInst::ICMP_SLT &&
                   cmp->getPredicate()!=ICmpInst::ICMP_SLE)) reject("loop condition");
      auto *i = dyn_cast<PHINode>(cmp->getOperand(0));
      if (!i || i->getParent()!=bb || i->getNumIncomingValues()!=2 ||
          !i->getType()->isIntegerTy(32)) reject("induction");
      auto *step = dyn_cast<BinaryOperator>(i->getIncomingValueForBlock(L->getLoopLatch()));
      if (!step || step->getOpcode()!=Instruction::Add || step->getOperand(0)!=i ||
          !step->hasNoSignedWrap() || !isa<ConstantInt>(step->getOperand(1)) ||
          !cast<ConstantInt>(step->getOperand(1))->isOne()) reject("non-unit step");
      string lo=affine(i->getIncomingValueForBlock(L->getLoopPreheader()));
      string hi=affine(cmp->getOperand(1));
      string name="i"+to_string(iv.size());
      iv[i]=name;
      path.push_back(to_string(++pos));
      path.push_back(name);
      domain.push_back(lo+"<="+name+(cmp->getPredicate()==ICmpInst::ICMP_SLT?"<":"<=")+hi);
      walk(br->getSuccessor(0),bb);
      path.pop_back();
      path.pop_back();
      iv.erase(i);
      domain.pop_back();
      bb=br->getSuccessor(1);
    }
  }
};
}
