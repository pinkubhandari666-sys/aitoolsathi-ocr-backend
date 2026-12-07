# Deploy के बाद OCR Demo टेस्ट

1. Render service deploy होने के बाद `/health` खोलें। `languages.eng`, `languages.hin` और `searchable_pdf_backend` तीनों `true` होने चाहिए।
2. `/docs` खोलें और `POST /ocr-pdf/extract` में `samples/sample_hindi_english_scan.pdf` अपलोड करें। `language=eng+hin`, `dpi=300` चुनें। English और Hindi दोनों lines response में दिखनी चाहिए।
3. `POST /ocr-pdf/searchable` में वही PDF अपलोड करें। डाउनलोड की गई PDF खोलकर English और Hindi शब्द खोजें / select करें।
4. Original sample और output PDF को 200% zoom पर साथ देखकर page artwork compare करें। OCRmyPDF का उद्देश्य original scan को दोबारा JPEG में encode किए बिना invisible text layer जोड़ना है।
5. असली customer PDF से पहले कम-से-कम एक साफ Hindi scan, एक English scan, और एक mixed-language scan पर अलग-अलग परीक्षण करें।

अगर `/health` में कोई language `false` हो या output में Hindi text missing हो, तो production OCR UI से न जोड़ें।


## Searchable PDF diagnostic check

If `/ocr-pdf/searchable` returns an error, copy the `reference` ID from the response. In Render > Application Logs, search for `Searchable PDF processing failed` and inspect the matching traceback. Share that log screenshot for diagnosis. Do not share secrets or environment-variable values.
