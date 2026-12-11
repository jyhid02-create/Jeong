# heartbeat

Scaffolded by qnxready for **QEMU x86_64 (no hardware needed)**.

```sh
source ~/qnx800/qnxsdp-env.sh     # QNX SDP 8.0 environment
qnxready check .                  # static readiness report
qnxready plan .                   # build + run script
./plan.sh
```

* `src/heartbeat.c` — periodic task: channel + pulse, CLOCK_MONOTONIC absolute
  timer, SCHED_FIFO, priority-inheriting mutex.
* `Makefile` — qcc with `-Vgcc_ntox86_64`.
* `qnx.image.build` — mkifs script for the emulator image.
