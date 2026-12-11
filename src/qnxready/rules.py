"""Rule catalogue for QNX readiness checks.

Every rule states *why* it matters on QNX, not only what to change, because the
whole point of the tool is to teach the pattern while it flags the line.  Rules
are data, so the catalogue can be reviewed, extended and printed (`qnxready
rules`) without touching the analyser.

Kinds
-----
call    : a function/symbol name that is a problem wherever it is called
include : a header that signals a Linux-only dependency
regex   : a structural pattern in the (comment-free) source
handler : a name that is unsafe when reachable from a signal handler / ISR /
          thread entry point; severity depends on the role
build   : checked by the build-file analyser, not by the source analyser
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional

SEVERITY_ORDER = {"high": 3, "medium": 2, "low": 1, "info": 0}


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    severity: str
    kind: str
    why: str
    fix: str
    docs: str = ""
    pattern: Optional[str] = None
    roles: tuple = ()          # for kind == "handler"
    names: tuple = ()          # for kind == "call" / "include" / "handler"
    category: str = "portability"


RULES: List[Rule] = [
    # ------------------------------------------------------------------ portability
    Rule(
        id="QP001", title="epoll is not part of QNX", severity="high", kind="call",
        names=("epoll_create", "epoll_create1", "epoll_ctl", "epoll_wait", "epoll_pwait"),
        why="QNX has no epoll. Event waiting is done by receiving pulses on a channel "
            "(MsgReceivePulse) or by ionotify() on a resource manager.",
        fix="Create a channel with ChannelCreate(), arm notifications with ionotify() (or "
            "deliver SIGEV_PULSE from your own event sources), and block in MsgReceivePulse().",
        docs="QNX Neutrino Programmer's Guide — 'Channels and connections', 'ionotify()'",
    ),
    Rule(
        id="QP002", title="eventfd is not available", severity="high", kind="call",
        names=("eventfd", "eventfd_write", "eventfd_read"),
        why="eventfd is a Linux construct. QNX has no equivalent file descriptor for "
            "counting events.",
        fix="Send a pulse to your own channel (MsgSendPulse) or use a counting semaphore "
            "created with sem_init() when only a counter is needed.",
        docs="QNX Neutrino Programmer's Guide — 'Pulses', 'sem_init()'",
    ),
    Rule(
        id="QP003", title="signalfd / timerfd / inotify are Linux-only", severity="high", kind="call",
        names=("signalfd", "timerfd_create", "timerfd_settime", "timerfd_gettime",
               "inotify_init", "inotify_init1", "inotify_add_watch", "inotify_rm_watch"),
        why="These interfaces do not exist on QNX. Their usual purpose is already covered "
            "by QNX's pulse and timer mechanisms.",
        fix="signalfd -> sigwaitinfo() or a pulse; timerfd -> TimerCreate() with SIGEV_PULSE; "
            "inotify -> ionotify() on the resource manager you watch.",
        docs="QNX Neutrino Programmer's Guide — 'Timers', 'ionotify()'",
    ),
    Rule(
        id="QP004", title="io_uring is not available", severity="high", kind="call",
        names=("io_uring_setup", "io_uring_enter", "io_uring_register", "io_uring_queue_init"),
        why="QNX has no io_uring. Kernel-bypass submission queues are a Linux design.",
        fix="Use POSIX AIO (aio_read/aio_write with SIGEV_PULSE) or a request thread that "
            "serves a pulse-driven queue.",
        docs="QNX Neutrino Programmer's Guide — 'Asynchronous I/O'",
    ),
    Rule(
        id="QP005", title="Linux process/namespace calls", severity="high", kind="call",
        names=("clone", "unshare", "setns", "prctl", "memfd_create", "perf_event_open", "epoll_pwait2"),
        why="QNX does not implement the Linux process model behind these calls: there are no "
            "namespaces, no memfd, and no perf_event.",
        fix="Start processes with posix_spawn(); share memory with shm_open()/mmap() under "
            "/dev/shmem; profile with the QNX instrumented kernel trace instead of perf_event.",
        docs="QNX Neutrino Programmer's Guide — 'Process creation', 'tracelogger'",
    ),
    Rule(
        id="QP006", title="cgroup / netlink / D-Bus style system interfaces", severity="high", kind="call",
        names=("sd_notify", "sd_bus_open", "dbus_bus_get", "netlink_send", "cgset"),
        why="systemd, D-Bus and netlink are not part of a QNX system image.",
        fix="Publish state with QNX PPS (Persistent Publish/Subscribe) and configure services "
            "in the .build script instead of a service manager.",
        docs="QNX Neutrino Utilities Reference — 'pps', 'mkifs'",
    ),
    # ------------------------------------------------------------------ real-time hygiene
    Rule(
        id="QR001", title="Mutex without priority inheritance", severity="high", kind="regex",
        pattern=r"pthread_mutex_init\s*\(",
        why="A plain mutex lets a high priority thread wait behind a low priority holder "
            "(unbounded priority inversion). On a real-time system that is a deadline miss "
            "waiting to happen.",
        fix="Initialise the attribute, call pthread_mutexattr_setprotocol(&a, PTHREAD_PRIO_INHERIT) "
            "before pthread_mutex_init(), or remove the shared lock from the real-time path.",
        docs="QNX Neutrino Programmer's Guide — 'Thread synchronization', 'Priority inheritance'",
    ),
    Rule(
        id="QR002", title="CLOCK_REALTIME used for timing", severity="medium", kind="regex",
        pattern=r"CLOCK_REALTIME",
        why="CLOCK_REALTIME jumps when the clock is set or NTP corrects it, so timers and "
            "timeouts built on it are not steady.",
        fix="Use CLOCK_MONOTONIC (and TIMER_ABSTIME) for deadlines and periodic timers; keep "
            "CLOCK_REALTIME only for timestamps you show to people.",
        docs="QNX Neutrino Programmer's Guide — 'Clocks and timers'",
    ),
    Rule(
        id="QR003", title="Period built on sleep/usleep", severity="medium", kind="call",
        names=("usleep", "sleep", "delay"),
        why="Sleep-based periods accumulate drift and give no deadline guarantee; a late wake-up "
            "silently shifts every following period.",
        fix="Create a timer with TimerCreate() and SIGEV_PULSE, then wait with an absolute "
            "timer_settime(TIMER_ABSTIME) so each period starts on schedule.",
        docs="QNX Neutrino Programmer's Guide — 'Timers'",
    ),
    Rule(
        id="QR004", title="Classic interval timers", severity="medium", kind="call",
        names=("setitimer", "alarm"),
        why="setitimer()/alarm() deliver signals asynchronously and cannot carry data. QNX "
            "prefers a pulse that names the timer in its payload.",
        fix="Replace with TimerCreate() + SIGEV_PULSE_INIT(timer code in sigev_value) and a "
            "single MsgReceivePulse() loop.",
        docs="QNX Neutrino Programmer's Guide — 'Timers', 'Pulses'",
    ),
    Rule(
        id="QR005", title="Blocking call with no timeout", severity="low", kind="regex",
        pattern=r"\bMsgReceive\s*\(\s*[^,]+,\s*[^,]+,\s*[^,]+,\s*NULL\s*\)",
        why="A receive with no timeout can wait forever; a supervisor then cannot tell a quiet "
            "system from a stuck one.",
        fix="Use a timeout (or receive pulses and keep a watchdog timer) so the loop can report "
            "liveness.",
        docs="QNX Neutrino Programmer's Guide — 'Message passing'",
    ),
    Rule(
        id="QR006", title="fork() in a real-time service", severity="medium", kind="call",
        names=("fork", "vfork"),
        why="fork() duplicates the address space and costs time proportional to memory; it has "
            "no place in a deterministic path.",
        fix="Use posix_spawn() (or spawn()) to start a program, and threads for concurrency.",
        docs="QNX Neutrino Programmer's Guide — 'posix_spawn()'",
    ),
    Rule(
        id="QR007", title="Heap allocation in a periodic path", severity="low", kind="loop",
        names=("malloc", "calloc", "realloc"),
        why="The allocator is not time-bounded. Allocation inside a periodic loop turns a "
            "deterministic cycle into a variable one.",
        fix="Allocate at start-up and reuse buffers; if a growing structure needs memory, use a "
            "fixed-size pool you own.",
        docs="QNX Neutrino Programmer's Guide — 'Memory management'",
    ),
    Rule(
        id="QR008", title="Floating point in interrupt context", severity="low", kind="call",
        names=("floor", "ceil", "sqrt", "pow", "sin", "cos", "atan2"),
        why="Floating point work in an ISR forces the kernel to save and restore FP context in "
            "the interrupt path, which is expensive and hard to bound.",
        fix="Move the arithmetic into the thread that receives the pulse; keep the ISR to "
            "timestamping and a single notification.",
        docs="QNX Neutrino Programmer's Guide — 'Writing an interrupt handler'",
    ),
    Rule(
        id="QR009", title="Targeting a 32-bit QNX 8.0 build", severity="high", kind="regex",
        pattern=r"-Vgcc_nto(arm|armv7|x86)\b|\s-m32\b",
        why="QNX SDP 8.0 builds 64-bit targets (aarch64le, x86_64). The 32-bit gcc variants "
            "belong to earlier SDP releases and will not link against an 8.0 sysroot.",
        fix="Use -Vgcc_ntoaarch64le or -Vgcc_ntox86_64 and rebuild the dependency that forced "
            "32-bit.",
        docs="QNX SDP 8.0 Quick Start Guide",
        category="build",
    ),
    Rule(
        id="QR010", title="Pointer stored in a 32-bit integer", severity="medium", kind="regex",
        pattern=r"\(\s*(?:unsigned\s+)?(?:int|long\s+long|uint32_t|int32_t)\s*\)\s*[A-Za-z_]\w*\s*;",
        why="Casting a pointer to a 32-bit integer truncates it on a 64-bit QNX 8.0 target. "
            "The bug usually appears only under load or at a high address.",
        fix="Use uintptr_t (or a void*) for pointer-sized values.",
        docs="QNX SDP 8.0 Quick Start Guide — 'Porting to 64-bit'",
        category="build",
    ),
    Rule(
        id="QR011", title="Busy-wait spin loop", severity="medium", kind="regex",
        pattern=r"while\s*\([^)]*\)\s*\{[^}]{0,200}(clock_gettime|rdtsc|hrtime|_TSC)",
        why="A spinning thread at real-time priority starves lower priority threads and the "
            "idle thread; on QNX it also burns the thread's adaptive-partition budget.",
        fix="Block on a pulse or a condition variable; if you must poll, sleep between polls or "
            "use TimerTimeout() with a deadline.",
        docs="QNX Neutrino Programmer's Guide — 'Scheduling policies'",
    ),
    # ------------------------------------------------------------------ handler safety
    Rule(
        id="QH001", title="Non-async-signal-safe call reachable from a signal handler",
        severity="high", kind="handler",
        roles=("signal-handler",),
        names=("printf", "fprintf", "sprintf", "snprintf", "puts", "perror", "syslog",
               "malloc", "calloc", "realloc", "free", "pthread_mutex_lock",
               "pthread_mutex_unlock", "sem_wait", "exit", "abort", "strcpy", "strcat"),
        why="A signal handler may interrupt the very function whose internal state these calls "
            "touch. Calling them from the handler is undefined behaviour — on any POSIX system, "
            "QNX included.",
        fix="Have the handler do one bounded thing: set a volatile sig_atomic_t flag or send a "
            "pulse (MsgSendPulse) and return; do the work in a normal thread.",
        docs="QNX Neutrino Programmer's Guide — 'Signal handling'",
    ),
    Rule(
        id="QH002", title="Blocking call reachable from an ISR", severity="high", kind="handler",
        roles=("isr",),
        names=("MsgSend", "MsgSendv", "MsgReceive", "MsgReceivePulse", "malloc", "free",
               "printf", "fprintf", "syslog", "pthread_mutex_lock", "pthread_cond_wait",
               "sem_wait", "usleep", "sleep", "open", "read", "write", "delay"),
        why="An interrupt handler runs with the interrupt masked and no thread context. Anything "
            "that can block there stops the whole system, not just one thread.",
        fix="Keep the handler to InterruptLock/timestamp work and return a pulse to a waiting "
            "thread (InterruptAttachEvent, or MsgSendPulse from the ISR).",
        docs="QNX Neutrino Programmer's Guide — 'Writing an interrupt handler'",
    ),
    Rule(
        id="QH003", title="Unbounded work in a real-time thread entry", severity="low", kind="handler",
        roles=("thread-entry",),
        names=("sprintf", "snprintf", "fprintf", "syslog", "system", "popen"),
        why="A thread that must meet a deadline should not format text or start processes on "
            "its critical path.",
        fix="Queue the message and let a lower priority logger thread do the formatting.",
        docs="QNX Neutrino Programmer's Guide — 'Scheduling policies'",
    ),
    # ------------------------------------------------------------------ includes
    Rule(
        id="QI001", title="Linux-only header", severity="high", kind="include",
        names=("sys/epoll.h", "sys/eventfd.h", "sys/signalfd.h", "sys/timerfd.h",
               "sys/inotify.h", "linux/io_uring.h", "sys/prctl.h", "linux/netlink.h",
               "systemd/sd-daemon.h", "sys/memfd.h"),
        why="This header ships with Linux. Including it means the file cannot be compiled for "
            "QNX 8.0 as it stands.",
        fix="See the matching QP rule for the QNX mechanism, and remove the include.",
        docs="QNX Neutrino Library Reference",
    ),
    Rule(
        id="QI002", title="QNX system header missing", severity="medium", kind="include",
        names=("ChannelCreate", "MsgSend", "MsgReceive", "MsgSendPulse", "MsgReceivePulse",
               "TimerCreate", "SchedSet", "ThreadCtl", "InterruptAttach", "ionotify"),
        why="QNX kernel calls are declared in <sys/neutrino.h> and <sys/siginfo.h>. Without them "
            "the build fails with implicit-declaration errors that look unrelated.",
        fix="Add #include <sys/neutrino.h> (and <sys/siginfo.h> for sigevent).",
        docs="QNX Neutrino Library Reference — 'sys/neutrino.h'",
    ),
    Rule(
        id="QI003", title="Socket API without -lsocket", severity="low", kind="include",
        names=("socket", "bind", "connect", "accept", "recv", "send"),
        why="On QNX the BSD socket calls live in libsocket; a link line that works on glibc "
            "fails here.",
        fix="Add -lsocket to the link line (the generated Makefile already does).",
        docs="QNX Neutrino Library Reference — 'libsocket'",
        category="build",
    ),
]

CALL_RULES: Dict[str, Rule] = {}
INCLUDE_RULES: Dict[str, Rule] = {}
for _r in RULES:
    if _r.kind == "call":
        for _n in _r.names:
            CALL_RULES.setdefault(_n, _r)
    elif _r.kind == "include":
        for _n in _r.names:
            INCLUDE_RULES.setdefault(_n, _r)

REGEX_RULES = [r for r in RULES if r.kind == "regex"]
HANDLER_RULES = [r for r in RULES if r.kind == "handler"]
BUILD_RULES = [r for r in RULES if r.category == "build"]


def by_id(rule_id: str) -> Optional[Rule]:
    for r in RULES:
        if r.id == rule_id:
            return r
    return None


def catalog_rows() -> List[tuple]:
    return [(r.id, r.severity, r.category, r.title) for r in RULES]
