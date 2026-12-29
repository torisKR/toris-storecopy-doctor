"""Offline command-line interface; never echo draft copy or input paths."""

import json
import sys
from pathlib import Path

from . import __version__


HELP = """StoreCopy Doctor: local marketplace copy draft checks

Usage:
  python -B -m storecopy_doctor check PATH [--output text|json]
  python -B -m storecopy_doctor check PATH --output html
  python -B -m storecopy_doctor --help
  python -B -m storecopy_doctor --version

PATH identifies one explicit schema-versioned UTF-8 JSON manifest.
The default output is text. Use --output json for machine-readable results
or --output html for a self-contained offline report.
Use -- before a literal dash-leading path (or supply its relative path).

Exit 0: no local findings; 1: local findings; 2: invalid input or output error.
No uploads, network requests, store eligibility or acceptance checks.
Character budgets use local raw Unicode code-point counts; App Store
keywords use a conservative UTF-8 byte budget. No normalization.
"""


class UsageError(ValueError):
    """Invalid command arguments (do not retain the supplied arguments)."""


def parse_arguments(argv):
    args = list(argv)
    if args in (["--help"], ["-h"], ["check", "--help"], ["check", "-h"]):
        return "help", None, None
    if args == ["--version"]:
        return "version", None, None
    if not args or args[0] != "check":
        raise UsageError()
    path = output = None
    literal = False
    index = 1
    while index < len(args):
        token = args[index]
        if not literal and token == "--":
            literal = True
        elif not literal and (token == "--output" or token.startswith("--output=")):
            if output is not None:
                raise UsageError()
            if token == "--output":
                index += 1
                if index == len(args):
                    raise UsageError()
                output = args[index]
            else:
                output = token.split("=", 1)[1]
            if output not in ("text", "json", "html"):
                raise UsageError()
        elif not literal and token.startswith("-"):
            raise UsageError()
        elif path is not None or not token:
            raise UsageError()
        else:
            path = Path(token)
        index += 1
    if path is None:
        raise UsageError()
    return "check", path, output or "text"


def write_bytes(stream, payload):
    """Write binary LF bytes directly; no second buffered shutdown write."""
    buffer = stream.buffer
    target = getattr(buffer, "raw", buffer)
    remaining = memoryview(payload)
    while remaining:
        written = target.write(remaining)
        if not written:
            raise OSError("short output write")
        remaining = remaining[written:]
    target.flush()


def error(message):
    try:
        write_bytes(sys.stderr, (message + "\n").encode("utf-8"))
    except (OSError, ValueError):
        # A closed stderr must not turn an input/output error into traceback.
        pass
    return 2


def render_text(report):
    summary = report["summary"]
    status = (
        "clean (no local findings)" if report["status"] == "clean"
        else "findings (review local draft)"
    )
    lines = [
        "StoreCopy Doctor | local copy draft check",
        f"Profile: {report['profile']}",
        f"Status: {status}.",
        "Store acceptance checked: no. This is not a store approval or eligibility check.",
        "Counting: raw Unicode code points; App Store keywords use a local UTF-8 byte budget.",
        "UTF-16 units and UTF-8 bytes are shown for context. No normalization.",
        "",
        "Summary:",
        f"  Configured stores: {summary['stores']}",
        f"  Required locale labels: {summary['required_locales']}",
        f"  Supplied listings: {summary['listings']}",
        f"  Present fields measured: {summary['fields_measured']}",
        f"  Explicit name pairs: {summary['name_pairs']}",
        f"  Local findings: {summary['findings']}",
        "",
        "Field measurements (copy text omitted):",
    ]
    for row in report["fields"]:
        location = f"{row['store']} / {row['locale']} / {row['field']}"
        unit = "code points" if row["budget_unit"] == "code_points" else "UTF-8 bytes"
        budget = (
            f"{row['min']}..{row['max']} {unit}" if row["min"] is not None
            else f"up to {row['max']} {unit}"
        )
        requirement = "required" if row["required"] else "optional"
        if not row["present"]:
            measurement = "absent (not measured)"
        else:
            state = "blank" if row["blank"] else "present"
            measurement = (
                f"{state}, {row['code_points']} code points; "
                f"{row['utf16_units']} UTF-16 units; {row['utf8_bytes']} UTF-8 bytes"
            )
        lines.append(f"  {location}: {requirement}, {measurement}; local budget {budget}.")
    if not report["fields"]:
        lines.append("  No supplied listing fields.")
    lines.extend(("", "Local findings:"))
    for finding in report["findings"]:
        location = f"{finding['store']} / {finding['locale']}"
        if finding["field"] is not None:
            location += f" / {finding['field']}"
        if finding["peer_store"] is not None:
            location += f" (peer: {finding['peer_store']} / {finding['peer_locale']})"
        lines.append(f"  [{finding['code']}] {location}: {finding['detail']}")
    if not report["findings"]:
        lines.append("  None in these local checks.")
    lines.extend(("", "Read-only local check; verify the actual store console separately."))
    return "\n".join(lines) + "\n"


def main(argv=None):
    try:
        command, path, output = parse_arguments(sys.argv[1:] if argv is None else argv)
    except UsageError:
        return error("Invalid arguments. See --help.")
    if command == "help":
        payload, status = HELP.encode("utf-8"), 0
    elif command == "version":
        payload, status = (__version__ + "\n").encode("ascii"), 0
    else:
        # The parser owns bounded input access and reports only safe details.
        from .parser import ManifestError, load_manifest
        from .policy import build_report

        try:
            report = build_report(load_manifest(path))
            if output == "json":
                payload = (json.dumps(report, ensure_ascii=True, indent=2, allow_nan=False)
                           + "\n").encode("ascii")
            elif output == "html":
                from .html_report import render_html

                payload = render_html(report).encode("utf-8")
            else:
                payload = render_text(report).encode("utf-8")
            status = 1 if report["findings"] else 0
        except ManifestError as exc:
            return error(f"Invalid manifest: {exc}")
        except Exception:
            # Do not expose OS paths, draft text, or intermediate structures
            # even if an unexpected report preparation failure occurs.
            return error("Could not prepare the local report.")
    try:
        write_bytes(sys.stdout, payload)
    except (OSError, ValueError):
        return error("Could not write output.")
    return status
