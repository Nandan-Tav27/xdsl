#!/usr/bin/env python3
"""
Measure the steady-state throughput (cycles per iteration) of basic blocks
on the machine this runs on. Written for AMD Zen 4, works on any x86-64 Linux.

Follows the measurement method of the uiCA paper (Abel & Reineke, ICS'22, Sec. 5)
and reports both of its throughput notions for each block in blocks/*.s (Intel
syntax, one instruction per line):

  TP_U  the block unrolled: r = ceil(500/#instrs) and 2r copies back to back,
        inside a loop of n trips;  TP_U = (t(2r) - t(r)) / (r * n).
        Use this to compare with llvm-mca and our estimator (no loop branch).
  TP_L  the block followed by `dec r15; jnz`, run as a loop;
        TP_L = (t(20000 trips) - t(10000 trips)) / 10000.

Each kernel is timed --reps times (100) with the core-cycle counter; the top and
bottom 20% are dropped and the median is reported. A block is flagged unstable
if the remaining values span more than 0.02 cycles. As a sanity check the same
differences are computed for retired instructions, which must equal the number
of instructions in the block (+2 for TP_L, the dec and jnz).

Before running, for clean numbers: plug in / set the performance governor,
keep the machine otherwise idle, and pick a core whose SMT sibling is idle.

Requirements: Linux, python3 (stdlib only), gcc or clang, perf events readable
by your user (kernel.perf_event_paranoid <= 2, the default on most distros).

Usage:
    python3 bench.py                    # all blocks, CPU 2, writes results/
    python3 bench.py --cpu 4 --reps 50
    python3 bench.py --only b01 b14     # a subset (prefix match)

Conventions every block must follow (checked):
  * rdi points at a zeroed 1 MiB buffer; [rdi+2048] holds 16 floats = 1.0;
    [rdi+4096] holds the buffer's own address (for the pointer-chase block b27).
  * r15 is the loop counter, do not touch it. rsp is the real stack: pushes and
    pops must balance within the block.
  * Initial values: rax=0x123456789, rdx=0, rcx=1 (so idiv never faults),
    rbx, rsi, rbp, r8-r14 = 7, every vector register = 1.0f in every lane.
"""

import argparse
import csv
import math
import os
import platform
import re
import statistics
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

PROLOGUE = """\
    push rbx
    push rbp
    push r12
    push r13
    push r14
    push r15
    mov r15, rsi
    mov [rdi+4096], rdi
    mov rax, 0x123456789
    xor edx, edx
    mov ecx, 1
    mov ebx, 7
    mov esi, 7
    mov ebp, 7
    mov r8d, 7
    mov r9d, 7
    mov r10d, 7
    mov r11d, 7
    mov r12d, 7
    mov r13d, 7
    mov r14d, 7
{vinit}
    .p2align 6
1:
"""

EPILOGUE = """\
    dec r15
    jnz 1b
    vzeroupper
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbp
    pop rbx
    ret
"""


def vec_init(avx512: bool) -> str:
    if avx512:
        return "\n".join(
            f"    vbroadcastss zmm{i}, dword ptr [rdi+2048]" for i in range(32)
        )
    return "\n".join(
        f"    vbroadcastss ymm{i}, dword ptr [rdi+2048]" for i in range(16)
    )


def cpu_has_avx512() -> bool:
    try:
        return " avx512f" in Path("/proc/cpuinfo").read_text()
    except OSError:
        return False


def cpu_model() -> str:
    try:
        m = re.search(
            r"^model name\s*:\s*(.*)$", Path("/proc/cpuinfo").read_text(), re.M
        )
        return m.group(1) if m else platform.processor()
    except OSError:
        return platform.processor()


def load_blocks(only: list[str]) -> dict[str, list[str]]:
    blocks = {}
    for f in sorted((HERE / "blocks").glob("*.s")):
        if only and not any(f.stem.startswith(o) for o in only):
            continue
        lines = [l.strip() for l in f.read_text().splitlines()]
        lines = [l for l in lines if l and not l.startswith((";", "#", "//", "."))]
        for l in lines:
            if re.search(r"\br15\b", l):
                sys.exit(f"{f.name}: uses r15, which is reserved for the loop counter")
        pushes = sum(l.split()[0] == "push" for l in lines)
        pops = sum(l.split()[0] == "pop" for l in lines)
        if pushes != pops:
            sys.exit(f"{f.name}: {pushes} pushes but {pops} pops")
        blocks[f.stem] = lines
    return blocks


def generate(blocks, unrolls, avx512, build: Path):
    s = [".intel_syntax noprefix", ".text"]
    h = []
    for name, lines in blocks.items():
        for u in unrolls[name]:
            sym = f"kern_{name}_{u}"
            s += [f".globl {sym}", ".p2align 6", f"{sym}:"]
            s.append(PROLOGUE.format(vinit=vec_init(avx512)))
            body = "\n".join("    " + l for l in lines)
            s += [body] * u
            s.append(EPILOGUE)
            h.append((name, u, sym))
    s.append('.section .note.GNU-stack,"",@progbits')
    (build / "kernels.S").write_text("\n".join(s) + "\n")
    decl = "\n".join(f"void {sym}(void *, long);" for _, _, sym in h)
    table = ",\n".join(f'  {{"{n}", {u}, {sym}}}' for n, u, sym in h)
    (build / "kernels.h").write_text(
        f"{decl}\nstatic struct kernel KERNELS[] = {{\n{table}\n}};\n"
        f"#define NUM_KERNELS {len(h)}\n"
    )


def trimmed(xs, frac=0.2):
    xs = sorted(xs)
    k = int(len(xs) * frac)
    return xs[k : len(xs) - k] if len(xs) > 2 * k else xs


def per_rep(rows, name, u, n, key):
    return [
        int(r[key])
        for r in rows
        if r["block"] == name and int(r["unroll"]) == u and int(r["n"]) == n
    ]


def throughput(rows, name, u_lo, u_hi, n_lo, n_hi, iters, key):
    """Per-rep throughput = (t(hi) - t(lo)) / iters, trimmed 20% each side (uiCA, Sec. 5.3)."""
    hi, lo = per_rep(rows, name, u_hi, n_hi, key), per_rep(rows, name, u_lo, n_lo, key)
    vals = trimmed([(h - l) / iters for h, l in zip(sorted(hi), sorted(lo))])
    return statistics.median(vals), max(vals) - min(vals)


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--cpu", type=int, default=2, help="core to pin to (default 2)")
    ap.add_argument(
        "--reps", type=int, default=100, help="timed runs per kernel (uiCA uses 100)"
    )
    ap.add_argument(
        "--n", type=int, default=10000, help="TP_U: loop trips around the unrolled body"
    )
    ap.add_argument("--cc", default=os.environ.get("CC", "cc"))
    ap.add_argument(
        "--tsc",
        action="store_true",
        help="no perf counters: use TSC (reference cycles, NOT core cycles)",
    )
    ap.add_argument("--only", nargs="*", default=[])
    ap.add_argument("--out", default=str(HERE / "results"))
    a = ap.parse_args()

    blocks = load_blocks(a.only)
    avx512 = cpu_has_avx512()
    if not avx512:
        for n in [n for n, ls in blocks.items() if any("zmm" in l for l in ls)]:
            print(f"skipping {n}: CPU has no AVX-512", file=sys.stderr)
            del blocks[n]

    # TP_U: unroll r = ceil(500 / #instrs) and 2r (uiCA Sec. 5.3), inside a loop of
    # n trips so one timed run is long enough for read() overhead not to matter.
    # TP_L: the block once followed by dec/jnz, 10000 vs 20000 trips (uiCA Sec. 5.2/5.3).
    r_of = {name: math.ceil(500 / len(lines)) for name, lines in blocks.items()}
    unrolls = {name: sorted({1, r, 2 * r}) for name, r in r_of.items()}

    out = Path(a.out)
    build = out / "build"
    build.mkdir(parents=True, exist_ok=True)
    generate(blocks, unrolls, avx512, build)
    exe = build / "bench"
    subprocess.run(
        [
            a.cc,
            "-O2",
            "-o",
            str(exe),
            f"-I{build}",
            str(HERE / "harness.c"),
            str(build / "kernels.S"),
        ],
        check=True,
    )

    n_lo, n_hi = 10000, 20000
    ns = sorted({a.n, n_lo, n_hi})
    proc = subprocess.run(
        [str(exe), str(a.cpu), ",".join(map(str, ns)), str(a.reps)]
        + (["tsc"] if a.tsc else []),
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        sys.exit(proc.stderr.strip() or f"bench exited with {proc.returncode}")
    raw = proc.stdout
    (out / "raw.csv").write_text(raw)
    rows = list(csv.DictReader(raw.splitlines()))

    key = "tsc" if a.tsc else "cycles"
    summary = []
    for name, lines in blocks.items():
        r = r_of[name]
        tpu, tpu_spread = throughput(rows, name, r, 2 * r, a.n, a.n, r * a.n, key)
        tpl, tpl_spread = throughput(rows, name, 1, 1, n_lo, n_hi, n_hi - n_lo, key)
        ins_u, _ = throughput(rows, name, r, 2 * r, a.n, a.n, r * a.n, "instructions")
        ins_l, _ = throughput(rows, name, 1, 1, n_lo, n_hi, n_hi - n_lo, "instructions")
        summary.append(
            {
                "block": name,
                "tp_u": round(tpu, 3),
                "tp_l": round(tpl, 3),
                "tp_u_spread": round(tpu_spread, 3),
                "tp_l_spread": round(tpl_spread, 3),
                "instrs_u": round(ins_u, 2),
                "instrs_l": round(ins_l, 2),
                "expected_instrs": len(lines),
                "stable": tpu_spread <= 0.02 and tpl_spread <= 0.02,
            }
        )
    with open(out / "summary.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=summary[0].keys())
        w.writeheader()
        w.writerows(summary)
    (out / "machine.txt").write_text(
        f"cpu_model: {cpu_model()}\nkernel: {platform.release()}\ncore: {a.cpu}\n"
        f"counter: {'tsc (reference cycles)' if a.tsc else 'core cycles (perf)'}\n"
        f"reps: {a.reps}  tp_u n: {a.n}  tp_l n: {n_lo},{n_hi}\n"
    )
    print(
        f"{'block':26s} {'TP_U':>7s} {'TP_L':>7s} {'instrU':>7s} {'instrL':>7s} {'exp':>4s}  note"
    )
    for s in summary:
        notes = []
        if not a.tsc:
            if abs(s["instrs_u"] - s["expected_instrs"]) > 0.05:
                notes.append("instr count mismatch (U)")
            if abs(s["instrs_l"] - s["expected_instrs"] - 2) > 0.05:
                notes.append("instr count mismatch (L)")
        if not s["stable"]:
            notes.append(
                f"unstable (spread U {s['tp_u_spread']}, L {s['tp_l_spread']})"
            )
        print(
            f"{s['block']:26s} {s['tp_u']:7.3f} {s['tp_l']:7.3f} {s['instrs_u']:7.2f} {s['instrs_l']:7.2f} "
            f"{s['expected_instrs']:4d}  {'; '.join(notes)}"
        )
    print(f"\nwrote {out / 'summary.csv'}, {out / 'raw.csv'}, {out / 'machine.txt'}")


if __name__ == "__main__":
    main()
