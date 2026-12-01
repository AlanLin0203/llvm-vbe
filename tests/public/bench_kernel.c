#include <stddef.h>
#include <stdint.h>
#include <string.h>

enum { RECORD_BYTES = 32 };

#ifdef MANUAL_ENDIAN_CONVERSION

static uint16_t load_be16(const unsigned char *p)
{
    uint16_t value;
    memcpy(&value, p, sizeof(value));
    return __builtin_bswap16(value);
}

static uint32_t load_be32(const unsigned char *p)
{
    uint32_t value;
    memcpy(&value, p, sizeof(value));
    return __builtin_bswap32(value);
}

static uint64_t load_be64(const unsigned char *p)
{
    uint64_t value;
    memcpy(&value, p, sizeof(value));
    return __builtin_bswap64(value);
}

static void store_be16(unsigned char *p, uint16_t value)
{
    value = __builtin_bswap16(value);
    memcpy(p, &value, sizeof(value));
}

static void store_be32(unsigned char *p, uint32_t value)
{
    value = __builtin_bswap32(value);
    memcpy(p, &value, sizeof(value));
}

static void store_be64(unsigned char *p, uint64_t value)
{
    value = __builtin_bswap64(value);
    memcpy(p, &value, sizeof(value));
}

static float load_float(const unsigned char *p)
{
    uint32_t bits = load_be32(p);
    float value;
    memcpy(&value, &bits, sizeof(value));
    return value;
}

static void store_float(unsigned char *p, float value)
{
    uint32_t bits;
    memcpy(&bits, &value, sizeof(bits));
    store_be32(p, bits);
}

static double load_double(const unsigned char *p)
{
    uint64_t bits = load_be64(p);
    double value;
    memcpy(&value, &bits, sizeof(value));
    return value;
}

static void store_double(unsigned char *p, double value)
{
    uint64_t bits;
    memcpy(&bits, &value, sizeof(bits));
    store_be64(p, bits);
}

void update_samples(void *buffer, size_t count)
{
    unsigned char *record = buffer;
    for (size_t i = 0; i < count; ++i, record += RECORD_BYTES) {
        store_be64(record + 2, load_be64(record + 2) + 73);
        store_be32(record + 10, load_be32(record + 10) + 17);
        store_be16(record + 14, load_be16(record + 14) ^ 0xa503);
        store_float(record + 16, load_float(record + 16) + 0.25f);
        store_float(record + 20, -load_float(record + 20));
        store_double(record + 24, -load_double(record + 24));
    }
}

#else

struct __attribute__((packed)) WireSample {
    uint16_t reserved;
    uint64_t tick;
    uint32_t count;
    uint16_t flags;
    float accumulated;
    float phase;
    double pressure;
};

_Static_assert(sizeof(struct WireSample) == RECORD_BYTES, "unexpected record size");
_Static_assert(offsetof(struct WireSample, tick) == 2 && offsetof(struct WireSample, count) == 10 &&
               offsetof(struct WireSample, flags) == 14,
               "unexpected integer-field layout");
_Static_assert(offsetof(struct WireSample, accumulated) == 16 && offsetof(struct WireSample, phase) == 20 &&
               offsetof(struct WireSample, pressure) == 24, "unexpected floating-point layout");

void update_samples(void *buffer, size_t count)
{
    struct WireSample *samples = buffer;
    for (size_t i = 0; i < count; ++i) {
        struct WireSample *record = &samples[i];
        record->tick += 73;
        record->count += 17;
        record->flags ^= 0xa503;
        record->accumulated += 0.25f;
        record->phase = -record->phase;
        record->pressure = -record->pressure;
    }
}

#endif
