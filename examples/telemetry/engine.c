#include "telemetry.h"

uint8_t telemetry_apply(struct TelemetryState *state, const struct TelemetryCommand *command)
{
    switch (command->opcode) {
    case SAMPLE:
        if (command->delta > UINT32_MAX - state->total ||
            !(command->sample >= -128.0f && command->sample <= 128.0f))
            break;
        state->total += command->delta;
        state->last_sample = command->sample;
        ++state->accepted;
        return OK;
    case SELECT_CHANNEL:
        if (command->channel > 3)
            break;
        state->channel = command->channel;
        ++state->accepted;
        return OK;
    case QUERY:
        return OK;
    }
    ++state->rejected;
    return BAD_COMMAND;
}
