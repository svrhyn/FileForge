import json
import sys
from pathlib import Path
from subprocess import TimeoutExpired
from zipfile import BadZipFile

from PIL import Image

from . import config
from .common import UserError, Work, flag, safe_name, save_json
from .tools.archives import create_archive, extract_archive
from .tools.audio_video import AUDIO_ACTIONS, VIDEO_ACTIONS, media_metadata, merge_av, process_av
from .tools.documents import convert_document, images_to_pdf
from .tools.images import image_metadata, process_image
from .tools.media_download import media_job
from .tools.pdf import open_pdf, pdf_merge, pdf_result
from .tools.svg import svg_to_png

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".avif", ".heic", ".heif", ".bmp", ".tif", ".tiff", ".gif", ".ico"}


def inspect_metadata(source, name, work, index):
    detail = {"name": name, "bytes": source.stat().st_size}
    if source.suffix in IMAGE_SUFFIXES:
        detail.update(image_metadata(source))
    elif source.suffix == ".pdf":
        with open_pdf(source, {}) as pdf:
            detail.update(format="PDF", pages=len(pdf), metadata=pdf.metadata)
    elif source.suffix == ".zip":
        from zipfile import ZipFile
        with ZipFile(source) as archive:
            entries = archive.infolist()
            detail.update(format="ZIP", entries=len(entries), names=[item.filename for item in entries[:100]])
    else:
        try:
            detail.update(media_metadata(source))
        except UserError:
            detail["note"] = "No supported embedded metadata detected."
    target = work.path(name + "-metadata.json")
    save_json(target, detail)
    work.add(target, source_index=index)


def process_file(source, name, operation, options, work, index, watermark):
    if operation == "metadata":
        inspect_metadata(source, name + source.suffix, work, index)
    elif operation == "metadata-remove":
        options = {**options, "strip": True}
        if source.suffix == ".pdf":
            pdf_result(source, name, operation, options, work, index)
        elif source.suffix in IMAGE_SUFFIXES:
            process_image(source, name, operation, options, work, index)
        else:
            process_av(source, name, operation, {**options, "sourceFormat": source.suffix[1:]}, work, index)
    elif operation == "document-convert":
        convert_document(source, name, options, work, index)
    elif operation.startswith("pdf-"):
        pdf_result(source, name, operation, options, work, index, watermark)
    elif operation.startswith("image-"):
        if operation == "image-convert" and source.suffix == ".svg":
            rendered = work.folder / f"svg-{index}.png"
            svg_to_png(source, rendered)
            source = rendered
        process_image(source, name, operation, options, work, index)
    elif operation in VIDEO_ACTIONS or operation in AUDIO_ACTIONS:
        process_av(source, name, operation, options, work, index)
    elif operation == "zip-extract":
        extract_archive(source, work)
    else:
        raise UserError("Unknown operation.")


def execute(folder, payload, work):
    operation = payload["tool"]
    options = payload["options"]
    entries = payload["files"]
    sources = [folder / item["path"] for item in entries]
    if operation == "media":
        return media_job(options, work)
    if operation == "zip-create":
        target = work.path("files.zip")
        create_archive(target, zip(sources, [entry["name"] for entry in entries]))
        work.add(target)
        return None
    if operation == "pdf-merge":
        pdf_merge(sources, work, options)
        return None
    if operation in {"audio-merge", "video-merge"}:
        merge_av(sources, operation, work)
        return None
    if operation == "document-convert" and flag(options, "combine"):
        if options.get("format") != "pdf" or any(source.suffix not in {".png", ".jpg", ".jpeg"} for source in sources):
            raise UserError("Combined PDF requires only JPG or PNG sources and PDF output.")
        target = work.path("combined-images.pdf")
        images_to_pdf(sources, target)
        work.add(target)
        return None
    watermark = None
    if operation == "pdf-watermark" and payload.get("watermark"):
        watermark = folder / payload["watermark"]
    for index, (source, entry) in enumerate(zip(sources, entries)):
        work.stage(f"Processing file {index + 1} of {len(sources)}", index, len(sources))
        name = Path(entry["name"]).stem
        previous = len(work.results)
        try:
            process_file(source, name, operation, options, work, index, watermark)
        except (UserError, OSError, ValueError, BadZipFile, Image.DecompressionBombError, TimeoutExpired) as error:
            work.results[previous:] = []
            for path in work.output.iterdir():
                if path.name[:3].isdigit() and int(path.name[:3]) > previous:
                    path.unlink()
            message = str(error) if isinstance(error, UserError) else "The file is unreadable or the settings are incompatible."
            work.warnings.append(f"{safe_name(entry['name'])}: {message}")
    if not work.results:
        raise UserError(" ".join(work.warnings) or "No files were produced.")
    return None


def main():
    folder = Path(sys.argv[1]).resolve()
    manifest = folder / "request.json"
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    manifest.unlink()
    work = Work(folder, config.MEDIA_MAX_BYTES if payload["tool"] == "media" else None)
    try:
        work.stage("Starting processor")
        detail = execute(folder, payload, work)
        bundle = None
        if len(work.results) > 1 and payload["tool"] != "pdf-preview":
            work.stage("Packaging results")
            archive = work.output / "bundle.zip"
            create_archive(archive, [(work.output / entry["file"], entry["name"]) for entry in work.results])
            if archive.stat().st_size <= work.max_output:
                bundle = {"file": archive.name, "name": "fileforge-results.zip", "bytes": archive.stat().st_size}
            else:
                archive.unlink()
                work.warnings.append("The combined ZIP exceeds the size limit; download results individually.")
        save_json(folder / "result.json", {"results": work.results, "bundle": bundle,
                                          "detail": detail, "warnings": work.warnings})
    except (UserError, ValueError, OSError, TimeoutExpired) as error:
        message = str(error) if isinstance(error, UserError) else "Processing failed. Check the file and settings, then try again."
        save_json(folder / "result.json", {"error": message})


if __name__ == "__main__":
    main()
