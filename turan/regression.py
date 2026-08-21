from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path


def _stop_test_tree(proc: subprocess.Popen | None) -> None:
    """Stop only descendants belonging to one isolated regression process."""
    if proc is None:
        return
    if os.name == "nt":
        # taskkill /T is scoped to the PID we just created. It cannot target the
        # user's normal browser unless that browser was spawned by this test.
        try:
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                shell=False,
            )
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        return

    try:
        import signal

        os.killpg(proc.pid, signal.SIGTERM)
        time.sleep(0.08)
        os.killpg(proc.pid, signal.SIGKILL)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _run_batch(
    project_home: Path,
    runtime_home: Path,
    modules: list[str],
    name: str,
    timeout: int,
) -> dict:
    """Run one test module/method set in a pristine interpreter."""
    runtime_home.mkdir(parents=True, exist_ok=True)
    log_dir = runtime_home / "regression_logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / f"{name}.log"

    isolated_home = (runtime_home / f"home_{name}").resolve()
    if isolated_home.exists():
        shutil.rmtree(isolated_home, ignore_errors=True)
    isolated_home.mkdir(parents=True, exist_ok=True)

    env = dict(os.environ)
    env["TURAN_HOME"] = str(isolated_home)
    env["PYTHONPATH"] = str(project_home) + (
        os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""
    )

    # Windows uses the proven in-process descendant cleanup before os._exit.
    # POSIX does not touch browser children from inside Playwright; the parent
    # reaps the dedicated process group after the test result has been flushed.
    windows_cleanup = ""
    if os.name == "nt":
        windows_cleanup = """
try:
    import psutil
    me = psutil.Process()
    children = me.children(recursive=True)
    for child in children:
        try:
            child.terminate()
        except Exception:
            pass
    _, alive = psutil.wait_procs(children, timeout=2.0)
    for child in alive:
        try:
            child.kill()
        except Exception:
            pass
except Exception:
    pass
"""

    runner_code = f"""
import os, sys, unittest
names = {modules!r}
suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromName(n) for n in names)
result = unittest.TextTestRunner(stream=sys.stdout, verbosity=2).run(suite)
sys.stdout.flush(); sys.stderr.flush()
{windows_cleanup}
os._exit(0 if result.wasSuccessful() else 1)
"""

    started = time.time()
    proc: subprocess.Popen | None = None
    timed_out = False
    returncode = -2
    try:
        with log_path.open("w", encoding="utf-8", errors="replace") as log:
            kwargs: dict = {
                "cwd": str(project_home),
                "env": env,
                "stdout": log,
                "stderr": subprocess.STDOUT,
                "text": True,
                "shell": False,
            }
            if os.name != "nt":
                kwargs["start_new_session"] = True
            elif hasattr(subprocess, "CREATE_NEW_PROCESS_GROUP"):
                kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP

            proc = subprocess.Popen([sys.executable, "-c", runner_code], **kwargs)
            try:
                returncode = proc.wait(timeout=max(30, int(timeout)))
            except subprocess.TimeoutExpired:
                timed_out = True
                _stop_test_tree(proc)
                try:
                    proc.wait(timeout=3)
                except Exception:
                    pass
            finally:
                # A successful unittest interpreter may os._exit while its
                # Chromium/Node helpers are still alive. They are isolated to
                # this test process/session and must not contaminate the next.
                if os.name != "nt":
                    _stop_test_tree(proc)

        output = log_path.read_text(encoding="utf-8", errors="replace")
        if timed_out:
            return {
                "file": name,
                "pass": False,
                "returncode": -1,
                "tests": 0,
                "seconds": round(time.time() - started, 2),
                "output": ("REGRESSION_TIMEOUT\n" + output)[-30000:],
            }

        match = re.search(r"Ran\s+(\d+)\s+tests?", output)
        tests = int(match.group(1)) if match else 0
        passed = (
            returncode == 0
            and tests > 0
            and re.search(r"(?m)^OK\s*$", output) is not None
        )
        return {
            "file": name,
            "pass": passed,
            "returncode": returncode,
            "tests": tests,
            "seconds": round(time.time() - started, 2),
            "output": output[-30000:],
        }
    except Exception as exc:
        _stop_test_tree(proc)
        output = (
            log_path.read_text(encoding="utf-8", errors="replace")
            if log_path.exists()
            else ""
        )
        return {
            "file": name,
            "pass": False,
            "returncode": -2,
            "tests": 0,
            "seconds": round(time.time() - started, 2),
            "output": (f"RUNNER_ERROR: {exc}\n" + output)[-30000:],
        }



def _run_portable_discovery(project_home: Path, runtime_home: Path, timeout: int) -> dict:
    """Run the full suite in one fresh interpreter on non-Windows hosts.

    The wrapper calls os._exit immediately after unittest flushes its summary,
    so optional Playwright threads cannot stall interpreter shutdown. Any
    browser helpers left in the dedicated session are then reaped by the parent.
    """
    runtime_home.mkdir(parents=True, exist_ok=True)
    log_dir = runtime_home / "regression_logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "portable_discovery.log"
    isolated_home = (runtime_home / "home_portable_discovery").resolve()
    if isolated_home.exists():
        shutil.rmtree(isolated_home, ignore_errors=True)
    isolated_home.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env["TURAN_HOME"] = str(isolated_home)
    env["PYTHONPATH"] = str(project_home) + (
        os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""
    )
    runner_code = r"""
import os, sys, unittest
suite = unittest.defaultTestLoader.discover('tests')
result = unittest.TextTestRunner(stream=sys.stdout, verbosity=1).run(suite)
sys.stdout.flush(); sys.stderr.flush()
os._exit(0 if result.wasSuccessful() else 1)
"""
    started = time.time()
    proc = None
    try:
        with log_path.open("w", encoding="utf-8", errors="replace") as log:
            proc = subprocess.Popen(
                [sys.executable, "-c", runner_code],
                cwd=str(project_home), env=env, stdout=log, stderr=subprocess.STDOUT,
                text=True, shell=False, start_new_session=True,
            )
            try:
                returncode = proc.wait(timeout=max(90, int(timeout)))
            except subprocess.TimeoutExpired:
                _stop_test_tree(proc)
                try: proc.wait(timeout=3)
                except Exception: pass
                output = log_path.read_text(encoding="utf-8", errors="replace")
                return {
                    "file": "portable_discovery", "pass": False, "returncode": -1,
                    "tests": 0, "seconds": round(time.time()-started, 2),
                    "output": ("REGRESSION_TIMEOUT\n" + output)[-30000:],
                }
            finally:
                _stop_test_tree(proc)
        output = log_path.read_text(encoding="utf-8", errors="replace")
        match = re.search(r"Ran\s+(\d+)\s+tests?", output)
        tests = int(match.group(1)) if match else 0
        passed = returncode == 0 and tests > 0 and re.search(r"(?m)^OK\s*$", output) is not None
        return {
            "file": "portable_discovery", "pass": passed, "returncode": returncode,
            "tests": tests, "seconds": round(time.time()-started, 2), "output": output[-30000:],
        }
    except Exception as exc:
        _stop_test_tree(proc)
        output = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
        return {
            "file": "portable_discovery", "pass": False, "returncode": -2,
            "tests": 0, "seconds": round(time.time()-started, 2),
            "output": (f"RUNNER_ERROR: {exc}\n" + output)[-30000:],
        }

def run_regression_suite(
    project_home: Path,
    *,
    runtime_home: Path,
    timeout_per_file: int = 180,
    workers: int = 1,
) -> dict:
    """Run every bundled test file in its own fresh interpreter.

    V23 intentionally uses the same isolation contract on Windows and package
    verification hosts. A browser/UIA/thread leak in one module cannot poison
    the next module or make a second regression run behave differently.
    """
    del workers  # serial isolation is deliberate and deterministic
    project_home = Path(project_home).resolve()
    runtime_home = Path(runtime_home).resolve()
    runtime_home.mkdir(parents=True, exist_ok=True)
    test_files = sorted((project_home / "tests").glob("test_*.py"))
    if not test_files:
        return {
            "pass": False,
            "tests": 0,
            "files": 0,
            "seconds": 0,
            "results": [],
            "failures": [{"file": "tests", "output": "No bundled tests found."}],
            "output": "No bundled tests found.",
        }

    started = time.time()
    ceiling = max(60, int(timeout_per_file))

    # Windows acceptance uses per-file isolation. Portable verification uses a
    # single fresh wrapper with a hard os._exit because Linux/macOS Playwright
    # helper lifecycles differ from Windows. Test coverage remains identical.
    if os.name != "nt":
        row = _run_portable_discovery(project_home, runtime_home, max(180, ceiling * 2))
        failures = [] if row.get("pass") else [row]
        output = f"portable_discovery: {'PASS' if row.get('pass') else 'FAIL'} - {row.get('tests',0)} tests / {row.get('seconds',0)}s"
        if failures:
            output += "\n\nFAILURE DETAILS:\n" + str(row.get("output") or "")[-12000:]
        return {
            "pass": bool(row.get("pass")), "tests": int(row.get("tests", 0) or 0),
            "files": len(test_files), "seconds": round(time.time()-started, 2),
            "results": [row], "failures": failures, "output": output[-30000:],
        }

    results: list[dict] = []
    for test_file in test_files:
        module = f"tests.{test_file.stem}"
        if module == "tests.test_workflow_guard":
            guard_methods = [
                "tests.test_workflow_guard.WorkflowGuardRegression.test_internet_scope_detection_is_explicit",
                "tests.test_workflow_guard.WorkflowGuardRegression.test_local_web_task_cannot_drift_into_browser_404_loop",
            ]
            for index, method in enumerate(guard_methods, 1):
                results.append(
                    _run_batch(
                        project_home,
                        runtime_home,
                        [method],
                        f"workflow_guard_{index}",
                        min(60, ceiling),
                    )
                )
            continue

        results.append(
            _run_batch(
                project_home,
                runtime_home,
                [module],
                test_file.stem,
                min(ceiling, 120),
            )
        )

    tests = sum(int(row.get("tests", 0) or 0) for row in results)
    failures = [row for row in results if not row.get("pass")]
    lines = [
        f"{row['file']}: {'PASS' if row['pass'] else 'FAIL'} - "
        f"{row['tests']} tests / {row['seconds']}s"
        for row in results
    ]
    if failures:
        lines.append(
            "\nFAILURE DETAILS:\n"
            + "\n\n".join(str(row.get("output") or "")[-9000:] for row in failures)
        )

    return {
        "pass": not failures and tests > 0,
        "tests": tests,
        "files": len(test_files),
        "seconds": round(time.time() - started, 2),
        "results": results,
        "failures": failures,
        "output": "\n".join(lines)[-30000:],
    }
