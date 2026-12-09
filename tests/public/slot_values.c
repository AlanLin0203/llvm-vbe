#include <stdint.h>
#include <stdio.h>

const uint16_t host_source = 0x1234;
uint16_t wire_source = 0x5678;

int main(void)
{
    uint16_t slot = 0x1234;
    const unsigned char *bytes = (const unsigned char *)&slot;
    printf("%04x %02x%02x\n", (unsigned)slot, (unsigned)bytes[0], (unsigned)bytes[1]);

    const volatile uint16_t *host = &host_source;
    slot = *host;
    printf("%04x %02x%02x\n", (unsigned)slot, (unsigned)bytes[0], (unsigned)bytes[1]);

    slot = wire_source;
    printf("%04x %02x%02x\n", (unsigned)slot, (unsigned)bytes[0], (unsigned)bytes[1]);
    return 0;
}
