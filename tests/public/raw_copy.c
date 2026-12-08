#include <stdint.h>
#include <stdio.h>
#include <string.h>

uint16_t record;
static const unsigned char encoded[] = {0x12, 0x34};

int main(void)
{
    memcpy(&record, encoded, sizeof(record));
    const unsigned char *wire = (const unsigned char *)&record;
    printf("%02x%02x\n", (unsigned)wire[0], (unsigned)wire[1]);
    return 0;
}
