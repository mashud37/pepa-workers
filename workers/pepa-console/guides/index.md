# Getting started

pepa is a set of workers for academic reading and writing. Each one does one job: prepare PDFs,
summarise papers, search what has been read, explore a literature, outline an argument, or sketch a
section to test an idea. Each works on its own, so use only the ones you need.

## Install

With Python 3.10 or newer installed, open PowerShell (a terminal on macOS or Linux) and run:

```
pip install pepa-workers
pepa-console
```

The console opens in your browser. Closing the PowerShell window stops it, and `pepa-console`
starts it again.

## Where your files live

Every worker keeps its files in one project folder, `pepa-workers` in your home folder. The
**Folders** page shows each worker's folders and changes any of them, including the project
folder itself. A folder of papers you already have can be linked there; pepa only ever reads it.

## Keys

Summaries, notes, outlines and sketches call a language model: Claude or OpenAI, which need an
API key, or a model on this computer, which needs none. Preparing PDFs
and searching call no model. Choose the model on the **Models** page; a key added there reaches
every worker that needs it. Steps marked **API costs** are billed to that key and show their cost
before they run.

## Models

Every worker writes with the model chosen on the **Models** page: Claude, OpenAI, or one running
on this computer. [Models](models.md) explains the choices.

## A first run

1. On **Library**, drop some PDFs on the page, or press **Copy PDFs in** and choose them.
2. **Process items** opens for the new papers. Press **Run**: they are prepared, summarised and
   indexed for search, and each paper shows its progress.
3. Click a finished paper's name to read its brief, its paragraph rundown and its quotes.
4. **Explore** searches the papers, or one list's papers, by their words, their meaning or a whole
   text of yours, maps them into themes, and answers questions about them, as an answer or as notes on your points.
5. **Develop** outlines an idea paragraph by paragraph, writes an outline out as a sketch, and checks
   a text's argument and the papers it misses.

Wherever papers are listed, tick them (Shift-click ticks a range) to ask about them, add them to a
list or find papers like them. Every run shows in the chip at the bottom left, on every page.

## The workers

| Worker | What it does |
|---|---|
| [pepa-prep](pepa-prep.md) | Turns PDFs into clean text |
| [pepa-sum](pepa-sum.md) | Summarises each paper: a brief, a paragraph rundown and checked quotes |
| [pepa-read](pepa-read.md) | Searches everything prepared and summarised; keeps literature lists |
| [pepa-review](pepa-review.md) | Maps a field into themes, answers questions about it, gathers literature notes, finds gaps in a text, looks up citations |
| [pepa-plan](pepa-plan.md) | Outlines a paper idea paragraph by paragraph |
| [pepa-draft](pepa-draft.md) | Sketches a paper in prose from an outline and literature notes |
