; Use an empty region file. The __vbe_ prefix selects the destination.
; IR checks warning-mode transformations. WARN and ERR check the diagnostics.

target datalayout = "e-m:e-i64:64-f80:128-n8:16:32:64-S128"
target triple = "x86_64-pc-linux-gnu"

%Record = type <{ i16, i32 }>
@source = private constant %Record <{ i16 4660, i32 1450744508 }>, align 1
@__vbe_record = global %Record zeroinitializer, align 1
@samples = private constant [4 x i16] [i16 1, i16 2, i16 3, i16 4], align 2
@__vbe_samples = global [4 x i16] zeroinitializer, align 2

declare void @llvm.memcpy.p0i8.p0i8.i64(i8*, i8*, i64, i1 immarg)

; IR-LABEL: define void @copy_first_field(
; IR:       call void @llvm.memcpy.p0i8.p0i8.i64
; IR:       call i16 @llvm.bswap.i16
; IR:       ret void
define void @copy_first_field() {
  %src = getelementptr inbounds %Record, %Record* @source, i64 0, i32 0
  %dst = getelementptr inbounds %Record, %Record* @__vbe_record, i64 0, i32 0
  %sp = bitcast i16* %src to i8*
  %dp = bitcast i16* %dst to i8*
  call void @llvm.memcpy.p0i8.p0i8.i64(i8* %dp, i8* %sp, i64 2, i1 false)
  ret void
}

; IR-LABEL: define void @copy_array_slice(
; IR:       call void @llvm.memcpy.p0i8.p0i8.i64
; IR:       call i16 @llvm.bswap.i16
; IR:       call i16 @llvm.bswap.i16
; IR:       ret void
define void @copy_array_slice() {
  %src = getelementptr inbounds [4 x i16], [4 x i16]* @samples, i64 0, i64 2
  %dst = getelementptr inbounds [4 x i16], [4 x i16]* @__vbe_samples, i64 0, i64 2
  %sp = bitcast i16* %src to i8*
  %dp = bitcast i16* %dst to i8*
  call void @llvm.memcpy.p0i8.p0i8.i64(i8* %dp, i8* %sp, i64 4, i1 false)
  ret void
}

; IR-LABEL: define void @cross_source_field(
; IR:       call void @llvm.memcpy.p0i8.p0i8.i64(i8* %dp, i8* %sp, i64 6
; IR-NEXT:  ret void
; WARN:      warning:
; WARN-SAME: in function cross_source_field
; WARN-SAME: VBE: cross-order memcpy exceeds a homogeneous source or destination range
; ERR:       error:
; ERR-SAME:  in function cross_source_field
; ERR-SAME:  VBE: cross-order memcpy exceeds a homogeneous source or destination range
define void @cross_source_field() {
  %src = getelementptr inbounds %Record, %Record* @source, i64 0, i32 0
  %sp = bitcast i16* %src to i8*
  %dp = bitcast [4 x i16]* @__vbe_samples to i8*
  call void @llvm.memcpy.p0i8.p0i8.i64(i8* %dp, i8* %sp, i64 6, i1 false)
  ret void
}

; IR-LABEL: define void @cross_destination_field(
; IR:       call void @llvm.memcpy.p0i8.p0i8.i64(i8* %dp, i8* %sp, i64 6
; IR-NEXT:  ret void
; WARN:      warning:
; WARN-SAME: in function cross_destination_field
; WARN-SAME: VBE: cross-order memcpy exceeds a homogeneous source or destination range
define void @cross_destination_field() {
  %dst = getelementptr inbounds %Record, %Record* @__vbe_record, i64 0, i32 0
  %sp = bitcast [4 x i16]* @samples to i8*
  %dp = bitcast i16* %dst to i8*
  call void @llvm.memcpy.p0i8.p0i8.i64(i8* %dp, i8* %sp, i64 6, i1 false)
  ret void
}
