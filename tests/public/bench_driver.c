#define _POSIX_C_SOURCE 200809L

#include <errno.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

enum { RECORD_BYTES = 32 };

void update_samples(void *buffer, size_t count);

static size_t positive_size(const char *text)
{
    char *end;
    errno = 0;
    unsigned long long parsed = strtoull(text, &end, 10);
    if (*text < '0' || *text > '9' || *end || errno || parsed > SIZE_MAX) {
        return 0;
    }
    return (size_t)parsed;
}

int main(int argc, char **argv)
{
    if (argc != 3) {
        return EXIT_FAILURE;
    }
    size_t count = positive_size(argv[1]);
    size_t sweeps = positive_size(argv[2]);
    if (!count || !sweeps || count > SIZE_MAX / RECORD_BYTES) {
        return EXIT_FAILURE;
    }
    void *records = malloc(count * RECORD_BYTES);
    if (!records) {
        return EXIT_FAILURE;
    }

    struct timespec start;
    struct timespec finish;
    if (fread(records, RECORD_BYTES, count, stdin) != count ||
        clock_gettime(CLOCK_PROCESS_CPUTIME_ID, &start) != 0) {
        free(records);
        return EXIT_FAILURE;
    }
    for (size_t i = 0; i < sweeps; ++i) {
        update_samples(records, count);
    }
    if (clock_gettime(CLOCK_PROCESS_CPUTIME_ID, &finish) != 0) {
        free(records);
        return EXIT_FAILURE;
    }

    double elapsed = (double)(finish.tv_sec - start.tv_sec) +
                     (double)(finish.tv_nsec - start.tv_nsec) / 1e9;
    fprintf(stderr, "%.9f\n", elapsed);
    size_t written = fwrite(records, RECORD_BYTES, count, stdout);
    free(records);
    return written == count ? EXIT_SUCCESS : EXIT_FAILURE;
}
