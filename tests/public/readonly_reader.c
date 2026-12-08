#include <stdint.h>
#include <stdio.h>

extern const uint16_t wire_constant;
extern const uint16_t host_constant;
extern const unsigned char wire_bytes[2];

int main(void)
{
    const unsigned char *wire = (const unsigned char *)&wire_constant;
    const unsigned char *host = (const unsigned char *)&host_constant;
    printf("%04x %02x%02x\n", (unsigned)wire_constant,
           (unsigned)wire[0], (unsigned)wire[1]);
    printf("%04x %02x%02x\n", (unsigned)host_constant,
           (unsigned)host[0], (unsigned)host[1]);
    printf("%02x%02x\n", (unsigned)wire_bytes[0], (unsigned)wire_bytes[1]);
    return 0;
}
