#include "llvm/ADT/SmallPtrSet.h"
#include "llvm/ADT/SmallVector.h"
#include "llvm/IR/Constants.h"
#include "llvm/IR/Function.h"
#include "llvm/IR/IRBuilder.h"
#include "llvm/IR/Module.h"
#include "llvm/IR/PassManager.h"
#include "llvm/Passes/PassBuilder.h"
#include "llvm/Plugins/PassPlugin.h"

using namespace llvm;

struct StringInfo {
    GlobalVariable *GV;
    uint8_t Key;
    uint64_t Len;  // full array length including null terminator
};

struct LocalString {
    StringInfo *Info;
    AllocaInst *Buffer;
};

struct StringObfuscation : public PassInfoMixin<StringObfuscation> {
    PreservedAnalyses run(Module &M, ModuleAnalysisManager &AM) {
        (void)AM;
        LLVMContext &Ctx = M.getContext();

        // Only transform strings whose references lead directly to instructions
        // through constant expressions. Globals used by other global initializers
        // need separate lifetime handling and are intentionally left unchanged.
        SmallVector<StringInfo, 16> Strings;
        for (auto &GV : M.globals()) {
            if (!GV.hasInitializer() || !GV.isConstant()) continue;

            auto *CDA = dyn_cast<ConstantDataArray>(GV.getInitializer());
            if (!CDA || !CDA->isString()) continue;

            SmallPtrSet<Value *, 16> Visited;
            if (!hasSupportedUsers(GV, Visited)) continue;

            Visited.clear();
            if (!hasNonEscapingUses(GV, Visited)) continue;

            // MSVC emits mergeable string literals as COMDAT globals. The
            // linker may select the copy from another translation unit, so the
            // key must depend on the contents rather than module iteration order.
            uint32_t Hash = 2166136261u;
            for (uint64_t I = 0; I < CDA->getNumElements(); I++) {
                Hash ^= static_cast<uint8_t>(CDA->getElementAsInteger(I));
                Hash *= 16777619u;
            }
            uint8_t Key = static_cast<uint8_t>((Hash % 255u) + 1u);
            Strings.push_back({&GV, Key, CDA->getNumElements()});
        }

        if (Strings.empty()) return PreservedAnalyses::all();

        // Keep the global encrypted and constant. Runtime code decrypts from it
        // into a private stack buffer rather than mutating shared storage.
        for (auto &SI : Strings) {
            auto *CDA = cast<ConstantDataArray>(SI.GV->getInitializer());
            SmallVector<uint8_t, 64> Bytes;
            for (uint64_t I = 0; I < SI.Len; I++) Bytes.push_back(static_cast<uint8_t>(CDA->getElementAsInteger(I)) ^ SI.Key);

            // Replace the COFF COMDAT literal instead of changing its linkage
            // in place. LLVM retains COMDAT bookkeeping on an existing MSVC
            // string global, which is invalid once that global becomes private.
            auto *EncodedInit = ConstantDataArray::get(Ctx, ArrayRef<uint8_t>(Bytes));
            auto *Original = SI.GV;
            auto *Encoded = new GlobalVariable(M, Original->getValueType(), true, GlobalValue::PrivateLinkage, EncodedInit, Original->getName() + ".veles");
            Encoded->setUnnamedAddr(Original->getUnnamedAddr());
            if (MaybeAlign Alignment = Original->getAlign()) Encoded->setAlignment(*Alignment);

            Original->replaceAllUsesWith(Encoded);
            SI.GV = Encoded;
            Original->eraseFromParent();
        }

        Function *DecryptFn = createDecryptStringFunction(M);
        Function *ClearFn = createClearStringFunction(M);

        DenseMap<Function *, SmallVector<StringInfo *, 4>> FuncToStrings;
        for (auto &SI : Strings) {
            SmallPtrSet<Function *, 4> Seen;
            SmallPtrSet<Value *, 16> Visited;
            findUsers(*SI.GV, Seen, Visited);
            for (Function *F : Seen) {
                if (F != DecryptFn && F != ClearFn) FuncToStrings[F].push_back(&SI);
            }
        }

        Type *I64Ty = Type::getInt64Ty(Ctx);
        Type *I8Ty = Type::getInt8Ty(Ctx);

        for (auto &[F, SIList] : FuncToStrings) {
            if (F->isDeclaration()) continue;

            Instruction *Entry = &*F->getEntryBlock().getFirstInsertionPt();
            IRBuilder<> EntryB(Entry);
            SmallVector<LocalString, 4> Locals;

            for (StringInfo *SI : SIList) {
                auto *BufferTy = ArrayType::get(I8Ty, SI->Len);
                auto *Buffer = EntryB.CreateAlloca(BufferTy, nullptr, SI->GV->getName() + ".plaintext");
                Buffer->setAlignment(Align(1));

                // Rewrite existing uses before adding the decrypt call, otherwise
                // the encrypted source operand would also be redirected locally.
                rewriteFunctionUses(*F, *SI, Buffer);

                EntryB.CreateCall(DecryptFn, {Buffer, SI->GV, ConstantInt::get(I64Ty, SI->Len), ConstantInt::get(I8Ty, SI->Key)});
                Locals.push_back({SI, Buffer});
            }

            SmallVector<ReturnInst *, 8> Returns;
            for (BasicBlock &BB : *F) {
                if (auto *Ret = dyn_cast<ReturnInst>(BB.getTerminator())) Returns.push_back(Ret);
            }

            // Volatile clearing prevents optimization from leaving plaintext in
            // the stack frame after an ordinary function return.
            for (ReturnInst *Ret : Returns) {
                IRBuilder<> RetB(Ret);
                for (const LocalString &Local : Locals) RetB.CreateCall(ClearFn, {Local.Buffer, ConstantInt::get(I64Ty, Local.Info->Len)});
            }
        }

        return PreservedAnalyses::none();
    }

    Function *createDecryptStringFunction(Module &M) {
        LLVMContext &Ctx = M.getContext();
        Type *VoidTy = Type::getVoidTy(Ctx);
        Type *PtrTy = PointerType::getUnqual(Ctx);
        Type *I64Ty = Type::getInt64Ty(Ctx);
        Type *I8Ty = Type::getInt8Ty(Ctx);

        auto *FTy = FunctionType::get(VoidTy, {PtrTy, PtrTy, I64Ty, I8Ty}, false);
        auto *F = Function::Create(FTy, Function::InternalLinkage, "__decrypt_string", M);
        F->addFnAttr(Attribute::AlwaysInline);

        auto *Dest = F->getArg(0);
        Dest->setName("dest");
        auto *Source = F->getArg(1);
        Source->setName("source");
        auto *Len = F->getArg(2);
        Len->setName("len");
        auto *Key = F->getArg(3);
        Key->setName("key");

        auto *EntryBB = BasicBlock::Create(Ctx, "entry", F);
        auto *LoopBB = BasicBlock::Create(Ctx, "loop", F);
        auto *BodyBB = BasicBlock::Create(Ctx, "body", F);
        auto *ExitBB = BasicBlock::Create(Ctx, "exit", F);

        IRBuilder<> B(EntryBB);
        B.CreateBr(LoopBB);

        B.SetInsertPoint(LoopBB);
        auto *Idx = B.CreatePHI(I64Ty, 2, "i");
        Idx->addIncoming(ConstantInt::get(I64Ty, 0), EntryBB);
        B.CreateCondBr(B.CreateICmpULT(Idx, Len), BodyBB, ExitBB);

        B.SetInsertPoint(BodyBB);
        auto *SourcePtr = B.CreateGEP(I8Ty, Source, Idx);
        auto *DestPtr = B.CreateGEP(I8Ty, Dest, Idx);
        auto *Decoded = B.CreateXor(B.CreateLoad(I8Ty, SourcePtr), Key);
        B.CreateStore(Decoded, DestPtr);
        auto *Next = B.CreateAdd(Idx, ConstantInt::get(I64Ty, 1));
        Idx->addIncoming(Next, BodyBB);
        B.CreateBr(LoopBB);

        B.SetInsertPoint(ExitBB);
        B.CreateRetVoid();
        return F;
    }

    Function *createClearStringFunction(Module &M) {
        LLVMContext &Ctx = M.getContext();
        Type *VoidTy = Type::getVoidTy(Ctx);
        Type *PtrTy = PointerType::getUnqual(Ctx);
        Type *I64Ty = Type::getInt64Ty(Ctx);
        Type *I8Ty = Type::getInt8Ty(Ctx);

        auto *FTy = FunctionType::get(VoidTy, {PtrTy, I64Ty}, false);
        auto *F = Function::Create(FTy, Function::InternalLinkage, "__clear_string", M);
        F->addFnAttr(Attribute::AlwaysInline);

        auto *Data = F->getArg(0);
        Data->setName("data");
        auto *Len = F->getArg(1);
        Len->setName("len");

        auto *EntryBB = BasicBlock::Create(Ctx, "entry", F);
        auto *LoopBB = BasicBlock::Create(Ctx, "loop", F);
        auto *BodyBB = BasicBlock::Create(Ctx, "body", F);
        auto *ExitBB = BasicBlock::Create(Ctx, "exit", F);

        IRBuilder<> B(EntryBB);
        B.CreateBr(LoopBB);

        B.SetInsertPoint(LoopBB);
        auto *Idx = B.CreatePHI(I64Ty, 2, "i");
        Idx->addIncoming(ConstantInt::get(I64Ty, 0), EntryBB);
        B.CreateCondBr(B.CreateICmpULT(Idx, Len), BodyBB, ExitBB);

        B.SetInsertPoint(BodyBB);
        auto *ElemPtr = B.CreateGEP(I8Ty, Data, Idx);
        auto *Clear = B.CreateStore(ConstantInt::get(I8Ty, 0), ElemPtr);
        Clear->setVolatile(true);
        auto *Next = B.CreateAdd(Idx, ConstantInt::get(I64Ty, 1));
        Idx->addIncoming(Next, BodyBB);
        B.CreateBr(LoopBB);

        B.SetInsertPoint(ExitBB);
        B.CreateRetVoid();
        return F;
    }

    bool hasSupportedUsers(Value &V, SmallPtrSet<Value *, 16> &Visited) {
        if (!Visited.insert(&V).second) return true;

        for (User *U : V.users()) {
            if (isa<Instruction>(U)) continue;
            if (auto *CE = dyn_cast<ConstantExpr>(U)) {
                if (!hasSupportedUsers(*CE, Visited)) return false;
                continue;
            }
            return false;
        }
        return true;
    }

    bool hasNonEscapingUses(Value &V, SmallPtrSet<Value *, 16> &Visited) {
        if (!Visited.insert(&V).second) return true;

        for (User *U : V.users()) {
            if (auto *CE = dyn_cast<ConstantExpr>(U)) {
                if (!hasNonEscapingUses(*CE, Visited)) return false;
                continue;
            }

            auto *I = cast<Instruction>(U);
            if (isa<ReturnInst>(I) || isa<PtrToIntInst>(I)) return false;

            if (auto *Store = dyn_cast<StoreInst>(I)) {
                if (Store->getValueOperand() == &V) return false;
                continue;
            }

            // Calls are treated as synchronous consumers. Strings passed to an
            // API that retains the pointer must be excluded by a future escape
            // policy or annotation.
            if (isa<CallBase>(I) || isa<LoadInst>(I) || isa<ICmpInst>(I)) continue;

            if (!hasNonEscapingUses(*I, Visited)) return false;
        }
        return true;
    }

    void findUsers(Value &V, SmallPtrSet<Function *, 4> &Seen, SmallPtrSet<Value *, 16> &Visited) {
        if (!Visited.insert(&V).second) return;

        for (User *U : V.users()) {
            if (auto *I = dyn_cast<Instruction>(U))
                Seen.insert(I->getFunction());
            else if (auto *CE = dyn_cast<ConstantExpr>(U))
                findUsers(*CE, Seen, Visited);
        }
    }

    bool referencesGlobal(Value *V, GlobalVariable *GV) {
        if (V == GV) return true;
        if (auto *CE = dyn_cast<ConstantExpr>(V)) {
            for (Value *Operand : CE->operands()) {
                if (referencesGlobal(Operand, GV)) return true;
            }
        }
        return false;
    }

    Value *materializeLocalReference(Value *V, GlobalVariable *GV, AllocaInst *Buffer, Instruction *InsertBefore) {
        if (V == GV) return Buffer;

        auto *CE = cast<ConstantExpr>(V);
        Instruction *Expanded = CE->getAsInstruction();
        for (unsigned I = 0; I < Expanded->getNumOperands(); I++) {
            Value *Operand = Expanded->getOperand(I);
            if (referencesGlobal(Operand, GV)) Expanded->setOperand(I, materializeLocalReference(Operand, GV, Buffer, InsertBefore));
        }
        Expanded->insertBefore(InsertBefore->getIterator());
        return Expanded;
    }

    void rewriteFunctionUses(Function &F, StringInfo &SI, AllocaInst *Buffer) {
        SmallVector<Instruction *, 64> Instructions;
        for (BasicBlock &BB : F) {
            for (Instruction &I : BB) Instructions.push_back(&I);
        }

        for (Instruction *I : Instructions) {
            for (unsigned Op = 0; Op < I->getNumOperands(); Op++) {
                Value *Operand = I->getOperand(Op);
                if (!referencesGlobal(Operand, SI.GV)) continue;

                Instruction *InsertBefore = I;
                if (auto *Phi = dyn_cast<PHINode>(I)) InsertBefore = Phi->getIncomingBlock(Op)->getTerminator();

                I->setOperand(Op, materializeLocalReference(Operand, SI.GV, Buffer, InsertBefore));
            }
        }
    }
};

llvm::PassPluginLibraryInfo getStringObfuscationPluginInfo() {
    return {LLVM_PLUGIN_API_VERSION, "StringObfuscation", LLVM_VERSION_STRING, [](PassBuilder &PB) {
                PB.registerPipelineParsingCallback([](StringRef Name, ModulePassManager &MPM, ArrayRef<PassBuilder::PipelineElement>) {
                    if (Name == "string-obfuscation") {
                        MPM.addPass(StringObfuscation());
                        return true;
                    }
                    return false;
                });
            }};
}

extern "C" LLVM_ATTRIBUTE_WEAK ::llvm::PassPluginLibraryInfo llvmGetPassPluginInfo() { return getStringObfuscationPluginInfo(); }
