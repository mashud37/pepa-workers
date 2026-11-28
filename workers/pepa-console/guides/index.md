# Getting started

pepa is a set of workers for academic reading and writing. Each one does one job: prepare PDFs,
summarise papers, search what has been read, map a field, ask about the literature, or outline an
argument. Each works on its own, so use only the ones you need.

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

Summaries, chats, notes, outlines and checks call a language model: Claude or OpenAI, which need an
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
4. **Search** finds papers by their words, their meaning or a whole text of yours, in the whole
   library or in one list.
5. **Map** sorts the papers into themes, by who cites whom, or both, and draws each paper as a dot
   beside the papers closest to it.
6. **Ask** chats with papers you pick, puts a question to the literature (the closest papers, a
   list, or a theme of a map), or works on your own text: notes on your points, an outline of your
   idea, or a check of your draft.

Wherever papers are listed, tick them (Shift-click ticks a range) to ask about them, add them to a
list or find papers like them. Every chat, set of notes, map, outline and check can be renamed or
deleted from its page, and so can an item from the Library; Undo brings it back. Every run shows in
the chip at the bottom left, on every page.

## The workers

| Worker | What it does |
|---|---|
| [pepa-prep](pepa-prep.md) | Turns PDFs into clean text |
| [pepa-sum](pepa-sum.md) | Summarises each paper: a brief, a paragraph rundown and checked quotes |
| [pepa-read](pepa-read.md) | Searches everything prepared and summarised; keeps literature lists |
| [pepa-review](pepa-review.md) | Maps a field into themes, answers questions about it, gathers literature notes, finds gaps in a text, looks up citations |
| [pepa-plan](pepa-plan.md) | Outlines a paper idea paragraph by paragraph |
