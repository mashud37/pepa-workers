# Models

Summaries, notes, outlines and sketches are written by a language model from Anthropic (Claude),
OpenAI, or a server running on this computer.

## Choosing a model

1. On **Models**, paste the key for Anthropic or OpenAI, or give the address of the server on this
   computer.
2. **Show models** lists the models that key or server offers. Tick the ones to offer, then **Save**.
3. Every form that calls a model has a **Model** menu of the ticked models, and remembers the last
   choice. Pick a different one for any run, a follow-up question included.

pepa-review and pepa-plan use two models in some runs: one for the many short steps, such as
labelling every paragraph, and one for the writing.

Batch mode halves the price of a large run. It works with Claude and with OpenAI; a model on
another server runs without it.

## A model on this computer

With [Ollama](https://ollama.com) installed, `ollama pull qwen3:8b` fetches a model. Its address is
`http://localhost:11434/v1` and its name `qwen3:8b`, and nothing leaves the computer.

pepa-sum sends each paper whole when it fits the model's context window, the number given on
**Models** as "Longest text its models read" (usually 32,768 tokens). Ollama drops whatever goes past
its own context length, so start it with `OLLAMA_CONTEXT_LENGTH` set to the same number.

## Thinking

Some models think before they answer. Each worker's page under **Settings › Workers** has "How much the model thinks":
as little as the model allows, its usual amount, or more. A model on this computer never thinks.

## Embeddings

pepa-review's index and pepa-draft's style matching compare texts by their embeddings, a list of
numbers for each text. Both use Gemini unless the Models page names OpenAI or a model on this
computer (`ollama pull bge-m3`). A hosted provider's key goes in the **Embeddings** card on **Models**.

The index records the model that built it and refuses any other. After a change, rebuild it: run
pepa-review's index command with **Rebuild from scratch** ticked.
