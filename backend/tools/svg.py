import re

import pymupdf
from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

from ..common import UserError


def svg_to_png(source, target):
    if source.stat().st_size > 2 * 1024 * 1024:
        raise UserError("SVG inputs are limited to 2 MiB.")
    try:
        raw = source.read_bytes()
        root = ElementTree.fromstring(raw)
        if root.tag.rsplit("}", 1)[-1] != "svg":
            raise UserError("The XML does not contain an SVG image.")
        elements = list(root.iter())
        if len(elements) > 5000:
            raise UserError("The SVG contains too many elements.")
        denied = {"script", "foreignobject", "image", "feimage", "style", "iframe", "animate", "set"}
        for element in elements:
            if element.tag.rsplit("}", 1)[-1].lower() in denied:
                raise UserError("Use a self-contained SVG without scripts, stylesheets, animation, or embedded images.")
            for key, value in element.attrib.items():
                attr = key.rsplit("}", 1)[-1].lower()
                if attr.startswith("on") or (attr == "href" and not re.fullmatch(r"#[\w:-]+", value)):
                    raise UserError("SVG scripts and external references are not supported.")
                if "\\" in value or "@" in value or any(
                    not re.fullmatch(r"\s*#[\w:-]+\s*", ref) for ref in re.findall(r"url\s*\(([^)]*)\)", value, re.I)
                ):
                    raise UserError("SVG external styles and resources are not supported.")
        normalized = ElementTree.tostring(root, encoding="utf-8")
        with pymupdf.open(stream=normalized, filetype="svg") as drawing:
            page = drawing[0]
            scale = min(1, 4096 / max(1, page.rect.width, page.rect.height))
            page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=True).save(target)
    except (DefusedXmlException, ElementTree.ParseError, pymupdf.FileDataError):
        raise UserError("The SVG is not valid or contains unsafe XML.") from None
