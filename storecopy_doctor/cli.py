"""Offline command-line interface; never echo draft copy or input paths."""

import csv
import io
import json
import re
import sys
from pathlib import Path

from . import __version__


HELP = """StoreCopy Doctor: local marketplace copy draft checks

Usage:
  python -B -m storecopy_doctor check PATH [--output text|json]
  python -B -m storecopy_doctor check PATH --output html
  python -B -m storecopy_doctor check PATH --output line-review-json
  python -B -m storecopy_doctor compare BEFORE AFTER [--output text|json]
  python -B -m storecopy_doctor check-files CONFIG [--output text|json|html]
  python -B -m storecopy_doctor check-files CONFIG --output line-review-json
  python -B -m storecopy_doctor compare-files BEFORE AFTER [--output text|json]
  python -B -m storecopy_doctor plan-fastlane CONFIG
  python -B -m storecopy_doctor check-android-release-notes CONFIG [--output text|json]
  python -B -m storecopy_doctor check-batch CONFIG [--output text|json]
  python -B -m storecopy_doctor compare-batch BEFORE AFTER [--output text|json]
  python -B -m storecopy_doctor plan-handoff PATH --mode inline|files [--output text|json]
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
Compare accepts two manifest paths with the same local check scope;
exit 0/1 reflects AFTER local findings, not equality or store approval.
HTML output is only available for check and check-files.
Check-files reads a separate explicit JSON configuration of relative text
files below its parent directory; no discovery or normalization.
Compare-files compares two of these explicit file configurations using
the same local comparison scope and after-status exit codes as compare.
Compare and compare-files optionally accept --fail-on after|new-or-worsened.
The opt-in gate detects new finding identities, worsening retained measured
limits and changed unscored details. Existing findings remain visible;
a non-triggered gate does not mean the after draft is clean or approved.
Check and check-files also support --output csv for metadata-only spreadsheet
review (summary, field and finding rows; no copy, paths or free-text details).
Check and check-files also support --output line-review-json to distinguish
single terminal LF/CRLF from other CR/LF patterns in raw single-line fields.
A terminal-removal projection is hypothetical budget metadata only; original
findings and exit codes are unchanged. No copy or files are modified.
Plan-fastlane emits a JSON file map for explicit local metadata roots and
required locale labels without reading text. Exit 0 means plan creation only;
run check-files separately. No Fastlane execution or effective metadata inference.
Check-android-release-notes checks explicit locale coverage for one version code,
with optional default fallback. Local raw budget only; no store or Fastlane run.
Check-batch summarizes 1 to 8 explicit local drafts. Exit 1 means any draft
has local findings; invalid input in any draft produces no batch summary.
Compare-batch pairs explicit draft IDs with the same local scope per draft.
The optional --fail-on after|new-or-worsened gate triggers if any pair triggers.
After findings remain visible even when the regression gate does not trigger.
Plan-handoff expands missing/blank required field slots into local tasks;
original finding counts and exit status remain authoritative. Specify inline
or files mode; task presence is not store readiness.
"""


class UsageError(ValueError):
    """Invalid command arguments (do not retain the supplied arguments)."""


def parse_arguments(argv):
    args = list(argv)
    if args in (["--help"], ["-h"], ["check", "--help"], ["check", "-h"],
                ["compare", "--help"], ["compare", "-h"],
                ["check-files", "--help"], ["check-files", "-h"],
                ["compare-files", "--help"], ["compare-files", "-h"],
                ["plan-fastlane", "--help"], ["plan-fastlane", "-h"],
                ["check-batch", "--help"], ["check-batch", "-h"],
                ["compare-batch", "--help"], ["compare-batch", "-h"],
                ["plan-handoff", "--help"], ["plan-handoff", "-h"],
                ["check-android-release-notes", "--help"], ["check-android-release-notes", "-h"]):
        return "help", None, None, None
    if args == ["--version"]:
        return "version", None, None, None
    if args and args[0] == "plan-handoff":
        return parse_handoff_arguments(args)
    if args and args[0] == "plan-fastlane":
        paths = args[1:]
        literal = bool(paths and paths[0] == "--")
        if literal:
            paths = paths[1:]
        if len(paths) != 1 or not paths[0] or (not literal and paths[0].startswith("-")):
            raise UsageError()
        return "plan-fastlane", Path(paths[0]), None, None
    if not args or args[0] not in ("check", "compare", "check-files", "compare-files", "check-batch",
                                   "compare-batch", "check-android-release-notes"):
        raise UsageError()
    if args[0] in ("compare", "compare-files", "compare-batch"):
        return parse_compare_arguments(args)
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
            formats = (("text", "json") if args[0] in ("check-batch", "check-android-release-notes") else
                       ("text", "json", "html", "csv", "line-review-json"))
            if output not in formats:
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
    return args[0], path, output or "text", None


def parse_handoff_arguments(args):
    path = mode = output = None
    literal = False
    index = 1
    while index < len(args):
        token = args[index]
        if not literal and token == "--":
            literal = True
        elif not literal and (token == "--mode" or token.startswith("--mode=")
                              or token == "--output" or token.startswith("--output=")):
            option, separator, value = token.partition("=")
            if not separator:
                index += 1
                if index == len(args):
                    raise UsageError()
                value = args[index]
            if option == "--mode":
                if mode is not None or value not in ("inline", "files"):
                    raise UsageError()
                mode = value
            else:
                if output is not None or value not in ("text", "json"):
                    raise UsageError()
                output = value
        elif not literal and token.startswith("-"):
            raise UsageError()
        elif path is not None or not token:
            raise UsageError()
        else:
            path = Path(token)
        index += 1
    if path is None or mode is None:
        raise UsageError()
    return "plan-handoff", path, output or "text", mode


def parse_compare_arguments(args):
    paths = []
    output = fail_on = None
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
            if output not in ("text", "json"):
                raise UsageError()
        elif not literal and (token == "--fail-on" or token.startswith("--fail-on=")):
            if fail_on is not None:
                raise UsageError()
            if token == "--fail-on":
                index += 1
                if index == len(args):
                    raise UsageError()
                fail_on = args[index]
            else:
                fail_on = token.split("=", 1)[1]
            if fail_on not in ("after", "new-or-worsened"):
                raise UsageError()
        elif not literal and token.startswith("-"):
            raise UsageError()
        elif len(paths) == 2 or not token:
            raise UsageError()
        else:
            paths.append(Path(token))
        index += 1
    if len(paths) != 2:
        raise UsageError()
    return args[0], tuple(paths), output or "text", fail_on or "after"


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


# A fixed, metadata-only table. All permitted string cells begin with an
# ASCII letter and contain only identifier characters. Do not expose diagnostic
# prose or draft content, and do not rely on CSV quoting to neutralize formulas.
_CSV_HEADER = (
    "record_type", "csv_schema_version", "report_schema_version", "profile", "status",
    "store_acceptance_checked", "store", "locale", "field", "peer_store", "peer_locale",
    "field_state", "required", "present", "blank", "code_points", "utf16_units",
    "utf8_bytes", "budget_unit", "min", "max", "finding_code",
    "stores", "required_locales", "listings", "fields_measured", "name_pairs", "findings",
)
_CSV_TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9_.-]*", flags=re.ASCII)
_CSV_FIELD_COLUMNS = ("required", "present", "blank", "code_points", "utf16_units",
                      "utf8_bytes", "budget_unit", "min", "max")


def _csv_cell(value):
    if value is None:
        return ""
    if type(value) is bool:
        return "true" if value else "false"
    if type(value) is int and value >= 0:
        return str(value)
    if type(value) is str and _CSV_TOKEN.fullmatch(value) is not None:
        return value
    # Fail closed on an unexpected future value rather than transform it or
    # emit a potentially interpreted spreadsheet cell.
    raise ValueError("unsupported metadata-only CSV cell")


def _csv_field(row):
    state = "absent" if not row["present"] else "blank" if row["blank"] else "present"
    return {"field_state": state, **{name: row[name] for name in _CSV_FIELD_COLUMNS}}


def render_csv(report):
    """Render a single-draft, content-free spreadsheet triage table."""
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=_CSV_HEADER, lineterminator="\n")
    writer.writeheader()
    common = {
        "csv_schema_version": 1,
        "report_schema_version": report["schema_version"],
        "profile": report["profile"],
        "status": report["status"],
        "store_acceptance_checked": report["counting"]["store_acceptance_checked"],
    }

    def write(kind, values):
        row = {"record_type": kind, **common, **values}
        writer.writerow({key: _csv_cell(value) for key, value in row.items()})

    write("summary", report["summary"])
    fields = {}
    for row in report["fields"]:
        location = {name: row[name] for name in ("store", "locale", "field")}
        measurements = _csv_field(row)
        fields[(row["store"], row["locale"], row["field"])] = measurements
        write("field", {**location, **measurements})
    for finding in report["findings"]:
        location = {name: finding[name] for name in
                    ("store", "locale", "field", "peer_store", "peer_locale")}
        if finding["field"] is None:
            if finding["code"] != "MISSING_LOCALE":
                raise ValueError("unsupported whole-listing CSV finding")
            measurements = {"field_state": "listing_missing"}
        else:
            measurements = fields[(finding["store"], finding["locale"], finding["field"])]
        write("finding", {**location, **measurements, "finding_code": finding["code"]})
    return output.getvalue()


def main(argv=None):
    try:
        command, path, output, fail_on = parse_arguments(sys.argv[1:] if argv is None else argv)
    except UsageError:
        return error("Invalid arguments. See --help.")
    if command == "help":
        payload, status = HELP.encode("utf-8"), 0
    elif command == "version":
        payload, status = (__version__ + "\n").encode("ascii"), 0
    elif command == "plan-handoff":
        from .handoff import plan_handoff, render_handoff_text
        from .parser import ManifestError, load_manifest

        mode = fail_on  # Explicit handoff mode occupies the command-specific slot.
        try:
            loader = load_manifest
            if mode == "files":
                from .file_adapter import load_file_manifest

                loader = load_file_manifest
            report = plan_handoff(loader(path))
            if output == "json":
                payload = (json.dumps(report, ensure_ascii=True, indent=2, allow_nan=False)
                           + "\n").encode("ascii")
            else:
                payload = render_handoff_text(report).encode("utf-8")
            status = 1 if report["status"] == "findings" else 0
        except ManifestError as exc:
            return error(f"Invalid handoff input: {exc}")
        except Exception:
            return error("Could not prepare the local handoff.")
    elif command == "compare-batch":
        from .batch_compare import compare_batch, render_batch_comparison_text
        from .parser import ManifestError

        try:
            report = compare_batch(path[0], path[1], fail_on)
            if output == "json":
                payload = (json.dumps(report, ensure_ascii=True, indent=2, allow_nan=False)
                           + "\n").encode("ascii")
            else:
                payload = render_batch_comparison_text(report).encode("ascii")
            status = report["gate"]["exit_code"]
        except ManifestError as exc:
            return error(f"Invalid batch comparison: {exc}")
        except Exception:
            return error("Could not prepare the local batch comparison.")
    elif command == "check-batch":
        from .batch import check_batch, render_batch_text
        from .parser import ManifestError

        try:
            report = check_batch(path)
            if output == "json":
                payload = (json.dumps(report, ensure_ascii=True, indent=2, allow_nan=False)
                           + "\n").encode("ascii")
            else:
                payload = render_batch_text(report).encode("ascii")
            status = 1 if report["status"] == "findings" else 0
        except ManifestError as exc:
            return error(f"Invalid batch: {exc}")
        except Exception:
            return error("Could not prepare the local batch report.")
    elif command == "check-android-release-notes":
        from .android_release_notes import check_release_notes, render_release_notes_text
        from .parser import ManifestError

        try:
            report = check_release_notes(path)
            if output == "json":
                payload = (json.dumps(report, ensure_ascii=True, indent=2, allow_nan=False)
                           + "\n").encode("ascii")
            else:
                payload = render_release_notes_text(report).encode("ascii")
            status = 1 if report["findings"] else 0
        except ManifestError as exc:
            return error(f"Invalid Android release-note input: {exc}")
        except Exception:
            return error("Could not prepare the local Android release-note report.")
    elif command == "plan-fastlane":
        from .fastlane_plan import plan_fastlane
        from .parser import ManifestError

        try:
            mapped = plan_fastlane(path)
            payload = (json.dumps(mapped, ensure_ascii=True, indent=2, sort_keys=True,
                                  allow_nan=False) + "\n").encode("ascii")
            status = 0
        except ManifestError as exc:
            return error(f"Invalid Fastlane plan: {exc}")
        except Exception:
            return error("Could not prepare the local file map.")
    elif command in ("compare", "compare-files"):
        from .compare import ScopeError, compare_manifests, render_comparison_text, with_regression_gate
        from .parser import ManifestError, load_manifest

        loader = load_manifest
        input_label = "manifest"
        if command == "compare-files":
            from .file_adapter import load_file_manifest

            loader = load_file_manifest
            input_label = "file configuration"

        try:
            before = loader(path[0])
        except ManifestError as exc:
            return error(f"Invalid before {input_label}: {exc}")
        except Exception:
            return error(f"Could not read the before {input_label}.")
        try:
            after = loader(path[1])
        except ManifestError as exc:
            return error(f"Invalid after {input_label}: {exc}")
        except Exception:
            return error(f"Could not read the after {input_label}.")
        try:
            report = compare_manifests(before, after)
            if fail_on == "new-or-worsened":
                report = with_regression_gate(report)
            if output == "json":
                payload = (json.dumps(report, ensure_ascii=True, indent=2, allow_nan=False)
                           + "\n").encode("ascii")
            else:
                payload = render_comparison_text(report).encode("utf-8")
            status = 1 if report["status"] == "findings" else 0
            if fail_on == "new-or-worsened":
                status = report["gate"]["exit_code"]
        except ScopeError as exc:
            return error(f"Invalid comparison: {exc}")
        except Exception:
            return error("Could not prepare the local comparison.")
    else:
        # The parser owns bounded input access and reports only safe details.
        from .parser import ManifestError, load_manifest
        from .policy import build_report

        try:
            if command == "check-files":
                from .file_adapter import load_file_manifest

                manifest = load_file_manifest(path)
            else:
                manifest = load_manifest(path)
            report = build_report(manifest)
            if output == "json":
                payload = (json.dumps(report, ensure_ascii=True, indent=2, allow_nan=False)
                           + "\n").encode("ascii")
            elif output == "html":
                from .html_report import render_html

                payload = render_html(report).encode("utf-8")
            elif output == "csv":
                payload = render_csv(report).encode("ascii")
            elif output == "line-review-json":
                from .line_review import build_line_review

                review = build_line_review(manifest, report)
                payload = (json.dumps(review, ensure_ascii=True, indent=2, allow_nan=False)
                           + "\n").encode("ascii")
            else:
                payload = render_text(report).encode("utf-8")
            status = 1 if report["findings"] else 0
        except ManifestError as exc:
            prefix = "Invalid file configuration" if command == "check-files" else "Invalid manifest"
            return error(f"{prefix}: {exc}")
        except Exception:
            # Do not expose OS paths, draft text, or intermediate structures
            # even if an unexpected report preparation failure occurs.
            return error("Could not prepare the local report.")
    try:
        write_bytes(sys.stdout, payload)
    except (OSError, ValueError):
        return error("Could not write output.")
    return status
