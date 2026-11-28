"""Call any server that accepts OpenAI's chat format, such as DeepSeek, Kimi, Qwen, Ollama or vLLM, through OpenAI's own library."""
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from urllib.parse import urlparse

import openai

import config
from backends.anthropic_client import CONTINUATIONS, CONTINUE_PROMPT, whole_paragraphs

TIMEOUT_SECONDS = 600
RETRIES = 4
NO_KEY = "no-key"
CLOUD_RUN_HOST = ".run.app"
# Ollama's own port: a model it serves thinks before answering unless asked not to, which on a laptop's processor takes minutes.
OLLAMA_PORT = ":11434"
OPENAI_ADDRESS = os.environ.get("PEPA_OPENAI_ADDRESS", "https://api.openai.com/v1")
# OpenAI's reasoning models count their thinking in the output limit, so they get this much more room.
OPENAI_REASONING_TOKENS = 16000
SIGN_IN_SECONDS = 1800
# OpenAI's models that answer without thinking first; its newer models think, and bill it as output.
ANSWERS_WITHOUT_THINKING = ("gpt-4",)
# OpenAI's models that think at one fixed effort only.
FIXED_EFFORT = "-pro"
# OpenAI's Batch API: answers within 24 hours at half price, and only at OpenAI's own address.
BATCH_ENDPOINT = "/v1/chat/completions"
BATCH_MAX_REQUESTS = 50_000
BATCH_MAX_BYTES = 180_000_000
BATCH_ENDED = [
    "completed",
    "failed",
    "expired",
    "cancelled",
]

_lock = threading.Lock()
_clients = {}
_sign_in = {"token": "", "fetched": 0.0}
_gate = {"semaphore": None}
_usage = {}


def make_client(connection):
    """One client per server and key, shared by every thread so they share its connections."""
    key = connection["api_key"] or NO_KEY
    with _lock:
        if (connection["base_url"], key) not in _clients:
            _clients[(connection["base_url"], key)] = openai.OpenAI(
                base_url=connection["base_url"],
                api_key=key,
                timeout=TIMEOUT_SECONDS,
                max_retries=RETRIES,
            )
        return _clients[(connection["base_url"], key)]


def calls_in_flight():
    """One semaphore sized to the concurrency setting, so every thread together stays under the cap."""
    with _lock:
        if _gate["semaphore"] is None:
            _gate["semaphore"] = threading.BoundedSemaphore(config.load()["concurrency"])
        return _gate["semaphore"]


def cloud_run_headers(base_url):
    """Google's sign-in for a model on Cloud Run, which admits only your own account; nothing for any other server.
    The token comes from gcloud and is reused for half an hour, half its lifetime, since fetching one takes seconds."""
    host = urlparse(base_url).hostname or ""
    if not host.endswith(CLOUD_RUN_HOST):
        return {}
    with _lock:
        expired = time.monotonic() - _sign_in["fetched"] > SIGN_IN_SECONDS
        if not _sign_in["token"] or expired:
            gcloud = shutil.which("gcloud")
            if gcloud is None:
                raise SystemExit("A model on Cloud Run needs the gcloud command, signed in with: gcloud auth login")
            made = subprocess.run([gcloud, "auth", "print-identity-token"], capture_output=True, text=True)
            if made.returncode != 0:
                raise SystemExit(f"gcloud could not sign in to Cloud Run: {made.stderr.strip()}")
            _sign_in["token"] = made.stdout.strip()
            _sign_in["fetched"] = time.monotonic()
        return {"X-Serverless-Authorization": f"Bearer {_sign_in['token']}"}


def output_limit(base_url, model, max_tokens):
    """The output limit field this server takes: OpenAI's own models refuse max_tokens and want max_completion_tokens,
    and those that think count their thinking in it, so they get the thinking room on top."""
    if base_url.rstrip("/") != OPENAI_ADDRESS.rstrip("/"):
        return {"max_tokens": max_tokens}
    room = 0
    if reasons(model):
        room = OPENAI_REASONING_TOKENS * config.THINKING_ROOM[config.THINKING]
    return {"max_completion_tokens": max_tokens + room}


def least_effort(model):
    """The least thinking an OpenAI model takes: "low" for the o-series, "minimal" for gpt-5 and its mini and nano, "none" for later ones."""
    if model.startswith("o"):
        return "low"
    if model == "gpt-5" or model.startswith("gpt-5-"):
        return "minimal"
    return "none"


def thinking_fields(base_url, model):
    """The request field for how much the model thinks: always off on an Ollama server; for OpenAI's own models
    that take an effort, the least they take when thinking is off and high when it is more; else nothing."""
    if OLLAMA_PORT in base_url:
        return {"reasoning_effort": "none"}
    on_openai = base_url.rstrip("/") == OPENAI_ADDRESS.rstrip("/")
    can_change = not model.startswith(ANSWERS_WITHOUT_THINKING) and not model.endswith(FIXED_EFFORT)
    if not on_openai or not can_change:
        return {}
    if config.THINKING == "off":
        return {"reasoning_effort": least_effort(model)}
    if config.THINKING == "more":
        return {"reasoning_effort": "high"}
    return {}


def drop_thinking(text):
    """Remove the reasoning some open models write between think tags before their answer; nothing is left when it never finished thinking."""
    answer = text.strip()
    if answer.startswith("<think>"):
        if "</think>" not in answer:
            return ""
        answer = answer.split("</think>", 1)[1]
    return answer.strip()


def _send(client, connection, model, messages, max_tokens):
    """One request to the server.

    Returns:
        dict with "text", the answer, and "truncated", True when it stopped at max_tokens.

    Raises:
        RuntimeError: the server stayed busy or unreachable, or the prompt is too long for the
            model's context; the paper is skipped and a re-run tries it again.
        SystemExit: the server refused the request, for example a wrong key or model name.
    """
    try:
        with calls_in_flight():
            reply = client.chat.completions.create(
                model=model,
                messages=messages,
                **output_limit(connection["base_url"], model, max_tokens),
                extra_headers=cloud_run_headers(connection["base_url"]),
                extra_body=thinking_fields(connection["base_url"], model),
            )
    except (openai.APIConnectionError, openai.RateLimitError, openai.InternalServerError) as error:
        raise RuntimeError(f"LLM server unavailable at {connection['base_url']}: {error}")
    except openai.BadRequestError as error:
        if "context" in str(error).lower():
            raise RuntimeError(f"prompt too long for the model's context: {error}")
        raise SystemExit(f"LLM server refused the request: {error}")
    except (openai.AuthenticationError, openai.PermissionDeniedError):
        raise SystemExit("The model server refused the API key: it may have expired or been revoked. Add a new key and run again.")
    except openai.APIStatusError as error:
        raise SystemExit(f"LLM server error {error.status_code}: {error}")
    count_usage(model, reply.usage, batch=False)
    choice = reply.choices[0]
    return {
        "text": drop_thinking(choice.message.content or ""),
        "truncated": choice.finish_reason == "length",
    }


def complete(system, prompt, max_tokens, quality=False):
    """Send one system and user message pair and return the whole answer, from the quality model when asked,
    continuing it when it reaches max_tokens."""
    connection = config.llm_connection()
    client = make_client(connection)
    model = connection["model"]
    if quality:
        model = connection["quality_model"]
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": prompt},
    ]
    parts = []
    for round_number in range(1 + CONTINUATIONS):
        reply = _send(client, connection, model, messages, max_tokens)
        kept = whole_paragraphs(reply["text"])
        last_round = round_number == CONTINUATIONS
        if not reply["truncated"] or last_round or not kept:
            parts.append(reply["text"])
            break
        parts.append(kept)
        messages.append({"role": "assistant", "content": kept})
        messages.append({"role": "user", "content": CONTINUE_PROMPT})
    if reply["truncated"]:
        print("The model stopped at its length limit; the text ends where it stopped.", file=sys.stderr)
    return "\n\n".join(parts)


def reasons(model):
    return not model.startswith(ANSWERS_WITHOUT_THINKING)


# ---- Tokens used ----

def count_usage(model, usage, batch):
    """Add one answer's token counts to this model's totals; a server that reports none adds nothing.
    `usage` is the reply's usage, as an object from the library or a dict from a batch file."""
    if usage is None:
        return
    if not isinstance(usage, dict):
        usage = usage.model_dump()
    prompt_tokens = usage.get("prompt_tokens") or 0
    completion_tokens = usage.get("completion_tokens") or 0
    with _lock:
        totals = _usage.setdefault(model, {"input": 0, "output": 0, "batch_input": 0, "batch_output": 0, "calls": 0})
        if batch:
            totals["batch_input"] += prompt_tokens
            totals["batch_output"] += completion_tokens
        else:
            totals["input"] += prompt_tokens
            totals["output"] += completion_tokens
        totals["calls"] += 1


def usage_snapshot():
    """Tokens used per model since the last reset, the basis for the run's cost estimate."""
    with _lock:
        return {model: dict(totals) for model, totals in _usage.items()}


def reset_usage():
    with _lock:
        _usage.clear()


# ---- Batch ----

def batch_available():
    """Whether the server in use takes batches: OpenAI's own address does, other servers in its format do not."""
    base_url = config.get("llm_base_url") or ""
    return base_url.rstrip("/") == OPENAI_ADDRESS.rstrip("/")


def batch_files(requests, connection):
    """The batch file lines for these requests, grouped per model and under OpenAI's count and size ceilings,
    since one batch file may name only one model."""
    files = []
    by_model = {}
    for request in requests:
        by_model.setdefault(request.get("model") or connection["model"], []).append(request)
    for model, model_requests in by_model.items():
        lines = []
        size = 0
        for request in model_requests:
            body = {
                "model": model,
                "messages": [
                    {"role": "system", "content": request["system"]},
                    {"role": "user", "content": request["prompt"]},
                ],
            }
            body.update(output_limit(connection["base_url"], model, request["max_tokens"]))
            body.update(thinking_fields(connection["base_url"], model))
            line = json.dumps({"custom_id": request["custom_id"], "method": "POST", "url": BATCH_ENDPOINT, "body": body})
            line_bytes = len(line.encode("utf-8")) + 1
            if lines and (len(lines) >= BATCH_MAX_REQUESTS or size + line_bytes > BATCH_MAX_BYTES):
                files.append({"model": model, "lines": lines})
                lines = []
                size = 0
            lines.append(line)
            size += line_bytes
        files.append({"model": model, "lines": lines})
    return files


def wait_for_batch(client, batch_id, on_progress):
    """Check the batch every poll interval until it ends and return it; on Ctrl-C ask OpenAI to stop it, then stop."""
    poll = config.load()["batch_poll_seconds"]
    try:
        while True:
            batch = client.batches.retrieve(batch_id)
            counts = batch.request_counts
            total = counts.total if counts else 0
            completed = counts.completed if counts else 0
            failed = counts.failed if counts else 0
            if on_progress:
                on_progress({"state": batch.status, "succeeded": completed, "errored": failed, "processing": max(0, total - completed - failed)})
            if batch.status in BATCH_ENDED:
                return batch
            time.sleep(poll)
    except KeyboardInterrupt:
        try:
            client.batches.cancel(batch_id)
        except openai.OpenAIError:
            pass
        raise


def batch_answers(client, batch, model):
    """The text of every request the ended batch answered, by its custom id; refusals and failures are left out."""
    answers = {}
    if not batch.output_file_id:
        return answers
    for line in client.files.content(batch.output_file_id).text.splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        response = row.get("response") or {}
        if response.get("status_code") != 200:
            continue
        body = response["body"]
        count_usage(model, body.get("usage"), batch=True)
        message = body["choices"][0]["message"]
        if message.get("refusal"):
            continue
        answers[row["custom_id"]] = drop_thinking(message.get("content") or "")
    return answers


def run_batch(requests, on_progress=None, on_created=None):
    """Run many calls through OpenAI's Batch API and wait for the answers, like the Claude batch.

    Args:
        requests: list of {custom_id, system, prompt, max_tokens, model}.
        on_progress: called each check with {state, succeeded, errored, processing}.
        on_created: called with each batch id as soon as it is sent, so paid work can be recovered.

    Returns:
        dict mapping custom_id to the answer, for every request answered; a missing id failed.
    """
    connection = config.llm_connection()
    client = make_client(connection)
    answers = {}
    for batch_file in batch_files(requests, connection):
        content = ("\n".join(batch_file["lines"]) + "\n").encode("utf-8")
        uploaded = client.files.create(file=("batch.jsonl", content), purpose="batch")
        batch = client.batches.create(input_file_id=uploaded.id, endpoint=BATCH_ENDPOINT, completion_window="24h")
        if on_created:
            on_created(batch.id)
        ended = wait_for_batch(client, batch.id, on_progress)
        answers.update(batch_answers(client, ended, batch_file["model"]))
    return answers
