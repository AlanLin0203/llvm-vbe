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
@host_word = global i16 0
@readonly_words = constant [2 x i16] [i16 1, i16 2]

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

define i16 @selected_volatile() {
  %value = load volatile i16, i16* @wire
  ret i16 %value
}

define void @selected_atomic_store() {
  store atomic i16 1, i16* @wire monotonic, align 2
  ret void
}

define i16 @selected_atomic_rmw() {
  %atomic = atomicrmw add i16* @wire, i16 1 monotonic
  ret i16 %atomic
}

define <2 x i16> @selected_vector() {
  %value = load <2 x i16>, <2 x i16>* @wire_vector
  ret <2 x i16> %value
}

define void @variable_copy(i64 %length) {
  %host = bitcast [4 x i8]* @host_bytes to i8*
  %wire = bitcast [4 x i8]* @wire_bytes to i8*
  call void @llvm.memcpy.p0i8.p0i8.i64(i8* %wire, i8* %host, i64 %length, i1 false)
  ret void
}

define void @cross_order_bytes() {
  %host = bitcast [4 x i8]* @host_bytes to i8*
  %wire = bitcast [4 x i8]* @wire_bytes to i8*
  call void @llvm.memcpy.p0i8.p0i8.i64(i8* %wire, i8* %host, i64 4, i1 false)
  ret void
}

define void @cross_order_move() {
  %host = bitcast [4 x i8]* @host_bytes to i8*
  %wire = bitcast [4 x i8]* @wire_bytes to i8*
  call void @llvm.memmove.p0i8.p0i8.i64(i8* %wire, i8* %host, i64 4, i1 false)
  ret void
}

define void @partial_element_copy() {
  %host = bitcast i16* @host_word to i8*
  %dst = bitcast i16* @wire to i8*
  call void @llvm.memcpy.p0i8.p0i8.i64(i8* %dst, i8* %host, i64 1, i1 false)
  ret void
}

define void @byte_fill() {
  %wire = bitcast [4 x i8]* @wire_bytes to i8*
  call void @llvm.memset.p0i8.i64(i8* %wire, i8 0, i64 4, i1 false)
  ret void
}

define i16 @select_with_unmarked(i1 %use_wire, i16* %unmarked) {
  %address = select i1 %use_wire, i16* @wire, i16* %unmarked
  %value = load i16, i16* %address
  ret i16 %value
}

define i16 @phi_with_unmarked(i1 %use_wire, i16* %unmarked) {
  br i1 %use_wire, label %from_wire, label %from_host
from_wire:
  br label %merge
from_host:
  br label %merge
merge:
  %address = phi i16* [@wire, %from_wire], [%unmarked, %from_host]
  %value = load i16, i16* %address
  ret i16 %value
}

define i16 @spill_with_unmarked(i1 %use_wire, i16* %unmarked) {
  %slot = alloca i16*
  br i1 %use_wire, label %from_wire, label %from_host
from_wire:
  store i16* @wire, i16** %slot
  br label %merge
from_host:
  store i16* %unmarked, i16** %slot
  br label %merge
merge:
  %address = load i16*, i16** %slot
  %value = load i16, i16* %address
  ret i16 %value
}

define i16 @select_same_order(i1 %use_wire, i16* %marked) {
  %address = select i1 %use_wire, i16* @wire, i16* %marked
  %value = load i16, i16* %address
  ret i16 %value
}

define i16 @merged_values(i1 %use_wire, i16* %host) {
  %slot = alloca i16
  %wire_value = load i16, i16* @wire
  %host_value = load i16, i16* %host
  %value = select i1 %use_wire, i16 %wire_value, i16 %host_value
  store i16 %value, i16* %slot
  %loaded = load i16, i16* %slot
  ret i16 %loaded
}
