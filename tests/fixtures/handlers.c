/* Handler-safety fixtures: calls that must never run in interrupt or signal
 * context, reachable through one helper call so the call graph is exercised. */
#include <stdio.h>
#include <stdlib.h>
#include <fcntl.h>
#include <signal.h>
#include <pthread.h>
#include <sys/neutrino.h>
#include <sys/siginfo.h>

static volatile sig_atomic_t g_stop;

static void log_line(const char *msg)
{
    fflush(stdout);
    printf("%s\n", msg);                 /* QH001 / QH002 */
}

static void helper(void)
{
    void *p = malloc(32);                /* QH001 / QH002 */
    free(p);
}

static void on_signal(int signo)
{
    (void)signo;
    g_stop = 1;
    helper();                            /* QH001 through helper() */
    log_line("caught");                  /* QH001 through log_line() */
    syslog(3, "signal %d", signo);
}

static const struct sigevent *sensor_isr(void *area, int id)
{
    (void)area;
    (void)id;
    helper();                            /* QH002 through helper() */
    open("/dev/null", O_RDONLY);         /* QH002: blocking call in an ISR */
    return NULL;
}

static void *ticker(void *arg)
{
    (void)arg;
    char buf[64];
    snprintf(buf, sizeof(buf), "tick");  /* QH003 */
    (void)buf;
    return NULL;
}

int main(void)
{
    pthread_t tid;
    signal(SIGTERM, on_signal);
    InterruptAttach(1, sensor_isr, NULL, 0, 0);
    pthread_create(&tid, NULL, ticker, NULL);
    return g_stop;
}
