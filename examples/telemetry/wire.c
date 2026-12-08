#include "telemetry.h"

#include <stddef.h>
#include <string.h>

struct __attribute__((packed)) WireCommand {
    uint16_t magic;
    uint16_t sequence;
    uint32_t delta;
    float sample;
    uint8_t opcode;
    uint8_t channel;
    uint16_t crc;
};

struct __attribute__((packed)) WireReply {
    uint16_t magic;
    uint16_t sequence;
    uint8_t status;
    uint8_t channel;
    uint16_t accepted;
    uint16_t rejected;
    uint32_t total;
    float last_sample;
    double calibration[1];
    uint16_t crc;
};

_Static_assert(sizeof(struct WireCommand) == COMMAND_BYTES, "unexpected command layout");
_Static_assert(sizeof(struct WireReply) == REPLY_BYTES, "unexpected reply layout");

static struct WireCommand wire_command;
static struct WireReply wire_reply;
static struct TelemetryState state;
static const double calibration[] = {1.25};

#ifdef TELEMETRY_MANUAL_ENDIAN
#if __BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__
#error TELEMETRY_MANUAL_ENDIAN expects a little-endian host
#endif
#define wire_u16(value) __builtin_bswap16(value)
#define wire_u32(value) __builtin_bswap32(value)

static inline float wire_f32(float value)
{
    uint32_t bits;
    memcpy(&bits, &value, sizeof(bits));
    bits = __builtin_bswap32(bits);
    memcpy(&value, &bits, sizeof(value));
    return value;
}

static inline double wire_f64(double value)
{
    uint64_t bits;
    memcpy(&bits, &value, sizeof(bits));
    bits = __builtin_bswap64(bits);
    memcpy(&value, &bits, sizeof(value));
    return value;
}
#else
#define wire_u16(value) (value)
#define wire_u32(value) (value)
#define wire_f32(value) (value)
#endif

static uint16_t crc16(const uint8_t *bytes, size_t length)
{
    uint16_t crc = UINT16_C(0xffff);
    for (size_t i = 0; i < length; ++i) {
        crc ^= (uint16_t)bytes[i] << 8;
        for (unsigned bit = 0; bit < 8; ++bit) {
            uint16_t polynomial = (crc & UINT16_C(0x8000)) ? UINT16_C(0x1021) : 0;
            crc = (uint16_t)((crc << 1) ^ polynomial);
        }
    }
    return crc;
}

void telemetry_process(const uint8_t input[COMMAND_BYTES], uint8_t output[REPLY_BYTES])
{
    memcpy(&wire_command, input, sizeof(wire_command));
    uint8_t status = BAD_FRAME;
    if (wire_u16(wire_command.magic) == UINT16_C(0x544d) &&
        wire_u16(wire_command.crc) == crc16(input, offsetof(struct WireCommand, crc))) {
        struct TelemetryCommand command;
        command.delta = wire_u32(wire_command.delta);
        command.sample = wire_f32(wire_command.sample);
        command.opcode = wire_command.opcode;
        command.channel = wire_command.channel;
        status = telemetry_apply(&state, &command);
    } else {
        ++state.rejected;
    }

    wire_reply.magic = wire_u16(UINT16_C(0x5452));
    wire_reply.sequence = wire_command.sequence;
    wire_reply.status = status;
    wire_reply.channel = state.channel;
    wire_reply.accepted = wire_u16(state.accepted);
    wire_reply.rejected = wire_u16(state.rejected);
    wire_reply.total = wire_u32(state.total);
    wire_reply.last_sample = wire_f32(state.last_sample);
#ifdef TELEMETRY_MANUAL_ENDIAN
    wire_reply.calibration[0] = wire_f64(calibration[0]);
#else
    memcpy(wire_reply.calibration, calibration, sizeof(calibration));
#endif
    wire_reply.crc = wire_u16(crc16((const uint8_t *)&wire_reply, offsetof(struct WireReply, crc)));
    memcpy(output, &wire_reply, sizeof(wire_reply));
}
