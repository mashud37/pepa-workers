# Models

Summaries, notes, outlines and sketches are written by a language model. On the **Models** page,
choose one of three providers: Anthropic (Claude), OpenAI, or a model running on this computer.

## Choosing a model

1. On **Models**, pick the provider.
2. For Anthropic or OpenAI, paste its API key; the models that key can use appear in the menu.
3. Pick a model. **Choose per worker** gives one worker a different model.

pepa-review and pepa-plan use two models: one for the many short steps, such as labelling every
paragraph, and one for the writing.

Batch mode halves the price of a large run. It works with Claude and with OpenAI; a model on
another server runs without it.

## A model on this computer

With [Ollama](https://ollama.com) installed, `ollama pull qwen3:8b` fetches a model. Its address is
`http://localhost:11434/v1` and its name `qwen3:8b`, and nothing leaves the computer.

pepa-sum sends each paper whole when it fits the model's context window, 32,768 tokens unless
`CONTEXT_TOKENS` in pepa-sum's `env.yaml` says otherwise. Ollama drops whatever goes past its own
context length, so start it with `OLLAMA_CONTEXT_LENGTH` set to the same number.

## Embeddings

pepa-review's index and pepa-draft's style matching compare texts by their embeddings, a list of
numbers for each text. Both use Gemini unless the Models page names OpenAI or a model on this
computer (`ollama pull bge-m3`). A hosted provider's key goes in the **Embeddings** card on **Models**.

The index records the model that built it and refuses any other. After a change, rebuild it: run
pepa-review's index command with **Rebuild from scratch** ticked.
