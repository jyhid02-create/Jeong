/* Deliberately Linux-shaped service, used by the test-suite.
 * Every marked line must be reported by qnxready check. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <time.h>
#include <pthread.h>
#include <sys/epoll.h>      /* QI001 */
#include <sys/eventfd.h>    /* QI001 */
#include <sys/timerfd.h>    /* QI001 */

static pthread_mutex_t lock;

struct job {
    int   fd;
    char *payload;
};

static void *worker(void *arg)
{
    struct job *job = (struct job *)arg;
    int guard = (int)job;                 /* QR010 */
    (void)guard;
    return NULL;
}

static void process(struct job *job)
{
    /* QR007: allocation inside a loop */
    for (int i = 0; i < 10; i++) {
        job->payload = malloc(64);
        if (job->payload == NULL) {
            return;
        }
    }
    printf("processed %d\n", job->fd);    /* QH003 via worker() */
}

int main(void)
{
    int efd = epoll_create1(0);           /* QP001 */
    int evfd = eventfd(0, 0);             /* QP002 */
    int tfd = timerfd_create(CLOCK_REALTIME, 0);  /* QP003 + QR002 */
    struct itimerspec its;
    pthread_t tid;
    struct job job = { .fd = efd, .payload = NULL };

    memset(&its, 0, sizeof(its));
    its.it_value.tv_nsec = 1000000;

    pthread_mutex_init(&lock, NULL);      /* QR001 */
    pthread_create(&tid, NULL, worker, &job);

    for (;;) {
        usleep(1000);                     /* QR003 */
        process(&job);
        (void)evfd;
        (void)tfd;
        (void)its;
    }
    return 0;
}
