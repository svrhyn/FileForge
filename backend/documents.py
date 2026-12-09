import csv
import html
import io
import re
from zipfile import BadZipFile, ZipFile

import bleach
import markdown
import pymupdf
from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException
from docx import Document
from openpyxl import Workbook, load_workbook
from pptx import Presentation

from . import config
from .capabilities import features
from .common import UserError, choice, run
from .images import open_image
from .pdf_tools import open_pdf, ocr_page, pdf_result, save_pdf

SAFE_TAGS = ["p", "br", "b", "strong", "i", "em", "u", "blockquote", "code", "pre", "ul", "ol", "li",
             "h1", "h2", "h3", "h4", "table", "thead", "tbody", "tr", "td", "th", "hr", "div", "span"]


def read_text(path):
    if path.stat().st_size > 12 * config.MIB:
        raise UserError("Text documents are limited to 12 MiB.")
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise UserError("Save the input as UTF-8 and try again.") from None


def validate_office(path, extension):
    expected = {"docx": "word/document.xml", "xlsx": "xl/workbook.xml", "pptx": "ppt/presentation.xml",
                "odt": "content.xml"}[extension]
    try:
        with ZipFile(path) as archive:
            entries = archive.infolist()
            if len(entries) > 3000 or sum(entry.file_size for entry in entries) > 180 * config.MIB:
                raise UserError("The Office document exceeds the expanded size limit.")
            if expected not in archive.namelist():
                raise UserError("The file content does not match its Office format.")
            for entry in entries:
                key = entry.filename.lower()
                if ("vbaproject" in key or "/embeddings/" in key or "activex/" in key
                        or (extension == "odt" and key.startswith(("scripts/", "basic/", "object ")))):
                    raise UserError("Office files with macros or embedded objects are not accepted.")
                if key.endswith(".rels"):
                    relationships = ElementTree.fromstring(archive.read(entry))
                    if any(item.get("TargetMode", "").lower() == "external" and not
                           item.get("Type", "").endswith("/hyperlink") for item in relationships):
                        raise UserError("Office files with external document relationships are not accepted.")
                if extension == "odt" and key == "content.xml":
                    body = ElementTree.fromstring(archive.read(entry))
                    for item in body.iter():
                        if any(attr.endswith("}href") and not value.startswith(("#", "Pictures/"))
                               for attr, value in item.attrib.items()):
                            raise UserError("ODT files with external resources are not accepted.")
    except (BadZipFile, ElementTree.ParseError, DefusedXmlException):
        raise UserError("The Office document is damaged or contains unsafe XML.") from None


def html_pdf(content, target):
    clean = bleach.clean(content, tags=SAFE_TAGS, attributes={}, strip=True)
    story = pymupdf.Story(html=clean, user_css="body{font-family:sans-serif;font-size:11pt;}table{width:100%;}")
    with pymupdf.DocumentWriter(str(target)) as writer:
        page = pymupdf.paper_rect("a4")
        bounds = page + (42, 42, -42, -42)
        for _ in range(250):
            device = writer.begin_page(page)
            more, _ = story.place(bounds)
            story.draw(device)
            writer.end_page()
            if not more:
                return
    raise UserError("The document exceeds 250 rendered pages.")


def office_convert(source, target_ext, work):
    if not config.SOFFICE:
        raise UserError("Install LibreOffice to convert this Office format.")
    base = work.folder / "office"
    base.mkdir(exist_ok=True)
    profile = work.folder / "lo-profile"
    (profile / "user").mkdir(parents=True, exist_ok=True)
    (profile / "user" / "registrymodifications.xcu").write_text(
        """<?xml version="1.0"?><oor:items xmlns:oor="http://openoffice.org/2001/registry">
        <item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop></item>
        <item oor:path="/org.openoffice.Office.Writer/Content/Update"><prop oor:name="Link" oor:op="fuse"><value>0</value></prop></item>
        </oor:items>""", encoding="utf-8")
    result = base / f"{source.stem}.{target_ext}"
    result.unlink(missing_ok=True)
    run([config.SOFFICE, f"-env:UserInstallation={profile.as_uri()}",
         "--headless", "--invisible", "--nologo", "--nodefault", "--norestore", "--convert-to", target_ext,
         "--outdir", str(base), str(source)], "LibreOffice could not convert this file.")
    if not result.is_file():
        raise UserError("LibreOffice did not produce the expected output.")
    return result


def images_to_pdf(sources, target):
    with pymupdf.open() as document:
        for source in sources:
            with open_image(source) as image:
                width, height = image.size
                scale = min(1, 1200 / max(width, height))
                page = document.new_page(width=max(1, width * scale), height=max(1, height * scale))
                buffer = io.BytesIO()
                image.convert("RGB").save(buffer, format="JPEG", quality=92)
                page.insert_image(page.rect, stream=buffer.getvalue())
        save_pdf(document, target)


def pdf_editable(source, target, output, options):
    with open_pdf(source, options) as pdf:
        texts = [page.get_text(sort=True).strip() for page in pdf]
        if output in {"docx", "html", "pptx"} and not any(texts):
            raise UserError("There is no selectable text. Run OCR before converting this scan.")
        if output == "html":
            content = "\n".join(f"<section><h2>Page {index}</h2><pre>{html.escape(text)}</pre></section>"
                                for index, text in enumerate(texts, 1))
            target.write_text("<!doctype html><html lang='en'><meta charset='utf-8'><title>Extracted document</title>" +
                              content + "</html>", encoding="utf-8")
        elif output == "docx":
            document = Document()
            for index, text in enumerate(texts):
                if index:
                    document.add_page_break()
                for line in text.splitlines():
                    document.add_paragraph(line)
            document.save(target)
        elif output == "pptx":
            from pptx.util import Inches, Pt
            presentation = Presentation()
            for index, text in enumerate(texts, 1):
                chunks = [text[offset:offset + 800] for offset in range(0, len(text), 800)] or [""]
                for chunk in chunks:
                    slide = presentation.slides.add_slide(presentation.slide_layouts[5])
                    slide.shapes.title.text = f"Page {index}"
                    frame = slide.shapes.add_textbox(Inches(.6), Inches(1.4), Inches(8.8), Inches(5)).text_frame
                    frame.word_wrap = True
                    frame.text = chunk
                    for paragraph in frame.paragraphs:
                        paragraph.font.size = Pt(14)
            presentation.save(target)
        else:
            workbook = Workbook()
            workbook.remove(workbook.active)
            for index, page in enumerate(pdf, 1):
                tables = page.find_tables().tables
                for table_index, table in enumerate(tables, 1):
                    sheet = workbook.create_sheet(f"Page {index} table {table_index}")
                    for row in table.extract():
                        for cell in row:
                            if cell is not None and len(cell) > 32767:
                                raise UserError("A PDF table cell exceeds Excel’s text limit.")
                        sheet.append(row)
                        for cell in sheet[sheet.max_row]:
                            if cell.data_type == "f":
                                cell.data_type = "s"
            if not workbook.worksheets:
                raise UserError("No tables were detected. Try OCR or export the text.")
            workbook.save(target)


def convert_document(source, name, options, work, index):
    extension = source.suffix.lower()[1:]
    outputs = features()["documentFormats"].get(extension, [])
    if not outputs:
        raise UserError("This source format has no installed converter.")
    output = choice(options, "format", "", outputs)
    if extension in {"docx", "xlsx", "pptx", "odt"}:
        validate_office(source, extension)
    if extension == "rtf":
        if source.stat().st_size > 12 * config.MIB:
            raise UserError("RTF inputs are limited to 12 MiB.")
        rtf = source.read_bytes().lstrip()
        if not rtf.startswith(b"{\\rtf"):
            raise UserError("The file does not contain an RTF document.")
        if re.search(rb"\\(?:object|objdata|field|filetbl|datastore|xmlopen|bin)(?![a-z])", rtf, re.I):
            raise UserError("RTF inputs with embedded objects, external fields, or binary content are not supported.")
    if output in {"ocr-txt", "searchable-pdf"}:
        with open_image(source):
            pass
        mode = "txt" if output == "ocr-txt" else "pdf"
        result = ocr_page(source, work.folder / f"ocr-{index}", mode)
        target = work.path(f"{name}.{mode}")
        result.replace(target)
    else:
        target = work.path(f"{name}.{output}")
    note = None
    if extension == "pdf":
        if output in {"txt", "jpg", "png"}:
            pdf_result(source, name, "pdf-text" if output == "txt" else f"pdf-{output}", options, work, index)
            return
        pdf_editable(source, target, output, options)
        note = "Editable extraction; original page layout may need manual correction."
    elif output in {"ocr-txt", "searchable-pdf"}:
        note = "Review OCR output for recognition errors."
    elif extension in {"jpg", "jpeg", "png"}:
        images_to_pdf([source], target)
    elif extension in {"txt", "md", "markdown", "html", "htm"}:
        text = read_text(source)
        if extension == "txt" and output == "docx":
            document = Document()
            for line in text.splitlines():
                document.add_paragraph(line)
            document.save(target)
        else:
            if extension == "txt":
                content = "<pre>" + html.escape(text) + "</pre>"
            elif extension in {"md", "markdown"}:
                content = markdown.markdown(text, extensions=["tables", "fenced_code"])
            else:
                content = text
            if output == "pdf":
                html_pdf(content, target)
            else:
                target.write_text("<!doctype html><html lang='en'><meta charset='utf-8'><title>Converted document</title>" +
                                  bleach.clean(content, tags=SAFE_TAGS, attributes={}, strip=True) + "</html>", encoding="utf-8")
    elif extension == "docx" and output == "txt":
        document = Document(source)
        paragraphs = [item.text for item in document.paragraphs]
        paragraphs.extend("\t".join(cell.text for cell in row.cells) for table in document.tables for row in table.rows)
        target.write_text("\n".join(paragraphs), encoding="utf-8")
    elif extension == "csv":
        workbook = Workbook(write_only=True)
        sheet = workbook.create_sheet("Data")
        from openpyxl.cell import WriteOnlyCell
        for index_row, row in enumerate(csv.reader(read_text(source).splitlines(keepends=True))):
            if index_row >= 100000 or len(row) > 512:
                raise UserError("CSV is limited to 100,000 rows and 512 columns.")
            cells = [WriteOnlyCell(sheet, value=value) for value in row]
            for cell in cells:
                cell.data_type = "s"
            sheet.append(cells)
        workbook.save(target)
    elif extension == "xlsx" and output == "csv":
        workbook = load_workbook(source, read_only=True, data_only=True, keep_links=False)
        try:
            sheet = workbook.active
            if (sheet.max_row or 0) > 100000 or (sheet.max_column or 0) > 512:
                raise UserError("The first worksheet exceeds 100,000 rows or 512 columns.")
            with target.open("w", newline="", encoding="utf-8-sig") as handle:
                writer = csv.writer(handle)
                for index_row, row in enumerate(sheet.values):
                    if index_row >= 100000 or len(row) > 512:
                        raise UserError("The first worksheet exceeds the conversion limit.")
                    writer.writerow(["'" + value if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")) else value for value in row])
        finally:
            workbook.close()
        note = "Only the first worksheet is exported; formula cells use cached values."
    elif output in {"jpg", "png"}:
        result = office_convert(source, "pdf", work)
        pdf_result(result, name, f"pdf-{output}", options, work, index)
        return
    else:
        office_convert(source, output, work).replace(target)
    work.add(target, source.stat().st_size, note, index)
