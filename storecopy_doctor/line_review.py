"""Content-free diagnostics for raw single-line CR/LF findings."""

from collections import Counter

from .parser import MAX_LOCALES
from .policy import _FIELDS


_MAX_ROWS = MAX_LOCALES * sum(
    rule.single_line for fields in _FIELDS.values() for rule in fields.values()
)
_ASSUMPTION = "remove_exactly_one_terminal_lf_or_crlf_only"


def _identity(row):
    return row["store"], row["locale"], row["field"]


def _break_pattern(text):
    cr = text.count("\r")
    lf = text.count("\n")
    crlf = text.count("\r\n")
    sequences = cr + lf - crlf
    if sequences < 1:
        raise ValueError("Expected a raw single-line finding.")
    remove = 0
    if sequences != 1:
        classification = "multiple_or_mixed"
    elif text.endswith("\r\n"):
        classification, remove = "single_terminal_crlf", 2
    elif text.endswith("\n"):
        classification, remove = "single_terminal_lf", 1
    elif text.endswith("\r"):
        classification = "single_terminal_cr"
    else:
        classification = "nonterminal_single"
    return cr, lf, crlf, sequences, classification, remove


def _projection(text, row, remove):
    if not remove:
        return None
    # Hypothetical removal of exactly one ASCII LF or CRLF terminator.
    # Both code points occupy one UTF-16 unit and one UTF-8 byte each.
    # No normalization, whitespace stripping (other than the existing blank
    # predicate), change of the original model, or projected finding/exit.
    blank = text[:-remove].strip() == ""
    metrics = {
        key: row[key] - remove for key in ("code_points", "utf16_units", "utf8_bytes")
    }
    measured = metrics[row["budget_unit"]]
    if blank:
        state = "blank_not_measured"
    elif measured > row["max"]:
        state = "over_local_budget"
    elif row["min"] is not None and measured < row["min"]:
        state = "under_local_budget"
    else:
        state = "within_local_budget"
    return {"removed_code_points": remove, "blank": blank,
            **metrics, "budget_state": state}


def build_line_review(manifest, report):
    """Inspect the same validated in-memory manifest and its raw check report.

    Only a single terminal LF/CRLF receives an optional budget-only what-if.
    Do not treat the projection as an alternative check or store decision.
    """
    affected = sorted({_identity(f) for f in report["findings"]
                       if f["code"] == "SINGLE_LINE_BREAK"})
    if len(affected) > _MAX_ROWS:
        raise ValueError("Single-line review row limit exceeded.")
    field_rows = {_identity(row): row for row in report["fields"]}
    rows = []
    for store, locale, field in affected:
        row = field_rows[(store, locale, field)]
        if not _FIELDS[store][field].single_line or not row["present"]:
            raise ValueError("Expected a present single-line field.")
        text = manifest["stores"][store]["listings"][locale][field]
        cr, lf, crlf, sequences, classification, remove = _break_pattern(text)
        rows.append({
            "store": store, "locale": locale, "field": field,
            "required": row["required"],
            "raw": {key: row[key] for key in ("blank", "code_points", "utf16_units", "utf8_bytes")},
            "budget": {"unit": row["budget_unit"], "min": row["min"], "max": row["max"]},
            "cr_count": cr, "lf_count": lf, "crlf_count": crlf,
            "line_break_sequences": sequences, "classification": classification,
            "projection": _projection(text, row, remove),
        })
    counts = Counter(f["code"] for f in report["findings"])
    projected = sum(row["projection"] is not None for row in rows)
    return {
        "schema_version": 1,
        "report_type": "single_line_break_review",
        "profile": report["profile"],
        "status": report["status"],
        "store_acceptance_checked": False,
        "projection_assumption": _ASSUMPTION,
        "summary": {
            "original_findings": report["summary"]["findings"],
            "affected_fields": len(rows),
            "projected_fields": projected,
            "without_projection": len(rows) - projected,
        },
        "original_finding_codes": [{"code": code, "count": counts[code]} for code in sorted(counts)],
        "rows": rows,
    }
