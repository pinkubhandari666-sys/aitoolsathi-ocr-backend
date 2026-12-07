# AIToolSathi OCR Backend Demo (अलग परीक्षण सेवा)

यह Demo मुख्य वेबसाइट के मौजूदा Backend या किसी टूल को नहीं बदलता। इसे अलग Render Web Service के रूप में deploy करके जाँचना है।

## इसमें क्या है

- Tesseract 5 आधारित Hindi (`hin`) और English (`eng`) OCR
- PDF पेज को OCR के लिए 300 DPI तक render करना
- `/ocr-pdf/extract`: page-wise text JSON
- `/ocr-pdf/searchable`: OCRmyPDF से searchable PDF बनाना। यह original page artwork को JPEG में दोबारा encode नहीं करता; searchable text layer अलग जोड़ी जाती है।
- `/health`: service, Tesseract language packs और limits
- Uploaded PDF को server disk पर स्थायी रूप से save नहीं किया जाता; processing के बाद temporary files हट जाती हैं

## Render पर अलग deploy

1. ZIP extract करके `ocr-backend-demo` folder को अलग GitHub repository में रखें, या उसी repository में अलग folder के रूप में जोड़ें।
2. Render Dashboard → New → Blueprint या Docker Web Service से deploy करें।
3. अलग repository हो तो इस folder की `render.yaml` इस्तेमाल करें। Monorepo में Render service का Root Directory `ocr-backend-demo` रखें।
4. Deploy के बाद `/health` खोलें। `languages.eng` और `languages.hin` true होने चाहिए।
5. Swagger UI `/docs` से PDF upload करके endpoint manually test करें।

## API

### Text extraction
`POST /ocr-pdf/extract` multipart fields:
- `file`: PDF
- `language`: `eng+hin` (default), `eng`, या `hin`
- `dpi`: 150–300 (default 300)

Returns JSON with per-page text.

### Searchable PDF
`POST /ocr-pdf/searchable` uses the same fields and returns `application/pdf`. OCRmyPDF/Tesseract adds a Unicode text layer while retaining original page artwork. Pages that already contain text are skipped (`skip_text`) to avoid duplicating an existing text layer.

## Limits and caveats

- Demo limits: 15 MB, 10 pages, one OCR job at a time, up to 300 DPI.
- OCR accuracy depends on scan clarity, skew, handwriting, tables, stamps and language. 300 DPI improves recognition input but cannot restore details absent from the original scan.
- This backend does not implement visual text replacement or exact original font-family detection.
- Do not connect it to the production OCR UI until sample PDFs are tested and the user approves integration.
- Render Free services can sleep when idle and have limited CPU/RAM; larger PDFs may be slow or exceed resource limits. No paid upgrade is configured by this demo.

## Local run

Install Tesseract 5 with `eng` and `hin` trained data, Ghostscript, qpdf, pngquant, then:

```bash
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 10000
```


## Diagnostic update (v0.1.1)

If `/ocr-pdf/searchable` fails, the API response now includes a short reference ID. Open Render **Application Logs** and search for `Searchable PDF processing failed`; the matching entry includes the Python traceback and exception type. Logs do not include the uploaded PDF contents. The Extract endpoint and its OCR behavior are unchanged.


### Compatibility fix (v0.1.2)

`pikepdf` is pinned to `9.11.0` because OCRmyPDF 16.10.4 currently calls the older `Pdf.check()` API. pikepdf 10 renamed this API, which caused the Searchable PDF endpoint to fail. This pin does not change the Extract endpoint or OCR settings.
