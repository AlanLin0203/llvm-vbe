#include <stdint.h>
#include <stdio.h>

struct PrimaryHeader {
    uint16_t identification;
    uint16_t sequence;
    uint16_t length;
};

static struct PrimaryHeader header;
_Static_assert(sizeof(header) == 6, "Expected a six-byte primary header");

static unsigned char payload[65537];

int main(void)
{
    if (fread(&header, 1, sizeof(header), stdin) != sizeof(header))
        return 2;

    uint16_t id = header.identification;
    uint16_t sequence = header.sequence;
    uint16_t length = header.length;
    /* This example handles version-zero, unsegmented telemetry packets
       without a secondary header and omits the idle APID. */
    if ((id & 0xf800u) || (id & 0x7ffu) == 0x7ffu ||
        (sequence >> 14) != 3)
        return 2;

    size_t data_length = fread(payload, 1, sizeof(payload), stdin);
    if (ferror(stdin) || data_length != (size_t)length + 1)
        return 2;

    printf("%u %u %zu\n", (unsigned)id, (unsigned)(sequence & 0x3fffu),
           data_length);
    header.identification = id;
    header.sequence = (uint16_t)(0xc000u | ((sequence + 1u) & 0x3fffu));
    header.length = length;
    if (fwrite(&header, 1, sizeof(header), stdout) != sizeof(header) ||
        fwrite(payload, 1, data_length, stdout) != data_length)
        return 1;
    return 0;
}
