# pepa-console

One local web page for all the pepa workers. Pick a worker, fill in a form, and watch it run;
keys and folders are set once and handed to every worker. It runs each worker through its own
`manage.py` and answers only on this machine.

## How it works

```mermaid
flowchart TD
    USER["Web console"] -->|"run a command"| JOB["Job"]
    KEYS[("Keys and folders<br/>in the user profile")] -->|"environment variables"| JOB
    JOB --> CHILD[("Worker's manage.py<br/>in its own folder")]
    CHILD -->|"live output"| USER
```

| Page | What it does |
|---|---|
| Library | The items and how far each stage has got; drop PDFs on it to add them, tick items to ask about them, add them to a list or process only those, and press Process items to run the stages in order |
| Search | Find papers, in the whole library or one list, by their words, their meaning or a whole text of your own; read a paper with its connections beside it, and keep literature lists |
| Map | Sort the papers into themes, by who cites whom, or both, with each paper drawn as a dot beside the papers closest to it |
| Ask | Chat with papers you pick; put a question to the closest papers, a list or a theme of a map; or get notes on your points, an outline of your idea, or a check of your draft. Each result shows what it was made from and can be renamed or deleted |
| Jobs | Every run, kept for as long as chosen there; the chip at the bottom left shows the runs of the moment on every page |
| Settings | Folders: the project folder, and where each worker reads and writes. Models: the keys, and the models every form offers. Workers: one page per worker, each command as a form with its live log, its settings, and every file it reads or writes. References: Zotero or an export file for looking up citations |
| Guide | How to start, and what each worker does |

## Setup

```powershell
pip install -r requirements.txt
python manage.py install
```

## Commands

| Action | Command |
|---|---|
| Open the web console | `python manage.py` |
| Open any worker's own menu from one list | `python manage.py --cli` |
| List every worker and its commands | `python manage.py status` |
| Run one worker command | `python manage.py run <app> <command>` |
| Check dependencies | `python manage.py install` |
