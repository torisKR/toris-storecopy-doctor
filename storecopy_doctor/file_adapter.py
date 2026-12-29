"""Explicit, bounded local text-file inputs for the existing draft-copy profile."""

import os
from pathlib import Path
import re
import stat

from .parser import ManifestError, MAX_TEXT_CODE_POINTS, read_json_file, validate_manifest


# A scalar takes at most four bytes in strict UTF-8. Count referenced bytes,
# including a reused file once per field, toward the separate total.
MAX_FILE_BYTES = MAX_TEXT_CODE_POINTS * 4
MAX_TOTAL_BYTES = 4 * 1024 * 1024
MAX_PATH_CHARS = 512
MAX_PATH_COMPONENTS = 16
_COMPONENT = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}")
_RESERVED = frozenset(
    ["CON", "PRN", "AUX", "NUL"]
    + [f"{prefix}{number}" for prefix in ("COM", "LPT") for number in range(10)]
)
_REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


def _components(value, *, extension=".txt"):
    # Only portable, relative ASCII slash paths, deliberately not a generic
    # path resolver. Never interpret an OS drive, stream, dot or escape syntax.
    parts = value.split("/")
    if (len(value) > MAX_PATH_CHARS or len(parts) > MAX_PATH_COMPONENTS
            or any(_COMPONENT.fullmatch(part) is None or part.endswith(".")
                   or part.split(".", 1)[0].upper() in _RESERVED for part in parts)
            or not parts[-1].lower().endswith(extension)):
        if extension == ".txt":
            raise ManifestError("text reference must be a portable relative .txt path")
        raise ManifestError("reference must be a portable relative JSON path")
    return tuple(parts)


def _unlinked(info):
    return not stat.S_ISLNK(info.st_mode) and not (
        getattr(info, "st_file_attributes", 0) & _REPARSE
    )


def _regular_text(info):
    # A hard-linked leaf may alias a file outside the chosen directory. This
    # adapter intentionally refuses it, even if both names are inside.
    return _unlinked(info) and stat.S_ISREG(info.st_mode) and info.st_nlink == 1


def _check_size(size, remaining):
    if size > MAX_FILE_BYTES:
        raise ManifestError("text file exceeds the 256000 byte input limit")
    if size > remaining:
        raise ManifestError("referenced text exceeds the 4 MiB aggregate input limit")


def _read_text(root, parts, remaining):
    # Root is the physical parent of the explicit config path. All descendants
    # must be ordinary, unlinked entries. This is for trusted, quiescent local
    # directories; it is not a race-proof sandbox for hostile directory changes.
    fd = None
    try:
        path = root
        for component in parts[:-1]:
            path = path / component
            directory = path.lstat()
            if not _unlinked(directory) or not stat.S_ISDIR(directory.st_mode):
                raise ManifestError("text reference parent must be an ordinary directory")
        path = path / parts[-1]
        info = path.lstat()
        if not _regular_text(info):
            raise ManifestError("text reference must be an unlinked regular file")

        # A separate physical containment check before opening each leaf.
        # Lexical syntax validation alone does not prove this property.
        try:
            path.resolve(strict=True).relative_to(root)
        except (ValueError, RuntimeError):
            raise ManifestError("text reference must remain below the configuration directory") from None

        _check_size(info.st_size, remaining)
        flags = (os.O_RDONLY | getattr(os, "O_BINARY", 0)
                 | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
        fd = os.open(path, flags)
        opened = os.fstat(fd)
        if not _regular_text(opened):
            raise ManifestError("text reference must be an unlinked regular file")
        _check_size(opened.st_size, remaining)
        with os.fdopen(fd, "rb") as stream:
            fd = None
            raw = stream.read(min(MAX_FILE_BYTES, remaining) + 1)
    except ManifestError:
        raise
    except (OSError, ValueError, TypeError, RuntimeError):
        raise ManifestError("could not read referenced text file") from None
    finally:
        if fd is not None:
            os.close(fd)
    _check_size(len(raw), remaining)
    if raw.startswith(b"\xef\xbb\xbf"):
        raise ManifestError("referenced text must be UTF-8 without a BOM")
    try:
        value = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        raise ManifestError("referenced text must be valid UTF-8") from None
    if len(value) > MAX_TEXT_CODE_POINTS:
        raise ManifestError("referenced text exceeds the 64000 code point limit")
    return value, len(raw)


def load_file_manifest(path: Path) -> dict:
    """Load an explicit file map, then return one validated inline manifest.

    No discovery, write, network request, inferred locale or implicit missing
    file. Each reference is required to exist; omitting the field is distinct.
    """
    data = read_json_file(path)
    if (type(data) is not dict or "file_schema_version" not in data
            or "schema_version" in data):
        raise ManifestError("configuration must use file_schema_version instead of schema_version")
    # Reuse the existing structural constraints on the map (including exact
    # config keys and identifiers). Path strings are validated before any
    # referenced file is read, regardless of their listing order.
    mapped = dict(data)
    mapped["schema_version"] = mapped.pop("file_schema_version")
    validate_manifest(mapped)
    references = []
    for store, section in sorted(mapped["stores"].items()):
        for locale, listing in sorted(section["listings"].items()):
            for field, reference in sorted(listing.items()):
                location = f"{store} / {locale} / {field}"
                try:
                    parts = _components(reference)
                except ManifestError as exc:
                    raise ManifestError(f"{location}: {exc}") from None
                references.append((location, listing, field, parts))

    try:
        root = Path(path).parent.resolve(strict=True)
    except (OSError, ValueError, RuntimeError):
        raise ManifestError("could not identify configuration directory") from None

    remaining = MAX_TOTAL_BYTES
    # Mutate only the freshly parsed, local map. No report is built until all
    # reference reads and strict decoding have completed successfully.
    for location, listing, field, parts in references:
        try:
            value, size = _read_text(root, parts, remaining)
        except ManifestError as exc:
            raise ManifestError(f"{location}: {exc}") from None
        listing[field] = value
        remaining -= size
    return validate_manifest(mapped)
