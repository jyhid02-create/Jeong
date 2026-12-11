# qnxready

**Is your code QNX-ready?** A dependency-free static checker and project
scaffolder for QNX SDP 8.0 (QNX Everywhere), written for the wave of developers
who are bringing Linux-shaped C code to a real-time operating system for the
first time.

QNX 8.0 is now free for non-commercial use, and it runs on a laptop under QEMU
or on a Raspberry Pi 5. The hard part is no longer getting access. The hard part
is that code which compiles on Linux silently breaks on QNX in two ways:

1. **It does not compile.** `epoll`, `eventfd`, `timerfd`, `signalfd`, `io_uring`,
   `prctl`, `memfd_create`, systemd and D-Bus are simply not there.
2. **It compiles and still misses deadlines.** A plain mutex, `CLOCK_REALTIME`,
   a `usleep()` period, a `printf()` inside a signal handler, `malloc()` in an
   interrupt handler — each of these is a real-time bug that a build will never
   tell you about.

`qnxready` reports both, with the line, the reason, and the QNX construct to use
instead, and it can scaffold a project that already follows the rules.

```console
$ qnxready check examples/linux-port
QNX readiness report — examples/linux-port
  2 source file(s), 8 function(s), 4 handler/thread registration(s)
  findings: 14 high, 3 medium, 2 low

handlers.c
  HIGH   QH001  line 16: Non-async-signal-safe call reachable from a signal handler
         printf("%s\n", msg);
         context: printf() is reachable from signal handler on_signal() through log_line() (depth 2)
         why : A signal handler may interrupt the very function whose internal state these calls touch.
               Calling them from the handler is undefined behaviour — on any POSIX system, QNX included.
         fix : Have the handler do one bounded thing: set a volatile sig_atomic_t flag or send a
               pulse (MsgSendPulse) and return; do the work in a normal thread.
```

## Install

Python 3.9+. Nothing else — no SDK, no compiler, no network.

```sh
git clone https://github.com/jyhid02-create/Jeong.git && cd Jeong
export PYTHONPATH=$PWD/src
python3 -m qnxready --help

# or install it as a command
pip install -e .
qnxready --help
```

## Quick start

```sh
# Analyse anything with C sources
qnxready check .

# Fail a CI job on any high-severity finding
qnxready check . --fail-on high

# Machine readable, for a dashboard or a pull-request comment
qnxready check . --json > report.json
qnxready report . -o REPORT.md

# Start a project that already passes
qnxready init my-rt-task --target qemu-x86_64
qnxready check my-rt-task            # 0 findings
qnxready plan my-rt-task             # writes plan.sh: qcc build, mkifs image, QEMU boot
```

Targets: `qemu-x86_64` (default), `rpi5`, `aarch64le-generic`. QNX SDP 8.0 is a
64-bit release, so the tool only emits 64-bit compiler variants
(`-Vgcc_ntox86_64`, `-Vgcc_ntoaarch64le`).

## The rule catalogue

23 rules, in three groups. `qnxready rules` prints the list; every finding
carries its "why" and its "fix" in the report, because the point is to teach the
pattern while flagging the line.

| Group | IDs | Examples |
|---|---|---|
| Linux API that QNX does not have | QP001–QP006, QI001 | epoll → `ChannelCreate` + `MsgReceivePulse`/`ionotify`; eventfd → pulse or semaphore; timerfd → `TimerCreate` + `SIGEV_PULSE`; io_uring → AIO or a pulse-driven queue; prctl/clone/memfd → `posix_spawn`, `shm_open` |
| Real-time hygiene | QR001–QR011 | mutex without `PTHREAD_PRIO_INHERIT`; `CLOCK_REALTIME` for deadlines; `usleep()` periods; `setitimer`; `fork()`; heap allocation in a periodic path; floating point in interrupt context; 32-bit QNX 8.0 flags; pointer truncated into `int` |
| Handler safety (call-graph aware) | QH001–QH003 | non-async-signal-safe calls **reachable** from a signal handler; blocking calls **reachable** from an ISR; formatting on a real-time thread |

Two rules are not naive text matches:

* **`QR007`** only fires when an allocation sits inside a loop, i.e. in a
  repeated path, not on every `malloc()` in the program.
* **`QH001`/`QH002`** build a small intra-project call graph and report a call in
  a *helper* with the path that reaches it:
  `printf() is reachable from signal handler on_signal() through log_line() (depth 2)`.

## How it works

```
src/qnxready/
  cisource.py   C source model: blank comments/literals (offsets and line numbers
                preserved), locate function bodies by brace matching, collect
                calls/includes, find handler registrations, build a call graph
  rules.py      the catalogue as data (id, severity, why, fix, reference)
  scanner.py    applies the catalogue, walks handler → callee depths, dedupes
  targets.py    QNX 8.0 targets: qcc variant, board, deploy recipe
  buildgen.py   scaffolds Makefile / qnx.image.build / src, writes plan.sh
  report.py     terminal, Markdown and JSON renderers
  cli.py        init · check · plan · report · rules
```

No compiler is invoked and no SDK is required, so `qnxready check` runs on any
machine, including CI, before a QNX installation exists.

## The scaffold it writes

`qnxready init` produces a project that the checker itself scores 0 findings:

* `src/heartbeat.c` — a periodic 10 ms task built from `ChannelCreate` +
  `SIGEV_PULSE_INIT` + `TimerCreate(CLOCK_MONOTONIC, …)`, re-armed with
  `timer_settime(TIMER_ABSTIME)`, running at `SCHED_FIFO` priority 20, with a
  `PTHREAD_PRIO_INHERIT` mutex around its statistics and no allocation or
  formatting in the period. It counts deadline misses and worst-case latency.
* `Makefile` — `qcc -V<arch>` with the right link libraries.
* `qnx.image.build` — an `mkifs` script producing a bootable image.
* `plan.sh` — `qnxsdp-env.sh` → `make` → `mkifs` → `qemu-system-x86_64 -kernel`, or
  `scp` + `ssh` for a board.

## Tests

```console
$ python3 -m unittest discover -s tests -p "test_*.py" -v
Ran 21 tests ... OK
```

The suite covers the source model (offset-preserving comment stripping, brace
matching, registrations), every rule family, the call-graph reachability and its
depth, the false-positive guards (a mutex with `PTHREAD_PRIO_INHERIT` is not
reported; allocation outside a loop is not reported), the scaffold (0 findings,
correct compiler variant per target, refusal to overwrite), that the generated
`plan.sh` is valid shell, and the CLI contract (`--json`, `--fail-on` exit code).

## Limits, stated plainly

* It is a static heuristic checker, not a compiler or a proof. It cannot know
  the priority of the thread that calls a function; it reports the pattern and
  the path.
* C is parsed by a small whole-file model, not a preprocessor. Code that only
  exists after macro expansion, or that is generated at build time, is invisible
  to it (generate the sources first, then check them).
* The 0-finding scaffold has been reviewed against the QNX 8.0 API surface but
  the repository is developed on a host without a QNX licence; the first
  `make` should be run inside `qnxsdp-env.sh` and any BSP-specific path adjusted
  (both paths are marked `ADAPT` in `qnx.image.build`).

## Licence

MIT — see `LICENSE`.
