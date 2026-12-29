"""Run the local source CLI and retain a report only for local exits 0 or 1."""

import argparse
import os
from pathlib import Path
import re
import stat
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[2]
_NAME = re.compile(r"[a-z][a-z0-9-]{0,47}")
_RESERVED = frozenset(
    ["con", "prn", "aux", "nul"]
    + [f"{prefix}{number}" for prefix in ("com", "lpt") for number in range(10)]
)
_REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


class PreflightError(ValueError):
    """A safe, fixed diagnostic with no input path or copy."""


class Parser(argparse.ArgumentParser):
    def error(self, _message):
        raise PreflightError("Invalid preflight arguments. See --help.")


class UniqueOption(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        seen = getattr(namespace, "_seen_options", set())
        if self.dest in seen:
            parser.error("duplicate option")
        seen.add(self.dest)
        setattr(namespace, "_seen_options", seen)
        setattr(namespace, self.dest, values)


def arguments(argv):
    parser = Parser(description="Retain an offline StoreCopy report below a fresh runner temp directory.",
                    allow_abbrev=False)
    parser.add_argument("--mode", required=True, choices=("inline", "files"), action=UniqueOption)
    parser.add_argument("--input", required=True, action=UniqueOption, help="Explicit inline manifest or file map.")
    parser.add_argument("--runner-temp", required=True, action=UniqueOption, help="Existing trusted runner temporary directory.")
    parser.add_argument("--name", default="storecopy-preflight", action=UniqueOption, help="Fresh child directory ID.")
    parser.add_argument("--output", default="json", choices=("text", "json", "html"), action=UniqueOption)
    args = parser.parse_args(argv)
    if not args.input or not args.runner_temp:
        raise PreflightError("Invalid preflight arguments. See --help.")
    return args


def output_directory(raw_root, name):
    if _NAME.fullmatch(name) is None or name in _RESERVED:
        raise PreflightError("Report directory ID must be a portable lowercase ASCII name.")
    try:
        chosen = Path(raw_root)
        if not chosen.is_absolute():
            raise PreflightError("Runner temp must be an explicit absolute directory.")
        info = chosen.lstat()
        if (not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode)
                or getattr(info, "st_file_attributes", 0) & _REPARSE):
            raise PreflightError("Runner temp must be an existing ordinary directory.")
        root = chosen.resolve(strict=True)
        target = root / name
        # Do not retain reports within this source checkout or the caller's
        # working directory. Give the runner a separate, trusted temp root.
        for checkout in (ROOT, Path.cwd().resolve(strict=True)):
            if target.is_relative_to(checkout):
                raise PreflightError("Report directory must be outside source and caller directories.")
        try:
            target.lstat()
        except FileNotFoundError:
            pass
        else:
            raise PreflightError("Report directory already exists; choose a fresh ID.")
        return target
    except PreflightError:
        raise
    except (OSError, ValueError, RuntimeError):
        raise PreflightError("Could not verify the runner temp directory.") from None


def publish(target, output, payload):
    # The exact fixed target is created exclusively. A concurrent invocation
    # with the same ID, or a stale directory/file/link, cannot be overwritten.
    try:
        target.mkdir(mode=0o700)
    except OSError:
        raise PreflightError("Could not create a fresh report directory.") from None
    temporary = target / ".report.tmp"
    final = target / ("report." + {"text": "txt", "json": "json", "html": "html"}[output])
    try:
        with temporary.open("xb") as stream:
            if stream.write(payload) != len(payload):
                raise OSError("short report write")
        # Atomic publication within the fresh trusted directory. No final
        # filename exists until the entire report has been written and closed.
        temporary.replace(final)
    except (OSError, ValueError):
        # Only clean up our own temporary entry and fresh directory. A failed
        # cleanup cannot cause a partial final report to be uploaded by the gate.
        try:
            temporary.unlink(missing_ok=True)
            target.rmdir()
        except OSError:
            pass
        raise PreflightError("Could not retain the preflight report.") from None


def diagnostic(payload):
    # Do not retry a buffered write at interpreter shutdown when a diagnostic
    # pipe is already closed. A broken stderr must not change exit status 2.
    try:
        buffer = sys.stderr.buffer
        target = getattr(buffer, "raw", buffer)
        remaining = memoryview(payload)
        while remaining:
            written = target.write(remaining)
            if not written:
                break
            remaining = remaining[written:]
        target.flush()
    except (OSError, ValueError):
        pass


def run(argv=None):
    try:
        args = arguments(argv)
        target = output_directory(args.runner_temp, args.name)
        # Input paths are literal argv data, relative to the caller rather than
        # the source checkout. Do not resolve the leaf: the CLI owns link checks.
        source = Path(args.input).absolute()
        command = "check" if args.mode == "inline" else "check-files"
        child = subprocess.run(
            [sys.executable, "-B", "-m", "storecopy_doctor", command,
             "--output", args.output, "--", str(source)],
            cwd=ROOT, capture_output=True, timeout=120, check=False,
        )
        if child.returncode == 2:
            # The existing CLI owns validated, content-free diagnostics.
            diagnostic(child.stderr)
            return 2
        if child.returncode not in (0, 1) or not child.stdout or child.stderr:
            raise PreflightError("The local check did not produce a complete report.")
        publish(target, args.output, child.stdout)
        return child.returncode
    except PreflightError as exc:
        diagnostic((str(exc) + "\n").encode("utf-8"))
        return 2
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        diagnostic(b"Could not complete the local preflight.\n")
        return 2


if __name__ == "__main__":
    sys.exit(run())
