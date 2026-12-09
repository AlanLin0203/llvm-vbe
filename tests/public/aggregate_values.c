#include <stdint.h>
#include <stdio.h>

uint16_t words[2][2] = {{0x1234, 0x5678}, {0, 0x9abc}};
float samples[] = {1.25f, -4.5f};

static void show_bytes(const unsigned char *bytes, size_t count)
{
    for (size_t i = 0; i < count; ++i)
        printf("%02x", (unsigned)bytes[i]);
    putchar('\n');
}

int main(void)
{
    printf("%04x %04x %04x %04x\n", (unsigned)words[0][0],
           (unsigned)words[0][1], (unsigned)words[1][0], (unsigned)words[1][1]);
    show_bytes((const unsigned char *)words, sizeof(words));
    printf("%.2f %.2f\n", (double)samples[0], (double)samples[1]);
    show_bytes((const unsigned char *)samples, sizeof(samples));
    return 0;
}
