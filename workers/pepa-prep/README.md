# pepa-prep

Turns a folder of PDFs (papers and scanned volumes) into clean markdown that the other workers can
read. Everything runs locally, with no model calls.

## How it works

Each PDF becomes one markdown file; a scan goes through Tesseract OCR first. Paragraphs are
recovered from the page layout; headers, footers, page numbers and reference lists are stripped.
Each document is also written whole to `output/complete/`, every page included.

```mermaid
flowchart LR
    IN[/"input/ PDFs"/] --> CAT{"route"}
    CAT -->|"paper"| GEOM["recover paragraphs"]
    CAT -->|"scan"| OCR["OCR"] --> GEOM
    GEOM --> OUT[("output/text/ markdown")]
    GEOM --> WHOLE[("output/complete/ whole documents")]
```

## Setup

```powershell
pip install -r requirements.txt
python manage.py install
```

Put the PDFs into `input/`.

## Commands

| Action | Command |
|---|---|
| Convert PDFs to markdown | `python manage.py extract` |
| Show or change the settings | `python manage.py config` |
| Check dependencies | `python manage.py install` |
