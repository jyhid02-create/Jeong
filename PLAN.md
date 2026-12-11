# qnxready — QNX Global Hackathon 기획·아키텍처 요약

> 제출 카테고리: **Developer Tooling & Host Tools**
> 저장소: 이 폴더 전체(`해커톤_자료/2_QNX_해커톤/`)를 그대로 GitHub에 올리면 됩니다.
> 마감: 2026-12-16 04:00 KST (Devpost 기준 2026-12-15 14:00 ET)

## 1. 한 줄 정의

**QNX 8.0에 처음 코드를 옮기는 개발자를 위해, "컴파일은 되는데 실시간으로는 틀린 코드"와 "아예 컴파일되지 않는 코드"를 빌드 전에 잡아 주는 정적 검사기 겸 프로젝트 생성기.**

## 2. 왜 이 문제인가

QNX Everywhere 이후 QNX SDP 8.0은 비상업적 용도로 무료이고, QEMU나 라즈베리파이 5에서 바로 돌아갑니다. 진입 장벽은 더 이상 "라이선스"가 아니라 **"리눅스에서 잘 돌던 C 코드"**입니다. 실제로 두 종류의 사고가 반복됩니다.

1. **빌드 실패**: `epoll`, `eventfd`, `timerfd`, `signalfd`, `io_uring`, `prctl`, `memfd_create`, systemd/D-Bus는 QNX에 없습니다. include 단계에서 무너지지만, 오류 메시지는 원인을 알려주지 않습니다.
2. **빌드는 되는데 데드라인을 놓침**: 일반 뮤텍스(우선순위 역전), `CLOCK_REALTIME` 기반 타이머(NTP 보정에 흔들림), `usleep()` 주기(드리프트), 시그널 핸들러 안의 `printf()`, ISR 안의 `malloc()`. 컴파일러는 이 중 어느 것도 알려주지 않습니다. 그런데 이 OS의 존재 이유가 바로 그 타이밍입니다.

기존 도구(QNX Momentics, System Profiler)는 **빌드가 된 뒤** 실행 중인 시스템을 봅니다. qnxready는 그 반대편, **빌드 전**에 서 있습니다. SDK도, 크로스 컴파일러도, 보드도 필요 없습니다.

## 3. 사용자

| 사용자 | 지금 겪는 일 |
| --- | --- |
| QNX를 처음 쓰는 리눅스 개발자 | 코드를 옮기면 빌드 오류부터 시작해, 통과해도 타이밍이 왜 흔들리는지 모른 채 넘어감 |
| 의료·차량·로봇 팀의 리뷰어 | "이 코드가 실시간으로 안전한가"를 리뷰마다 손으로 확인 |
| CI 운영자 | QNX SDK가 없는 빌드 머신에서는 아무 검사도 못 함 |

## 4. 무엇을 하는가

```sh
qnxready check .                 # 정적 검사: 파일:줄 + 이유 + QNX 대안
qnxready check . --fail-on high  # CI 게이트 (종료 코드 1)
qnxready check . --json          # 대시보드·PR 코멘트용
qnxready report . -o REPORT.md   # 사람이 읽는 리포트
qnxready init my-task --target qemu-x86_64   # 규칙을 지키는 프로젝트 생성
qnxready plan my-task            # qcc 빌드 → mkifs 이미지 → QEMU 부팅 스크립트
qnxready rules                   # 규칙 카탈로그
```

## 5. 규칙 23개 (3계열)

**① QNX에 없는 리눅스 API (QP001–QP006, QI001)** — epoll→`ChannelCreate`+`MsgReceivePulse`/`ionotify`, eventfd→pulse 또는 세마포어, timerfd→`TimerCreate`+`SIGEV_PULSE`, signalfd→`sigwaitinfo`, io_uring→AIO 또는 pulse 구동 큐, prctl/clone/memfd→`posix_spawn`/`shm_open`, systemd/D-Bus/netlink→PPS와 `.build` 스크립트.

**② 실시간 위생 (QR001–QR011)** — `PTHREAD_PRIO_INHERIT` 없는 뮤텍스, `CLOCK_REALTIME` 타이머, `usleep()` 주기, `setitimer`/`alarm`, `fork()`, 반복 경로 안의 힙 할당, 인터럽트 문맥의 부동소수 연산, 타임아웃 없는 `MsgReceive`, 32비트 QNX 8.0 빌드 플래그, 포인터를 32비트 정수로 자르는 캐스팅.

**③ 핸들러 안전성 (QH001–QH003)** — 시그널 핸들러에서 **도달 가능한** 비동기-시그널-안전하지 않은 호출, ISR에서 **도달 가능한** 블로킹 호출, 실시간 스레드 진입점에서의 포맷팅.

두 가지는 단순 문자열 매칭이 아닙니다.
- `QR007`은 할당이 **루프 안**에 있을 때만 보고합니다(반복 경로).
- `QH001`/`QH002`는 프로젝트 내부 호출 그래프를 만들어, 헬퍼 함수 안의 위험한 호출을 **어느 핸들러에서 몇 단계 만에 도달하는지**와 함께 보고합니다.
  예: `printf() is reachable from signal handler on_signal() through log_line() (depth 2)`

## 6. 아키텍처

```
cisource.py ── 주석·문자열 리터럴을 공백으로 치환(오프셋·줄번호 보존)
             ├─ 중괄호 매칭으로 함수 본문 경계 탐색
             ├─ 호출·include 수집, 핸들러 등록 탐지
             └─ 함수 단위 호출 그래프

rules.py  ─── 규칙을 데이터로: id·심각도·이유·수정·참고문서
scanner.py ── 규칙 적용 + 핸들러에서의 BFS 도달 깊이 + 중복 제거
targets.py ── QNX 8.0 타깃(qcc 변형·보드·배포 방식)
buildgen.py ─ Makefile / qnx.image.build / src 생성, plan.sh 작성
report.py ─── 터미널·Markdown·JSON 출력
cli.py ────── init · check · plan · report · rules
```

설계 원칙
- **컴파일러를 부르지 않는다.** 어떤 머신에서도, CI에서도 QNX 설치 전에 돌아야 한다.
- **규칙은 데이터다.** `rules.py`만 고치면 카탈로그·문서·JSON이 함께 바뀐다.
- **거짓 양성을 줄이는 조건을 규칙에 내장한다** (루프 조건, PRIO_INHERIT 존재 시 억제, include 존재 확인).

## 7. 생성되는 프로젝트 (스스로 0건을 받는 기준 구현)

`qnxready init`이 만드는 `src/heartbeat.c`는 권고를 그대로 구현한 10ms 주기 태스크입니다.
`ChannelCreate` + `SIGEV_PULSE_INIT` + `TimerCreate(CLOCK_MONOTONIC, …)`, `timer_settime(TIMER_ABSTIME)`로 위상 고정, `SchedSet(…, SCHED_FIFO, prio 20)`, 통계 보호용 `PTHREAD_PRIO_INHERIT` 뮤텍스, 주기 안에서는 할당·포맷팅·블로킹 없음. 데드라인 미스와 최악 지연을 직접 세어 출력합니다.
`qnxready check`는 이 프로젝트에 대해 **0건**을 보고합니다(테스트로 고정).

## 8. 검증

- 단위 테스트 21개 (`python3 -m unittest discover -s tests`) — 소스 모델, 규칙 계열별 탐지, 호출 그래프 도달 깊이, 거짓 양성 가드, 생성물(qcc 변형·덮어쓰기 거부·`plan.sh` 셸 문법), CLI 계약(`--json`, `--fail-on` 종료 코드).
- 예제 `examples/linux-port/`(일부러 잘못 쓴 리눅스 코드)에서 high 14·medium 3·low 2를 검출, `docs/example-report.md`에 실제 출력 보관.
- `examples/heartbeat/`(생성물)에서 0건.

## 9. 심사 기준 대응

| QNX 심사 항목 | 대응 |
| --- | --- |
| Technological Implementation | 호출 그래프 기반 도달성 분석, 오프셋 보존 C 모델, 23개 규칙 데이터화, qcc/mkifs/QEMU 계획 생성 |
| Design | 한 줄 명령 5개, 파일:줄 + 이유 + 수정 + 참고문서, JSON/Markdown 출력, 0건 기준 구현 |
| Potential Impact | QNX Everywhere로 유입되는 개발자 전체가 첫날 겪는 문제, SDK 없이 CI에서 상시 실행 |
| Innovation & AI Creativity | "빌드 후 프로파일링"이 아니라 "빌드 전 판정"이라는 반대편 접근, 핸들러 도달성이라는 QNX 고유 개념을 정적 분석으로 |

## 10. 한계 (정직하게)

- 정적 휴리스틱이며 증명이 아닙니다. 함수를 호출하는 스레드의 우선순위는 알 수 없어, 패턴과 경로를 보고합니다.
- 전처리기를 쓰지 않는 단일 파일 모델입니다. 매크로 확장으로만 존재하는 코드는 보이지 않습니다(생성 후 검사).
- 이 저장소는 QNX 라이선스가 없는 환경에서 개발되었습니다. 생성물은 QNX 8.0 API 문서 기준으로 검토했고, 첫 `make`는 `qnxsdp-env.sh` 안에서 실행해야 하며 BSP별 경로 2곳(`qnx.image.build`의 `ADAPT`)을 맞춰야 합니다. 데모 영상은 QEMU 부팅으로 촬영하는 것을 권장합니다.

## 11. 다음 단계

- `--fix` 자동 수정(기계적 치환만: `-m32` 제거, include 교체)
- QNX 트레이스(`tracelogger`)를 읽어 실제 데드라인 미스를 규칙 결과와 대조
- GitHub Action 배포, VS Code 진단(diagnostic) 출력
