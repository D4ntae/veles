#include "llvm/IR/BasicBlock.h"
#include "llvm/IR/Function.h"
#include "llvm/IR/IRBuilder.h"
#include "llvm/IR/Instructions.h"
#include "llvm/IR/Module.h"
#include "llvm/IR/PassManager.h"
#include "llvm/Passes/PassBuilder.h"
#include "llvm/Plugins/PassPlugin.h"
#include "llvm/Transforms/Utils/BasicBlockUtils.h"

#include <random>

using namespace llvm;

// Percentage of basic blocks this pass will transform per build (0–100).
static constexpr unsigned PROBABILITY = 70;

struct BogusCF : public PassInfoMixin<BogusCF> {
    PreservedAnalyses run(Module &M, ModuleAnalysisManager &) {
        std::mt19937 RNG(std::random_device{}());
        std::uniform_int_distribution<unsigned> ProbDist(0, 99);

        bool Changed = false;
        for (auto &F : M) {
            if (F.isDeclaration() || F.empty()) continue;

            // Collect eligible blocks up front to avoid iterator invalidation.
            SmallVector<BasicBlock *, 16> Eligible;
            for (auto &BB : F) {
                if (ProbDist(RNG) >= PROBABILITY) continue;
                if (BB.isEHPad()) continue;
                // Find the first non-PHI, non-debug, non-alloca instruction.
                // Allocas must stay in the head block — moving them into bcf.tail
                // would break dominance when passes like CFF rewire the CFG so
                // that other blocks can be entered without going through bcf.tail.
                Instruction *First = splitPoint(BB);
                if (!First || First == BB.getTerminator()) continue;
                Eligible.push_back(&BB);
            }

            for (auto *BB : Eligible) Changed |= transform(*BB, F, RNG);
        }
        return Changed ? PreservedAnalyses::none() : PreservedAnalyses::all();
    }

   private:
    // First non-PHI, non-debug, non-alloca instruction in BB, or nullptr if none
    // exists before the terminator. Using this as the split point keeps allocas
    // in the head block, preserving their dominance over all successors.
    static Instruction *splitPoint(BasicBlock &BB) {
        Instruction *I = &*BB.getFirstNonPHIOrDbg();
        while (isa<AllocaInst>(I) && I != BB.getTerminator()) I = I->getNextNode();
        return (I == BB.getTerminator()) ? nullptr : I;
    }

    // Returns an i32 value available inside F at the IRBuilder's current point.
    // Prefers the first integer argument (non-constant, unknown to the optimizer
    // at call sites after inlining has run). Falls back to zero.
    Value *predicateBase(Function &F, IRBuilder<> &B) {
        Type *I32 = Type::getInt32Ty(F.getContext());
        for (auto &Arg : F.args()) {
            if (Arg.getType() == I32) return &Arg;
            if (Arg.getType()->isIntegerTy()) return B.CreateZExtOrTrunc(&Arg, I32, "bcf.base");
        }
        return ConstantInt::get(I32, 0);
    }

    // Opaque always-true predicate: (y * (y + 1)) & 1 == 0
    // The product of any two consecutive integers is always even.
    Value *alwaysTrue(IRBuilder<> &B, Value *Y) {
        Type *I32 = Type::getInt32Ty(B.getContext());
        Value *YP1 = B.CreateAdd(Y, ConstantInt::get(I32, 1), "bcf.yp1");
        Value *Prod = B.CreateMul(Y, YP1, "bcf.prod");
        Value *Rem = B.CreateAnd(Prod, ConstantInt::get(I32, 1), "bcf.rem");
        return B.CreateICmpEQ(Rem, ConstantInt::get(I32, 0), "bcf.cond");
    }

    bool transform(BasicBlock &BB, Function &F, std::mt19937 &RNG) {
        LLVMContext &Ctx = BB.getContext();

        // ── Step 1: split BB into Head (BB) and Tail ─────────────────────────
        //
        //   Before:  BB: [PHIs] → [instrs...] → [terminator]
        //   After:   BB: [PHIs] → br Tail
        //            Tail:        [instrs...] → [terminator]
        //
        // PHIs stay in BB so Tail has no PHI complications.
        // BB still dominates Tail (it's the unique predecessor after the split).
        Instruction *SplitAt = splitPoint(BB);  // never null here — checked in eligibility
        BasicBlock *Tail = SplitBlock(&BB, SplitAt, (DominatorTree *)nullptr, nullptr, nullptr, "bcf.tail");

        // ── Step 2: create the bogus block ────────────────────────────────────
        //
        // This block is never reached (the opaque predicate always takes the
        // true branch to Tail). It contains junk arithmetic to look plausible
        // in disassembly and then falls through to Tail.
        //
        // Because BB dominates the bogus block (it's BB's sole predecessor),
        // the function arguments used here are still in scope — no PHIs needed.
        //
        // Instruction count and constants are randomised per block per build so
        // there is no fixed byte signature to match across different binaries.
        BasicBlock *Bogus = BasicBlock::Create(Ctx, "bcf.bogus", &F, Tail);
        {
            std::uniform_int_distribution<uint32_t> ConstDist(1, 0x7FFFFFFFu);
            IRBuilder<> Bj(Bogus);
            Type *I32 = Type::getInt32Ty(Ctx);
            Value *J = predicateBase(F, Bj);
            unsigned K = 3 + (RNG() % 3);  // 3–5 instructions
            for (unsigned k = 0; k < K; ++k) {
                auto *C = ConstantInt::get(I32, ConstDist(RNG));
                switch (RNG() % 5) {
                    case 0:
                        J = Bj.CreateAdd(J, C, "bcf.j");
                        break;
                    case 1:
                        J = Bj.CreateSub(J, C, "bcf.j");
                        break;
                    case 2:
                        J = Bj.CreateXor(J, C, "bcf.j");
                        break;
                    case 3:
                        J = Bj.CreateAnd(J, C, "bcf.j");
                        break;
                    case 4:
                        J = Bj.CreateOr(J, C, "bcf.j");
                        break;
                }
            }
            (void)J;
            Bj.CreateBr(Tail);
        }

        // ── Step 3: replace BB's unconditional br with a conditional one ──────
        //
        //   BB: [PHIs] → opaque_pred → br cond, Tail, Bogus
        //
        // Dominance is preserved: BB dominates both Tail and Bogus, so all
        // values defined in BB are still valid to use in both successors.
        auto *OldBr = cast<BranchInst>(BB.getTerminator());
        IRBuilder<> B(OldBr);
        Value *Y = predicateBase(F, B);
        Value *Cond = alwaysTrue(B, Y);
        B.CreateCondBr(Cond, Tail, Bogus);
        OldBr->eraseFromParent();

        return true;
    }
};

llvm::PassPluginLibraryInfo getBogusCFPluginInfo() {
    return {LLVM_PLUGIN_API_VERSION, "BogusCF", LLVM_VERSION_STRING, [](PassBuilder &PB) {
                PB.registerPipelineParsingCallback([](StringRef Name, ModulePassManager &MPM, ArrayRef<PassBuilder::PipelineElement>) {
                    if (Name == "bogus-cf") {
                        MPM.addPass(BogusCF());
                        return true;
                    }
                    return false;
                });
            }};
}

extern "C" LLVM_ATTRIBUTE_WEAK ::llvm::PassPluginLibraryInfo llvmGetPassPluginInfo() { return getBogusCFPluginInfo(); }
