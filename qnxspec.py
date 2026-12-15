#!/usr/bin/env python3
"""qnxspec: turn a small declarative system spec into a QNX 8 build file and startup script.

The point of the tool is the validation pass. It refuses specs that would not behave
as written on QNX 8, rather than formatting them and letting the mistake reach a board.
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from typing import Any

# QNX 8.0 System Architecture, "Scheduling priority": "The OS supports a total of 256
# scheduling priority levels." Priority 0 is the idle thread. The unprivileged ceiling
# is 63 unless procnto is started with -P.
PRIORITY_MIN = 1
PRIORITY_MAX = 255
DEFAULT_UNPRIVILEGED_MAX = 63
VALID_POLICIES = ("fifo", "rr", "other", "sporadic")


@dataclass
class Problem:
    code: str
    message: str
    subject: str = ""

    def render(self) -> str:
        where = f" [{self.subject}]" if self.subject else ""
        return f"{self.code}{where}: {self.message}"


@dataclass
class Spec:
    target: str
    unprivileged_max: int
    partitions: dict[str, int]
    processes: list[dict[str, Any]]
    search_paths: list[str] = field(default_factory=list)


def parse_spec(raw: dict[str, Any]) -> Spec:
    if not isinstance(raw, dict):
        raise ValueError("spec must be a JSON object")
    target = raw.get("target", "")
    unpriv = raw.get("unprivileged_max", DEFAULT_UNPRIVILEGED_MAX)
    partitions = raw.get("partitions", {}) or {}
    processes = raw.get("processes", []) or []
    paths = raw.get("search_paths", []) or []
    if not isinstance(processes, list):
        raise ValueError("processes must be a list")
    if not isinstance(partitions, dict):
        raise ValueError("partitions must be an object of name -> budget percent")
    return Spec(target=target, unprivileged_max=unpriv, partitions=partitions,
                processes=processes, search_paths=list(paths))


def validate(spec: Spec) -> list[Problem]:
    problems: list[Problem] = []

    if not spec.target:
        problems.append(Problem("E_TARGET", "no target architecture given; the build file "
                                "needs [virtual=<cpu>] to produce a runnable image", "target"))

    if not isinstance(spec.unprivileged_max, int) or not (
            PRIORITY_MIN <= spec.unprivileged_max <= PRIORITY_MAX):
        problems.append(Problem("E_UNPRIV", f"unprivileged_max must be an integer in "
                                f"{PRIORITY_MIN}..{PRIORITY_MAX}", "unprivileged_max"))

    # Partitions: budgets are percentages of CPU and cannot add up to more than 100.
    total = 0
    for name, budget in spec.partitions.items():
        if not isinstance(budget, int) or budget < 1 or budget > 100:
            problems.append(Problem("E_PARTITION_BUDGET",
                                    f"partition '{name}' budget must be an integer 1..100",
                                    name))
            continue
        total += budget
    if total > 100:
        problems.append(Problem("E_PARTITION_TOTAL",
                                f"partition budgets add up to {total}% of CPU, which is more "
                                f"than the machine has", "partitions"))

    seen: dict[str, int] = {}
    for index, proc in enumerate(spec.processes):
        if not isinstance(proc, dict):
            problems.append(Problem("E_PROCESS_TYPE", "each process must be an object",
                                    f"#{index}"))
            continue
        name = proc.get("name", "")
        subject = name or f"#{index}"
        if not name:
            problems.append(Problem("E_PROCESS_NAME", "process has no name", subject))
        elif name in seen:
            problems.append(Problem("E_DUPLICATE_NAME",
                                    f"process name '{name}' is used more than once, so the "
                                    f"startup script would start it twice", subject))
        else:
            seen[name] = index

        if not proc.get("path"):
            problems.append(Problem("E_PROCESS_PATH", "process has no path to an executable",
                                    subject))

        prio = proc.get("priority", None)
        if prio is None:
            problems.append(Problem("E_PRIORITY_MISSING",
                                    "no priority given; QNX would start it at the default "
                                    "rather than the priority you meant", subject))
        elif not isinstance(prio, int) or isinstance(prio, bool):
            problems.append(Problem("E_PRIORITY_TYPE", "priority must be an integer", subject))
        elif prio < PRIORITY_MIN or prio > PRIORITY_MAX:
            problems.append(Problem("E_PRIORITY_RANGE",
                                    f"priority {prio} is outside the {PRIORITY_MIN}.."
                                    f"{PRIORITY_MAX} range the OS provides", subject))
        elif prio > spec.unprivileged_max:
            problems.append(Problem(
                "E_PRIORITY_UNPRIVILEGED",
                f"priority {prio} is above the unprivileged ceiling of "
                f"{spec.unprivileged_max}; without procnto -P={prio} or a privileged "
                f"process the thread runs below the priority you asked for", subject))

        policy = proc.get("policy", "fifo")
        if policy not in VALID_POLICIES:
            problems.append(Problem("E_POLICY", f"unknown scheduling policy '{policy}'; "
                                    f"expected one of {', '.join(VALID_POLICIES)}", subject))
        elif policy == "other":
            problems.append(Problem("W_POLICY_OTHER",
                                    "SCHED_OTHER behaves as round-robin today and the docs "
                                    "say its behaviour may change; use rr or fifo instead",
                                    subject))

        part = proc.get("partition")
        if part:
            if part not in spec.partitions:
                problems.append(Problem("E_PARTITION_UNKNOWN",
                                        f"process joins partition '{part}', which the spec "
                                        f"does not define", subject))
        elif spec.partitions:
            problems.append(Problem("W_PARTITION_UNASSIGNED",
                                    "partitions are defined but this process joins none, so "
                                    "it runs in the system partition", subject))

        if proc.get("restart", False) and not proc.get("restart_command"):
            problems.append(Problem("E_RESTART_COMMAND",
                                    "restart is on but no restart_command is given, so the "
                                    "supervisor has nothing to run", subject))

    if spec.search_paths:
        for path in spec.search_paths:
            if not path.startswith("/"):
                problems.append(Problem("E_SEARCH_PATH",
                                        f"search path '{path}' is not absolute; the loader "
                                        f"resolves it relative to the image root", "search_paths"))

    return problems


def fatal(problems: list[Problem]) -> bool:
    return any(p.code.startswith("E_") for p in problems)


def render_buildfile(spec: Spec) -> str:
    lines = [
        f"# generated by qnxspec for target {spec.target}",
        f"[virtual={spec.target}]",
        f"[priority={spec.processes[0]['priority'] if spec.processes else 10}]",
        "",
    ]
    if spec.search_paths:
        lines.append("[+script] startup.sh=/proc/boot/startup.sh")
        lines.append("")
    for proc in spec.processes:
        attrs = []
        if proc.get("priority") is not None:
            attrs.append(f"prio={proc['priority']}")
        if proc.get("partition"):
            attrs.append(f"partition={proc['partition']}")
        attr_text = ("[" + " ".join(attrs) + "] ") if attrs else ""
        lines.append(f"{attr_text}{proc.get('path','')} {proc.get('name','')}.elf")
    lines.append("")
    lines.append("[+script] startup.sh")
    lines.append("#!/bin/sh")
    lines.append("# start processes in priority order so the important ones are up first")
    for proc in sorted(spec.processes, key=lambda p: -(p.get("priority") or 0)):
        args = " ".join(proc.get("args", []) or [])
        part = proc.get("partition")
        prefix = ""
        if part:
            budget = spec.partitions.get(part)
            prefix = f"# partition {part} ({budget}%)\n"
        lines.append(f"{prefix}{proc.get('path','')} {args}".rstrip())
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[1] not in ("check", "build"):
        print("usage: qnxspec check|build <spec.json> [--out DIR]", file=sys.stderr)
        return 2
    command = argv[1]
    rest = argv[2:]
    out_dir = "build"
    if "--out" in rest:
        index = rest.index("--out")
        out_dir = rest[index + 1]
        rest = rest[:index] + rest[index + 2:]
    if not rest:
        print("usage: qnxspec check|build <spec.json> [--out DIR]", file=sys.stderr)
        return 2
    spec_path = rest[0]

    with open(spec_path, encoding="utf-8") as handle:
        spec = parse_spec(json.load(handle))

    problems = validate(spec)
    for problem in problems:
        print(problem.render(), file=sys.stderr)
    if fatal(problems):
        print(f"refused: {sum(1 for p in problems if p.code.startswith('E_'))} error(s)",
              file=sys.stderr)
        return 1
    if command == "check":
        print(f"ok: {len(spec.processes)} process(es), "
              f"{len(spec.partitions)} partition(s)")
        return 0

    import os
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "buildfile"), "w", encoding="utf-8") as handle:
        handle.write(render_buildfile(spec))
    print(f"wrote {out_dir}/buildfile")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
