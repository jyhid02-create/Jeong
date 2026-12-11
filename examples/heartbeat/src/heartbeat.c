/*
 * heartbeat.c - a QNX 8.0 reference for a periodic real-time task.
 *
 * Every construct here is the one qnxready recommends, which makes this file a
 * working example of the advice the checker gives:
 *   - a channel + SIGEV_PULSE instead of signals or sleep()s,
 *   - CLOCK_MONOTONIC with TIMER_ABSTIME so periods do not drift,
 *   - SCHED_FIFO priority set explicitly before the first period,
 *   - a priority-inheriting mutex around the statistics block,
 *   - no allocation, no formatting and no blocking inside the period.
 *
 * Build:  source ~/qnx800/qnxsdp-env.sh && make
 * Run  :  see the plan printed by `qnxready plan .`
 */
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include <pthread.h>
#include <sched.h>
#include <sys/neutrino.h>
#include <sys/siginfo.h>

#define PERIOD_NS      10000000L        /* 10 ms */
#define REPORT_EVERY   100              /* ticks between reports */
#define LATENCY_BUDGET 2000000L         /* 2 ms: late past this is a miss */
#define PULSE_TICK     (_PULSE_CODE_MINAVAIL + 1)

static int      g_chid;
static timer_t  g_timer;

static pthread_mutex_t g_stats_lock;
static struct {
    unsigned long ticks;
    unsigned long misses;
    long          worst_ns;
} g_stats;

static long ts_diff_ns(const struct timespec *a, const struct timespec *b)
{
    return (a->tv_sec - b->tv_sec) * 1000000000L + (a->tv_nsec - b->tv_nsec);
}

static void ts_add_ns(struct timespec *ts, long ns)
{
    ts->tv_nsec += ns;
    while (ts->tv_nsec >= 1000000000L) {
        ts->tv_nsec -= 1000000000L;
        ts->tv_sec += 1;
    }
}

static void arm_deadline(const struct timespec *deadline)
{
    struct itimerspec its;

    memset(&its, 0, sizeof(its));
    its.it_value = *deadline;
    if (timer_settime(g_timer, TIMER_ABSTIME, &its, NULL) == -1) {
        fprintf(stderr, "timer_settime: %s\n", strerror(errno));
        _exit(1);
    }
}

static void report(const struct timespec *now)
{
    char line[160];
    int  n;

    pthread_mutex_lock(&g_stats_lock);
    n = snprintf(line, sizeof(line),
                 "ticks=%lu misses=%lu worst_latency_us=%ld\n",
                 g_stats.ticks, g_stats.misses, g_stats.worst_ns / 1000);
    g_stats.ticks = 0;
    g_stats.misses = 0;
    g_stats.worst_ns = 0;
    pthread_mutex_unlock(&g_stats_lock);

    if (n > 0) {
        ssize_t ignored = write(STDOUT_FILENO, line, (size_t)n);
        (void)ignored;
    }
}

int main(void)
{
    struct sigevent       ev;
    struct _pulse         pulse;
    struct sched_param    sp;
    struct timespec       next, now;
    pthread_mutexattr_t   attr;
    int                   i, limit, calls = 0;

    /* 1. A channel and a pulse, so the periodic wake-up carries data. */
    g_chid = ChannelCreate(0);
    if (g_chid == -1) {
        fprintf(stderr, "ChannelCreate: %s\n", strerror(errno));
        return 1;
    }

    SIGEV_PULSE_INIT(&ev, g_chid, SIGEV_PULSE_PRIO_INHERIT, PULSE_TICK, 0);
    g_timer = TimerCreate(CLOCK_MONOTONIC, &ev);
    if (g_timer == (timer_t)-1) {
        fprintf(stderr, "TimerCreate: %s\n", strerror(errno));
        return 1;
    }

    /* 2. A priority inheriting mutex: the logger may hold it, we must not wait
     *    behind it for an unbounded time. */
    pthread_mutexattr_init(&attr);
    pthread_mutexattr_setprotocol(&attr, PTHREAD_PRIO_INHERIT);
    pthread_mutex_init(&g_stats_lock, &attr);
    pthread_mutexattr_destroy(&attr);

    /* 3. The priority that the deadline analysis assumed. */
    sp.sched_priority = 20;
    if (SchedSet(0, 0, SCHED_FIFO, &sp) == -1) {
        fprintf(stderr, "SchedSet: %s\n", strerror(errno));
        return 1;
    }

    /* 4. First deadline on the monotonic clock, then absolute re-arming. */
    clock_gettime(CLOCK_MONOTONIC, &next);
    ts_add_ns(&next, PERIOD_NS);
    arm_deadline(&next);

    for (;;) {
        if (MsgReceivePulse(g_chid, &pulse, sizeof(pulse), NULL) == -1) {
            if (errno == EINTR) {
                continue;
            }
            fprintf(stderr, "MsgReceivePulse: %s\n", strerror(errno));
            break;
        }
        if (pulse.code != PULSE_TICK) {
            continue;
        }

        /* 5. Work. Nothing here allocates, formats or blocks. */
        clock_gettime(CLOCK_MONOTONIC, &now);
        {
            long late = ts_diff_ns(&now, &next);

            pthread_mutex_lock(&g_stats_lock);
            if (late > 0) {
                if (late > g_stats.worst_ns) {
                    g_stats.worst_ns = late;
                }
                if (late > LATENCY_BUDGET) {
                    g_stats.misses++;
                }
            }
            pthread_mutex_unlock(&g_stats_lock);
        }

        /* 6. Next absolute deadline, so a late wake-up does not shift the phase. */
        ts_add_ns(&next, PERIOD_NS);
        arm_deadline(&next);

        if (++calls % REPORT_EVERY == 0) {
            report(&now);
        }
    }

    timer_delete(g_timer);
    return 0;
}
