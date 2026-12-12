import json
import re
import subprocess
import time
import unicodedata
from pathlib import Path

from . import config


class UserError(Exception):
    """Input or capability failure safe to show to the user."""


def safe_name(value, fallback="file"):
    name = str(value).replace("\\", "/").rsplit("/", 1)[-1]
    name = unicodedata.normalize("NFKC", name)
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]', "_", name).strip(" .")
    if not name:
        return fallback
    suffix = Path(name).suffix[:16]
    stem = Path(name).stem[:110]
    if re.fullmatch(r"CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9]", stem.split(".")[0], re.I):
        stem = "_" + stem
    return stem + suffix


def number(options, key, default, low, high, cast=int):
    value = options.get(key)
    if value is None or value == "":
        return default
    try:
        value = cast(value)
    except (TypeError, ValueError, OverflowError):
        raise UserError(f"{key} must be a number.") from None
    if not low <= value <= high:
        raise UserError(f"{key} must be between {low} and {high}.")
    return value


def choice(options, key, default, values):
    value = options.get(key) or default
    if value not in values:
        raise UserError(f"Unsupported {key}.")
    return value


def flag(options, key, default=False):
    value = options.get(key, default)
    if not isinstance(value, bool):
        raise UserError(f"{key} must be on or off.")
    return value


def option_text(options, key, default="", limit=1000):
    value = options.get(key, default)
    if not isinstance(value, str) or len(value) > limit:
        raise UserError(f"{key} must be text up to {limit} characters.")
    return value


def run(args, error, **kwargs):
    result = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True,
                            timeout=config.TIMEOUT, **kwargs)
    if result.returncode:
        raise UserError(error)
    return result.stdout


def save_json(path, payload):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    # A concurrent status read can briefly hold the old file open on Windows.
    for attempt in range(8):
        try:
            temporary.replace(path)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(.025)


class Work:
    def __init__(self, folder, max_output=None):
        self.folder = folder
        self.max_output = min(config.MAX_OUTPUT, max_output) if max_output is not None else config.MAX_OUTPUT
        self.output = folder / "output"
        self.output.mkdir()
        self.results = []
        self.warnings = []

    def stage(self, message, done=0, total=0, eta_seconds=None):
        save_json(self.folder / "progress.json", {"stage": message, "done": done, "total": total,
                                                  "etaSeconds": eta_seconds})

    def path(self, name):
        if len(self.results) >= 250:
            raise UserError("The job exceeds 250 result files.")
        return self.output / f"{len(self.results) + 1:03d}-{safe_name(name)}"

    def add(self, path, source_bytes=None, note=None, source_index=None):
        size = path.stat().st_size
        if size == 0:
            raise UserError("The operation produced an empty result.")
        if size + sum(item["bytes"] for item in self.results) > self.max_output:
            raise UserError("The results exceed the configured output size limit.")
        self.results.append({"file": path.name, "name": path.name[4:], "bytes": size,
                             "sourceBytes": source_bytes, "note": note, "sourceIndex": source_index})
