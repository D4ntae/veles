#include "llvm/ADT/DenseMap.h"
#include "llvm/IR/BasicBlock.h"
#include "llvm/IR/CFG.h"
#include "llvm/IR/Constants.h"
#include "llvm/IR/Function.h"
#include "llvm/IR/IRBuilder.h"
#include "llvm/IR/Instructions.h"
#include "llvm/IR/Module.h"
#include "llvm/IR/PassManager.h"
#include "llvm/Passes/PassBuilder.h"
#include "llvm/Plugins/PassPlugin.h"
#include "llvm/Transforms/Utils/Local.h"

#include <random>

using namespace llvm;

// Per-function probability (0–100). CFF rewrites the entire function, so this
// is evaluated once per function rather than per basic block.
static constexpr unsigned PROBABILITY = 20;

struct CFF : public PassInfoMixin<CFF> {
    PreservedAnalyses run(Module &M, ModuleAnalysisManager &) {
        std::mt19937 RNG(std::random_device{}());
        std::uniform_int_distribution<unsigned> ProbDist(0, 99);

        bool Changed = false;
        for (auto &F : M) {
            if (F.isDeclaration() || F.empty()) continue;
            if (ProbDist(RNG) >= PROBABILITY) continue;
            Changed |= flatten(F, RNG);
        }
        return Changed ? PreservedAnalyses::none() : PreservedAnalyses::all();
    }

   private:
    // Demote any non-PHI instruction in a non-entry block whose uses span basic
    // blocks to alloca/store/load. After flattening, the dispatcher can enter any
    // block directly, so cross-block SSA uses — including alloca pointers defined
    // in one block and used via GEP/load/store/call in another — violate dominance.
    //
    // The entry block is excluded: it always executes before the dispatcher, so
    // its instructions (including all normal allocas) still dominate everything.
    static void demoteCrossBlockUses(Function &F) {
        BasicBlock *Entry = &F.getEntryBlock();
        SmallVector<Instruction *, 16> ToPromote;
        for (auto &BB : F) {
            if (&BB == Entry) continue;
            for (auto &I : BB) {
                if (isa<PHINode>(&I)) continue;
                for (auto *U : I.users())
                    if (auto *UI = dyn_cast<Instruction>(U))
                        if (UI->getParent() != &BB) {
                            ToPromote.push_back(&I);
                            break;
                        }
            }
        }
        for (auto *I : ToPromote) DemoteRegToStack(*I);
    }

    // Demote all PHI nodes in F to alloca/store/load so the CFG can be freely
    // rewired without SSA violations. DemotePHIToStack handles the stores in
    // each predecessor and inserts the alloca in the entry block.
    static void demoteAllPHIs(Function &F) {
        SmallVector<PHINode *, 16> PHIs;
        for (auto &BB : F)
            for (auto &I : BB)
                if (auto *PN = dyn_cast<PHINode>(&I)) PHIs.push_back(PN);
        for (auto *PN : PHIs) DemotePHIToStack(PN);
    }

    // Compute the value to store in the state variable for a br terminator.
    // For conditional branches, emits a select between the two target state IDs.
    // Returns nullptr if any successor is not in the ID map.
    static Value *stateForBranch(BranchInst *BI, DenseMap<BasicBlock *, uint32_t> &IDs, IRBuilder<> &B, Type *I32Ty) {
        if (BI->isUnconditional()) {
            auto It = IDs.find(BI->getSuccessor(0));
            return It != IDs.end() ? ConstantInt::get(I32Ty, It->second) : nullptr;
        }
        auto TIt = IDs.find(BI->getSuccessor(0));
        auto FIt = IDs.find(BI->getSuccessor(1));
        if (TIt == IDs.end() || FIt == IDs.end()) return nullptr;
        return B.CreateSelect(BI->getCondition(), ConstantInt::get(I32Ty, TIt->second), ConstantInt::get(I32Ty, FIt->second), "cff.next");
    }

    // Flatten a switch terminator by creating one small routing block per case.
    // Each routing block stores the target's state ID and branches to Dispatcher.
    static void flattenSwitch(SwitchInst *SI, DenseMap<BasicBlock *, uint32_t> &IDs, AllocaInst *StateVar, BasicBlock *Dispatcher, Function &F, Type *I32Ty) {
        LLVMContext &Ctx = F.getContext();
        SmallVector<BasicBlock *, 8> Routes;

        auto makeRoute = [&](BasicBlock *Target) -> BasicBlock * {
            auto It = IDs.find(Target);
            if (It == IDs.end()) return nullptr;
            BasicBlock *R = BasicBlock::Create(Ctx, "cff.sw", &F);
            IRBuilder<> RB(R);
            RB.CreateStore(ConstantInt::get(I32Ty, It->second), StateVar);
            RB.CreateBr(Dispatcher);
            Routes.push_back(R);
            return R;
        };

        BasicBlock *DefRoute = makeRoute(SI->getDefaultDest());
        if (!DefRoute) return;

        SmallVector<std::pair<ConstantInt *, BasicBlock *>, 8> Cases;
        for (auto &C : SI->cases()) {
            BasicBlock *R = makeRoute(C.getCaseSuccessor());
            if (!R) {
                for (auto *Rb : Routes) Rb->eraseFromParent();
                return;
            }
            Cases.push_back({C.getCaseValue(), R});
        }

        IRBuilder<> B(SI);
        auto *NewSW = B.CreateSwitch(SI->getCondition(), DefRoute, Cases.size());
        for (auto &[CV, R] : Cases) NewSW->addCase(CV, R);
        SI->eraseFromParent();
    }

    bool flatten(Function &F, std::mt19937 &RNG) {
        LLVMContext &Ctx = F.getContext();
        // Use IntegerType* so ConstantInt::get returns ConstantInt* (needed by addCase).
        IntegerType *I32Ty = Type::getInt32Ty(Ctx);
        BasicBlock *Entry = &F.getEntryBlock();

        // Only flatten functions with enough blocks to make it worthwhile.
        if (F.size() < 4) return false;

        // Skip functions with exception handling or invoke terminators — those
        // require landing pads and unwind paths we don't model in the dispatcher.
        for (auto &BB : F)
            if (BB.isEHPad() || isa<InvokeInst>(BB.getTerminator())) return false;

        // Skip if any non-entry block jumps back to entry. Adding entry to the
        // state map complicates the pre-dispatcher setup considerably.
        for (auto &BB : F)
            if (&BB != Entry)
                for (auto *S : successors(&BB))
                    if (S == Entry) return false;

        // Entry must end with a br so we can compute an initial state.
        if (!isa<BranchInst>(Entry->getTerminator())) return false;

        // Also reject entry → entry (self-loop via either branch). The preceding
        // check only covers non-entry blocks. Without this, stateForBranch would
        // return null for entry's branch after PHI demotion has already run,
        // leaving the IR partially modified and broken.
        for (auto *S : successors(Entry))
            if (S == Entry) return false;

        // ── PHI demotion ──────────────────────────────────────────────────────
        // Convert every PHI to alloca/store/load. This lets us freely rewire the
        // CFG — after flattening, all blocks are entered from the dispatcher, so
        // the predecessor information that PHIs rely on no longer holds.
        // PHIs first: their demotion creates loads in the head block that may be
        // used in the tail. Cross-block use demotion then catches those loads.
        demoteAllPHIs(F);
        demoteCrossBlockUses(F);

        // ── Assign state IDs ──────────────────────────────────────────────────
        // Every non-entry block gets a random 31-bit ID. IDs are per-build, so
        // the switch case layout changes on every compile.
        SmallVector<BasicBlock *, 16> Blocks;
        for (auto &BB : F)
            if (&BB != Entry) Blocks.push_back(&BB);

        std::uniform_int_distribution<uint32_t> IDDist(1, 0x7FFFFFFFu);
        DenseMap<BasicBlock *, uint32_t> IDs;
        for (auto *BB : Blocks) IDs[BB] = IDDist(RNG);

        // ── State variable ────────────────────────────────────────────────────
        // Alloca in the entry block. IRBuilder inserts at front, after any
        // allocas already added by DemotePHIToStack.
        AllocaInst *StateVar = IRBuilder<>(&Entry->front()).CreateAlloca(I32Ty, nullptr, "cff.state");

        // ── Dispatcher and unreachable default ────────────────────────────────
        BasicBlock *Dispatcher = BasicBlock::Create(Ctx, "cff.dispatch", &F);
        BasicBlock *DefaultBB = BasicBlock::Create(Ctx, "cff.default", &F);
        IRBuilder<>(DefaultBB).CreateUnreachable();

        // ── Wire entry → Dispatcher ───────────────────────────────────────────
        // Replace entry's br with: compute initial state, store, br Dispatcher.
        {
            auto *Term = Entry->getTerminator();
            auto *BI = cast<BranchInst>(Term);
            IRBuilder<> B(Term);
            Value *Init = stateForBranch(BI, IDs, B, I32Ty);
            // Unreachable: all checks above guarantee every successor of Entry
            // is a non-entry block present in IDs. Kept as a safety net.
            if (!Init) return false;
            B.CreateStore(Init, StateVar);
            B.CreateBr(Dispatcher);
            Term->eraseFromParent();
        }

        // ── Build dispatcher switch ───────────────────────────────────────────
        {
            IRBuilder<> B(Dispatcher);
            Value *State = B.CreateLoad(I32Ty, StateVar, "cff.cur");
            auto *SW = B.CreateSwitch(State, DefaultBB, Blocks.size());
            for (auto *BB : Blocks) SW->addCase(ConstantInt::get(I32Ty, IDs[BB]), BB);
        }

        // ── Rewrite each block's terminator ──────────────────────────────────
        for (auto *BB : Blocks) {
            auto *Term = BB->getTerminator();

            // ret and unreachable exit the function — leave them alone.
            if (isa<ReturnInst>(Term) || isa<UnreachableInst>(Term)) continue;

            if (auto *SI = dyn_cast<SwitchInst>(Term)) {
                flattenSwitch(SI, IDs, StateVar, Dispatcher, F, I32Ty);
                continue;
            }

            if (auto *BI = dyn_cast<BranchInst>(Term)) {
                IRBuilder<> B(Term);
                Value *Next = stateForBranch(BI, IDs, B, I32Ty);
                if (!Next) continue;  // Partial flatten: leave the terminator as-is.
                B.CreateStore(Next, StateVar);
                B.CreateBr(Dispatcher);
                Term->eraseFromParent();
                continue;
            }
            // resume, catchswitch, etc. — leave alone.
        }

        return true;
    }
};

llvm::PassPluginLibraryInfo getCFFPluginInfo() {
    return {LLVM_PLUGIN_API_VERSION, "CFF", LLVM_VERSION_STRING, [](PassBuilder &PB) {
                PB.registerPipelineParsingCallback([](StringRef Name, ModulePassManager &MPM, ArrayRef<PassBuilder::PipelineElement>) {
                    if (Name == "cff") {
                        MPM.addPass(CFF());
                        return true;
                    }
                    return false;
                });
            }};
}

extern "C" LLVM_ATTRIBUTE_WEAK ::llvm::PassPluginLibraryInfo llvmGetPassPluginInfo() { return getCFFPluginInfo(); }
