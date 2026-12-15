#include "llvm/IR/BasicBlock.h"
#include "llvm/IR/Constants.h"
#include "llvm/IR/Function.h"
#include "llvm/IR/IRBuilder.h"
#include "llvm/IR/Instructions.h"
#include "llvm/IR/Module.h"
#include "llvm/IR/PassManager.h"
#include "llvm/Passes/PassBuilder.h"
#include "llvm/Plugins/PassPlugin.h"

#include <random>

using namespace llvm;

// Percentage of eligible basic blocks that receive a dead chain (0–100).
// Only blocks with unconditional branches are eligible.
static constexpr unsigned PROBABILITY = 60;

struct DeadCode : public PassInfoMixin<DeadCode> {
    PreservedAnalyses run(Module &M, ModuleAnalysisManager &) {
        std::mt19937 RNG(std::random_device{}());
        std::uniform_int_distribution<unsigned> ProbDist(0, 99);

        bool Changed = false;
        for (auto &F : M) {
            if (F.isDeclaration() || F.empty()) continue;

            // Collect eligible blocks before modifying the function.
            SmallVector<BasicBlock *, 16> Eligible;
            for (auto &BB : F) {
                if (ProbDist(RNG) >= PROBABILITY) continue;
                auto *BI = dyn_cast<BranchInst>(BB.getTerminator());
                if (!BI || !BI->isUnconditional()) continue;
                Eligible.push_back(&BB);
            }

            for (auto *BB : Eligible) Changed |= inject(*BB, F, RNG);
        }
        return Changed ? PreservedAnalyses::none() : PreservedAnalyses::all();
    }

   private:
    // Return an i32 value usable as the arithmetic seed in dead blocks.
    // Function arguments always dominate all blocks, so they're always safe to use.
    static Value *seedValue(Function &F, IRBuilder<> &B, Type *I32Ty) {
        for (auto &Arg : F.args())
            if (Arg.getType() == I32Ty) return &Arg;
        for (auto &Arg : F.args())
            if (Arg.getType()->isIntegerTy()) return B.CreateZExtOrTrunc(&Arg, I32Ty, "dci.seed");
        // No integer args — use a non-trivial constant so the arithmetic still
        // varies and doesn't fold to a single constant by the backend.
        return ConstantInt::get(I32Ty, 0xDEADBEEFu & 0x7FFFFFFFu);
    }

    // Opaque always-true predicate: (y ^ (y + 1)) & 1 == 1
    // XOR of two consecutive integers always has the LSB set: one of the two is
    // even (LSB=0) and the other is odd (LSB=1), so their XOR has LSB=1.
    // Deliberately different from BogusCF's multiply-based predicate so a
    // signature match on one does not also identify the other.
    static Value *alwaysTrue(IRBuilder<> &B, Value *Y, Type *I32Ty) {
        Value *YP1 = B.CreateAdd(Y, ConstantInt::get(I32Ty, 1), "dci.yp1");
        Value *Xored = B.CreateXor(Y, YP1, "dci.xored");
        Value *Rem = B.CreateAnd(Xored, ConstantInt::get(I32Ty, 1), "dci.rem");
        return B.CreateICmpEQ(Rem, ConstantInt::get(I32Ty, 1), "dci.cond");
    }

    // Build a chain of 2–4 dead blocks filled with random i32 arithmetic,
    // ending with `unreachable`. Returns the head of the chain.
    //
    // Seed is an i32 value visible at the call site (a function argument or
    // a constant). Since the dead blocks are only reachable from the block that
    // holds the fake conditional branch, and that block's dominators include the
    // function entry, all function arguments are in scope here.
    static BasicBlock *buildDeadChain(Function &F, std::mt19937 &RNG, Type *I32Ty, Value *Seed) {
        LLVMContext &Ctx = F.getContext();
        std::uniform_int_distribution<uint32_t> ConstDist(1, 0x7FFFFFFFu);

        unsigned N = 2 + (RNG() % 3);  // 2–4 blocks per chain
        BasicBlock *First = nullptr, *Prev = nullptr;

        for (unsigned i = 0; i < N; ++i) {
            BasicBlock *Cur = BasicBlock::Create(Ctx, "dci.dead", &F);
            if (!First) First = Cur;
            // Link the previous block to this one (skipped on first iteration).
            if (Prev) IRBuilder<>(Prev).CreateBr(Cur);

            // Fill with a random sequence of arithmetic — 3–6 instructions.
            // The result is intentionally unused; the point is the byte pattern.
            IRBuilder<> B(Cur);
            Value *J = Seed;
            unsigned K = 3 + (RNG() % 4);
            for (unsigned k = 0; k < K; ++k) {
                auto *C = ConstantInt::get(I32Ty, ConstDist(RNG));
                switch (RNG() % 5) {
                    case 0:
                        J = B.CreateAdd(J, C, "dci.a");
                        break;
                    case 1:
                        J = B.CreateSub(J, C, "dci.s");
                        break;
                    case 2:
                        J = B.CreateXor(J, C, "dci.x");
                        break;
                    case 3:
                        J = B.CreateAnd(J, C, "dci.n");
                        break;
                    case 4:
                        J = B.CreateOr(J, C, "dci.o");
                        break;
                }
            }
            (void)J;
            Prev = Cur;
        }

        IRBuilder<>(Prev).CreateUnreachable();
        return First;
    }

    bool inject(BasicBlock &BB, Function &F, std::mt19937 &RNG) {
        LLVMContext &Ctx = BB.getContext();
        Type *I32Ty = Type::getInt32Ty(Ctx);
        auto *OldBr = cast<BranchInst>(BB.getTerminator());
        BasicBlock *RealNext = OldBr->getSuccessor(0);

        // All new instructions are inserted before OldBr.
        IRBuilder<> B(OldBr);

        // Resolve seed before building the chain so a potential cast instruction
        // ends up in BB (which dominates the chain) rather than in the chain itself.
        Value *Seed = seedValue(F, B, I32Ty);

        // Build the dead chain (new blocks appended to F; doesn't affect B).
        BasicBlock *DeadHead = buildDeadChain(F, RNG, I32Ty, Seed);

        // Replace the unconditional branch with a conditional one:
        //   true  → RealNext  (always taken — opaque predicate)
        //   false → DeadHead  (never reached)
        Value *Cond = alwaysTrue(B, Seed, I32Ty);
        B.CreateCondBr(Cond, RealNext, DeadHead);
        OldBr->eraseFromParent();

        return true;
    }
};

llvm::PassPluginLibraryInfo getDeadCodePluginInfo() {
    return {LLVM_PLUGIN_API_VERSION, "DeadCode", LLVM_VERSION_STRING, [](PassBuilder &PB) {
                PB.registerPipelineParsingCallback([](StringRef Name, ModulePassManager &MPM, ArrayRef<PassBuilder::PipelineElement>) {
                    if (Name == "dead-code") {
                        MPM.addPass(DeadCode());
                        return true;
                    }
                    return false;
                });
            }};
}

extern "C" LLVM_ATTRIBUTE_WEAK ::llvm::PassPluginLibraryInfo llvmGetPassPluginInfo() { return getDeadCodePluginInfo(); }
