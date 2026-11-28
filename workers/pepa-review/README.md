# pepa-review

Works with the literature pepa-sum has summarised: gather notes on what the literature says about a set of points,
find works a text is missing, ask questions of the literature, map how a field clusters into
themes, and look up each paper's citation details in Zotero, Crossref or OpenAlex. Only the model,
embedding, OpenAlex and Crossref calls leave the machine.

## How it works

Every summary is embedded into a local index. Each task retrieves the closest works by meaning and
by keyword, and Claude writes the notes, explains each gap, or answers the question. The map
groups all works into thematic threads and names each one.

```mermaid
flowchart LR
    SUM[/"pepa-sum summaries"/] --> IDX[("index")]
    IN[/"points or text"/] --> TASK["review, gaps,<br/>ask, map"]
    IDX --> TASK
    TASK --> OUT[("output/ reports .md")]
```

## Setup

```powershell
pip install -r requirements.txt
python manage.py install
python manage.py index
```

Add the Anthropic and Gemini keys to `secrets.yaml` before building the index, or name other
providers there with `backend` and `embed_provider`.

## Commands

| Action | Command |
|---|---|
| Build or update the index | `python manage.py index` |
| Gather literature notes on a set of points | `python manage.py review` |
| Find works a text is missing | `python manage.py gaps` |
| Find the indexed papers closest to a text | `python manage.py similar --input FILE` |
| Ask questions of the literature | `python manage.py explore` |
| Answer one question about the literature | `python manage.py ask --question TEXT` |
| Map the field into themes | `python manage.py map` |
| Map one theme in finer detail | `python manage.py threadmap` |
| Add the drawing to a map made earlier | `python manage.py place --map FILE` |
| Look up citations in Zotero, Crossref and OpenAlex, in the order given | `python manage.py biblio fetch --zotero-local --sources zotero,own_doi,crossref,openalex_doi` |
| Import, export or graph citation data | `python manage.py biblio ingest` (or `export`, `stats`, `network`) |
| Show the configuration | `python manage.py config` |
| Check dependencies | `python manage.py install` |
