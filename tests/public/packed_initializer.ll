target datalayout = "e-m:e-i64:64-f80:128-n8:16:32:64-S128"
target triple = "x86_64-pc-linux-gnu"

%struct.Packed = type <{ i8, i16 }>

; WARN: warning: VBE: unsupported nonzero packed initializer @packed_nonzero
; ERR: error: VBE: unsupported nonzero packed initializer @packed_nonzero
; IR: @packed_nonzero = global %struct.Packed <{ i8 7, i16 4660 }>
; IR: @packed_zero = global %struct.Packed zeroinitializer
; LITTLE: @packed_nonzero = global %struct.Packed <{ i8 7, i16 4660 }>
; LITTLE: @packed_zero = global %struct.Packed zeroinitializer
@packed_nonzero = global %struct.Packed <{ i8 7, i16 4660 }>
@packed_zero = global %struct.Packed zeroinitializer

; IR-LABEL: define i16 @read_initialized()
; IR: call i16 @llvm.bswap.i16
; LITTLE-LABEL: define i16 @read_initialized()
; LITTLE: load i16
; LITTLE-NEXT: ret i16
define i16 @read_initialized() {
  %value = load i16, i16* getelementptr (%struct.Packed, %struct.Packed* @packed_nonzero, i64 0, i32 1), align 1
  ret i16 %value
}

; IR-LABEL: define i16 @read_zero()
; IR: call i16 @llvm.bswap.i16
define i16 @read_zero() {
  %value = load i16, i16* getelementptr (%struct.Packed, %struct.Packed* @packed_zero, i64 0, i32 1), align 1
  ret i16 %value
}
