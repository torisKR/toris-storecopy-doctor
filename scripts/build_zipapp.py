"""Build one deterministic, source-only StoreCopy Python archive offline."""

import argparse
import io
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import zipfile


ROOT = Path(__file__).resolve().parents[1]
# Exact reviewed source allowlist. Do not crawl the checkout or import the
# package at build time. Add new runtime modules here deliberately.
SOURCES = (
    "LICENSE",
    "storecopy_doctor/__init__.py",
    "storecopy_doctor/__main__.py",
    "storecopy_doctor/android_release_notes.py",
    "storecopy_doctor/batch.py",
    "storecopy_doctor/batch_compare.py",
    "storecopy_doctor/cli.py",
    "storecopy_doctor/compare.py",
    "storecopy_doctor/fastlane_plan.py",
    "storecopy_doctor/file_adapter.py",
    "storecopy_doctor/handoff.py",
    "storecopy_doctor/html_report.py",
    "storecopy_doctor/line_review.py",
    "storecopy_doctor/parser.py",
    "storecopy_doctor/policy.py",
)
BOOTSTRAP = b"from storecopy_doctor.cli import main\n\nraise SystemExit(main())\n"
MAX_SOURCE_BYTES = 1024 * 1024
MAX_TOTAL_SOURCE_BYTES = 4 * 1024 * 1024
_TIMESTAMP = (1980, 1, 1, 0, 0, 0)
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}\.pyz")
_RESERVED = frozenset(
    ["con", "prn", "aux", "nul"]
    + [f"{prefix}{number}" for prefix in ("com", "lpt") for number in range(10)]
)
_REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


class BuildError(ValueError):
    """Safe fixed diagnostics; do not retain input or output paths."""


class Parser(argparse.ArgumentParser):
    def error(self, _message):
        raise BuildError("Invalid build arguments. See --help.")


def arguments(argv):
    parser = Parser(description="Build a deterministic source-only StoreCopy .pyz archive.",
                    allow_abbrev=False)
    parser.add_argument("--output", required=True, action="append",
                        help="One explicit new .pyz path in an existing trusted directory.")
    args = parser.parse_args(argv)
    if len(args.output) != 1 or not args.output[0]:
        raise BuildError("Invalid build arguments. See --help.")
    return args.output[0]


def _unlinked(info):
    return not stat.S_ISLNK(info.st_mode) and not (
        getattr(info, "st_file_attributes", 0) & _REPARSE
    )


def _regular(info):
    return _unlinked(info) and stat.S_ISREG(info.st_mode) and info.st_nlink == 1


def _directory(path):
    info = path.lstat()
    return _unlinked(info) and stat.S_ISDIR(info.st_mode)


def _destination(raw):
    try:
        requested = Path(raw).absolute()
        name = requested.name
        if (_NAME.fullmatch(name) is None or name.split(".", 1)[0].lower() in _RESERVED):
            raise BuildError("Output must use a portable .pyz filename.")
        if not _directory(requested.parent):
            raise BuildError("Output parent must be an existing ordinary directory.")
        parent = requested.parent.resolve(strict=True)
        target = parent / name
        try:
            target.lstat()
        except FileNotFoundError:
            return target
        raise BuildError("Output already exists; choose a new .pyz path.")
    except BuildError:
        raise
    except (OSError, ValueError, RuntimeError):
        raise BuildError("Could not verify the output directory.") from None


def _check_size(size, remaining):
    if size > MAX_SOURCE_BYTES:
        raise BuildError("An allowlisted source exceeds the 1 MiB file limit.")
    if size > remaining:
        raise BuildError("Allowlisted sources exceed the 4 MiB aggregate limit.")


def _read_source(path, remaining):
    fd = None
    try:
        info = path.lstat()
        if not _regular(info):
            raise BuildError("Allowlisted source must be an unlinked regular file.")
        _check_size(info.st_size, remaining)
        flags = (os.O_RDONLY | getattr(os, "O_BINARY", 0)
                 | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
        fd = os.open(path, flags)
        actual = os.fstat(fd)
        if not _regular(actual):
            raise BuildError("Allowlisted source must be an unlinked regular file.")
        _check_size(actual.st_size, remaining)
        with os.fdopen(fd, "rb") as stream:
            fd = None
            raw = stream.read(min(MAX_SOURCE_BYTES, remaining) + 1)
        _check_size(len(raw), remaining)
        return raw
    except BuildError:
        raise
    except (OSError, ValueError, RuntimeError):
        raise BuildError("Could not read an allowlisted source file.") from None
    finally:
        if fd is not None:
            os.close(fd)


def archive_bytes():
    try:
        if not _directory(ROOT / "storecopy_doctor"):
            raise BuildError("Package source directory must be an ordinary directory.")
    except OSError:
        raise BuildError("Could not verify the package source directory.") from None
    # Anchored to the trusted physical checkout, with exact fixed descendants.
    # This deliberately does not attempt to sandbox a hostile changing tree.
    entries = {"__main__.py": BOOTSTRAP}
    remaining = MAX_TOTAL_SOURCE_BYTES
    for name in SOURCES:
        data = _read_source(ROOT / name, remaining)
        entries[name] = data
        remaining -= len(data)
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_STORED, allowZip64=False) as archive:
        for name in sorted(entries):
            info = zipfile.ZipInfo(name, date_time=_TIMESTAMP)
            info.compress_type = zipfile.ZIP_STORED
            info.create_system = 3  # Explicit Unix archive metadata on every host.
            info.create_version = 20
            info.extract_version = 20
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            info.internal_attr = 0
            info.comment = b""
            info.extra = b""
            archive.writestr(info, entries[name])
    return output.getvalue()


def publish(target, payload):
    fd = None
    temporary = None
    linked = False
    try:
        fd, name = tempfile.mkstemp(prefix=".storecopy-zipapp-", suffix=".tmp", dir=target.parent)
        temporary = Path(name)
        with os.fdopen(fd, "wb") as stream:
            fd = None
            if stream.write(payload) != len(payload):
                raise OSError("short archive write")
        # Atomic no-clobber publication: the complete temp file is linked at
        # the fresh explicit destination. Filesystems without hardlinks fail
        # closed rather than falling back to a potentially replacing rename.
        os.link(temporary, target)
        linked = True
        temporary.unlink()
        temporary = None
    except FileExistsError:
        raise BuildError("Output already exists; choose a new .pyz path.") from None
    except (OSError, ValueError):
        if linked and temporary is not None:
            # If post-publication cleanup fails, roll back our own link when
            # the filesystem permits it. No partial final file is ever linked.
            try:
                if target.samefile(temporary):
                    target.unlink()
            except OSError:
                pass
        raise BuildError("Could not publish the archive using an exclusive hardlink.") from None
    finally:
        if fd is not None:
            os.close(fd)
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass


def diagnostic(message):
    # Fixed messages only. A closed stderr must not change exit status 2.
    try:
        buffer = sys.stderr.buffer
        target = getattr(buffer, "raw", buffer)
        remaining = memoryview((message + "\n").encode("utf-8"))
        while remaining:
            written = target.write(remaining)
            if not written:
                break
            remaining = remaining[written:]
        target.flush()
    except (OSError, ValueError):
        pass


def main(argv=None):
    try:
        target = _destination(arguments(argv))
        payload = archive_bytes()
        publish(target, payload)
        return 0
    except BuildError as exc:
        diagnostic(str(exc))
        return 2
    except (OSError, ValueError, RuntimeError, zipfile.LargeZipFile):
        diagnostic("Could not build the portable archive.")
        return 2


if __name__ == "__main__":
    sys.exit(main())
