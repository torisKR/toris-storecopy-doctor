"""Read and validate one explicitly supplied, size-bounded store copy draft."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import stat

MAX_INPUT_BYTES = 4 * 1024 * 1024
MAX_TEXT_CODE_POINTS = 64_000
MAX_LOCALES = 64
MAX_NAME_PAIRS = 64

_LOCALE = re.compile(r"[a-z]{2,3}(?:-[A-Z][a-z]{3})?(?:-(?:[A-Z]{2}|[0-9]{3}))?")
_STORE_FIELDS = {
    "google_play": frozenset({"app_name", "short_description", "full_description"}),
    "app_store": frozenset(
        {"app_name", "subtitle", "description", "keywords", "promotional_text", "whats_new"}
    ),
}
_REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


class ManifestError(ValueError):
    """The explicit input is unreadable or outside the supported draft schema."""


def _regular(info: os.stat_result) -> bool:
    return stat.S_ISREG(info.st_mode) and not (
        getattr(info, "st_file_attributes", 0) & _REPARSE_POINT
    )


def _read(path: Path) -> bytes:
    # Reject non-regular and linked leaves before opening (notably a FIFO that
    # could otherwise wait for a producer). This is an explicit local input
    # under trusted, quiescent parent directories; it is not a path sandbox.
    fd = None
    try:
        path = Path(path)
        info = path.lstat()
        if not _regular(info):
            raise ManifestError("manifest must be a regular file, not a link or reparse point")
        if info.st_size > MAX_INPUT_BYTES:
            raise ManifestError("manifest exceeds the 4 MiB input limit")

        # O_NOFOLLOW and O_NONBLOCK where available, plus fstat, also avoid
        # opening a newly substituted linked leaf or waiting on a FIFO. We do
        # not promise race-proof handling of a changing parent directory.
        flags = (
            os.O_RDONLY
            | getattr(os, "O_BINARY", 0)
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_NONBLOCK", 0)
        )
        fd = os.open(path, flags)
        opened = os.fstat(fd)
        if not _regular(opened):
            raise ManifestError("manifest must be a regular file, not a link or reparse point")
        if opened.st_size > MAX_INPUT_BYTES:
            raise ManifestError("manifest exceeds the 4 MiB input limit")
        with os.fdopen(fd, "rb") as stream:
            fd = None  # The stream owns the descriptor from here.
            raw = stream.read(MAX_INPUT_BYTES + 1)
    except ManifestError:
        raise
    except (OSError, ValueError, TypeError):
        # Do not expose OS diagnostics, a supplied path, or source contents.
        raise ManifestError("could not read manifest file") from None
    finally:
        if fd is not None:
            os.close(fd)
    if len(raw) > MAX_INPUT_BYTES:
        raise ManifestError("manifest exceeds the 4 MiB input limit")
    return raw


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ManifestError("manifest contains a duplicate JSON key")
        result[key] = value
    return result


def _integer(token: str) -> int:
    # The only numeric field is an exact integer schema version. Bound the
    # token before conversion, including on Python versions without a
    # built-in large-decimal conversion limit.
    if len(token) > 20:
        raise ManifestError("manifest contains an unsupported numeric value")
    return int(token)


def _unsupported_number(_token: str) -> object:
    raise ManifestError("manifest contains an unsupported numeric value")


def _locale(value: object) -> str:
    if type(value) is not str or _LOCALE.fullmatch(value) is None:
        raise ManifestError("locale label has unsupported syntax")
    return value


def _text(value: object) -> None:
    if type(value) is not str:
        raise ManifestError("listing field values must be strings")
    if len(value) > MAX_TEXT_CODE_POINTS:
        raise ManifestError("listing field exceeds the 64000 code point limit")
    try:
        value.encode("utf-8", errors="strict")
    except UnicodeEncodeError:
        raise ManifestError("manifest strings must contain valid Unicode scalar values") from None
    # Empty strings, line breaks and other scalar characters remain raw:
    # coverage and copy hygiene are findings, not structural parse failures.


def _object_keys(
    value: object, required: frozenset[str], optional: frozenset[str], error: str
) -> None:
    if type(value) is not dict:
        raise ManifestError(error)
    keys = value.keys()
    if any(type(key) is not str for key in keys):
        raise ManifestError(error)
    if not required <= keys or not keys <= required | optional:
        raise ManifestError(error)


def validate_manifest(data: object) -> dict:
    """Validate a decoded draft; keep all accepted strings and key order raw.

    JSON duplicate keys are checked by the decoder in load_manifest; a
    caller-supplied Python dictionary cannot preserve duplicate object keys.
    """
    _object_keys(
        data,
        frozenset({"schema_version", "stores"}),
        frozenset({"name_pairs"}),
        "manifest must contain only schema_version, stores and optional name_pairs",
    )
    if type(data["schema_version"]) is not int or data["schema_version"] != 1:
        raise ManifestError("schema_version must be the integer 1")
    stores = data["stores"]
    if (
        type(stores) is not dict
        or not 1 <= len(stores) <= len(_STORE_FIELDS)
        or any(type(key) is not str for key in stores)
        or not stores.keys() <= _STORE_FIELDS.keys()
    ):
        raise ManifestError("stores must contain one or two supported stores")

    for store, section in stores.items():
        _object_keys(
            section,
            frozenset({"required_locales", "listings"}),
            frozenset({"release_type"}) if store == "app_store" else frozenset(),
            "store must contain required_locales and listings, plus supported optional fields",
        )
        if "release_type" in section:
            release_type = section["release_type"]
            if type(release_type) is not str or release_type not in ("initial", "update"):
                raise ManifestError("app_store release_type must be initial or update")

        required = section["required_locales"]
        if type(required) is not list or not 1 <= len(required) <= MAX_LOCALES:
            raise ManifestError("required_locales must contain 1 to 64 locale labels")
        seen = set()
        for value in required:
            label = _locale(value)
            if label in seen:
                raise ManifestError("required_locales contains a duplicate locale label")
            seen.add(label)

        listings = section["listings"]
        if type(listings) is not dict or len(listings) > MAX_LOCALES:
            raise ManifestError("listings must contain at most 64 locale objects")
        for label, listing in listings.items():
            _locale(label)
            _object_keys(
                listing,
                frozenset(),
                _STORE_FIELDS[store],
                "listing contains an unsupported field or is not an object",
            )
            for value in listing.values():
                _text(value)

    if "name_pairs" in data:
        pairs = data["name_pairs"]
        if type(pairs) is not list or len(pairs) > MAX_NAME_PAIRS:
            raise ManifestError("name_pairs must contain at most 64 pairs")
        if stores.keys() != _STORE_FIELDS.keys():
            raise ManifestError("name_pairs requires both stores")
        required_by_store = {
            store: set(section["required_locales"]) for store, section in stores.items()
        }
        seen_pairs = set()
        for pair in pairs:
            _object_keys(
                pair,
                frozenset(_STORE_FIELDS),
                frozenset(),
                "each name pair must contain exactly google_play and app_store",
            )
            google = _locale(pair["google_play"])
            apple = _locale(pair["app_store"])
            if (
                google not in required_by_store["google_play"]
                or apple not in required_by_store["app_store"]
            ):
                raise ManifestError("name pair locale must be required by its store")
            item = (google, apple)
            if item in seen_pairs:
                raise ManifestError("name_pairs contains a duplicate locale pair")
            seen_pairs.add(item)

    return data


def read_json_file(path: Path) -> object:
    """Read one explicit regular bounded UTF-8 JSON file, without schema inference."""
    raw = _read(path)
    if raw.startswith(b"\xef\xbb\xbf"):
        raise ManifestError("manifest must be UTF-8 without a BOM")
    try:
        data = json.loads(
            raw.decode("utf-8", errors="strict"),
            object_pairs_hook=_unique_object,
            parse_int=_integer,
            parse_float=_unsupported_number,
            parse_constant=_unsupported_number,
        )
    except ManifestError:
        raise
    except UnicodeDecodeError:
        raise ManifestError("manifest must be valid UTF-8") from None
    except (ValueError, RecursionError):
        raise ManifestError("manifest must be valid JSON") from None
    return data


def load_manifest(path: Path) -> dict:
    """Read exactly one explicit regular UTF-8 JSON file, then validate it."""
    return validate_manifest(read_json_file(path))
