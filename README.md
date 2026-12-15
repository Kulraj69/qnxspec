# qnxspec

A host-side tool for QNX 8 systems: describe the processes you want, their priorities and
their CPU partitions, and `qnxspec` either refuses the spec with a reason or emits a QNX 8
image build file and the startup script that goes with it.

The refusals are the point. A spec that looks fine and then starves a process, or asks for a
priority the unprivileged range will not give it, is worse than a spec that fails loudly on a
laptop.

## What it checks, and where the rules come from

QNX SDP 8.0 documentation, not folklore:

- **Priority range.** The System Architecture page *Scheduling priority* says "The OS supports
  a total of 256 scheduling priority levels", with priority 0 being idle. `qnxspec` refuses a
  priority outside 1..255.
- **Unprivileged ceiling.** The same page documents the ceiling of 63 for unprivileged
  processes unless `procnto` is started with `-P`. A priority above that ceiling is refused,
  because the thread would silently run lower than the spec claims.
- **Partitions.** Partition budgets are percentages of CPU. A spec whose budgets add up to
  more than 100 percent is refused rather than written out.
- **Structure.** Duplicate process names, a process joining a partition the spec never
  defines, a missing priority, and `restart` without a `restart_command` are all refused.
- **`SCHED_OTHER`.** A warning, not a refusal, quoting the Programmer's Guide: it behaves like
  round-robin today and the docs say the behaviour may change.

## The QNX target claim, kept honest

Two separate claims, and the README keeps them apart on purpose:

1. **The tool is real either way.** Validation and generation are pure logic with tests. That
   part does not need a QNX machine.
2. **The QNX 8 target proof** is the SDP toolchain compiling the sample target binary with
   `qcc` and `mkifs` consuming the generated build file to produce an image. If those commands
   run, this README states the exact commands and what their output proves. If they do not
   run in the environment where this was built, the target proof is missing and the claim is
   not made.

Status of claim 2 is recorded in `TARGET_PROOF.md`, and that file is the only place the claim
is made.

## Usage

```bash
python3 qnxspec.py check examples/gateway.json
python3 qnxspec.py build examples/gateway.json --out build
```

`check` prints every problem and exits 1 if any of them is fatal. `build` does the same, then
writes `build/buildfile` and the startup script.

Spec format is JSON:

```json
{
  "target": "aarch64le",
  "unprivileged_max": 63,
  "partitions": {"system": 70, "realtime": 30},
  "search_paths": ["/proc/boot", "/usr/lib"],
  "processes": [
    {"name": "logger", "path": "/proc/boot/logger", "priority": 10, "policy": "fifo", "partition": "system"},
    {"name": "control", "path": "/proc/boot/control", "priority": 40, "policy": "rr", "partition": "realtime"}
  ]
}
```

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## Licence

Apache-2.0, see LICENSE.
