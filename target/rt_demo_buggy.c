/*
 * rt_demo_buggy.c — QNX 8.0 real-time demo, DELIBERATELY BUGGY version.
 *
 * Four threads at priorities 50 / 30 / 20 / 10 share one mutex. The
 * high-priority worker waits on a plain mutex held by the low-priority
 * thread while a mid-priority thread burns CPU — the classic priority
 * inversion. It also shows the other pitfalls qrtlint checks for:
 *   RT-01  mutex without PTHREAD_PRIO_INHERIT
 *   RT-02  same mutex locked at priorities 50 and 30
 *   RT-03  ChannelCreate(0) without _NTO_CHF_FIXED_PRIORITY
 *   RT-04  MsgSend() with no TimerTimeout()
 *   RT-05  SCHED_FIFO busy loop with no blocking call
 *   RT-06  malloc()/printf() inside a priority-50 thread
 *   RT-07  sleep() used for periodic timing
 *
 * Written from scratch for the qnx-trace-view project (QNX Global
 * Hackathon). Cross-compile with qcc -Vgcc_ntox86_64; run on QNX 8.0
 * (QEMU). See target/README.md.
 */

#include <errno.h>
#include <pthread.h>
#include <sched.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/neutrino.h>
#include <sys/netmgr.h>
#include <time.h>
#include <unistd.h>

#define PERIOD_NS   5000000L   /* 5 ms period for the high-priority worker */
#define RUN_SECONDS 2

struct rt_shared {
    pthread_mutex_t lock;
    volatile long   counter;   /* burned by the mid-priority thread */
    volatile int    stop;
    int             missed;    /* deadlines missed by the high worker */
};

static struct rt_shared g_shared;
static int g_chid = -1;        /* our channel */
static int g_coid = -1;        /* connection to our own channel */

/* The server side of the channel: receives and replies. */
static void *server_thread(void *arg)
{
    (void)arg;
    char buf[64];
    while (!g_shared.stop) {
        int rcvid = MsgReceive(g_chid, buf, sizeof(buf), NULL);
        if (rcvid > 0) {
            MsgReply(rcvid, 0, "ok", 3);
        }
    }
    return NULL;
}

/* Priority 50: waits on the shared mutex, then sends a message.
 * BUG: malloc/printf inside the RT thread, MsgSend with no timeout. */
static void *high_worker(void *arg)
{
    (void)arg;
    struct timespec t0, t1;
    char reply[64];
    while (!g_shared.stop) {
        clock_gettime(CLOCK_MONOTONIC, &t0);
        pthread_mutex_lock(&g_shared.lock);
        /* BUG (RT-06): heap allocation + formatted I/O in a prio-50 thread. */
        char *note = malloc(32);
        if (note != NULL) {
            snprintf(note, 32, "tick %ld", g_shared.counter);
            printf("high: %s\n", note);
            free(note);
        }
        pthread_mutex_unlock(&g_shared.lock);
        /* BUG (RT-04): no TimerTimeout() — unbounded wait if the
         * server never replies. */
        MsgSend(g_coid, "ping", 5, reply, sizeof(reply));
        clock_gettime(CLOCK_MONOTONIC, &t1);
        long elapsed = (t1.tv_sec - t0.tv_sec) * 1000000000L
                     + (t1.tv_nsec - t0.tv_nsec);
        if (elapsed > PERIOD_NS) {
            g_shared.missed++;
        }
        struct timespec rest = {0, PERIOD_NS};
        nanosleep(&rest, NULL);
    }
    return NULL;
}

/* Priority 30: also locks the shared mutex (RT-02: same mutex at
 * prio 50 and prio 30), and sleeps for its period (RT-07). */
static void *mid_logger(void *arg)
{
    (void)arg;
    while (!g_shared.stop) {
        pthread_mutex_lock(&g_shared.lock);
        printf("mid: counter=%ld\n", g_shared.counter);
        pthread_mutex_unlock(&g_shared.lock);
        sleep(1);   /* BUG (RT-07): sleep() is not a timer */
    }
    return NULL;
}

/* Priority 20: burns CPU in a tight loop.
 * BUG (RT-05): SCHED_FIFO thread whose loop never blocks — it starves
 * everything at its priority and below while it runs. */
static void *cpu_burner(void *arg)
{
    (void)arg;
    while (!g_shared.stop) {
        g_shared.counter++;
    }
    return NULL;
}

/* Priority 10: holds the shared mutex while doing slow work. */
static void *low_holder(void *arg)
{
    (void)arg;
    while (!g_shared.stop) {
        pthread_mutex_lock(&g_shared.lock);
        volatile long spin = 0;
        for (long i = 0; i < 200000; i++) {
            spin += i;
        }
        (void)spin;
        pthread_mutex_unlock(&g_shared.lock);
        struct timespec rest = {0, 1000000L};
        nanosleep(&rest, NULL);
    }
    return NULL;
}

int main(void)
{
    pthread_mutexattr_t mattr;
    pthread_t server, high, mid, burn, low;
    pthread_attr_t attr;
    struct sched_param sp;

    /* BUG (RT-01): attribute created, but setprotocol() with
     * PTHREAD_PRIO_INHERIT is never called — plain mutex. */
    pthread_mutexattr_init(&mattr);
    pthread_mutex_init(&g_shared.lock, &mattr);

    /* BUG (RT-03): channel without _NTO_CHF_FIXED_PRIORITY. */
    g_chid = ChannelCreate(0);
    if (g_chid < 0) {
        fprintf(stderr, "ChannelCreate: %s\n", strerror(errno));
        return 1;
    }
    g_coid = ConnectAttach(ND_LOCAL_NODE, getpid(), g_chid,
                           _NTO_SIDE_CHANNEL, 0);
    if (g_coid < 0) {
        fprintf(stderr, "ConnectAttach: %s\n", strerror(errno));
        return 1;
    }

    /* Threads are created directly (not via a helper) so that the
     * priority/policy of each thread is visible in the source. */
    pthread_attr_init(&attr);
    pthread_attr_setinheritsched(&attr, PTHREAD_EXPLICIT_SCHED);
    pthread_attr_setschedpolicy(&attr, SCHED_FIFO);
    sp.sched_priority = 10;
    pthread_attr_setschedparam(&attr, &sp);
    pthread_create(&server, &attr, server_thread, NULL);

    sp.sched_priority = 50;
    pthread_attr_setschedparam(&attr, &sp);
    pthread_create(&high, &attr, high_worker, NULL);

    sp.sched_priority = 30;
    pthread_attr_setschedparam(&attr, &sp);
    pthread_create(&mid, &attr, mid_logger, NULL);

    sp.sched_priority = 20;
    pthread_attr_setschedparam(&attr, &sp);
    pthread_create(&burn, &attr, cpu_burner, NULL);

    sp.sched_priority = 10;
    pthread_attr_setschedparam(&attr, &sp);
    pthread_create(&low, &attr, low_holder, NULL);
    pthread_attr_destroy(&attr);

    sleep(RUN_SECONDS);
    g_shared.stop = 1;
    pthread_join(high, NULL);
    pthread_join(mid, NULL);
    pthread_join(burn, NULL);
    pthread_join(low, NULL);
    pthread_join(server, NULL);

    printf("done: missed=%d counter=%ld\n",
           g_shared.missed, g_shared.counter);
    return 0;
}
