"""Verification helper for Tether.

Why run pytest inside the harness instead of trusting the model's "done"?
Models routinely claim a fix works without running tests or after misreading output.
Running pytest in the harness turns test failures into grounded feedback.
"""

import subprocess
import sys


def run_pytest(workspace, timeout=30):
    """Run pytest inside workspace and return (passed: bool, output: str)."""
    cmd = [sys.executable, "-B", "-m", "pytest", "-q"]
    try:
        proc = subprocess.run(
            cmd,
            cwd=workspace,
            capture_output=True,
            text=True,
            timeout=timeout,
            shell=False,
        )
    except subprocess.TimeoutExpired:
        return False, "ERROR: pytest timed out after 30 seconds."
    except Exception as err:
        return False, f"ERROR: Failed to run pytest: {err}"

    parts = []
    if proc.stdout:
        parts.append(proc.stdout.rstrip())
    if proc.stderr:
        parts.append(proc.stderr.rstrip())
    output = "\n".join(parts).strip() or "(no pytest output)"

    return proc.returncode == 0, output
