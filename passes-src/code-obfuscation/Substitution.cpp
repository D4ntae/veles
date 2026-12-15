#include "llvm/IR/Function.h"
#include "llvm/IR/IRBuilder.h"
#include "llvm/IR/Instructions.h"
#include "llvm/IR/Module.h"
#include "llvm/IR/PassManager.h"
#include "llvm/Passes/PassBuilder.h"
#include "llvm/Plugins/PassPlugin.h"

#include <random>

using namespace llvm;

// Percentage of basic blocks this pass will obfuscate per build (0–100).
static constexpr unsigned PROBABILITY = 75;

struct InstructionSubstitution : public PassInfoMixin<InstructionSubstitution> {
    PreservedAnalyses run(Module &M, ModuleAnalysisManager &) {
        std::mt19937 RNG(std::random_device{}());
        std::uniform_int_distribution<unsigned> ProbDist(0, 99);

        bool Changed = false;
        for (auto &F : M) {
            if (F.isDeclaration()) continue;
            for (auto &BB : F) {
                if (ProbDist(RNG) >= PROBABILITY) continue;

                SmallVector<BinaryOperator *, 8> Worklist;
                for (auto &I : BB)
                    if (auto *BO = dyn_cast<BinaryOperator>(&I)) Worklist.push_back(BO);

                for (auto *BO : Worklist) Changed |= substitute(BO, RNG);
            }
        }
        return Changed ? PreservedAnalyses::none() : PreservedAnalyses::all();
    }

   private:
    bool substitute(BinaryOperator *BO, std::mt19937 &RNG) {
        // Only touch plain integers; skip i1 (booleans/condition codes) and vectors.
        Type *Ty = BO->getType();
        if (!Ty->isIntegerTy() || Ty->isIntegerTy(1)) return false;

        switch (BO->getOpcode()) {
            case Instruction::Add:
                return subAdd(BO, RNG);
            case Instruction::Sub:
                return subSub(BO, RNG);
            case Instruction::Xor:
                return subXor(BO, RNG);
            case Instruction::And:
                return subAnd(BO, RNG);
            case Instruction::Or:
                return subOr(BO, RNG);
            default:
                return false;
        }
    }

    // a + b  →  (a ^ b) + 2*(a & b)        [carry-save form]
    // a + b  →  (a | b) + (a & b)
    bool subAdd(BinaryOperator *BO, std::mt19937 &RNG) {
        IRBuilder<> B(BO);
        Value *A = BO->getOperand(0), *Bv = BO->getOperand(1);
        Value *Result;

        if (std::uniform_int_distribution<unsigned>(0, 1)(RNG) == 0) {
            Value *Xor = B.CreateXor(A, Bv, "add.xor");
            Value *And = B.CreateAnd(A, Bv, "add.and");
            Value *Shl = B.CreateShl(And, 1, "add.shl");
            Result = B.CreateAdd(Xor, Shl, "add.sub1");
        } else {
            Value *Or = B.CreateOr(A, Bv, "add.or");
            Value *And = B.CreateAnd(A, Bv, "add.and");
            Result = B.CreateAdd(Or, And, "add.sub2");
        }

        BO->replaceAllUsesWith(Result);
        BO->eraseFromParent();
        return true;
    }

    // a - b  →  (a + ~b) + 1
    // a - b  →  (a ^ ~b) + 2*(a & ~b) + 1
    bool subSub(BinaryOperator *BO, std::mt19937 &RNG) {
        IRBuilder<> B(BO);
        Value *A = BO->getOperand(0), *Bv = BO->getOperand(1);
        Value *One = ConstantInt::get(BO->getType(), 1);
        Value *Result;

        if (std::uniform_int_distribution<unsigned>(0, 1)(RNG) == 0) {
            Value *NotB = B.CreateNot(Bv, "sub.notb");
            Value *Add = B.CreateAdd(A, NotB, "sub.add");
            Result = B.CreateAdd(Add, One, "sub.sub1");
        } else {
            Value *NotB = B.CreateNot(Bv, "sub.notb");
            Value *Xor = B.CreateXor(A, NotB, "sub.xor");
            Value *And = B.CreateAnd(A, NotB, "sub.and");
            Value *Shl = B.CreateShl(And, 1, "sub.shl");
            Value *Add = B.CreateAdd(Xor, Shl, "sub.add");
            Result = B.CreateAdd(Add, One, "sub.sub2");
        }

        BO->replaceAllUsesWith(Result);
        BO->eraseFromParent();
        return true;
    }

    // a ^ b  →  (a | b) - (a & b)
    // a ^ b  →  (a & ~b) | (~a & b)         [direct definition]
    bool subXor(BinaryOperator *BO, std::mt19937 &RNG) {
        IRBuilder<> B(BO);
        Value *A = BO->getOperand(0), *Bv = BO->getOperand(1);
        Value *Result;

        if (std::uniform_int_distribution<unsigned>(0, 1)(RNG) == 0) {
            Value *Or = B.CreateOr(A, Bv, "xor.or");
            Value *And = B.CreateAnd(A, Bv, "xor.and");
            Result = B.CreateSub(Or, And, "xor.sub1");
        } else {
            Value *NotA = B.CreateNot(A, "xor.nota");
            Value *NotB = B.CreateNot(Bv, "xor.notb");
            Value *AndANB = B.CreateAnd(A, NotB, "xor.andb");
            Value *AndNAB = B.CreateAnd(NotA, Bv, "xor.anda");
            Result = B.CreateOr(AndANB, AndNAB, "xor.sub2");
        }

        BO->replaceAllUsesWith(Result);
        BO->eraseFromParent();
        return true;
    }

    // a & b  →  (a + b) - (a | b)
    // a & b  →  ~(~a | ~b)                  [De Morgan]
    bool subAnd(BinaryOperator *BO, std::mt19937 &RNG) {
        IRBuilder<> B(BO);
        Value *A = BO->getOperand(0), *Bv = BO->getOperand(1);
        Value *Result;

        if (std::uniform_int_distribution<unsigned>(0, 1)(RNG) == 0) {
            Value *Add = B.CreateAdd(A, Bv, "and.add");
            Value *Or = B.CreateOr(A, Bv, "and.or");
            Result = B.CreateSub(Add, Or, "and.sub1");
        } else {
            Value *NotA = B.CreateNot(A, "and.nota");
            Value *NotB = B.CreateNot(Bv, "and.notb");
            Value *Or = B.CreateOr(NotA, NotB, "and.or");
            Result = B.CreateNot(Or, "and.sub2");
        }

        BO->replaceAllUsesWith(Result);
        BO->eraseFromParent();
        return true;
    }

    // a | b  →  (a + b) - (a & b)
    // a | b  →  ~(~a & ~b)                  [De Morgan]
    bool subOr(BinaryOperator *BO, std::mt19937 &RNG) {
        IRBuilder<> B(BO);
        Value *A = BO->getOperand(0), *Bv = BO->getOperand(1);
        Value *Result;

        if (std::uniform_int_distribution<unsigned>(0, 1)(RNG) == 0) {
            Value *Add = B.CreateAdd(A, Bv, "or.add");
            Value *And = B.CreateAnd(A, Bv, "or.and");
            Result = B.CreateSub(Add, And, "or.sub1");
        } else {
            Value *NotA = B.CreateNot(A, "or.nota");
            Value *NotB = B.CreateNot(Bv, "or.notb");
            Value *And = B.CreateAnd(NotA, NotB, "or.and");
            Result = B.CreateNot(And, "or.sub2");
        }

        BO->replaceAllUsesWith(Result);
        BO->eraseFromParent();
        return true;
    }
};

llvm::PassPluginLibraryInfo getInstructionSubstitutionPluginInfo() {
    return {LLVM_PLUGIN_API_VERSION, "InstructionSubstitution", LLVM_VERSION_STRING, [](PassBuilder &PB) {
                PB.registerPipelineParsingCallback([](StringRef Name, ModulePassManager &MPM, ArrayRef<PassBuilder::PipelineElement>) {
                    if (Name == "instruction-substitution") {
                        MPM.addPass(InstructionSubstitution());
                        return true;
                    }
                    return false;
                });
            }};
}

extern "C" LLVM_ATTRIBUTE_WEAK ::llvm::PassPluginLibraryInfo llvmGetPassPluginInfo() { return getInstructionSubstitutionPluginInfo(); }
