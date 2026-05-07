"""subprocess wrapper for osascript / pbcopy / pbpaste / open / say etc.

Always uses subprocess.run with a finite timeout to prevent hanging
tools (e.g. an osascript that triggers a TCC permission dialog and
blocks pending user interaction).
"""

from __future__ import annotations

import subprocess


def run_subprocess(
    argv: list[str],
    *,
    input_text: str | None = None,
    timeout: float = 10.0,
) -> str:
    """Run a command, return stdout (newline-stripped). Raise RuntimeError
    on non-zero exit or timeout.

    Args:
        argv: command + args
        input_text: optional UTF-8 text passed as stdin
        timeout: max seconds before SIGTERMing the child (default 10s)

    The error message includes stderr if non-empty, else stdout, so
    on-call engineers always see why a command failed.
    """
    try:
        result = subprocess.run(
            argv,
            input=input_text,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError(
            f"command timed out after {timeout}s: {' '.join(argv)}")

    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip() or "(no output)"
        raise RuntimeError(
            f"command failed (exit {result.returncode}): {detail}")

    return result.stdout.rstrip("\n")
