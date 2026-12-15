// Virtual Big-Endian: encode selected C storage in big-endian order on a
// little-endian target. The region-file syntax is documented in the README.
//
// The module pass encodes supported scalar and scalar-array initializers. The
// function pass converts loads, stores and selected fixed-length copies.

#include "llvm/ADT/DenseMap.h"
#include "llvm/ADT/ScopeExit.h"
#include "llvm/ADT/SmallPtrSet.h"
#include "llvm/ADT/SmallVector.h"
#include "llvm/ADT/StringRef.h"
#include "llvm/Analysis/MemorySSA.h"
#include "llvm/Analysis/ValueTracking.h"
#include "llvm/IR/Argument.h"
#include "llvm/IR/Constants.h"
#include "llvm/IR/DataLayout.h"
#include "llvm/IR/DiagnosticInfo.h"
#include "llvm/IR/DerivedTypes.h"
#include "llvm/IR/Function.h"
#include "llvm/IR/GetElementPtrTypeIterator.h"
#include "llvm/IR/IRBuilder.h"
#include "llvm/IR/Instructions.h"
#include "llvm/IR/IntrinsicInst.h"
#include "llvm/IR/Intrinsics.h"
#include "llvm/IR/Module.h"
#include "llvm/IR/Operator.h"
#include "llvm/IR/PassManager.h"
#include "llvm/Passes/PassBuilder.h"
#include "llvm/Passes/PassPlugin.h"
#include "llvm/Support/Alignment.h"
#include "llvm/Support/raw_ostream.h"
#include <cstdlib>
#include <fstream>
#include <limits>
#include <set>
#include <sstream>
#include <string>
#include <vector>

using namespace llvm;

namespace {

// A global named with the __vbe_ prefix is explicitly big-endian.
static const char *kRegionPrefix = "__vbe_";

// External region rules read from vbe.regions.
struct RegionTable {
  bool defaultBig = false; // default big/little
  std::set<std::string> bigGlobals, bigFuncs;
  std::set<std::string> littleGlobals, littleFuncs;
  std::set<std::string> littleTypes; // Host-order structure name substrings.
  std::set<std::string> exactLittleTypes;
  std::vector<std::string> diagnostics;
};

static bool envEnabled(const char *Name) {
  const char *Value = std::getenv(Name);
  return Value && StringRef(Value) == "1";
}

static RegionTable readRegions() {
  RegionTable T;
  const char *Env = std::getenv("VBE_REGIONS");
  std::string Path = Env ? Env : "vbe.regions";
  if (!Env)
    T.diagnostics.emplace_back("VBE_REGIONS is unset; checking 'vbe.regions'");
  std::ifstream Input(Path);
  if (!Input) {
    T.diagnostics.push_back("cannot open region file '" + Path + "'");
    return T;
  }

  std::string Line;
  unsigned LineNumber = 0;
  while (std::getline(Input, Line)) {
    ++LineNumber;
    std::istringstream Fields(Line);
    std::string Kind, Name, Trailing;
    if (!(Fields >> Kind) || Kind[0] == '#')
      continue;

    auto Warn = [&](StringRef Message) {
      T.diagnostics.push_back(
          (Twine(Path) + ":" + Twine(LineNumber) + ": " + Message).str());
    };
    if (!(Fields >> Name) || Name[0] == '#') {
      Warn("missing region rule argument");
      continue;
    }
    if ((Fields >> Trailing) && Trailing[0] != '#')
      Warn("unexpected tokens after region rule argument");

    if (Kind == "default") {
      if (Name == "big" || Name == "little")
        T.defaultBig = Name == "big";
      else
        Warn("expected 'default big' or 'default little'");
    } else if (Kind == "global")
      T.bigGlobals.insert(Name);
    else if (Kind == "func")
      T.bigFuncs.insert(Name);
    else if (Kind == "little")
      T.littleGlobals.insert(Name);
    else if (Kind == "func-little")
      T.littleFuncs.insert(Name);
    else if (Kind == "little-type")
      T.littleTypes.insert(Name);
    else if (Kind == "little-type-exact")
      T.exactLittleTypes.insert(Name);
    else
      Warn((Twine("unknown region directive '") + Kind + "'").str());
  }
  if (Input.bad() || !Input.eof()) {
    T = RegionTable();
    T.diagnostics.push_back("cannot read region file '" + Path + "'");
  }
  return T;
}

static const RegionTable &regions() {
  static const RegionTable T = readRegions();
  return T;
}

// Return the integer type used for swapping, or null for unsupported types.
static Type *getSwapIntType(Type *Ty) {
  if (Ty->isIntegerTy(16) || Ty->isIntegerTy(32) || Ty->isIntegerTy(64))
    return Ty;
  if (Ty->isFloatTy())
    return Type::getInt32Ty(Ty->getContext());
  if (Ty->isDoubleTy())
    return Type::getInt64Ty(Ty->getContext());
  return nullptr;
}

static bool isExplicitBig(const GlobalVariable &G, const RegionTable &T) {
  return G.getName().startswith(kRegionPrefix) ||
         T.bigGlobals.count(G.getName().str());
}

static bool isLittleStruct(const StructType &ST, const RegionTable &T) {
  if (!ST.hasName())
    return false;
  StringRef Name = ST.getName();
  if (T.exactLittleTypes.count(Name.str()))
    return true;
  for (const std::string &Pattern : T.littleTypes)
    if (Name.contains(Pattern))
      return true;
  return false;
}

static bool isByteStorage(Type *Ty) {
  while (auto *Array = dyn_cast<ArrayType>(Ty))
    Ty = Array->getElementType();
  return Ty->isIntegerTy() && Ty->getIntegerBitWidth() <= 8;
}

static Function *getBswapFn(Module *M, Type *IntTy) {
  return Intrinsic::getDeclaration(M, Intrinsic::bswap, {IntTy});
}

static void reportSite(const Module &M, StringRef Symbol, StringRef Kind,
                       StringRef Reason, uint64_t Count) {
  if (!envEnabled("VBE_REPORT"))
    return;
  std::string Record;
  raw_string_ostream OS(Record);
  auto Field = [&](StringRef Text) {
    for (char Ch : Text)
      OS << ((Ch == '\t' || Ch == '\r' || Ch == '\n') ? ' ' : Ch);
    OS << '\t';
  };
  OS << "VBE_REPORT\t";
  Field(M.getSourceFileName());
  Field(Symbol);
  Field(Kind);
  Field(Reason);
  OS << Count << '\n';
  errs() << OS.str();
}

static Constant *encodeInitializer(Constant *Initializer) {
  if (Initializer->isNullValue() || isa<UndefValue>(Initializer) ||
      isa<PoisonValue>(Initializer))
    return Initializer;
  if (auto *Array = dyn_cast<ArrayType>(Initializer->getType())) {
    SmallVector<Constant *, 8> Elements;
    for (uint64_t I = 0; I < Array->getNumElements(); ++I) {
      Constant *Element = Initializer->getAggregateElement(
          ConstantInt::get(Type::getInt64Ty(Initializer->getContext()), I));
      Constant *Encoded = Element ? encodeInitializer(Element) : nullptr;
      if (!Encoded)
        return nullptr;
      Elements.push_back(Encoded);
    }
    return ConstantArray::get(Array, Elements);
  }
  if (!getSwapIntType(Initializer->getType()))
    return nullptr;
  if (auto *CI = dyn_cast<ConstantInt>(Initializer))
    return ConstantInt::get(CI->getContext(), CI->getValue().byteSwap());
  if (auto *CF = dyn_cast<ConstantFP>(Initializer)) {
    const APFloat &Value = CF->getValueAPF();
    APFloat Encoded(Value.getSemantics(), Value.bitcastToAPInt().byteSwap());
    return ConstantFP::get(CF->getContext(), Encoded);
  }
  return nullptr;
}

// Packed fields can select big-endian accesses even under a little-endian
// default. Inspect the initializer type and fields in the defining module;
// accesses to the global can occur in a separate translation unit.
static bool hasNonzeroPackedValue(Constant *Init, const RegionTable &T,
                                  bool Packed = false) {
  if (Init->isNullValue() || isa<UndefValue>(Init) || isa<PoisonValue>(Init))
    return false;

  Type *Ty = Init->getType();
  if (auto *ST = dyn_cast<StructType>(Ty)) {
    if (isLittleStruct(*ST, T))
      return false;
    Packed |= ST->isPacked();
  } else if (auto *Array = dyn_cast<ArrayType>(Ty)) {
    Type *Element = Array->getElementType();
    if (!Element->isAggregateType())
      return Packed && getSwapIntType(Element);
  } else {
    return Packed && getSwapIntType(Ty);
  }

  for (Value *Element : Init->operands())
    if (hasNonzeroPackedValue(cast<Constant>(Element), T, Packed))
      return true;
  return false;
}

static void diagnoseInitializer(GlobalVariable &G, StringRef Message) {
  auto Text = (Twine("VBE: ") + Message + " @" + G.getName()).str();
  if (envEnabled("VBE_STRICT"))
    G.getContext().emitError(Text);
  else
    errs() << "warning: " << Text << '\n';
}

class VBEInitializersPass : public PassInfoMixin<VBEInitializersPass> {
public:
  PreservedAnalyses run(Module &M, ModuleAnalysisManager &) {
    if (M.getDataLayout().isBigEndian()) {
      M.getContext().emitError("VBE requires a little-endian compilation target");
      return PreservedAnalyses::all();
    }
    bool Changed = false;
    const RegionTable &T = regions();
    for (const std::string &Message : T.diagnostics)
      if (envEnabled("VBE_STRICT"))
        M.getContext().emitError(Twine("VBE: ") + Message);
      else
        errs() << "warning: VBE: " << Message << '\n';
    if (envEnabled("VBE_STRICT") && !T.diagnostics.empty())
      return PreservedAnalyses::all();

    for (GlobalVariable &G : M.globals()) {
      const std::string Name = G.getName().str();
      const bool ExplicitBig = isExplicitBig(G, T);
      if (T.littleGlobals.count(Name) || (G.isConstant() && !ExplicitBig))
        continue;

      if (!ExplicitBig && !T.defaultBig) {
        if (G.hasInitializer() && !G.isExternallyInitialized() &&
            hasNonzeroPackedValue(G.getInitializer(), T))
          diagnoseInitializer(G, "unsupported nonzero packed initializer");
        continue;
      }

      Type *Ty = G.getValueType();
      if (G.isConstant() && !getSwapIntType(Ty) && !isByteStorage(Ty)) {
        diagnoseInitializer(G, "unsupported selected read-only global");
        continue;
      }
      if (!G.hasInitializer() || G.isExternallyInitialized())
        continue;

      Constant *Init = G.getInitializer();
      if (Init->isNullValue() || isByteStorage(Ty))
        continue;
      if (Constant *Encoded = encodeInitializer(Init)) {
        if (Encoded != Init) {
          G.setInitializer(Encoded);
          reportSite(M, G.getName(), "initializer",
                     ExplicitBig ? "explicit-big" : "default-big", 1);
          Changed = true;
        }
      } else if (getSwapIntType(Ty) || Ty->isAggregateType() || Ty->isVectorTy()) {
        diagnoseInitializer(G, "unsupported selected nonzero initializer");
      }
    }
    return Changed ? PreservedAnalyses::none() : PreservedAnalyses::all();
  }
};

// Byte-order information collected while tracing a pointer.
struct Prov {
  bool big = false;
  bool little = false;
  bool packed = false;
  bool logical = false;
  bool mixed = false;
  bool unresolved = false;
  bool truncated = false;
  bool indirect = false;

  bool requiresSwap() const {
    return !(little || logical) && (big || packed || regions().defaultBig);
  }

  void merge(const Prov &Other) {
    big |= Other.big;
    little |= Other.little;
    packed |= Other.packed;
    logical |= Other.logical;
    mixed |= Other.mixed;
    unresolved |= Other.unresolved;
    truncated |= Other.truncated;
    indirect |= Other.indirect;
  }
};

using LocalPointerOrigins = DenseMap<const LoadInst *, SmallVector<Value *, 4>>;

// Trace a pointer-valued load back to the writes that can reach its local
// slot. An empty result represents a recognized slot without a proof.
static SmallVector<Value *, 4> findPointerStores(LoadInst &Load,
                                                const AllocaInst &Slot,
                                                MemorySSA &SSA) {
  const DataLayout &DL = Load.getModule()->getDataLayout();
  int64_t LoadOffset;
  if (Load.isVolatile() || Load.isAtomic() ||
      GetPointerBaseWithConstantOffset(Load.getPointerOperand(), LoadOffset,
                                      DL) != &Slot)
    return {};

  MemoryAccess *Use = SSA.getMemoryAccess(&Load);
  if (!Use)
    return {};
  MemorySSAWalker &Walker = *SSA.getWalker();
  const MemoryLocation Location = MemoryLocation::get(&Load);
  SmallVector<MemoryAccess *, 8> Worklist{Use};
  SmallPtrSet<MemoryAccess *, 16> Seen;
  SmallVector<Value *, 4> Values;
  while (!Worklist.empty()) {
    MemoryAccess *Access =
        Walker.getClobberingMemoryAccess(Worklist.pop_back_val(), Location);
    if (!Seen.insert(Access).second)
      continue;
    if (Seen.size() > 32 || SSA.isLiveOnEntryDef(Access))
      return {};
    if (auto *Phi = dyn_cast<MemoryPhi>(Access)) {
      for (unsigned I = 0; I < Phi->getNumIncomingValues(); ++I)
        Worklist.push_back(Phi->getIncomingValue(I));
      continue;
    }

    auto *Def = dyn_cast<MemoryDef>(Access);
    auto *Store = Def ? dyn_cast<StoreInst>(Def->getMemoryInst()) : nullptr;
    int64_t StoreOffset;
    if (!Store || Store->isVolatile() || Store->isAtomic() ||
        Store->getValueOperand()->getType() != Load.getType() ||
        GetPointerBaseWithConstantOffset(Store->getPointerOperand(),
                                        StoreOffset, DL) != &Slot ||
        StoreOffset != LoadOffset)
      return {};
    Values.push_back(Store->getValueOperand());
  }
  return Values;
}

static LocalPointerOrigins collectLocalPointerOrigins(
    Function &F, FunctionAnalysisManager &FAM) {
  LocalPointerOrigins Origins;
  for (BasicBlock &BB : F) {
    for (Instruction &I : BB) {
      auto *Load = dyn_cast<LoadInst>(&I);
      if (!Load || !Load->getType()->isPointerTy())
        continue;
      auto *Slot = dyn_cast<AllocaInst>(
          getUnderlyingObject(Load->getPointerOperand(), 12));
      if (!Slot)
        continue;
      MemorySSA &SSA = FAM.getResult<MemorySSAAnalysis>(F).getMSSA();
      Origins.try_emplace(Load, findPointerStores(*Load, *Slot, SSA));
    }
  }
  return Origins;
}

static void classifyProv(Value *V, const LocalPointerOrigins &Origins,
                         SmallPtrSetImpl<Value *> &Seen, bool FuncBig,
                         bool FuncLittle, Prov &out, unsigned Depth = 0) {
  if (!V)
    return;
  // A partial trace may have missed a rule that overrides the default.
  if (Depth > 12) {
    out.truncated = true;
    return;
  }
  if (!Seen.insert(V).second) // Stop when a trace revisits a value.
    return;
  auto Leave = make_scope_exit([&] { Seen.erase(V); });

  // Qualifiers on the common address expression apply to every alternative.
  auto MergePaths = [&](auto Paths) {
    const Prov Shared = out;
    bool BigPath = false;
    bool LittlePath = false;
    for (Value *Path : Paths) {
      if (Seen.contains(Path))
        continue;
      Prov Branch = Shared;
      classifyProv(Path, Origins, Seen, FuncBig, FuncLittle, Branch, Depth + 1);
      if (!Branch.unresolved && !Branch.truncated) {
        const bool Swap = Branch.requiresSwap();
        BigPath |= Swap;
        LittlePath |= !Swap;
      }
      out.merge(Branch);
    }
    // Merging logical scalar values does not mean their storage addresses
    // have mixed origins.
    out.mixed |= V->getType()->isPointerTy() && BigPath && LittlePath;
  };

  const RegionTable &T = regions();

  if (auto *G = dyn_cast<GlobalVariable>(V)) {
    bool ExplicitBig = isExplicitBig(*G, T);
    if (ExplicitBig)
      out.big = true;
    if (T.littleGlobals.count(G->getName().str()))
      out.little = true;
    Type *Ty = G->getValueType();
    // Ordinary constants and unsupported selected read-only objects keep
    // native storage. Explicitly selected byte arrays may hold wire bytes.
    if (G->isConstant() &&
        (!ExplicitBig || (!getSwapIntType(Ty) && !isByteStorage(Ty))))
      out.logical = true;
    return;
  }
  if (isa<Argument>(V)) {
    if (FuncBig)
      out.big = true;
    if (FuncLittle)
      out.little = true;
    return;
  }
  if (auto *GEP = dyn_cast<GEPOperator>(V)) {
    // A single GEP may index an array and a record field together.
    // Preserve the same evidence as a chain of separate GEPs.
    auto Record = [&](StructType *ST) {
      out.packed |= ST->isPacked();
      out.little |= isLittleStruct(*ST, T);
    };
    if (auto *ST = dyn_cast<StructType>(GEP->getSourceElementType()))
      Record(ST);
    for (auto It = gep_type_begin(GEP), End = gep_type_end(GEP); It != End; ++It)
      if (auto *ST = It.getStructTypeOrNull())
        Record(ST);
    classifyProv(GEP->getPointerOperand(), Origins, Seen, FuncBig, FuncLittle,
                 out, Depth + 1);
    return;
  }
  if (auto *BC = dyn_cast<BitCastOperator>(V)) {
    classifyProv(BC->getOperand(0), Origins, Seen, FuncBig, FuncLittle, out,
                 Depth + 1);
    return;
  }
  if (auto *ASC = dyn_cast<AddrSpaceCastOperator>(V)) {
    classifyProv(ASC->getOperand(0), Origins, Seen, FuncBig, FuncLittle, out,
                 Depth + 1);
    return;
  }
  if (auto *PTI = dyn_cast<PtrToIntOperator>(V)) {
    classifyProv(PTI->getPointerOperand(), Origins, Seen, FuncBig, FuncLittle,
                 out, Depth + 1);
    return;
  }
  if (auto *Sel = dyn_cast<SelectInst>(V)) {
    Value *Paths[] = {Sel->getTrueValue(), Sel->getFalseValue()};
    MergePaths(ArrayRef<Value *>(Paths));
    return;
  }
  if (auto *Phi = dyn_cast<PHINode>(V)) {
    MergePaths(Phi->incoming_values());
    return;
  }
  if (auto *CE = dyn_cast<ConstantExpr>(V)) {
    unsigned Op = CE->getOpcode();
    if (Op == Instruction::BitCast || Op == Instruction::GetElementPtr ||
        Op == Instruction::AddrSpaceCast || Op == Instruction::PtrToInt)
      classifyProv(CE->getOperand(0), Origins, Seen, FuncBig, FuncLittle, out,
                   Depth + 1);
    return;
  }
  if (auto *LI = dyn_cast<LoadInst>(V)) {
    auto Local = Origins.find(LI);
    if (Local != Origins.end()) {
      if (Local->second.empty())
        out.unresolved = true;
      else
        MergePaths(Local->second);
      return;
    }
    // The pointer container does not prove the pointee's representation.
    // Keep the previous inference for warning builds and flag it at the
    // dependent access so strict builds cannot silently rely on it.
    out.indirect = true;
    classifyProv(LI->getPointerOperand(), Origins, Seen, FuncBig, FuncLittle,
                 out, Depth + 1);
    return;
  }
}

struct AccessOrder {
  bool Swap;
  StringRef Reason;
  bool Ambiguous = false;
};

static void diagnoseAccess(Instruction &Access, const Twine &Message) {
  Function &F = *Access.getFunction();
  F.getContext().diagnose(DiagnosticInfoUnsupported(
      F, Message, Access.getDebugLoc(),
      envEnabled("VBE_STRICT") ? DS_Error : DS_Warning));
}

static AccessOrder classifyAccess(Instruction &Access, Value *Ptr,
                                 const LocalPointerOrigins &Origins,
                                 bool FuncBig, bool FuncLittle) {
  // A func-little rule retains host order throughout the function.
  // This also covers local objects passed to host APIs.
  if (FuncLittle)
    return {false, "function-little"};
  Prov p;
  SmallPtrSet<Value *, 16> Seen;
  classifyProv(Ptr, Origins, Seen, FuncBig, FuncLittle, p);
  if (p.truncated) {
    diagnoseAccess(Access, "VBE: pointer origin trace limit exceeded (12 edges), access left unchanged");
    return {false, "trace-limit-host-fallback", true};
  }
  if (p.unresolved) {
    diagnoseAccess(Access, "VBE: unresolved local pointer origin, access left unchanged");
    return {false, "unresolved-host-fallback", true};
  }
  if (p.mixed) {
    diagnoseAccess(Access, "VBE: ambiguous byte order at a mixed-endian pointer access");
    return {false, "mixed-host-fallback", true};
  }
  if (p.indirect)
    diagnoseAccess(Access, "VBE: unresolved pointer load outside a single local slot, "
                           "pointee order inferred from pointer storage in warning mode");
  if (p.little)
    return {false, "little-exception"};
  if (p.logical)
    return {false, "host-constant"};
  if (p.big)
    return {true, "explicit-big"};
  if (p.packed)
    return {true, "packed-field"};
  return regions().defaultBig ? AccessOrder{true, "default-big"}
                              : AccessOrder{false, "default-little"};
}

static AccessOrder classifyScalarAccess(Instruction &Access, Value *Ptr,
                                        Type *Ty, bool IsVolatileOrAtomic,
                                        const LocalPointerOrigins &Origins,
                                        bool FuncBig, bool FuncLittle) {
  if (Ty->isPointerTy() || (Ty->isIntegerTy() && Ty->getIntegerBitWidth() <= 8))
    return {false, {}};

  AccessOrder Order = classifyAccess(Access, Ptr, Origins, FuncBig, FuncLittle);
  if (!Order.Swap)
    return Order;
  if (IsVolatileOrAtomic) {
    diagnoseAccess(Access, "VBE: selected volatile or atomic access left unchanged");
    return {false, {}};
  }
  if (!getSwapIntType(Ty)) {
    diagnoseAccess(Access, "VBE: selected access with unsupported value type left unchanged");
    return {false, {}};
  }
  return Order;
}

static void checkUnconvertedTransfer(CallInst &Call,
                                     const LocalPointerOrigins &Origins,
                                     bool FuncBig,
                                     bool FuncLittle, bool IsVolatile) {
  if (const auto *Length = dyn_cast<ConstantInt>(Call.getArgOperand(2)))
    if (Length->isZero())
      return;

  AccessOrder Dst = classifyAccess(Call, Call.getArgOperand(0), Origins,
                                   FuncBig, FuncLittle);
  AccessOrder Src = classifyAccess(Call, Call.getArgOperand(1), Origins,
                                   FuncBig, FuncLittle);
  if (!Dst.Ambiguous && !Src.Ambiguous &&
      (Dst.Swap != Src.Swap || (IsVolatile && Dst.Swap)))
    diagnoseAccess(Call, "VBE: unsupported memory transfer left unchanged");
}

struct CopyRange {
  Type *Layout = nullptr;
  uint64_t Bytes = 0;
};

static uint64_t fixedAllocationSize(Type *Ty, const DataLayout &DL) {
  if (!Ty || !Ty->isSized())
    return 0;
  TypeSize Size = DL.getTypeAllocSize(Ty);
  return Size.isScalable() ? 0 : Size.getFixedValue();
}

// Track the layout and remaining bytes of a typed subobject. Within an array,
// an element pointer may start a slice. A struct field ends at its own extent.
static CopyRange getMemcpyRange(Value *Ptr, const DataLayout &DL,
                                unsigned Depth = 0) {
  if (Depth > 12)
    return {};
  Value *Base = Ptr;
  // Retain a typed GEP for the first member at offset zero.
  while (auto *Op = dyn_cast<Operator>(Base)) {
    if (Op->getOpcode() != Instruction::BitCast &&
        Op->getOpcode() != Instruction::AddrSpaceCast)
      break;
    Base = Op->getOperand(0);
  }
  if (auto *GEP = dyn_cast<GEPOperator>(Base)) {
    CopyRange Range = getMemcpyRange(GEP->getPointerOperand(), DL, Depth + 1);
    if (Range.Layout != GEP->getSourceElementType())
      return {};

    for (auto It = gep_type_begin(GEP), End = gep_type_end(GEP); It != End; ++It) {
      auto *Index = dyn_cast<ConstantInt>(It.getOperand());
      if (!Index || Index->isNegative() || Index->getValue().getActiveBits() > 64)
        return {};
      uint64_t Position = Index->getZExtValue();
      Type *IndexedType = It.getIndexedType();
      if (IndexedType->isVectorTy())
        return {};
      uint64_t Stride = fixedAllocationSize(IndexedType, DL);
      if (Stride == 0)
        return {};
      if (auto *Record = It.getStructTypeOrNull()) {
        uint64_t Offset = DL.getStructLayout(Record)->getElementOffset(Position);
        if (Offset > Range.Bytes || Stride > Range.Bytes - Offset)
          return {};
        Range.Bytes = Stride;
      } else {
        if (Position > Range.Bytes / Stride)
          return {};
        Range.Bytes -= Position * Stride;
      }
    }
    return {GEP->getResultElementType(), Range.Bytes};
  }

  Type *Ty = nullptr;
  uint64_t Instances = 1;
  if (auto *AI = dyn_cast<AllocaInst>(Base)) {
    Ty = AI->getAllocatedType();
    auto *Count = dyn_cast<ConstantInt>(AI->getArraySize());
    if (!Count || Count->getValue().getActiveBits() > 64)
      return {};
    Instances = Count->getZExtValue();
  } else if (auto *GV = dyn_cast<GlobalVariable>(Base)) {
    Ty = GV->getValueType();
  } else if (auto *Arg = dyn_cast<Argument>(Base)) {
    if (Arg->getType()->isPointerTy())
      Ty = Arg->getType()->getPointerElementType();
  }
  uint64_t Bytes = fixedAllocationSize(Ty, DL);
  if (Bytes == 0 || Instances > std::numeric_limits<uint64_t>::max() / Bytes)
    return {};
  return {Ty, Bytes * Instances};
}

static Type *getMemcpyScalarElementType(Type *Ty, const DataLayout &DL) {
  while (Ty && Ty->isArrayTy())
    Ty = Ty->getArrayElementType();

  if (!Ty || !getSwapIntType(Ty) ||
      DL.getTypeAllocSize(Ty) != DL.getTypeStoreSize(Ty))
    return nullptr;
  return Ty;
}

// Convert complete scalar elements after a fixed-length cross-order copy.
// For example, native doubles can be copied into a big-endian telemetry array.
// A copy between regions of the same order preserves the raw bytes.
static bool fixupMemcpyEndianness(CallInst *CI, Module *M,
                                  const LocalPointerOrigins &Origins,
                                  bool FuncBig,
                                  bool FuncLittle) {
  if (cast<MemCpyInst>(CI)->isVolatile()) {
    checkUnconvertedTransfer(*CI, Origins, FuncBig, FuncLittle, true);
    return false;
  }

  auto *LenC = dyn_cast<ConstantInt>(CI->getArgOperand(2));
  if (LenC && LenC->isZero())
    return false;

  Value *Dst = CI->getArgOperand(0);
  Value *Src = CI->getArgOperand(1);
  AccessOrder DstOrder = classifyAccess(*CI, Dst, Origins, FuncBig, FuncLittle);
  AccessOrder SrcOrder = classifyAccess(*CI, Src, Origins, FuncBig, FuncLittle);
  if (DstOrder.Ambiguous || SrcOrder.Ambiguous ||
      DstOrder.Swap == SrcOrder.Swap)
    return false;
  if (!LenC || LenC->getValue().getActiveBits() > 64) {
    diagnoseAccess(*CI, "VBE: cross-order memcpy without a supported constant length left unchanged");
    return false;
  }

  uint64_t Len = LenC->getZExtValue();
  const DataLayout &DL = M->getDataLayout();
  CopyRange DstRange = getMemcpyRange(Dst, DL);
  CopyRange SrcRange = getMemcpyRange(Src, DL);
  Type *ElemTy = getMemcpyScalarElementType(DstRange.Layout, DL);
  // A byte array can already contain wire data. Guessing its element width
  // from the destination would rewrite bytes that memcpy should preserve.
  if (!ElemTy || getMemcpyScalarElementType(SrcRange.Layout, DL) != ElemTy) {
    diagnoseAccess(*CI, "VBE: cross-order memcpy with unresolved or unsupported elements left unchanged");
    return false;
  }
  uint64_t ElemSize = DL.getTypeStoreSize(ElemTy).getFixedValue();
  uint64_t Count = Len / ElemSize;
  if (Len % ElemSize != 0 || Count > 65536) {
    diagnoseAccess(*CI, "VBE: cross-order memcpy length does not cover a supported number of whole elements");
    return false;
  }
  if (Len > DstRange.Bytes || Len > SrcRange.Bytes) {
    diagnoseAccess(*CI, "VBE: cross-order memcpy exceeds a homogeneous source or destination range");
    return false;
  }

  Type *IntTy = getSwapIntType(ElemTy);
  Instruction *InsertPt = CI->getNextNode();
  if (!InsertPt)
    return false;

  IRBuilder<> B(InsertPt);
  Function *Bswap = getBswapFn(M, IntTy);

  unsigned AS = Dst->getType()->getPointerAddressSpace();
  Value *ElemPtr = B.CreateBitCast(Dst, ElemTy->getPointerTo(AS));
  // A packed field may provide less alignment than its scalar element type.
  Align DstAlign = CI->getParamAlign(0).valueOrOne();
  for (uint64_t i = 0; i < Count; ++i) {
    Value *Ptr = B.CreateInBoundsGEP(ElemTy, ElemPtr, B.getInt64(i));
    Align ElemAlign = commonAlignment(DstAlign, i * ElemSize);
    Value *V = B.CreateAlignedLoad(ElemTy, Ptr, ElemAlign);
    Value *Bits = (ElemTy == IntTy) ? V : B.CreateBitCast(V, IntTy);
    Value *Swapped = B.CreateCall(Bswap, {Bits});
    Value *Out =
        (ElemTy == IntTy) ? Swapped : B.CreateBitCast(Swapped, ElemTy);
    B.CreateAlignedStore(Out, Ptr, ElemAlign);
  }

  reportSite(*M, CI->getFunction()->getName(), "memcpy",
             (Twine("dst=") + DstOrder.Reason + ";src=" + SrcOrder.Reason).str(),
             Count);
  return true;
}

class VBEFunctionPass : public PassInfoMixin<VBEFunctionPass> {
public:
  // Function accesses and encoded global initializers must agree even when
  // Clang marks unoptimized functions optnone.
  static bool isRequired() { return true; }

  PreservedAnalyses run(Function &F, FunctionAnalysisManager &FAM) {
    Module *M = F.getParent();
    bool Changed = false;
    const RegionTable &T = regions();
    if ((envEnabled("VBE_STRICT") && !T.diagnostics.empty()) ||
        T.littleFuncs.count(F.getName().str()))
      return PreservedAnalyses::all();
    bool FuncBig = T.bigFuncs.count(F.getName().str()) > 0;
    constexpr bool FuncLittle = false;
    // Capture the reaching pointer stores while the original IR is intact.
    const LocalPointerOrigins Origins = collectLocalPointerOrigins(F, FAM);
    std::vector<CallInst *> Memcpys;

    for (BasicBlock &BB : F) {
      for (Instruction &I : BB) {
        if (auto *LI = dyn_cast<LoadInst>(&I)) {
          Type *Ty = LI->getType();
          Type *IntTy = getSwapIntType(Ty);
          AccessOrder Order =
              classifyScalarAccess(I, LI->getPointerOperand(), Ty,
                                   LI->isVolatile() || LI->isAtomic(),
                                   Origins, FuncBig, FuncLittle);
          if (Order.Swap) {
            std::vector<User *> OldUsers;
            for (User *U : LI->users())
              OldUsers.push_back(U);

            auto *Next = I.getNextNode(); // A load has a following instruction.
            if (!Next)
              continue;
            IRBuilder<> B(Next); // Insert after the load.
            Function *Bswap = getBswapFn(M, IntTy);
            Value *Swapped = nullptr;
            if (Ty == IntTy) {
              Swapped = B.CreateCall(Bswap, {LI});
            } else {
              Value *Bits = B.CreateBitCast(LI, IntTy);
              Value *S = B.CreateCall(Bswap, {Bits});
              Swapped = B.CreateBitCast(S, Ty);
            }
            for (User *U : OldUsers)
              U->replaceUsesOfWith(LI, Swapped);
            reportSite(*M, F.getName(), "load", Order.Reason, 1);
            Changed = true;
          }
        } else if (auto *SI = dyn_cast<StoreInst>(&I)) {
          Value *Val = SI->getValueOperand();
          Type *Ty = Val->getType();
          Type *IntTy = getSwapIntType(Ty);
          AccessOrder Order =
              classifyScalarAccess(I, SI->getPointerOperand(), Ty,
                                   SI->isVolatile() || SI->isAtomic(),
                                   Origins, FuncBig, FuncLittle);
          if (Order.Swap) {
            IRBuilder<> B(&I); // Insert before the store.
            Function *Bswap = getBswapFn(M, IntTy);
            Value *ToStore = nullptr;
            if (Ty == IntTy) {
              ToStore = B.CreateCall(Bswap, {Val});
            } else {
              Value *Bits = B.CreateBitCast(Val, IntTy);
              Value *S = B.CreateCall(Bswap, {Bits});
              ToStore = B.CreateBitCast(S, Ty);
            }
            SI->setOperand(0, ToStore);
            reportSite(*M, F.getName(), "store", Order.Reason, 1);
            Changed = true;
          }
        } else if (auto *Atomic = dyn_cast<AtomicRMWInst>(&I)) {
          classifyScalarAccess(I, Atomic->getPointerOperand(),
                               Atomic->getValOperand()->getType(), true,
                               Origins, FuncBig, FuncLittle);
        } else if (auto *Atomic = dyn_cast<AtomicCmpXchgInst>(&I)) {
          classifyScalarAccess(I, Atomic->getPointerOperand(),
                               Atomic->getCompareOperand()->getType(), true,
                               Origins, FuncBig, FuncLittle);
        } else if (auto *CI = dyn_cast<CallInst>(&I)) {
          Function *Callee = CI->getCalledFunction();
          if (Callee && Callee->getIntrinsicID() == Intrinsic::memcpy)
            Memcpys.push_back(CI);
          else if (auto *Transfer = dyn_cast<AnyMemTransferInst>(CI))
            checkUnconvertedTransfer(*CI, Origins, FuncBig, FuncLittle,
                                     Transfer->isVolatile());
          else if (Callee && CI->arg_size() == 3 &&
                   (Callee->getName() == "memcpy" || Callee->getName() == "memmove"))
            checkUnconvertedTransfer(*CI, Origins, FuncBig, FuncLittle, false);
        }
      }
    }

    // Process copies after scanning scalar accesses so that the new
    // loads and stores are not swapped twice.
    for (CallInst *CI : Memcpys) {
      if (fixupMemcpyEndianness(CI, M, Origins, FuncBig, FuncLittle))
        Changed = true;
    }

    return Changed ? PreservedAnalyses::none() : PreservedAnalyses::all();
  }
};

static void addVBEPipeline(ModulePassManager &MPM) {
  MPM.addPass(VBEInitializersPass());
  MPM.addPass(createModuleToFunctionPassAdaptor(VBEFunctionPass()));
}

} // end anonymous namespace

// Register the plugin with the new pass manager:
//   - opt   -load-pass-plugin VBE.so -passes=vbe   （parsing callback）
//   - clang -fpass-plugin=VBE.so                   (pipeline extension)
extern "C" LLVM_ATTRIBUTE_WEAK ::llvm::PassPluginLibraryInfo
llvmGetPassPluginInfo() {
  return {LLVM_PLUGIN_API_VERSION, "VBE", LLVM_VERSION_STRING,
          [](PassBuilder &PB) {
            PB.registerPipelineParsingCallback(
                [](StringRef Name, ModulePassManager &MPM,
                   ArrayRef<PassBuilder::PipelineElement>) {
                  if (Name == "vbe") {
                    addVBEPipeline(MPM);
                    return true;
                  }
                  return false;
                });
            // clang -fpass-plugin uses an extension point to insert the pass
            // into the default optimization pipeline.
            PB.registerPipelineStartEPCallback(
                [](ModulePassManager &MPM, OptimizationLevel Level) {
                  addVBEPipeline(MPM);
                });
          }};
}
