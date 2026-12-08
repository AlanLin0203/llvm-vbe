target datalayout = "e-m:e-i64:64-f80:128-n8:16:32:64-S128"
target triple = "x86_64-pc-linux-gnu"

%struct.HostConfig = type <{ i16 }>
%struct.HostConfigShadow = type <{ i16 }>

@host = global %struct.HostConfig zeroinitializer
@shadow = global %struct.HostConfigShadow zeroinitializer
@wire = global i16 0
@wire_bytes = global [4 x i8] zeroinitializer
@wire_vector = global <2 x i16> zeroinitializer
@host_bytes = global [4 x i8] zeroinitializer

declare void @llvm.memcpy.p0i8.p0i8.i64(i8*, i8*, i64, i1 immarg)
declare void @llvm.memmove.p0i8.p0i8.i64(i8*, i8*, i64, i1 immarg)
declare void @llvm.memset.p0i8.i64(i8*, i8, i64, i1 immarg)

define i16 @exact_host() {
  %value = load i16, i16* getelementptr (%struct.HostConfig, %struct.HostConfig* @host, i64 0, i32 0)
  ret i16 %value
}

define i16 @shadow_wire() {
  %value = load i16, i16* getelementptr (%struct.HostConfigShadow, %struct.HostConfigShadow* @shadow, i64 0, i32 0)
  ret i16 %value
}

define void @unsupported(i64 %length) {
  %volatile = load volatile i16, i16* @wire
  store atomic i16 %volatile, i16* @wire monotonic, align 2
  %atomic = atomicrmw add i16* @wire, i16 1 monotonic
  %vector = load <2 x i16>, <2 x i16>* @wire_vector
  %host = bitcast [4 x i8]* @host_bytes to i8*
  %wire = bitcast [4 x i8]* @wire_bytes to i8*
  call void @llvm.memcpy.p0i8.p0i8.i64(i8* %wire, i8* %host, i64 %length, i1 false)
  call void @llvm.memcpy.p0i8.p0i8.i64(i8* %wire, i8* %host, i64 4, i1 false)
  call void @llvm.memmove.p0i8.p0i8.i64(i8* %wire, i8* %host, i64 4, i1 false)
  call void @llvm.memset.p0i8.i64(i8* %wire, i8 0, i64 4, i1 false)
  ret void
}
