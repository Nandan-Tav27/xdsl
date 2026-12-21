# Basic-block throughput measurements on Zen 4

This folder measures how many core cycles each basic block in
`blocks/` takes per iteration in steady state on a real machine. It needs
Linux on x86-64, `python3` (standard library only) and `gcc` or `clang`.
xDSL is **not** needed: the blocks are already printed to assembly.

## Steps to run

```sh
# 1. Allow user-space access to the cycle counter
cat /proc/sys/kernel/perf_event_paranoid    # needs to be <= 2
# sudo sysctl kernel.perf_event_paranoid=2  # only if it printed 3 or 4

# 2. Run (will take a few minutes). Pick a core that is otherwise idle.
python3 bench.py --cpu 2
```

Results (`summary.csv`, `raw.csv`, `machine.txt`) are stored in the `results/` folder.

## What it does

It follows the method of the uiCA paper and reports two numbers per block, **TP_U** and **TP_L**.

Terms used below:

* **I**: number of instructions in the block.
* **r**: how many copies of the block are placed back to back, r = ceil(500 / I).
* **t(copies, iterations)**: number of core cycles taken to run a loop whose body is that many copies
  of the block, for that many iterations.

The two numbers:

* **TP_U** (unrolled): `TP_U = (t(2r, 10000) - t(r, 10000)) / (r * 10000)`.
  Everything both runs share (setup, warm-up, the loop branch) cancels in the
  subtraction, leaving only the extra r * 10000 copies of the block.
  This is the number we compare llvm-mca and our estimator against.
* **TP_L** (loop): the block followed by `dec r15; jnz`, run as a loop,
  `TP_L = (t(1, 20000) - t(1, 10000)) / 10000`.
  Closer to how compiled code runs; the loop branch is included.

Each measurement runs 100 times. The top and bottom 20% are dropped and the
median is kept. A block is flagged `unstable` if the remaining values span more
than 0.02 cycles. As a sanity check, the same subtraction is done on the retired-instruction
counter. It must give exactly I instructions per block run for TP_U (I + 2 for
TP_L, the extra dec and jnz).

## Conventions for blocks

* `rdi` points at a zeroed 1 MiB buffer. `[rdi+2048]` holds 1.0f values, and
  `[rdi+4096]` holds the buffer's own address (used by the pointer-chase block b27).
* `r15` is the loop counter, so blocks must not use it. `rsp` is the real
  stack, so pushes and pops must balance within a block.
* Start values: `rax=0x123456789`, `rdx=0`, `rcx=1` (so `idiv` never faults),
  the other GPRs are 7, and every vector lane is 1.0f (no denormals).
