#ifndef TELEMETRY_H
#define TELEMETRY_H

#include <stdint.h>

enum { COMMAND_BYTES = 16, REPLY_BYTES = 28 };
enum { SAMPLE = 1, SELECT_CHANNEL = 2, QUERY = 3 };
enum { OK, BAD_FRAME, BAD_COMMAND };

struct TelemetryCommand {
    uint32_t delta;
    float sample;
    uint8_t opcode;
    uint8_t channel;
};

struct TelemetryState {
    uint32_t total;
    uint16_t accepted;
    uint16_t rejected;
    float last_sample;
    uint8_t channel;
};

uint8_t telemetry_apply(struct TelemetryState *state, const struct TelemetryCommand *command);
void telemetry_process(const uint8_t input[COMMAND_BYTES], uint8_t output[REPLY_BYTES]);

#endif
