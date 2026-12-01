#include "telemetry.h"

#include <stdio.h>

int main(void)
{
    uint8_t input[COMMAND_BYTES];
    uint8_t output[REPLY_BYTES];
    size_t length;

    while ((length = fread(input, 1, sizeof(input), stdin)) == sizeof(input)) {
        telemetry_process(input, output);
        if (fwrite(output, 1, sizeof(output), stdout) != sizeof(output))
            return 1;
    }
    if (length != 0 || ferror(stdin)) {
        fputs("incomplete telemetry stream\n", stderr);
        return 2;
    }
    return fflush(stdout) == EOF;
}
