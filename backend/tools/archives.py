import shutil
import stat
from pathlib import Path, PurePosixPath
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

from .. import config
from ..common import UserError, safe_name

MAX_MEMBERS = 250


def unique_member(name, names):
    candidate = safe_name(name)
    base = Path(candidate)
    index = 2
    while candidate.casefold() in names:
        candidate = f"{base.stem}-{index}{base.suffix}"
        index += 1
    names.add(candidate.casefold())
    return candidate


def create_archive(path, files):
    names = set()
    with ZipFile(path, "w", ZIP_DEFLATED, compresslevel=4) as archive:
        for source, name in files:
            archive.write(source, unique_member(name, names))


def extract_archive(source, work):
    try:
        with ZipFile(source) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_MEMBERS:
                raise UserError(f"The archive exceeds {MAX_MEMBERS} entries.")
            if sum(entry.file_size for entry in entries) > config.MAX_OUTPUT:
                raise UserError("The uncompressed archive exceeds the output limit.")
            for entry in entries:
                member = PurePosixPath(entry.filename.replace("\\", "/"))
                if (member.is_absolute() or ".." in member.parts or ":" in entry.filename
                        or stat.S_ISLNK(entry.external_attr >> 16) or entry.flag_bits & 1):
                    raise UserError("The ZIP contains an unsafe path, link, or encrypted entry.")
            if not any(not entry.is_dir() and entry.file_size for entry in entries):
                raise UserError("The ZIP contains no non-empty files.")
            names = set()
            for entry in entries:
                if entry.is_dir():
                    continue
                target = work.path(unique_member(entry.filename, names))
                with archive.open(entry) as incoming, target.open("xb") as outgoing:
                    shutil.copyfileobj(incoming, outgoing, length=256 * 1024)
                if target.stat().st_size:
                    work.add(target)
                else:
                    target.unlink()
    except (BadZipFile, NotImplementedError, RuntimeError):
        raise UserError("This ZIP is damaged or uses unsupported compression.") from None
