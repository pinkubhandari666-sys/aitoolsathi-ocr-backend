import asyncio
import io
import logging
import os
import uuid
import tempfile
from pathlib import Path

import fitz
import pytesseract
from PIL import Image, ImageOps
from pytesseract import Output
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

APP_VERSION = "0.1.1-diagnostic"
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO").upper())
logger = logging.getLogger("aitoolsathi.ocr")
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "15"))
MAX_PAGES = int(os.getenv("MAX_PAGES", "10"))
MAX_DPI = int(os.getenv("MAX_DPI", "300"))
MAX_BYTES = MAX_UPLOAD_MB * 1024 * 1024
OCR_SEMAPHORE = asyncio.Semaphore(1)

app = FastAPI(
    title="AIToolSathi OCR Backend Demo",
    version=APP_VERSION,
    description=(
        "Hindi/English OCR for scanned PDFs. The searchable-PDF endpoint adds an "
        "invisible text layer while preserving the original page artwork."
    ),
)
origins = [
    item.strip()
    for item in os.getenv(
        "ALLOWED_ORIGINS",
        "https://aitoolsathi.in,https://www.aitoolsathi.in,http://localhost:3000",
    ).split(",")
    if item.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
    expose_headers=["Content-Disposition", "X-OCR-Pages", "X-OCR-Characters", "X-OCR-DPI"],
)

LANGUAGE_MAP = {
    "eng": "eng",
    "hin": "hin",
    "eng+hin": "eng+hin",
}


def _validate_pdf(data: bytes) -> fitz.Document:
    if not data:
        raise HTTPException(400, "Please upload a PDF file.")
    if len(data) > MAX_BYTES:
        raise HTTPException(413, f"PDF must be under {MAX_UPLOAD_MB} MB.")
    if not data.startswith(b"%PDF-"):
        raise HTTPException(400, "Invalid PDF file.")
    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise HTTPException(400, "PDF could not be opened. It may be damaged or encrypted.") from exc
    if doc.is_encrypted:
        doc.close()
        raise HTTPException(400, "Password-protected PDFs are not supported in this demo.")
    if doc.page_count < 1 or doc.page_count > MAX_PAGES:
        doc.close()
        raise HTTPException(400, f"PDF must contain between 1 and {MAX_PAGES} pages.")
    return doc


def _render_for_ocr(page: fitz.Page, dpi: int) -> Image.Image:
    scale = dpi / 72.0
    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), colorspace=fitz.csRGB, alpha=False)
    image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    # OCR-only preprocessing. This image is never written back to the PDF.
    gray = ImageOps.grayscale(image)
    gray = ImageOps.autocontrast(gray, cutoff=1)
    return gray


def _ocr_page(page: fitz.Page, dpi: int, language: str) -> str:
    image = _render_for_ocr(page, dpi)
    config = "--oem 1 --psm 3 preserve_interword_spaces=1"
    try:
        data = pytesseract.image_to_data(
            image,
            lang=language,
            config=config,
            output_type=Output.DICT,
            timeout=90,
        )
    except pytesseract.TesseractNotFoundError as exc:
        raise HTTPException(503, "OCR engine is not installed on the server.") from exc
    except pytesseract.TesseractError as exc:
        message = str(exc)
        if "Failed loading language" in message or "Error opening data file" in message:
            raise HTTPException(503, f"OCR language data unavailable: {language}.") from exc
        raise HTTPException(422, "OCR could not process this page. Try a clearer scan.") from exc

    lines = {}
    count = len(data.get("text", []))
    for i in range(count):
        word = (data["text"][i] or "").strip()
        try:
            confidence = float(data["conf"][i])
        except (ValueError, TypeError):
            confidence = -1
        if not word or confidence < 0:
            continue
        key = (
            data["page_num"][i], data["block_num"][i],
            data["par_num"][i], data["line_num"][i]
        )
        lines.setdefault(key, []).append(word)
    
    return "\n".join(" ".join(words) for words in lines.values())


@app.get("/health")
async def health():
    try:
        langs = set(pytesseract.get_languages(config=""))
    except Exception:
        langs = set()
    return {
        "status": "ok",
        "service": "aitoolsathi-ocr-demo",
        "version": APP_VERSION,
        "tesseract": pytesseract.get_tesseract_version().__str__(),
        "languages": {"eng": "eng" in langs, "hin": "hin" in langs},
        "searchable_pdf_backend": __import__("importlib.util").util.find_spec("ocrmypdf") is not None,
        "max_upload_mb": MAX_UPLOAD_MB,
        "max_pages": MAX_PAGES,
        "max_dpi": MAX_DPI,
    }


async def _read_upload(file: UploadFile) -> bytes:
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(400, "Please choose a PDF file.")
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, f"PDF must be under {MAX_UPLOAD_MB} MB.")
    return data


@app.post("/ocr-pdf/extract")
async def extract_pdf_text(
    file: UploadFile = File(...),
    language: str = Form("eng+hin"),
    dpi: int = Form(300),
):
    if language not in LANGUAGE_MAP:
        raise HTTPException(400, "Language must be eng, hin or eng+hin.")
    if dpi < 150 or dpi > MAX_DPI:
        raise HTTPException(400, f"DPI must be between 150 and {MAX_DPI}.")
    raw = await _read_upload(file)
    async with OCR_SEMAPHORE:
        doc = _validate_pdf(raw)
        try:
            pages = []
            for index, page in enumerate(doc):
                text = _ocr_page(page, dpi, LANGUAGE_MAP[language])
                pages.append({"page": index + 1, "text": text})
            return JSONResponse({
                "success": True,
                "language": language,
                "dpi": dpi,
                "page_count": len(pages),
                "pages": pages,
                "text": "\n\n".join(p["text"] for p in pages),
            })
        finally:
            doc.close()


@app.post("/ocr-pdf/searchable")
async def create_searchable_pdf(
    file: UploadFile = File(...),
    language: str = Form("eng+hin"),
    dpi: int = Form(300),
):
    """Create a searchable PDF using OCRmyPDF's text-layer grafting.

    OCRmyPDF keeps original page artwork instead of rebuilding every page as JPEG.
    It also handles Unicode text layers for supported Tesseract languages.
    """
    if language not in LANGUAGE_MAP:
        raise HTTPException(400, "Language must be eng, hin or eng+hin.")
    if dpi < 150 or dpi > MAX_DPI:
        raise HTTPException(400, f"DPI must be between 150 and {MAX_DPI}.")
    raw = await _read_upload(file)
    async with OCR_SEMAPHORE:
        doc = _validate_pdf(raw)
        page_count = doc.page_count
        doc.close()
        try:
            import ocrmypdf
        except ImportError as exc:
            raise HTTPException(503, "OCRmyPDF is not installed on this server image.") from exc

        with tempfile.TemporaryDirectory(prefix="aits-ocr-") as temp_dir:
            input_path = Path(temp_dir) / "source.pdf"
            output_path = Path(temp_dir) / "searchable.pdf"
            input_path.write_bytes(raw)
            try:
                ocrmypdf.ocr(
                    input_path,
                    output_path,
                    language=LANGUAGE_MAP[language],
                    output_type="pdf",
                    optimize=0,
                    oversample=dpi,
                    skip_text=True,
                    rotate_pages=False,
                    deskew=False,
                    clean=False,
                    remove_background=False,
                    jobs=1,
                    progress_bar=False,
                    use_threads=False,
                    tesseract_timeout=90,
                )
            except Exception as exc:
                # Keep private diagnostics in Render logs only; never log PDF contents.
                error_id = uuid.uuid4().hex[:10]
                logger.exception(
                    "Searchable PDF processing failed; error_id=%s language=%s dpi=%s pages=%s exception_type=%s",
                    error_id, language, dpi, page_count, type(exc).__name__,
                )
                # The client receives only a correlation ID, not internal paths or tracebacks.
                raise HTTPException(
                    422,
                    f"OCR processing failed (reference: {error_id}). Check Render application logs for details.",
                ) from exc
            if not output_path.exists() or output_path.stat().st_size == 0:
                raise HTTPException(500, "OCR engine did not produce an output PDF.")
            result = output_path.read_bytes()
            # Validate generated output before sending it to the browser.
            try:
                check = fitz.open(stream=result, filetype="pdf")
                output_pages = check.page_count
                check.close()
            except Exception as exc:
                raise HTTPException(500, "OCR engine returned an invalid PDF.") from exc
            if output_pages != page_count:
                raise HTTPException(500, "OCR output page count did not match the original PDF.")

        headers = {
            "Content-Disposition": 'attachment; filename="AIToolSathi_Searchable_OCR.pdf"',
            "X-OCR-Pages": str(page_count),
            "X-OCR-DPI": str(dpi),
            "Cache-Control": "no-store",
        }
        return Response(content=result, media_type="application/pdf", headers=headers)
