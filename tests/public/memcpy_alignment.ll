; VBE_REGIONS=/dev/null opt-14 -load-pass-plugin "$PLUGIN" -passes=vbe \
;   -verify-each -S memcpy_alignment.ll | FileCheck-14 memcpy_alignment.ll

target datalayout = "e-m:e-i64:64-f80:128-n8:16:32:64-S128"
target triple = "x86_64-pc-linux-gnu"

%PackedRecord = type <{ i8, [2 x double] }>
%PackedFirstRecord = type <{ [2 x double], i8 }>
@calibration = private constant [2 x double] [double 1.250000e+00, double -4.500000e+00], align 8
@calibration_first = private constant %PackedFirstRecord <{ [2 x double] [double 1.250000e+00, double -4.500000e+00], i8 0 }>, align 1
@samples = private constant [4 x i16] [i16 1, i16 2, i16 3, i16 4], align 8
@__vbe_output = global [4 x i16] zeroinitializer, align 8

declare void @llvm.memcpy.p0i8.p0i8.i64(i8* noalias nocapture writeonly, i8* noalias nocapture readonly, i64, i1 immarg)

; CHECK-LABEL: define void @copy_to_packed(
; CHECK:       call void @llvm.memcpy.p0i8.p0i8.i64(i8* align 1
; CHECK:       load double, double* {{.*}}, align 1
; CHECK:       store double {{.*}}, double* {{.*}}, align 1
; CHECK:       load double, double* {{.*}}, align 1
; CHECK:       store double {{.*}}, double* {{.*}}, align 1
; CHECK:       ret void
define void @copy_to_packed(%PackedRecord* %record) {
  %member = getelementptr inbounds %PackedRecord, %PackedRecord* %record, i64 0, i32 1
  %dst = bitcast [2 x double]* %member to i8*
  %src = bitcast [2 x double]* @calibration to i8*
  call void @llvm.memcpy.p0i8.p0i8.i64(i8* align 1 %dst, i8* align 8 %src, i64 16, i1 false)
  ret void
}

; CHECK-LABEL: define void @copy_to_aligned(
; CHECK:       load i16, i16* {{.*}}, align 8
; CHECK:       store i16 {{.*}}, i16* {{.*}}, align 8
; CHECK:       load i16, i16* {{.*}}, align 2
; CHECK:       store i16 {{.*}}, i16* {{.*}}, align 2
; CHECK:       load i16, i16* {{.*}}, align 4
; CHECK:       store i16 {{.*}}, i16* {{.*}}, align 4
; CHECK:       load i16, i16* {{.*}}, align 2
; CHECK:       store i16 {{.*}}, i16* {{.*}}, align 2
; CHECK:       ret void
define void @copy_to_aligned() {
  %dst = bitcast [4 x i16]* @__vbe_output to i8*
  %src = bitcast [4 x i16]* @samples to i8*
  call void @llvm.memcpy.p0i8.p0i8.i64(i8* align 8 %dst, i8* align 8 %src, i64 8, i1 false)
  ret void
}

; CHECK-LABEL: define void @copy_first_packed_field(
; CHECK:       call void @llvm.memcpy.p0i8.p0i8.i64(i8* align 1
; CHECK:       call i64 @llvm.bswap.i64
; CHECK:       store double {{.*}}, double* {{.*}}, align 1
; CHECK:       call i64 @llvm.bswap.i64
; CHECK:       store double {{.*}}, double* {{.*}}, align 1
; CHECK:       ret void
define void @copy_first_packed_field(%PackedFirstRecord* %record) {
  %out = getelementptr inbounds %PackedFirstRecord, %PackedFirstRecord* %record, i64 0, i32 0
  %in = getelementptr inbounds %PackedFirstRecord, %PackedFirstRecord* @calibration_first, i64 0, i32 0
  %dst = bitcast [2 x double]* %out to i8*
  %src = bitcast [2 x double]* %in to i8*
  call void @llvm.memcpy.p0i8.p0i8.i64(i8* align 1 %dst, i8* align 1 %src, i64 16, i1 false)
  ret void
}
