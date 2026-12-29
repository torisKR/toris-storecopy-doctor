"""Plan explicit file maps from a narrow, local Fastlane metadata layout."""

from pathlib import Path
import stat

from .file_adapter import (
    MAX_TOTAL_BYTES, _check_size, _components, _regular_text, _unlinked,
)
from .parser import ManifestError, read_json_file, validate_manifest


# Recognize only fields already supported by the local copy profile.
_FIELDS = {
    "google_play": {
        "app_name": "title.txt",
        "full_description": "full_description.txt",
        "short_description": "short_description.txt",
    },
    "app_store": {
        "app_name": "name.txt",
        "description": "description.txt",
        "keywords": "keywords.txt",
        "promotional_text": "promotional_text.txt",
        "subtitle": "subtitle.txt",
        "whats_new": "release_notes.txt",
    },
}


def _prepare(data):
    # Convert only scope to the existing manifest shape first. Never touch
    # metadata paths until all schema, locale, pair and path syntax is valid.
    if (type(data) is not dict or
            not {"fastlane_schema_version", "stores"} <= data.keys() or
            not data.keys() <= {"fastlane_schema_version", "stores", "name_pairs"}):
        raise ManifestError("Fastlane plan must contain only fastlane_schema_version, stores and optional name_pairs")
    if type(data["fastlane_schema_version"]) is not int or data["fastlane_schema_version"] != 1:
        raise ManifestError("fastlane_schema_version must be the integer 1")
    stores = data["stores"]
    if type(stores) is not dict or not stores or not stores.keys() <= _FIELDS.keys():
        raise ManifestError("stores must contain one or two supported stores")

    result = {"schema_version": 1, "stores": {}}
    for store, section in stores.items():
        required = {"metadata_path", "required_locales"}
        if store == "app_store":
            required.add("release_type")
        if type(section) is not dict or section.keys() != required:
            raise ManifestError("store must contain metadata_path, required_locales and App Store release_type")
        if type(section["metadata_path"]) is not str:
            raise ManifestError("metadata_path must be a portable relative directory path")
        mapped = {"required_locales": section["required_locales"], "listings": {}}
        if store == "app_store":
            mapped["release_type"] = section["release_type"]
        result["stores"][store] = mapped
    if "name_pairs" in data:
        result["name_pairs"] = data["name_pairs"]
    validate_manifest(result)

    # Validate the complete relative references, not just the metadata roots.
    # This shares the existing map's path length/component/reserved-name rules.
    plans = {}
    for store, section in sorted(stores.items()):
        directory = section["metadata_path"]
        locales = sorted(section["required_locales"])
        result["stores"][store]["required_locales"] = locales
        references = {}
        for locale in locales:
            fields = {}
            for field, filename in sorted(_FIELDS[store].items()):
                reference = f"{directory}/{locale}/{filename}"
                try:
                    _components(reference)
                except ManifestError:
                    raise ManifestError(f"{store} / {locale}: metadata paths must satisfy portable relative text-reference limits") from None
                fields[field] = reference
            references[locale] = fields
        plans[store] = (tuple(directory.split("/")), references)
    if "name_pairs" in result:
        result["name_pairs"] = sorted(result["name_pairs"], key=lambda p: (p["google_play"], p["app_store"]))
    return result, plans


def _contained(path, root):
    try:
        path.resolve(strict=True).relative_to(root)
    except (OSError, ValueError, RuntimeError):
        raise ManifestError("metadata entry must remain below the configuration directory") from None


def _directory(path, root, *, missing_ok=False):
    try:
        info = path.lstat()
    except FileNotFoundError:
        if missing_ok:
            return False
        raise ManifestError("metadata root must be an existing ordinary directory") from None
    if not _unlinked(info) or not stat.S_ISDIR(info.st_mode):
        raise ManifestError("metadata directory must be ordinary and unlinked")
    _contained(path, root)
    return True


def plan_fastlane(path: Path) -> dict:
    """Return a versioned explicit map, without opening any metadata file.

    Native filesystem names are looked up only at declared locations. Missing
    declared locale directories are omitted; existing ordinary ones produce a
    listing, even when all supported text leaves are absent.
    """
    result, plans = _prepare(read_json_file(path))
    remaining = MAX_TOTAL_BYTES
    try:
        root = Path(path).parent.resolve(strict=True)
        # Validate every declared root before probing locale entries. An
        # absent or misspelled root is an input error, not missing locales.
        roots = {}
        for store, (parts, _) in plans.items():
            parent = root
            for component in parts:
                parent /= component
                _directory(parent, root)
            roots[store] = parent

        for store, (_, references) in plans.items():
            for locale, fields in references.items():
                parent = roots[store] / locale
                if not _directory(parent, root, missing_ok=True):
                    continue
                listing = {}
                for field, reference in fields.items():
                    leaf = parent / _FIELDS[store][field]
                    try:
                        info = leaf.lstat()
                    except FileNotFoundError:
                        continue
                    if not _regular_text(info):
                        raise ManifestError("metadata text entry must be an unlinked regular file")
                    _contained(leaf, root)
                    # An observed oversized file cannot be consumed by the
                    # file adapter. No claim about bytes/encoding beyond stat.
                    _check_size(info.st_size, remaining)
                    remaining -= info.st_size
                    listing[field] = reference
                result["stores"][store]["listings"][locale] = listing
    except ManifestError:
        raise
    except (OSError, ValueError, TypeError, RuntimeError):
        raise ManifestError("could not inspect explicit metadata location") from None

    validate_manifest(result)
    result["file_schema_version"] = result.pop("schema_version")
    return result
