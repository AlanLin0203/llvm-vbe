#include <stdint.h>
#include <stdio.h>

uint16_t wire_word = 0x1234;
uint16_t host_word = 0x5678;

struct Slots {
    uint16_t *host;
    uint16_t *wire;
};

int main(void)
{
    struct Slots slots;
    slots.wire = &wire_word;
    slots.host = &host_word;
    printf("%04x %04x\n", (unsigned)*slots.wire, (unsigned)*slots.host);

    uint16_t *address = &wire_word;
    uint16_t first = *address;
    address = &host_word;
    printf("%04x %04x\n", (unsigned)first, (unsigned)*address);

    *slots.wire = 0x9abc;
    const unsigned char *bytes = (const unsigned char *)&wire_word;
    printf("%04x %02x%02x\n", (unsigned)*slots.wire,
           (unsigned)bytes[0], (unsigned)bytes[1]);
    return 0;
}
