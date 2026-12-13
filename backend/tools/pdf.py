import re

import pymupdf

from .. import config
from ..capabilities import features
from ..common import UserError, choice, flag, number, option_text, run
from .images import open_image

MAX_PAGES = 250
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def open_pdf(source, options):
    with source.open("rb") as handle:
        if b"%PDF-" not in handle.read(1024):
            raise UserError("The file does not contain a PDF document.")
    try:
        document = pymupdf.open(source, filetype="pdf")
    except pymupdf.FileDataError:
        raise UserError("The PDF is damaged or unreadable.") from None
    password = option_text(options, "password", "", 127)
    if document.needs_pass and not document.authenticate(password):
        document.close()
        raise UserError("This PDF requires its authorized password.")
    if not 1 <= len(document) <= MAX_PAGES:
        document.close()
        raise UserError(f"PDFs must contain between 1 and {MAX_PAGES} pages.")
    return document


def selected_pages(text, count):
    if not text.strip():
        return list(range(count))
    pages = []
    for part in text.replace("–", "-").split(","):
        match = re.fullmatch(r"\s*(\d{1,4})(?:\s*-\s*(\d{1,4}))?\s*", part)
        if not match:
            raise UserError("Enter page numbers or ranges such as 1,3-5.")
        start = int(match[1])
        end = int(match[2] or start)
        if not 1 <= start <= end <= count:
            raise UserError(f"Page selection must be within 1–{count}.")
        pages.extend(range(start - 1, end))
        if len(pages) > MAX_PAGES:
            raise UserError("Too many selected pages.")
    return pages


def save_pdf(document, target, **kwargs):
    document.save(target, garbage=4, deflate=True, deflate_images=True, deflate_fonts=True, **kwargs)


def pdf_merge(sources, work, options):
    with pymupdf.open() as merged:
        for source in sources:
            with open_pdf(source, options) as document:
                if len(merged) + len(document) > MAX_PAGES:
                    raise UserError(f"Merged PDF would exceed {MAX_PAGES} pages.")
                merged.insert_pdf(document)
        target = work.path("merged.pdf")
        save_pdf(merged, target)
    work.add(target, sum(source.stat().st_size for source in sources))


def raster(page, dpi):
    scale = min(dpi / 72, 4000 / max(1, page.rect.width, page.rect.height))
    return page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)


def ocr_page(image, target_base, mode):
    if not features()["ocr"]:
        raise UserError("OCR requires a local Tesseract installation with English data.")
    args = [config.TESSERACT, str(image), str(target_base), "-l", "eng"]
    if mode == "pdf":
        args.append("pdf")
    run(args, "Tesseract could not recognize this image.")
    return target_base.with_suffix("." + mode)


def pdf_ocr(document, work, target, dpi):
    with pymupdf.open() as result:
        for index, page in enumerate(document):
            work.stage("Recognizing scanned pages", index, len(document))
            if page.get_text().strip():
                result.insert_pdf(document, from_page=index, to_page=index)
                continue
            scratch = work.folder / "ocr.png"
            raster(page, dpi).save(scratch)
            path = ocr_page(scratch, work.folder / "ocr-result", "pdf")
            with pymupdf.open(path) as recognized:
                result.insert_pdf(recognized)
        save_pdf(result, target)


def pdf_result(source, name, action, options, work, index, watermark=None):
    size = source.stat().st_size
    with open_pdf(source, options) as document:
        pages = selected_pages(option_text(options, "pages", "", 3000), len(document))
        if action == "pdf-text":
            target = work.path(name + ".txt")
            content = "\n\n".join(document[page].get_text() for page in pages)
            if not content.strip():
                raise UserError("No selectable text was found. Try OCR for scanned pages.")
            target.write_text(content, encoding="utf-8")
        elif action in {"pdf-images", "pdf-preview", "pdf-jpg", "pdf-png", "pdf-split"}:
            exported = set()
            for page in pages:
                if action == "pdf-split":
                    part = work.path(f"{name}-page-{page + 1}.pdf")
                    with pymupdf.open() as split:
                        split.insert_pdf(document, from_page=page, to_page=page)
                        save_pdf(split, part)
                    work.add(part, source_index=index)
                elif action == "pdf-images":
                    for image in document[page].get_images():
                        xref = image[0]
                        if xref in exported:
                            continue
                        exported.add(xref)
                        if len(exported) > MAX_PAGES:
                            raise UserError("The document contains too many embedded images.")
                        data = document.extract_image(xref)
                        if data:
                            part = work.path(f"{name}-image-{xref}.{data['ext']}")
                            part.write_bytes(data["image"])
                            work.add(part, source_index=index)
                else:
                    extension = "jpg" if action == "pdf-jpg" else "png"
                    part = work.path(f"{name}-page-{page + 1}.{extension}")
                    raster(document[page], 55 if action == "pdf-preview" else 144).save(part)
                    work.add(part, source_index=index, note=f"Page {page + 1}")
            if action == "pdf-images" and not exported:
                raise UserError("No embedded images were found in the selected pages.")
            return
        elif action == "pdf-ocr":
            target = work.path(name + "-searchable.pdf")
            pdf_ocr(document, work, target, number(options, "dpi", 200, 72, 400))
        else:
            target = work.path(name + ".pdf")
            settings = {}
            if action in {"pdf-extract", "pdf-reorder", "pdf-delete"}:
                if action == "pdf-delete":
                    pages = [page for page in range(len(document)) if page not in set(pages)]
                if not pages:
                    raise UserError("The output must contain at least one page.")
                if action == "pdf-reorder" and sorted(pages) != list(range(len(document))):
                    raise UserError("Specify every page exactly once to rearrange the PDF.")
                document.select(pages)
            elif action == "pdf-rotate":
                angle = number(options, "angle", 90, -270, 270)
                if angle % 90:
                    raise UserError("PDF rotation must be a multiple of 90 degrees.")
                for index_page in set(pages):
                    page = document[index_page]
                    page.set_rotation((page.rotation + angle) % 360)
            elif action in {"pdf-number", "pdf-watermark"}:
                label = option_text(options, "text", "FileForge", 150)
                for page_index in pages:
                    page = document[page_index]
                    rect = page.rect * page.derotation_matrix
                    if action == "pdf-number":
                        page.insert_text((max(10, rect.width / 2 - 9), max(12, rect.height - 20)),
                                         str(page_index + 1), fontsize=10, color=(0.2, 0.23, 0.35))
                    elif watermark:
                        with open_image(watermark) as image:
                            if image.format not in {"PNG", "JPEG"}:
                                raise UserError("Watermark images must use PNG or JPEG.")
                        mark = pymupdf.Rect(rect.width * .27, rect.height * .39, rect.width * .73, rect.height * .61)
                        page.insert_image(mark, filename=str(watermark), keep_proportion=True, overlay=True)
                    else:
                        x, y = rect.width * .12, rect.height * .45
                        font_size = min(40, max(5, (rect.width - 2 * x) / max(1, pymupdf.get_text_length(label, fontsize=1))))
                        page.insert_text((x, y), label, fontsize=font_size,
                                         color=(0.31, 0.33, 0.57), fill_opacity=.35)
            elif action == "pdf-crop":
                for page_index in pages:
                    page = document[page_index]
                    rect = page.cropbox
                    margins = [number(options, side, 12, 0, 2000, float) for side in ("left", "top", "right", "bottom")]
                    box = pymupdf.Rect(rect.x0 + margins[0], rect.y0 + margins[1],
                                       rect.x1 - margins[2], rect.y1 - margins[3])
                    if box.is_empty:
                        raise UserError("Crop margins would remove the entire page.")
                    page.set_cropbox(box)
            elif action == "pdf-protect":
                password = option_text(options, "newPassword", "", 40)
                if not 4 <= len(password.encode("utf-8")) <= 40:
                    raise UserError("Enter a password between 4 and 40 UTF-8 bytes.")
                settings = {"encryption": pymupdf.PDF_ENCRYPT_AES_256,
                            "user_pw": password, "owner_pw": password,
                            "permissions": pymupdf.PDF_PERM_PRINT | pymupdf.PDF_PERM_COPY}
            elif action == "pdf-unlock":
                if not document.is_encrypted and not document.needs_pass:
                    raise UserError("This PDF is not password protected.")
                settings["encryption"] = pymupdf.PDF_ENCRYPT_NONE
            elif action in {"pdf-compress", "metadata-remove"}:
                if flag(options, "strip", True):
                    document.set_metadata({})
                    document.del_xml_metadata()
                if action == "pdf-compress":
                    level = choice(options, "preset", "medium", ["low", "medium", "high", "custom"])
                    dpi, quality = {"low": (220, 86), "medium": (150, 74), "high": (96, 58),
                                    "custom": (number(options, "dpi", 150, 50, 600),
                                               number(options, "quality", 74, 20, 100))}[level]
                    document.rewrite_images(dpi_threshold=dpi + 1, dpi_target=dpi, quality=quality,
                                            set_to_gray=False, bitonal=False)
            save_pdf(document, target, **settings)
    note = "The PDF is already highly optimized; this result is not smaller." if action == "pdf-compress" and target.stat().st_size >= size else None
    work.add(target, size, note, index)
