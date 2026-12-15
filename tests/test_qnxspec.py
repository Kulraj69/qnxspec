import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import qnxspec  # noqa: E402


def spec(**overrides):
    base = {
        "target": "aarch64le",
        "unprivileged_max": 63,
        "partitions": {"system": 70, "realtime": 30},
        "processes": [
            {"name": "logger", "path": "/proc/boot/logger", "priority": 10,
             "policy": "fifo", "partition": "system"},
            {"name": "control", "path": "/proc/boot/control", "priority": 40,
             "policy": "rr", "partition": "realtime"},
        ],
        "search_paths": ["/proc/boot", "/usr/lib"],
    }
    base.update(overrides)
    return base


def codes(problems):
    return sorted({p.code for p in problems})


class ValidationTests(unittest.TestCase):
    def test_clean_spec_has_no_errors(self):
        problems = qnxspec.validate(qnxspec.parse_spec(spec()))
        self.assertEqual([p for p in problems if p.code.startswith("E_")], [])

    def test_priority_above_os_maximum_is_refused(self):
        bad = spec(processes=[{"name": "a", "path": "/a", "priority": 300}])
        self.assertIn("E_PRIORITY_RANGE", codes(qnxspec.validate(qnxspec.parse_spec(bad))))

    def test_priority_zero_is_refused(self):
        bad = spec(processes=[{"name": "a", "path": "/a", "priority": 0}])
        self.assertIn("E_PRIORITY_RANGE", codes(qnxspec.validate(qnxspec.parse_spec(bad))))

    def test_priority_above_unprivileged_ceiling_is_refused(self):
        bad = spec(processes=[{"name": "a", "path": "/a", "priority": 90}])
        self.assertIn("E_PRIORITY_UNPRIVILEGED",
                      codes(qnxspec.validate(qnxspec.parse_spec(bad))))

    def test_raised_ceiling_allows_the_same_priority(self):
        good = spec(unprivileged_max=200,
                    processes=[{"name": "a", "path": "/a", "priority": 90}])
        self.assertEqual([p for p in qnxspec.validate(qnxspec.parse_spec(good))
                          if p.code.startswith("E_")], [])

    def test_partition_budgets_cannot_exceed_one_hundred_percent(self):
        bad = spec(partitions={"system": 70, "realtime": 40},
                   processes=[{"name": "a", "path": "/a", "priority": 10,
                               "partition": "system"}])
        self.assertIn("E_PARTITION_TOTAL", codes(qnxspec.validate(qnxspec.parse_spec(bad))))

    def test_process_in_undefined_partition_is_refused(self):
        bad = spec(processes=[{"name": "a", "path": "/a", "priority": 10,
                               "partition": "ghost"}])
        self.assertIn("E_PARTITION_UNKNOWN", codes(qnxspec.validate(qnxspec.parse_spec(bad))))

    def test_duplicate_process_names_are_refused(self):
        bad = spec(processes=[
            {"name": "dup", "path": "/a", "priority": 10},
            {"name": "dup", "path": "/b", "priority": 11},
        ])
        self.assertIn("E_DUPLICATE_NAME", codes(qnxspec.validate(qnxspec.parse_spec(bad))))

    def test_missing_priority_is_refused(self):
        bad = spec(processes=[{"name": "a", "path": "/a"}])
        self.assertIn("E_PRIORITY_MISSING", codes(qnxspec.validate(qnxspec.parse_spec(bad))))

    def test_sched_other_is_a_warning_not_an_error(self):
        warn = spec(processes=[{"name": "a", "path": "/a", "priority": 10,
                                "policy": "other"}])
        problems = qnxspec.validate(qnxspec.parse_spec(warn))
        self.assertIn("W_POLICY_OTHER", codes(problems))
        self.assertFalse(qnxspec.fatal(problems))

    def test_relative_search_path_is_refused(self):
        bad = spec(search_paths=["lib"])
        self.assertIn("E_SEARCH_PATH", codes(qnxspec.validate(qnxspec.parse_spec(bad))))

    def test_restart_without_command_is_refused(self):
        bad = spec(processes=[{"name": "a", "path": "/a", "priority": 10, "restart": True}])
        self.assertIn("E_RESTART_COMMAND", codes(qnxspec.validate(qnxspec.parse_spec(bad))))


class RenderingTests(unittest.TestCase):
    def test_buildfile_declares_target_and_priorities(self):
        rendered = qnxspec.render_buildfile(qnxspec.parse_spec(spec()))
        self.assertIn("[virtual=aarch64le]", rendered)
        self.assertIn("prio=40", rendered)
        self.assertIn("partition=realtime", rendered)

    def test_startup_script_starts_highest_priority_first(self):
        rendered = qnxspec.render_buildfile(qnxspec.parse_spec(spec()))
        script = rendered.split("\n[+script] startup.sh\n", 1)[1]
        control = script.index("/proc/boot/control")
        logger = script.index("/proc/boot/logger")
        self.assertLess(control, logger)


class CliTests(unittest.TestCase):
    def run_cli(self, payload, *args):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "spec.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(payload, handle)
            return subprocess.run(
                [sys.executable, os.path.join(ROOT, "qnxspec.py"), *args, path],
                capture_output=True, text=True, cwd=tmp)

    def test_cli_refuses_a_bad_spec(self):
        result = self.run_cli(spec(processes=[{"name": "a", "path": "/a", "priority": 300}]),
                              "check")
        self.assertEqual(result.returncode, 1)
        self.assertIn("E_PRIORITY_RANGE", result.stderr)

    def test_cli_writes_a_buildfile(self):
        result = self.run_cli(spec(), "build", "--out", "out")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("wrote out/buildfile", result.stdout)


if __name__ == "__main__":
    unittest.main()
