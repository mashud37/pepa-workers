# pepa-plan

Turns a paper idea into a paragraph-by-paragraph outline, along a structure the model chooses or a
template written by hand, and gives feedback on how a text builds its argument. Only the model
calls leave the machine.

## How it works

A language model plans the idea paragraph by paragraph and labels each paragraph with the move it
makes (background, method, finding and so on). The structure is the model's own, or follows a
template written by hand, and the outline is refined through feedback until it is ready.

```mermaid
flowchart LR
    IDEA[/"idea"/] --> GEN["outline"]
    TPL[/"template"/] --> GEN
    GEN -->|"feedback"| GEN
    GEN --> OUT[("output/ outline .md")]
```

## Setup

```powershell
pip install -r requirements.txt
python manage.py install
```

Add the Anthropic key to `secrets.yaml`, or set `backend`, `llm_base_url` and `llm_model` for
another provider, and put an idea file into `input/`.

## Commands

| Action | Command |
|---|---|
| Outline an idea | `python manage.py outline` |
| Create or list hand-written templates | `python manage.py template` |
| Check a text's argument against a template | `python manage.py review` |
| Show the configuration | `python manage.py config` |
| Check dependencies | `python manage.py install` |
