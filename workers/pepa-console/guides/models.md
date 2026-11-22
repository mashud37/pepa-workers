# Models

Summaries, notes, outlines and sketches are written by a language model. Each worker uses
Anthropic's Claude unless the **Models** page names another. Any service that accepts OpenAI's chat
format works the same way (experimental): DeepSeek, Kimi, Qwen and GLM, or a model running on this
computer in Ollama, LM Studio or vLLM.

## Choosing a model

1. On **Models**, choose where every worker's model runs: **Claude**, **Another service**, **This
   computer** or **Your own cloud**. **Choose per worker** gives one worker a different model.
2. For Claude, paste its API key.
3. Otherwise, pick the server's address with **Choose** or type it, then **Show models** lists the
   models that server offers.
4. For a hosted service, paste its key in the field below the model. A server on this computer
   needs no key.

pepa-review and pepa-plan use two models: one for the many short steps, such as labelling every
paragraph, and one for the writing.

| Provider | Address |
|---|---|
| DeepSeek | `https://api.deepseek.com/v1` |
| Kimi | `https://api.moonshot.ai/v1`, in mainland China `https://api.moonshot.cn/v1` |
| Qwen | `https://dashscope-intl.aliyuncs.com/compatible-mode/v1`, in mainland China `https://dashscope.aliyuncs.com/compatible-mode/v1` |
| GLM | `https://open.bigmodel.cn/api/paas/v4` |
| Hugging Face | `https://router.huggingface.co/v1` |
| OpenRouter | `https://openrouter.ai/api/v1` |
| Ollama | `http://localhost:11434/v1` |
| LM Studio | `http://localhost:1234/v1` |
| vLLM | `http://localhost:8000/v1` |

Batch mode, which halves the price of a large run, uses Anthropic's batch service and runs only
with Claude.

## A model on this computer

With [Ollama](https://ollama.com) installed, `ollama pull qwen3:8b` fetches a model. Its address is
`http://localhost:11434/v1` and its name `qwen3:8b`, and nothing leaves the computer.

pepa-sum sends each paper whole when it fits the model's context window, 32,768 tokens unless
`CONTEXT_TOKENS` in pepa-sum's `env.yaml` says otherwise. Ollama drops whatever goes past its own
context length, so start it with `OLLAMA_CONTEXT_LENGTH` set to the same number.

## A model in your own cloud

[pepa-host](pepa-host.md) puts a model server on Google Cloud or Azure in your own account. On
**Models**, **Your own cloud** then offers it to every worker.

## Embeddings

pepa-review's index and pepa-draft's style matching compare texts by their embeddings, a list of
numbers for each text. Both use Gemini unless the Models page names another provider. DeepSeek and
Kimi offer no embeddings; Qwen does (`text-embedding-v4`), and Ollama runs one on this computer
(`ollama pull bge-m3`). A hosted provider's key goes in the **Embeddings** card on **Models**.

The index records the model that built it and refuses any other. After a change, rebuild it: run
pepa-review's index command with **Rebuild from scratch** ticked.
