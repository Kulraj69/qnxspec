#include <stdio.h>
#include <time.h>

/* Small enough to be honest: it proves the toolchain produced a QNX 8 aarch64
 * binary that runs, not that this project is a QNX application by itself. */
int main(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    printf("qnxspec sample target: up, monotonic=%lld\n", (long long)ts.tv_sec);
    return 0;
}
