# Devpost submission — QNX Global Hackathon

**제출 기한: 2026-12-15 14:00 ET = 2026-12-16 04:00 KST.** 아래 영문 문안은 Devpost 폼에 그대로 붙여넣는 용도입니다. 맨 끝의 「제출 체크리스트(한국어)」를 먼저 확인하세요.

---

## Field: Project name

```
qnxready
```

## Field: Elevator pitch (tagline, ≤200 chars)

```
A static checker and project scaffolder that tells you, before you build, which lines of your C code will not compile on QNX 8.0 — and which ones compile but will miss their deadlines.
```

## Field: Category (choose exactly one on the submission form)

```
Developer Tooling & Host Tools
```

## Field: Built with

```
Python 3 (standard library only), QNX SDP 8.0, QNX Everywhere, qcc, mkifs, QEMU, Raspberry Pi 5
```

## Field: "About the project" / text description

```markdown
## Inspiration

QNX Everywhere made QNX 8.0 free for non-commercial use, and it boots in QEMU or on a
Raspberry Pi 5 in minutes. So the barrier is no longer access — it is the code people
bring with them. Two failures repeat for every Linux developer who arrives:

1. The build stops at once. `epoll`, `eventfd`, `timerfd`, `signalfd`, `io_uring`,
   `prctl`, `memfd_create`, systemd, D-Bus, netlink simply do not exist here.
2. Worse, the build *succeeds* and the timing is wrong. A plain mutex lets a high
   priority thread wait behind a low priority holder. A `CLOCK_REALTIME` timer moves
   when the clock is set. A `usleep()` period drifts. A `printf()` inside a signal
   handler, or a `malloc()` inside an interrupt handler, is undefined behaviour on
   any system — and catastrophic on the one OS whose whole promise is "exactly when".

Existing QNX tools look at a system that is already running. qnxready stands on the
other side of the build: no SDK, no cross compiler, no board required.

## What it does

`qnxready check .` walks your C sources and reports every finding as
**file:line + why it matters on QNX + the QNX construct to use instead + the manual
it comes from**. 23 rules in three families:

* **Missing Linux APIs (QP001–QP006, QI001)** — epoll → `ChannelCreate()` +
  `MsgReceivePulse()`/`ionotify()`; eventfd → a pulse or a counting semaphore;
  timerfd → `TimerCreate()` with `SIGEV_PULSE`; signalfd → `sigwaitinfo()`;
  io_uring → POSIX AIO or a pulse-driven queue; prctl/clone/memfd → `posix_spawn()`,
  `shm_open()`; systemd/D-Bus/netlink → PPS and the `.build` script.
* **Real-time hygiene (QR001–QR011)** — a mutex without `PTHREAD_PRIO_INHERIT`;
  `CLOCK_REALTIME` used for deadlines; `usleep()` periods; `setitimer()`/`alarm()`;
  `fork()`; heap allocation inside a periodic loop; floating point in interrupt
  context; `MsgReceive()` with no timeout; 32-bit QNX 8.0 flags; a pointer truncated
  into a 32-bit integer.
* **Handler safety (QH001–QH003)** — non-async-signal-safe calls *reachable* from a
  signal handler, blocking calls *reachable* from an ISR, formatting on a real-time
  thread entry point.

Two of these are not text matches. `QR007` only fires when the allocation sits inside
a loop, i.e. in a repeated path. `QH001`/`QH002` build a small intra-project call
graph and name the path that reaches the dangerous call:

    printf() is reachable from signal handler on_signal() through log_line() (depth 2)

`qnxready init` then creates a project that the checker itself scores **0 findings**:
a 10 ms periodic task built from `ChannelCreate` + `SIGEV_PULSE_INIT` +
`TimerCreate(CLOCK_MONOTONIC, …)`, re-armed with `timer_settime(TIMER_ABSTIME)` so a
late wake-up does not shift the phase, running at `SCHED_FIFO` priority 20, with a
`PTHREAD_PRIO_INHERIT` mutex around its statistics and no allocation, formatting or
blocking inside the period. It counts its own deadline misses and worst-case latency.
`qnxready plan` writes the rest: `qnxsdp-env.sh` → `qcc -Vgcc_ntox86_64` → `mkifs` →
`qemu-system-x86_64 -kernel`, or `scp` + `ssh` for a Raspberry Pi 5.

## Evidence of QNX use

* `src/qnxready/buildgen.py` — `IMAGE_BUILD` emits a real `mkifs` build file
  (`.bootstrap`, `startup-x86_64`, `procnto-smp-instr`, `.script`, `ldqnx-64.so.2`)
  and `HEARTBEAT_C` is the QNX source the tool scaffolds.
* The scaffolded `src/heartbeat.c` uses QNX-specific APIs end to end:
  `ChannelCreate`, `SIGEV_PULSE_INIT`, `TimerCreate(CLOCK_MONOTONIC, …)`,
  `MsgReceivePulse`, `SchedSet(…, SCHED_FIFO, …)`, `_PULSE_CODE_MINAVAIL`,
  `PTHREAD_PRIO_INHERIT`, and `TIMER_ABSTIME` re-arming.
* `src/qnxready/targets.py` carries the QNX 8.0 compiler variants
  (`gcc_ntox86_64`, `gcc_ntoaarch64le`) and the two deploy paths (QEMU image boot,
  board over ssh), and the rule catalogue refuses 32-bit 8.0 builds.
* `src/qnxready/rules.py` encodes QNX behaviour: pulses instead of eventfd, channels
  instead of epoll, `SIGEV_PULSE` instead of timerfd, ISR rules from the QNX
  programmer's guide, QNX PPS instead of D-Bus.

## How we built it

Python 3 with no third-party packages, because the tool must run anywhere — including a
CI runner with no QNX installation. `cisource.py` is a small C model: it blanks
comments and string literals while preserving byte offsets and line numbers, finds
function bodies by brace matching, collects calls and includes, detects handler
registrations (`signal()`, `sa_handler`, `InterruptAttach()`, `pthread_create()`) and
builds a call graph. `scanner.py` applies the catalogue, walks handler → callee depth
with a breadth-first search, and de-duplicates. `rules.py` is data, so a rule carries
its own severity, reason, fix and manual reference. `buildgen.py` writes the project
and the run plan; `report.py` renders terminal, Markdown and JSON.

## Challenges

The hard part was not finding `epoll`. It was keeping the report *trustworthy*: a
linter that cries wolf gets switched off. So each rule carries the condition that
makes it meaningful — allocation only inside a loop, the mutex rule suppressed when
`PTHREAD_PRIO_INHERIT` is already there, handler findings only when the call graph
actually reaches them. The offset-preserving source model exists for the same reason:
a finding must point at the line a reviewer will open.

## Accomplishments

* 23 rules, two of them call-graph aware, with a level of explanation that lets a
  developer learn the QNX pattern from the diagnostic alone.
* A scaffold that scores 0 findings — the tool is its own first user.
* 21 unit tests, including the false-positive guards and a check that the generated
  `plan.sh` is valid shell.
* A report you can put in front of a team: Markdown, JSON, `--fail-on high` for CI.

## What we learned

That "it builds" is the least interesting property of real-time code. The QNX-specific
knowledge lives in the deletion of assumptions — no epoll, no 32-bit, no unbounded
wait — and those assumptions are cheap to detect statically if you know what to look
for.

## What's next

`--fix` for the mechanical cases (`-m32`, header swaps), reading QNX `tracelogger`
output to compare real deadline misses with the static findings, and a GitHub Action
so every pull request gets the check on a runner with no SDK.

## Try it out

```sh
git clone https://github.com/jyhid02-create/Jeong.git && cd Jeong
export PYTHONPATH=$PWD/src
python3 -m qnxready check examples/linux-port     # 14 high, 3 medium, 2 low
python3 -m qnxready init demo && python3 -m qnxready check demo   # 0 findings
python3 -m qnxready plan demo                      # qcc → mkifs → QEMU, or ssh to a Pi 5
```
```

## Field: "Try it out" links

```
Repository: https://github.com/jyhid02-create/Jeong
Demo video: (YouTube 공개 링크)
Report: docs/example-report.md (in the repository)
```

---

## Demo video script (target 2:30, hard limit 3:00)

Record the terminal at 16–18 pt so the text is readable on a phone. No personal
information on screen (no email, no home path). Everything below runs without a QNX
licence until step 5, so record 1–4 first and 5 on the machine with the SDP.

| Time | Picture | Voice-over |
| --- | --- | --- |
| 0:00–0:12 | Title card: **qnxready — is your code QNX-ready?** | "QNX 8.0 is free now. The problem is the code people bring to it." |
| 0:12–0:30 | Split text: "It doesn't compile" / "It compiles and misses every deadline" | "Two failures repeat. One stops the build. The other passes the build and breaks the timing — and timing is the whole reason QNX exists." |
| 0:30–1:00 | `qnxready check examples/linux-port` scrolling, then pause on the `QH001` finding | "qnxready reads the C source and reports file, line, why it matters, and what to use instead. Here: a `printf` inside a helper, reachable from a signal handler in two calls." |
| 1:00–1:15 | Zoom on `epoll_create1`, `eventfd`, `timerfd_create` findings | "The Linux-only APIs are the easy half. epoll becomes a channel and a pulse. timerfd becomes a timer with a pulse." |
| 1:15–1:30 | `qnxready check . --json \| head`, then `--fail-on high; echo $?` → 1 | "JSON for a dashboard, and an exit code so CI can refuse the merge." |
| 1:30–1:55 | `qnxready init demo` then `qnxready check demo` → 0 findings; open `src/heartbeat.c` and highlight `TimerCreate(CLOCK_MONOTONIC`, `TIMER_ABSTIME`, `SchedSet` | "It can also start you from the right shape: a ten millisecond task on a monotonic absolute timer, at a real-time priority, with a priority-inheriting mutex and nothing in the period that allocates or blocks. The checker scores it zero." |
| 1:55–2:15 | `qnxready plan demo` → `cat plan.sh` | "And it writes the rest of the path: qcc with the right compiler variant, mkifs for a bootable image, QEMU to run it — or ssh to a Raspberry Pi 5." |
| 2:15–2:35 | QNX terminal: build, `mkifs`, QEMU boot, `heartbeat` printing `ticks=… misses=… worst_latency_us=…` | "Inside the SDP environment this becomes a QNX image that boots in QEMU and reports its own deadline misses." |
| 2:35–2:50 | Repo page: MIT licence, README, 23 rules | "Twenty-three rules, twenty-one tests, MIT licensed. QNX-ready, before the first build." |

---

## 제출 체크리스트 (한국어)

Devpost가 요구하는 것은 아래 전부입니다. 하나라도 빠지면 심사에서 불리합니다.

1. **공개 저장소 URL** — GitHub/GitLab/Bitbucket 중 하나, **public**. 이 폴더 전체
   (`해커톤_자료/2_QNX_해커톤/`)를 그대로 올리면 됩니다. 저장소 첫 화면(About)에
   **오픈소스 라이선스가 인식되어야** 하므로 `LICENSE`(MIT)를 루트에 둔 채로 올리세요.
   올린 뒤 `git log`의 첫 커밋 날짜가 2026-11-02 이후인지 확인하세요(신규 프로젝트 조건).
2. **텍스트 설명** — 위 `About the project` 블록.
3. **데모 영상** — 3분 미만, YouTube **공개(public)**, 영상 안에서 프로젝트가 동작하는
   모습이 보여야 하고, 서드파티 상표·저작권 음악 금지.
4. **빌드·실행 안내** — QNX 버전(8.0 / QNX Everywhere), 대상(QEMU x86_64 또는 Raspberry Pi 5),
   툴체인(qcc, `-Vgcc_ntox86_64`)을 명시. README의 Quick start가 이 역할을 합니다.
5. **카테고리 1개 선택** — `Developer Tooling & Host Tools`.
6. (선택) **Best Codelab / Tutorial** 보너스 상을 노리려면 Devpost 폼의 해당 칸에
   코랩 URL을 넣습니다. 지금은 준비된 코랩이 없으니 비워 두면 됩니다.
7. 저장소에 `plan.sh`나 빌드 산출물(`image.ifs`)은 커밋하지 않아도 됩니다
   (`.gitignore`에 포함). 심사자가 `README`만 보고 재현할 수 있으면 충분합니다.

### 영상 촬영 전 준비

- 1~4단계(검사·생성·계획)는 QNX 없이 녹화할 수 있습니다.
- 5단계(QEMU 부팅)는 QNX SDP 8.0이 설치된 환경에서만 됩니다. 아직 설치 전이라면
  영상에서 1~4단계까지만 보여 주고, 설명에 "the boot segment requires QNX SDP 8.0"
  이라고 밝히는 편이 안전합니다(없는 장면을 있는 것처럼 만들지 마세요).
- 터미널 글꼴 16~18pt, 이메일·집 경로가 화면에 보이지 않게 정리.
