import shutil
from dataclasses import dataclass
from typing import Protocol

import fitz


@dataclass
class OCRResult:
    text: str
    confidence_mean: float | None
    confidence_sample_count: int


class OCRAdapter(Protocol):
    def extract_pdf_page(self, page: fitz.Page) -> OCRResult: ...


class TesseractOCRAdapter:
    def __init__(self, executable: str = "tesseract"):
        self.executable = shutil.which(executable)
        if not self.executable:
            raise RuntimeError("OCR is enabled but the configured Tesseract executable is unavailable")

    def extract_pdf_page(self, page: fitz.Page) -> OCRResult:
        import pytesseract
        from PIL import Image

        pytesseract.pytesseract.tesseract_cmd = self.executable
        pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
        image = Image.frombytes("RGB", [pixmap.width, pixmap.height], pixmap.samples)
        data = pytesseract.image_to_data(image, output_type=pytesseract.Output.DICT)
        text = pytesseract.image_to_string(image)
        confidences = [float(value) for value in data.get("conf", []) if str(value).replace(".", "", 1).isdigit() and float(value) >= 0]
        mean = round(sum(confidences) / len(confidences), 2) if confidences else None
        return OCRResult(text=text, confidence_mean=mean, confidence_sample_count=len(confidences))
