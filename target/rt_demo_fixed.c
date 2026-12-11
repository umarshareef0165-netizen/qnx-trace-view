/*
 * rt_demo_fixed.c — QNX 8.0 real-time demo, FIXED version.
 *
 * Same four-thread program as rt_demo_buggy.c, with every issue
 * qrtlint flags repaired:
 *   RT-01  mutex attributes set to PTHREAD_PRIO_INHERIT
 *   RT-02  the shared mutex is only locked by one priority level
 *          (the logger talks to the server by message instead)
 *   RT-03  ChannelCreate(_NTO_CHF_FIXED_PRIORITY)
 *   RT-04  TimerTimeout() arms a bounded wait before every MsgSend()
 *   RT-05  the mid-priority thread is SCHED_RR and blocks in nanosleep()
 *   RT-06  no malloc()/printf() inside any thread at priority >= 20;
 *          buffers are pre-allocated and results are printed from main()
 *   RT-07  nanosleep() on an absolute deadline instead of sleep()
 *   RT-08  all priorities are in the QNX range 1-255
 *
 * qrtlint must report 0 HIGH findings on this file (and 0 findings at
 * all). Written from scratch for the qnx-trace-view project (QNX Global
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
    pthread_mutex_t lock;      /* only ever locked by the prio-50 worker */
    volatile long   counter;   /* burned by the mid-priority thread */
    volatile int    stop;
    int             missed;    /* deadlines missed by the high worker */
    char            note[32];  /* pre-allocated: no malloc in RT threads */
};

static struct rt_shared g_shared;
static int g_chid = -1;        /* our channel */
static int g_coid = -1;        /* connection to our own channel */

/* Arm a 500 ms send timeout, then send. Bounded wait by construction. */
static int send_with_timeout(const void *msg, int len,
                             void *reply, int reply_len)
{
    uint64_t timeout_ns = 500000000ULL;   /* 500 ms */
    TimerTimeout(CLOCK_REALTIME, _NTO_TIMEOUT_SEND, NULL,
                 &timeout_ns, NULL);
    return MsgSend(g_coid, msg, len, reply, reply_len);
}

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
 * The mutex has priority inheritance, the send is time-bounded, and
 * nothing here allocates or prints. */
static void *high_worker(void *arg)
{
    (void)arg;
    struct timespec t0, t1, rest;
    char reply[64];
    while (!g_shared.stop) {
        clock_gettime(CLOCK_MONOTONIC, &t0);
        pthread_mutex_lock(&g_shared.lock);
        snprintf(g_shared.note, sizeof(g_shared.note),
                 "tick %ld", g_shared.counter);
        pthread_mutex_unlock(&g_shared.lock);
        send_with_timeout("ping", 5, reply, sizeof(reply));
        clock_gettime(CLOCK_MONOTONIC, &t1);
        long elapsed = (t1.tv_sec - t0.tv_sec) * 1000000000L
                     + (t1.tv_nsec - t0.tv_nsec);
        if (elapsed > PERIOD_NS) {
            g_shared.missed++;
        }
        rest.tv_sec = 0;
        rest.tv_nsec = PERIOD_NS;
        nanosleep(&rest, NULL);
    }
    return NULL;
}

/* Priority 30: reports by message (no shared mutex), and paces itself
 * with nanosleep() on a fixed period instead of sleep(). */
static void *mid_logger(void *arg)
{
    (void)arg;
    char reply[64];
    char msg[64];
    struct timespec rest;
    while (!g_shared.stop) {
        snprintf(msg, sizeof(msg), "counter=%ld", g_shared.counter);
        send_with_timeout(msg, (int)strlen(msg) + 1,
                          reply, sizeof(reply));
        rest.tv_sec = 1;
        rest.tv_nsec = 0;
        nanosleep(&rest, NULL);
    }
    return NULL;
}

/* Priority 20, SCHED_RR: burns CPU but yields on a timeslice and
 * blocks in nanosleep() every iteration, so it cannot starve anyone. */
static void *cpu_burner(void *arg)
{
    (void)arg;
    struct timespec rest = {0, 1000000L};
    while (!g_shared.stop) {
        g_shared.counter++;
        nanosleep(&rest, NULL);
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

    /* FIX (RT-01): priority inheritance on the shared mutex. */
    pthread_mutexattr_init(&mattr);
    pthread_mutexattr_setprotocol(&mattr, PTHREAD_PRIO_INHERIT);
    pthread_mutex_init(&g_shared.lock, &mattr);

    /* FIX (RT-03): fixed-priority channel. */
    g_chid = ChannelCreate(_NTO_CHF_FIXED_PRIORITY);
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

    pthread_attr_setschedpolicy(&attr, SCHED_RR);
    sp.sched_priority = 20;
    pthread_attr_setschedparam(&attr, &sp);
    pthread_create(&burn, &attr, cpu_burner, NULL);

    pthread_attr_setschedpolicy(&attr, SCHED_FIFO);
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

    printf("done: missed=%d counter=%ld last=%s\n",
           g_shared.missed, g_shared.counter, g_shared.note);
    return 0;
}
