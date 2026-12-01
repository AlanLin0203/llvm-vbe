#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>

static uint16_t initial16 = UINT16_C(0x1122);
static uint32_t initial32 = UINT32_C(0x11223344);
static uint64_t initial64 = UINT64_C(0x0102030405060708);
static float initial_float = 1.25f;
static double initial_double = -4.5;
static uint32_t initial_host = UINT32_C(0x11223344);
static uint32_t wire_value;
static uint32_t host_value;

static uint32_t read_selected(int select_wire)
{
    return *(select_wire ? &wire_value : &host_value);
}

int main(void)
{
    unsigned char *wire = (unsigned char *)&wire_value;
    wire[0] = 0x01;
    wire[1] = 0x23;
    wire[2] = 0x45;
    wire[3] = 0x67;
    host_value = UINT32_C(0x01234567);

    printf("initial16=%04" PRIx16 "\n", initial16);
    printf("initial32=%08" PRIx32 "\n", initial32);
    printf("initial64=%016" PRIx64 "\n", initial64);
    printf("initial_float=%.2f\n", (double)initial_float);
    printf("initial_double=%.2f\n", initial_double);
    printf("initial_host=%08" PRIx32 "\n", initial_host);
    printf("wire_first_byte=%02x\n", (unsigned)((unsigned char *)&initial32)[0]);
    printf("host_first_byte=%02x\n", (unsigned)((unsigned char *)&initial_host)[0]);
    printf("direct_wire=%08" PRIx32 "\n", wire_value);
    printf("selected_wire=%08" PRIx32 "\n", read_selected(1));
    printf("selected_host=%08" PRIx32 "\n", read_selected(0));
    return 0;
}
