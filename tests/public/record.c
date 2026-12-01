#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

struct __attribute__((packed)) WireRecord {
    uint64_t timestamp;
    double calibration[2];
    uint32_t count;
    uint16_t identifier;
    float sample;
    uint8_t tag;
};

_Alignas(double) static struct WireRecord record;
static uint32_t host_increment;
static const double calibration[] = {1.25, -4.5};
static const unsigned char input[] = {
    0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08,
    0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0,
    0x01, 0x02, 0x03, 0x04,
    0x01, 0x23,
    0x3f, 0xc0, 0, 0,
    0x5a,
};

_Static_assert(sizeof(record) == sizeof(input), "unexpected record layout");
_Static_assert(sizeof(float) == 4 && sizeof(double) == 8, "unexpected floating-point width");

#ifdef MANUAL_ENDIAN_CONVERSION
static uint64_t load_be(const unsigned char *bytes, size_t width)
{
    uint64_t value = 0;
    for (size_t i = 0; i < width; ++i) {
        value = (value << 8) | bytes[i];
    }
    return value;
}

static void store_be(unsigned char *bytes, size_t width, uint64_t value)
{
    for (size_t i = width; i > 0; --i) {
        bytes[i - 1] = (unsigned char)value;
        value >>= 8;
    }
}

static void update_record(void)
{
    unsigned char *bytes = (unsigned char *)&record;
    store_be(bytes, 8, load_be(bytes, 8) + 17);
    for (size_t i = 0; i < 2; ++i) {
        uint64_t bits;
        memcpy(&bits, &calibration[i], sizeof(bits));
        store_be(bytes + 8 + 8 * i, 8, bits);
    }
    store_be(bytes + 24, 4, load_be(bytes + 24, 4) + host_increment);
    store_be(bytes + 28, 2, load_be(bytes + 28, 2) - 3);

    uint32_t bits = (uint32_t)load_be(bytes + 30, 4);
    float sample;
    memcpy(&sample, &bits, sizeof(sample));
    sample *= 2.0f;
    memcpy(&bits, &sample, sizeof(bits));
    store_be(bytes + 30, 4, bits);
    bytes[34] ^= 0xff;
}
#else
static void update_record(void)
{
    record.timestamp += 17;
    memcpy(record.calibration, calibration, sizeof(calibration));
    record.count += host_increment;
    record.identifier -= 3;
    record.sample *= 2.0f;
    record.tag ^= 0xff;
}
#endif

int main(void)
{
    if (sscanf("9", "%" SCNu32, &host_increment) != 1) {
        return 1;
    }

    memcpy(&record, input, sizeof(input));
    update_record();
    return fwrite(&record, 1, sizeof(record), stdout) == sizeof(record) ? 0 : 1;
}
