/* Synthetic memory objects only. The byte probes are test instrumentation. */
#include <stdint.h>
#include <stdio.h>

static uint16_t ordinary;
static volatile uint16_t length;

#if defined(EXPLICIT_LENGTH)
#if __BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__
#error This explicit conversion is for the little-endian host only
#endif
#define CONVERT(v) __builtin_bswap16(v)
#else
#define CONVERT(v) (v)
#endif

int main(void) {
    const unsigned char *a = (const unsigned char *)&ordinary;
    volatile unsigned char *b = (volatile unsigned char *)&length;
    unsigned char out[6];
    for (uint32_t i = 0; i < 65536; ++i) {
        ordinary = (uint16_t)i;
        length = CONVERT((uint16_t)i);
        out[0] = a[0];
        out[1] = a[1];
        out[2] = b[0];
        out[3] = b[1];
        /* Reset the input independently so two wrong conversions cannot cancel. */
        b[0] = (unsigned char)(i >> 8);
        b[1] = (unsigned char)i;
        uint16_t decoded = CONVERT(length);
        out[4] = (unsigned char)(decoded >> 8);
        out[5] = (unsigned char)decoded;
        if (fwrite(out, 1, sizeof out, stdout) != sizeof out)
            return 1;
    }
    return fflush(stdout) == EOF;
}
