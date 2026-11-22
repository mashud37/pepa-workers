# pepa-prep

Turns PDFs into clean text that the other workers can read: papers and scanned volumes. It runs on
your computer and calls no model.

## How it works

Each PDF becomes one text file. A scan is read with Tesseract first. Headers, footers, page numbers
and reference lists are removed. Every document is also kept whole, every page included, in the
**complete** folder under **Prepared text**.

## Use it

1. Put PDFs in its **PDFs to prepare** folder: **Copy files here** on its page, or **Copy PDFs in**
   on **Library**.
2. Run **extract**.
3. The results are under **Prepared text**. Open any file to read it.

Scanned PDFs need Tesseract. On Windows, install it with `winget install UB-Mannheim.TesseractOCR`.
