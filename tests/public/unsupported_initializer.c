#include <stdint.h>

struct Record {
    uint16_t mode;
    uint32_t count;
};

struct Record record = {0x1234, 0x01020304};

int main(void)
{
    return record.mode != 0x1234;
}
