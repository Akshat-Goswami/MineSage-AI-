import hashlib
import math
import re
from dataclasses import dataclass

import fitz
from docx import Document as DocxDocument
from app.services.ocr import OCRAdapter, TesseractOCRAdapter


@dataclass
class Extracted:
    number: int
    text: str
    method: str
    elements: list[dict]
    metadata: dict


def extract(content: bytes, media_type: str, ocr_adapter: OCRAdapter | None = None) -> list[Extracted]:
    if media_type == "application/pdf":
        document = fitz.open(stream=content, filetype="pdf")
        if document.needs_pass:
            raise ValueError("Password-protected PDFs are not supported")
        if len(document) > 5000:
            raise ValueError("PDF exceeds the supported page limit")
        pages = []
        active_ocr_adapter = ocr_adapter
        for index, page in enumerate(document):
            text = page.get_text("text")
            method = "pymupdf"
            needs_ocr = len(text.strip()) < 25
            metadata = {"requires_ocr": needs_ocr}
            if needs_ocr:
                from app.core.config import get_settings
                settings = get_settings()
                if settings.ocr_enabled:
                    active_ocr_adapter = active_ocr_adapter or TesseractOCRAdapter(settings.tesseract_cmd)
                    result = active_ocr_adapter.extract_pdf_page(page)
                    text = result.text
                    metadata.update({"ocr_confidence_mean": result.confidence_mean, "ocr_confidence_sample_count": result.confidence_sample_count})
                    method = "pymupdf_ocr"
                else:
                    method = "pymupdf_no_text"
            blocks = page.get_text("dict").get("blocks", [])
            elements = []
            for block in blocks:
                if block.get("type") != 0:
                    continue
                block_text = " ".join(span.get("text", "") for line in block.get("lines", []) for span in line.get("spans", [])).strip()
                if block_text:
                    heading = block_text if len(block_text) < 120 and block_text.isupper() else None
                    elements.append({"kind": "heading" if heading else "text", "text": block_text, "bbox": block.get("bbox"), "heading": heading, "heading_level": 1 if heading else None})
            if method.endswith("ocr") and text.strip():
                elements = [{"kind": "text", "text": text.strip(), "bbox": None, "heading": None}]
            try:
                table_finder = page.find_tables()
                for table in table_finder.tables:
                    rows = table.extract()
                    rendered = "\n".join(" | ".join(cell or "" for cell in row) for row in rows)
                    if rendered.strip():
                        elements.append({"kind": "table", "text": rendered, "table_data": rows, "bbox": list(table.bbox), "heading": None})
            except (AttributeError, RuntimeError, ValueError):
                pass
            pages.append(Extracted(index + 1, text, method, elements, metadata))
        return pages
    document = DocxDocument(__import__("io").BytesIO(content))
    elements = []
    text_parts = []
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    for item in document.iter_inner_content():
        if isinstance(item, Paragraph):
            text = item.text.strip()
            if text:
                style_name = item.style.name.lower() if item.style else ""
                heading = text if style_name.startswith("heading") else None
                level_match = re.search(r"heading\s+(\d+)", style_name)
                heading_level = int(level_match.group(1)) if level_match else (1 if heading else None)
                elements.append({"kind": "heading" if heading else "text", "text": text, "heading": heading, "heading_level": heading_level, "bbox": None})
                text_parts.append(text)
        elif isinstance(item, Table):
            rows = [[cell.text.strip() for cell in row.cells] for row in item.rows]
            rendered = "\n".join(" | ".join(row) for row in rows)
            if rendered.strip():
                elements.append({"kind": "table", "text": rendered, "table_data": rows, "heading": None, "heading_level": None, "bbox": None})
                text_parts.append(rendered)
    return [Extracted(1, "\n\n".join(text_parts), "python-docx", elements, {"page_number_kind": "logical_document"})]


def chunks(pages: list[tuple[int, str, str, list[dict]]], max_chars: int = 2400, overlap: int = 200) -> list[dict]:
    result, buffer, refs, methods, start, end, section = [], [], [], set(), None, None, []
    def flush():
        nonlocal buffer, refs, methods, start, end
        text = "\n".join(buffer).strip()
        if text:
            result.append({"text": text, "page_start": start or 1, "page_end": end or start or 1, "source_element_ids": refs[:], "extraction_methods": sorted(methods), "section_path": section[:]})
        buffer, refs, methods, start, end = [], [], set(), None, None
    for page_no, method, page_text, elements in pages:
        if not elements and page_text:
            elements = [{"id": None, "kind": "text", "text": page_text, "heading": None}]
        for element in elements:
            text = element["text"].strip()
            if not text:
                continue
            heading = element.get("heading")
            if heading:
                level = max(1, min(8, int(element.get("heading_level") or len(section) + 1)))
                section = (section[:level - 1] + [heading])[:8]
            if element.get("kind") == "table":
                if buffer:
                    flush()
                start = page_no
                end = page_no
                buffer.append(text)
                methods.add(method)
                if element.get("id"):
                    refs.append(str(element["id"]))
                flush()
                result[-1]["_table_element"] = True
                continue
            remainder = text
            while remainder:
                available = max_chars - sum(map(len, buffer))
                if available <= 0:
                    flush()
                    available = max_chars
                if len(remainder) > available:
                    split_at = remainder.rfind(" ", 0, available + 1)
                    if split_at < available // 2:
                        split_at = available
                    part, remainder = remainder[:split_at], remainder[split_at:].lstrip()
                else:
                    part, remainder = remainder, ""
                if start is None:
                    start = page_no
                end = page_no
                if part.strip():
                    buffer.append(part)
                    methods.add(method)
                    if element.get("id"):
                        refs.append(str(element["id"]))
                if remainder:
                    flush()
    flush()
    overlap = max(0, min(overlap, max_chars - 1))
    for index in range(1, len(result)):
        previous, current = result[index - 1], result[index]
        if previous.get("_table_element") or current.get("_table_element"):
            continue
        tail = previous["text"][-overlap:].strip() if overlap else ""
        if tail:
            current["text"] = f"{tail}\n{current['text']}"
            current["page_start"] = min(current["page_start"], previous["page_end"])
            current["source_element_ids"] = list(dict.fromkeys(previous["source_element_ids"] + current["source_element_ids"]))
            current["extraction_methods"] = sorted(set(previous["extraction_methods"] + current["extraction_methods"]))
    return result


def local_embedding(text: str, dimensions: int = 384) -> list[float]:
    """Deterministic feature-hash vector. Useful for offline retrieval, not semantic AI."""
    vector = [0.0] * dimensions
    tokens = re.findall(r"[\w-]+", text.lower())
    for token in tokens:
        digest = hashlib.sha256(token.encode()).digest()
        index = int.from_bytes(digest[:4], "big") % dimensions
        vector[index] += 1.0 if digest[4] & 1 else -1.0
    norm = math.sqrt(sum(value * value for value in vector))
    return [value / norm for value in vector] if norm else vector

