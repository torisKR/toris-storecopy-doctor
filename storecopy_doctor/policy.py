"""Pure local draft-copy checks for an already validated manifest.

The profile is a local estimate, not a store acceptance or eligibility check.
Counts are taken from raw Unicode scalar strings supplied by the parser.
"""

from dataclasses import dataclass
from typing import Optional


PROFILE = "storecopy-local-2026-12-29"


@dataclass(frozen=True)
class _Rule:
    required: bool
    budget_unit: str
    maximum: int
    minimum: Optional[int] = None
    single_line: bool = False


# Local draft checklist. No assumption about platform enablement, supported
# locales, store counters, submission readiness, SEO or policy approval.
_FIELDS = {
    "google_play": {
        "app_name": _Rule(True, "code_points", 30, single_line=True),
        "short_description": _Rule(True, "code_points", 80, single_line=True),
        "full_description": _Rule(True, "code_points", 4000),
    },
    "app_store": {
        "app_name": _Rule(True, "code_points", 30, minimum=2, single_line=True),
        "subtitle": _Rule(False, "code_points", 30, single_line=True),
        "description": _Rule(True, "code_points", 4000),
        # Apple's reference says bytes; other Apple guides say characters.
        # This profile deliberately uses a conservative local UTF-8 count.
        "keywords": _Rule(True, "utf8_bytes", 100, single_line=True),
        "promotional_text": _Rule(False, "code_points", 170),
        "whats_new": _Rule(False, "code_points", 4000),
    },
}


def _finding(code, store, locale, field, detail, peer_store=None, peer_locale=None):
    return {
        "code": code,
        "store": store,
        "locale": locale,
        "field": field,
        "detail": detail,
        "peer_store": peer_store,
        "peer_locale": peer_locale,
    }


def _finding_key(finding):
    return (
        finding["store"],
        finding["locale"],
        finding["field"] or "",
        finding["code"],
        finding["peer_store"] or "",
        finding["peer_locale"] or "",
    )


def _has_disallowed_control(text, single_line):
    # CR/LF are separately diagnosed for single-line fields. In multiline
    # fields CR, LF and TAB are allowed. Nothing else in C0/C1 is allowed.
    allowed = "\r\n" if single_line else "\r\n\t"
    return any(
        (ord(char) <= 31 or 127 <= ord(char) <= 159) and char not in allowed
        for char in text
    )


def _measure(store, locale, field, rule, required, listing, findings):
    present = field in listing
    blank = code_points = utf16_units = utf8_bytes = None
    if not present:
        if required:
            findings.append(_finding(
                "MISSING_FIELD", store, locale, field,
                "Required draft field is missing."
            ))
    else:
        text = listing[field]
        # Count raw scalar strings, without stripping, folding, or
        # normalizing. The parser rejects lone surrogates.
        blank = text.strip() == ""
        code_points = len(text)
        utf16_units = len(text.encode("utf-16-le")) // 2
        utf8_bytes = len(text.encode("utf-8"))

        if blank:
            if required:
                findings.append(_finding(
                    "BLANK_FIELD", store, locale, field,
                    "Required draft field is blank."
                ))
        else:
            measured = code_points if rule.budget_unit == "code_points" else utf8_bytes
            if measured > rule.maximum:
                findings.append(_finding(
                    "OVER_LIMIT", store, locale, field,
                    f"Local {rule.budget_unit} count {measured} exceeds maximum {rule.maximum}."
                ))
            if rule.minimum is not None and measured < rule.minimum:
                findings.append(_finding(
                    "UNDER_LIMIT", store, locale, field,
                    f"Local {rule.budget_unit} count {measured} is below minimum {rule.minimum}."
                ))

        # Hygiene is independent of the coverage and length checks, even
        # when the present value is blank or the field is optional.
        if rule.single_line and ("\r" in text or "\n" in text):
            findings.append(_finding(
                "SINGLE_LINE_BREAK", store, locale, field,
                "Single-line field contains CR or LF."
            ))
        if _has_disallowed_control(text, rule.single_line):
            findings.append(_finding(
                "CONTROL_CHARACTER", store, locale, field,
                "Field contains a disallowed control character."
            ))

    return {
        "store": store,
        "locale": locale,
        "field": field,
        "required": required,
        "present": present,
        "blank": blank,
        "code_points": code_points,
        "utf16_units": utf16_units,
        "utf8_bytes": utf8_bytes,
        "budget_unit": rule.budget_unit,
        "max": rule.maximum,
        "min": rule.minimum,
    }


def _required_for_listing(store, field, rule, config):
    """The one local required-field rule, shared by checks and handoff tasks."""
    return rule.required or (
        store == "app_store"
        and field == "whats_new"
        and config.get("release_type") == "update"
    )


def build_report(manifest: dict) -> dict:
    """Return a deterministic, content-free local report from validated input.

    This function does not read or write a filesystem, contact any service,
    mutate its input, or infer submission approval. Only an explicit
    name_pair requests exact raw app-name equality.
    """
    stores = manifest["stores"]
    fields = []
    findings = []
    for store in sorted(stores):
        config = stores[store]
        listings = config["listings"]
        for locale in sorted(config["required_locales"]):
            if locale not in listings:
                findings.append(_finding(
                    "MISSING_LOCALE", store, locale, None,
                    "Required locale listing is missing."
                ))
        # Additional supplied locales are drafts too: validate their
        # fields exactly as for the declared required locale labels.
        for locale in sorted(listings):
            listing = listings[locale]
            for field, rule in sorted(_FIELDS[store].items()):
                required = _required_for_listing(store, field, rule, config)
                fields.append(_measure(
                    store, locale, field, rule, required, listing, findings
                ))

    pairs = manifest.get("name_pairs", [])
    for pair in pairs:
        google_locale = pair["google_play"]
        apple_locale = pair["app_store"]
        google_name = stores["google_play"]["listings"].get(google_locale, {}).get("app_name")
        apple_name = stores["app_store"]["listings"].get(apple_locale, {}).get("app_name")
        # Coverage already handles absent/blank names. Do not turn a
        # single missing locale into a second (inferred) mismatch.
        if (google_name is not None and apple_name is not None
                and google_name.strip() != "" and apple_name.strip() != ""
                and google_name != apple_name):
            findings.append(_finding(
                "NAME_MISMATCH", "google_play", google_locale, "app_name",
                "Explicitly paired app names are not exactly equal.",
                "app_store", apple_locale,
            ))

    findings.sort(key=_finding_key)
    return {
        "schema_version": 1,
        "profile": PROFILE,
        "status": "findings" if findings else "clean",
        "counting": {
            "character_budget": "code_points",
            "keyword_budget": "utf8_bytes",
            "normalization": "none",
            "store_acceptance_checked": False,
        },
        "summary": {
            "stores": len(stores),
            "required_locales": sum(len(config["required_locales"]) for config in stores.values()),
            "listings": sum(len(config["listings"]) for config in stores.values()),
            "fields_measured": sum(row["present"] for row in fields),
            "name_pairs": len(pairs),
            "findings": len(findings),
        },
        "fields": fields,
        "findings": findings,
    }
