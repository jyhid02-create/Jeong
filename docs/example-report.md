# QNX readiness report

- path: `examples/linux-port`
- source files: 2
- functions parsed: 8
- handler registrations: 4
- findings: **14 high**, 3 medium, 2 low

| # | Severity | Rule | File:line | Issue | Fix |
|---|----------|------|-----------|-------|-----|
| 1 | high | QH001 | `handlers.c:16` | Non-async-signal-safe call reachable from a signal handler | Have the handler do one bounded thing: set a volatile sig_atomic_t flag or send a pulse (MsgSendPulse) and return; do the work in a normal thread. |
| 2 | high | QH001 | `handlers.c:21` | Non-async-signal-safe call reachable from a signal handler | Have the handler do one bounded thing: set a volatile sig_atomic_t flag or send a pulse (MsgSendPulse) and return; do the work in a normal thread. |
| 3 | high | QH002 | `handlers.c:21` | Blocking call reachable from an ISR | Keep the handler to InterruptLock/timestamp work and return a pulse to a waiting thread (InterruptAttachEvent, or MsgSendPulse from the ISR). |
| 4 | high | QH001 | `handlers.c:22` | Non-async-signal-safe call reachable from a signal handler | Have the handler do one bounded thing: set a volatile sig_atomic_t flag or send a pulse (MsgSendPulse) and return; do the work in a normal thread. |
| 5 | high | QH002 | `handlers.c:22` | Blocking call reachable from an ISR | Keep the handler to InterruptLock/timestamp work and return a pulse to a waiting thread (InterruptAttachEvent, or MsgSendPulse from the ISR). |
| 6 | high | QH001 | `handlers.c:31` | Non-async-signal-safe call reachable from a signal handler | Have the handler do one bounded thing: set a volatile sig_atomic_t flag or send a pulse (MsgSendPulse) and return; do the work in a normal thread. |
| 7 | high | QH002 | `handlers.c:39` | Blocking call reachable from an ISR | Keep the handler to InterruptLock/timestamp work and return a pulse to a waiting thread (InterruptAttachEvent, or MsgSendPulse from the ISR). |
| 8 | high | QI001 | `linux_service.c:9` | Linux-only header | See the matching QP rule for the QNX mechanism, and remove the include. |
| 9 | high | QI001 | `linux_service.c:10` | Linux-only header | See the matching QP rule for the QNX mechanism, and remove the include. |
| 10 | high | QI001 | `linux_service.c:11` | Linux-only header | See the matching QP rule for the QNX mechanism, and remove the include. |
| 11 | high | QP001 | `linux_service.c:42` | epoll is not part of QNX | Create a channel with ChannelCreate(), arm notifications with ionotify() (or deliver SIGEV_PULSE from your own event sources), and block in MsgReceivePulse(). |
| 12 | high | QP002 | `linux_service.c:43` | eventfd is not available | Send a pulse to your own channel (MsgSendPulse) or use a counting semaphore created with sem_init() when only a counter is needed. |
| 13 | high | QP003 | `linux_service.c:44` | signalfd / timerfd / inotify are Linux-only | signalfd -> sigwaitinfo() or a pulse; timerfd -> TimerCreate() with SIGEV_PULSE; inotify -> ionotify() on the resource manager you watch. |
| 14 | high | QR001 | `linux_service.c:52` | Mutex without priority inheritance | Initialise the attribute, call pthread_mutexattr_setprotocol(&a, PTHREAD_PRIO_INHERIT) before pthread_mutex_init(), or remove the shared lock from the real-time path. |
| 15 | medium | QR010 | `linux_service.c:23` | Pointer stored in a 32-bit integer | Use uintptr_t (or a void*) for pointer-sized values. |
| 16 | medium | QR002 | `linux_service.c:44` | CLOCK_REALTIME used for timing | Use CLOCK_MONOTONIC (and TIMER_ABSTIME) for deadlines and periodic timers; keep CLOCK_REALTIME only for timestamps you show to people. |
| 17 | medium | QR003 | `linux_service.c:56` | Period built on sleep/usleep | Create a timer with TimerCreate() and SIGEV_PULSE, then wait with an absolute timer_settime(TIMER_ABSTIME) so each period starts on schedule. |
| 18 | low | QH003 | `handlers.c:47` | Unbounded work in a real-time thread entry | Queue the message and let a lower priority logger thread do the formatting. |
| 19 | low | QR007 | `linux_service.c:32` | Heap allocation in a periodic path | Allocate at start-up and reuse buffers; if a growing structure needs memory, use a fixed-size pool you own. |

## Details

### 1. QH001 — Non-async-signal-safe call reachable from a signal handler (high)

- location: `handlers.c:16`
- code: `printf("%s\n", msg);                 /* QH001 / QH002 */`
- context: printf() is reachable from signal handler on_signal() through log_line() (depth 2)
- why: A signal handler may interrupt the very function whose internal state these calls touch. Calling them from the handler is undefined behaviour — on any POSIX system, QNX included.
- fix: Have the handler do one bounded thing: set a volatile sig_atomic_t flag or send a pulse (MsgSendPulse) and return; do the work in a normal thread.
- reference: QNX Neutrino Programmer's Guide — 'Signal handling'

### 2. QH001 — Non-async-signal-safe call reachable from a signal handler (high)

- location: `handlers.c:21`
- code: `void *p = malloc(32);                /* QH001 / QH002 */`
- context: malloc() is reachable from signal handler on_signal() through helper() (depth 2)
- why: A signal handler may interrupt the very function whose internal state these calls touch. Calling them from the handler is undefined behaviour — on any POSIX system, QNX included.
- fix: Have the handler do one bounded thing: set a volatile sig_atomic_t flag or send a pulse (MsgSendPulse) and return; do the work in a normal thread.
- reference: QNX Neutrino Programmer's Guide — 'Signal handling'

### 3. QH002 — Blocking call reachable from an ISR (high)

- location: `handlers.c:21`
- code: `void *p = malloc(32);                /* QH001 / QH002 */`
- context: malloc() is reachable from interrupt handler sensor_isr() through helper() (depth 2)
- why: An interrupt handler runs with the interrupt masked and no thread context. Anything that can block there stops the whole system, not just one thread.
- fix: Keep the handler to InterruptLock/timestamp work and return a pulse to a waiting thread (InterruptAttachEvent, or MsgSendPulse from the ISR).
- reference: QNX Neutrino Programmer's Guide — 'Writing an interrupt handler'

### 4. QH001 — Non-async-signal-safe call reachable from a signal handler (high)

- location: `handlers.c:22`
- code: `free(p);`
- context: free() is reachable from signal handler on_signal() through helper() (depth 2)
- why: A signal handler may interrupt the very function whose internal state these calls touch. Calling them from the handler is undefined behaviour — on any POSIX system, QNX included.
- fix: Have the handler do one bounded thing: set a volatile sig_atomic_t flag or send a pulse (MsgSendPulse) and return; do the work in a normal thread.
- reference: QNX Neutrino Programmer's Guide — 'Signal handling'

### 5. QH002 — Blocking call reachable from an ISR (high)

- location: `handlers.c:22`
- code: `free(p);`
- context: free() is reachable from interrupt handler sensor_isr() through helper() (depth 2)
- why: An interrupt handler runs with the interrupt masked and no thread context. Anything that can block there stops the whole system, not just one thread.
- fix: Keep the handler to InterruptLock/timestamp work and return a pulse to a waiting thread (InterruptAttachEvent, or MsgSendPulse from the ISR).
- reference: QNX Neutrino Programmer's Guide — 'Writing an interrupt handler'

### 6. QH001 — Non-async-signal-safe call reachable from a signal handler (high)

- location: `handlers.c:31`
- code: `syslog(3, "signal %d", signo);`
- context: called directly from signal handler on_signal()
- why: A signal handler may interrupt the very function whose internal state these calls touch. Calling them from the handler is undefined behaviour — on any POSIX system, QNX included.
- fix: Have the handler do one bounded thing: set a volatile sig_atomic_t flag or send a pulse (MsgSendPulse) and return; do the work in a normal thread.
- reference: QNX Neutrino Programmer's Guide — 'Signal handling'

### 7. QH002 — Blocking call reachable from an ISR (high)

- location: `handlers.c:39`
- code: `open("/dev/null", O_RDONLY);         /* QH002: blocking call in an ISR */`
- context: called directly from interrupt handler sensor_isr()
- why: An interrupt handler runs with the interrupt masked and no thread context. Anything that can block there stops the whole system, not just one thread.
- fix: Keep the handler to InterruptLock/timestamp work and return a pulse to a waiting thread (InterruptAttachEvent, or MsgSendPulse from the ISR).
- reference: QNX Neutrino Programmer's Guide — 'Writing an interrupt handler'

### 8. QI001 — Linux-only header (high)

- location: `linux_service.c:9`
- code: `#include <sys/epoll.h>      /* QI001 */`
- why: This header ships with Linux. Including it means the file cannot be compiled for QNX 8.0 as it stands.
- fix: See the matching QP rule for the QNX mechanism, and remove the include.
- reference: QNX Neutrino Library Reference

### 9. QI001 — Linux-only header (high)

- location: `linux_service.c:10`
- code: `#include <sys/eventfd.h>    /* QI001 */`
- why: This header ships with Linux. Including it means the file cannot be compiled for QNX 8.0 as it stands.
- fix: See the matching QP rule for the QNX mechanism, and remove the include.
- reference: QNX Neutrino Library Reference

### 10. QI001 — Linux-only header (high)

- location: `linux_service.c:11`
- code: `#include <sys/timerfd.h>    /* QI001 */`
- why: This header ships with Linux. Including it means the file cannot be compiled for QNX 8.0 as it stands.
- fix: See the matching QP rule for the QNX mechanism, and remove the include.
- reference: QNX Neutrino Library Reference

### 11. QP001 — epoll is not part of QNX (high)

- location: `linux_service.c:42`
- code: `int efd = epoll_create1(0);           /* QP001 */`
- why: QNX has no epoll. Event waiting is done by receiving pulses on a channel (MsgReceivePulse) or by ionotify() on a resource manager.
- fix: Create a channel with ChannelCreate(), arm notifications with ionotify() (or deliver SIGEV_PULSE from your own event sources), and block in MsgReceivePulse().
- reference: QNX Neutrino Programmer's Guide — 'Channels and connections', 'ionotify()'

### 12. QP002 — eventfd is not available (high)

- location: `linux_service.c:43`
- code: `int evfd = eventfd(0, 0);             /* QP002 */`
- why: eventfd is a Linux construct. QNX has no equivalent file descriptor for counting events.
- fix: Send a pulse to your own channel (MsgSendPulse) or use a counting semaphore created with sem_init() when only a counter is needed.
- reference: QNX Neutrino Programmer's Guide — 'Pulses', 'sem_init()'

### 13. QP003 — signalfd / timerfd / inotify are Linux-only (high)

- location: `linux_service.c:44`
- code: `int tfd = timerfd_create(CLOCK_REALTIME, 0);  /* QP003 + QR002 */`
- why: These interfaces do not exist on QNX. Their usual purpose is already covered by QNX's pulse and timer mechanisms.
- fix: signalfd -> sigwaitinfo() or a pulse; timerfd -> TimerCreate() with SIGEV_PULSE; inotify -> ionotify() on the resource manager you watch.
- reference: QNX Neutrino Programmer's Guide — 'Timers', 'ionotify()'

### 14. QR001 — Mutex without priority inheritance (high)

- location: `linux_service.c:52`
- code: `pthread_mutex_init(&lock, NULL);      /* QR001 */`
- why: A plain mutex lets a high priority thread wait behind a low priority holder (unbounded priority inversion). On a real-time system that is a deadline miss waiting to happen.
- fix: Initialise the attribute, call pthread_mutexattr_setprotocol(&a, PTHREAD_PRIO_INHERIT) before pthread_mutex_init(), or remove the shared lock from the real-time path.
- reference: QNX Neutrino Programmer's Guide — 'Thread synchronization', 'Priority inheritance'

### 15. QR010 — Pointer stored in a 32-bit integer (medium)

- location: `linux_service.c:23`
- code: `int guard = (int)job;                 /* QR010 */`
- why: Casting a pointer to a 32-bit integer truncates it on a 64-bit QNX 8.0 target. The bug usually appears only under load or at a high address.
- fix: Use uintptr_t (or a void*) for pointer-sized values.
- reference: QNX SDP 8.0 Quick Start Guide — 'Porting to 64-bit'

### 16. QR002 — CLOCK_REALTIME used for timing (medium)

- location: `linux_service.c:44`
- code: `int tfd = timerfd_create(CLOCK_REALTIME, 0);  /* QP003 + QR002 */`
- why: CLOCK_REALTIME jumps when the clock is set or NTP corrects it, so timers and timeouts built on it are not steady.
- fix: Use CLOCK_MONOTONIC (and TIMER_ABSTIME) for deadlines and periodic timers; keep CLOCK_REALTIME only for timestamps you show to people.
- reference: QNX Neutrino Programmer's Guide — 'Clocks and timers'

### 17. QR003 — Period built on sleep/usleep (medium)

- location: `linux_service.c:56`
- code: `usleep(1000);                     /* QR003 */`
- why: Sleep-based periods accumulate drift and give no deadline guarantee; a late wake-up silently shifts every following period.
- fix: Create a timer with TimerCreate() and SIGEV_PULSE, then wait with an absolute timer_settime(TIMER_ABSTIME) so each period starts on schedule.
- reference: QNX Neutrino Programmer's Guide — 'Timers'

### 18. QH003 — Unbounded work in a real-time thread entry (low)

- location: `handlers.c:47`
- code: `snprintf(buf, sizeof(buf), "tick");  /* QH003 */`
- context: called directly from thread entry ticker()
- why: A thread that must meet a deadline should not format text or start processes on its critical path.
- fix: Queue the message and let a lower priority logger thread do the formatting.
- reference: QNX Neutrino Programmer's Guide — 'Scheduling policies'

### 19. QR007 — Heap allocation in a periodic path (low)

- location: `linux_service.c:32`
- code: `job->payload = malloc(64);`
- context: inside the loop of process()
- why: The allocator is not time-bounded. Allocation inside a periodic loop turns a deterministic cycle into a variable one.
- fix: Allocate at start-up and reuse buffers; if a growing structure needs memory, use a fixed-size pool you own.
- reference: QNX Neutrino Programmer's Guide — 'Memory management'