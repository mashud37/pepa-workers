"""Call any server that accepts OpenAI's chat format, such as DeepSeek, Kimi, Qwen, Ollama or vLLM, through OpenAI's own library."""
import json
import os
import shutil
import subprocess
import threading
import time
import urllib.request
from urllib.parse import urlparse

import openai

import config

TIMEOUT_SECONDS = 600
RETRIES = 4
NO_KEY = "no-key"
CLOUD_RUN_HOST = ".run.app"
# Ollama's own port: a model it serves thinks before answering unless asked not to, which on a laptop's processor takes minutes.
OLLAMA_PORT = ":11434"
OPENAI_ADDRESS = os.environ.get("PEPA_OPENAI_ADDRESS", "https://api.openai.com/v1")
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
_usage = {"input": 0, "output": 0, "calls": 0, "batch_input": 0, "batch_output": 0}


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
    """One semaphore sized to MAX_CONCURRENCY, so every thread together stays under the cap."""
    with _lock:
        if _gate["semaphore"] is None:
            _gate["semaphore"] = threading.BoundedSemaphore(config.throughput('MAX_CONCURRENCY'))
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


def ollama_window(connection):
    """The context window Ollama runs the model with, in tokens, or None when the model sets none and Ollama's default applies.

    Raises:
        OSError: the server did not answer.
    """
    root = connection["base_url"].rstrip("/").removesuffix("/v1")
    asked = json.dumps({"model": connection["model"]}).encode("utf-8")
    request = urllib.request.Request(root + "/api/show", data=asked, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as reply:
        shown = json.loads(reply.read())
    for line in shown.get("parameters", "").splitlines():
        words = line.split()
        if len(words) == 2 and words[0] == "num_ctx":
            return int(words[1])
    return None


def reasons(model):
    return not model.startswith(ANSWERS_WITHOUT_THINKING)


def output_limit(base_url, model, max_tokens):
    """The output limit field this server takes: OpenAI's own models refuse max_tokens and want max_completion_tokens,
    and those that think count their thinking in it, so they get the thinking room on top."""
    if base_url.rstrip("/") != OPENAI_ADDRESS.rstrip("/"):
        return {"max_tokens": max_tokens}
    room = 0
    if reasons(model):
        room = config.thinking_room()
    return {"max_completion_tokens": max_tokens + room}


def least_effort(model):
    """The least thinking an OpenAI model takes: "low" for the o-series, "minimal" for gpt-5 and its mini and nano, "none" for later ones."""
    if model.startswith("o"):
        return "low"
    if model == "gpt-5" or model.startswith("gpt-5-"):
        return "minimal"
    return "none"


def thinking_fields(connection):
    """The request field that sets how much the model thinks: none on an Ollama server, the thinking setting's
    effort for OpenAI's own models that take one, and nothing for any other server, which may not know the field."""
    if OLLAMA_PORT in connection["base_url"]:
        return {"reasoning_effort": "none"}
    model = connection["model"]
    at_openai = connection["base_url"].rstrip("/") == OPENAI_ADDRESS.rstrip("/")
    can_change = reasons(model) and not model.endswith(FIXED_EFFORT)
    effort = config.thinking_level()["openai_effort"]
    if not at_openai or not can_change or not effort:
        return {}
    if effort == "least":
        effort = least_effort(model)
    return {"reasoning_effort": effort}


def drop_thinking(text):
    """Remove the reasoning some open models write between think tags before their answer; nothing is left when it never finished thinking."""
    answer = text.strip()
    if answer.startswith("<think>"):
        if "</think>" not in answer:
            return ""
        answer = answer.split("</think>", 1)[1]
    return answer.strip()


def complete(system, prompt, max_tokens):
    """Send one system and user message pair and return the answer.

    Returns:
        dict with "text", the answer, and "truncated", True when it stopped at max_tokens.

    Raises:
        RuntimeError: the server stayed busy or unreachable, or the paper is too long for the
            model's context; the paper is skipped and a re-run tries it again.
        SystemExit: the server refused the request, for example a wrong key or model name.
    """
    connection = config.llm_connection()
    client = make_client(connection)
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": prompt},
    ]
    try:
        with calls_in_flight():
            reply = client.chat.completions.create(
                model=connection["model"],
                messages=messages,
                **output_limit(connection["base_url"], connection["model"], max_tokens),
                extra_headers=cloud_run_headers(connection["base_url"]),
                extra_body=thinking_fields(connection),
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
    count_usage(reply.usage, batch=False)
    choice = reply.choices[0]
    return {
        "text": drop_thinking(choice.message.content or ""),
        "truncated": choice.finish_reason == "length",
    }


# ---- Tokens used ----

def count_usage(usage, batch):
    """Add one answer's token counts to the run's totals; a server that reports none adds nothing.
    `usage` is the reply's usage, as an object from the library or a dict from a batch file."""
    if usage is None:
        return
    if not isinstance(usage, dict):
        usage = usage.model_dump()
    prompt_tokens = usage.get("prompt_tokens") or 0
    completion_tokens = usage.get("completion_tokens") or 0
    with _lock:
        if batch:
            _usage["batch_input"] += prompt_tokens
            _usage["batch_output"] += completion_tokens
        else:
            _usage["input"] += prompt_tokens
            _usage["output"] += completion_tokens
        _usage["calls"] += 1


def usage_snapshot():
    with _lock:
        return dict(_usage)


def reset_usage():
    with _lock:
        _usage.update(input=0, output=0, calls=0, batch_input=0, batch_output=0)


# ---- Batch ----

def batch_available(base_url):
    """Whether this server takes batches: OpenAI's own address does, other servers in its format do not."""
    return base_url.rstrip("/") == OPENAI_ADDRESS.rstrip("/")


def batch_line(request, connection):
    """One request as a line of the batch file, in the same chat format complete() sends."""
    body = {
        "model": connection["model"],
        "messages": [
            {"role": "system", "content": request["system"]},
            {"role": "user", "content": request["prompt"]},
        ],
    }
    body.update(output_limit(connection["base_url"], connection["model"], request["max_tokens"]))
    body.update(thinking_fields(connection))
    line = {"custom_id": request["custom_id"], "method": "POST", "url": BATCH_ENDPOINT, "body": body}
    return json.dumps(line)


def split_lines(lines):
    """Group batch lines into files under both OpenAI's request count and file size ceilings."""
    groups = []
    group = []
    size = 0
    for line in lines:
        line_bytes = len(line.encode("utf-8")) + 1
        if group and (len(group) >= BATCH_MAX_REQUESTS or size + line_bytes > BATCH_MAX_BYTES):
            groups.append(group)
            group = []
            size = 0
        group.append(line)
        size += line_bytes
    if group:
        groups.append(group)
    return groups


def submit_batch(requests):
    """Upload many requests as batch files and start a batch for each, returning at once.

    Args:
        requests: list of {custom_id, system, prompt, max_tokens}.

    Returns:
        The ids of the batches sent; a very large set is split into several.
    """
    connection = config.llm_connection()
    client = make_client(connection)
    lines = [batch_line(request, connection) for request in requests]
    batch_ids = []
    for group in split_lines(lines):
        content = ("\n".join(group) + "\n").encode("utf-8")
        uploaded = client.files.create(file=("batch.jsonl", content), purpose="batch")
        batch = client.batches.create(input_file_id=uploaded.id, endpoint=BATCH_ENDPOINT, completion_window="24h")
        batch_ids.append(batch.id)
    return batch_ids


def batch_client(base_url):
    """The client a batch sent to this address is checked and collected with, using the key set now."""
    return make_client({"base_url": base_url, "api_key": config.load("LLM_API_KEY")})


def batch_status(base_url, batch_id):
    """Where one batch stands, in the same shape as a Claude batch: its `state` (in_progress or ended) and its request `counts`."""
    batch = batch_client(base_url).batches.retrieve(batch_id)
    counts = batch.request_counts
    total = counts.total if counts else 0
    completed = counts.completed if counts else 0
    failed = counts.failed if counts else 0
    unanswered = max(0, total - completed - failed)
    ended = batch.status in BATCH_ENDED
    return {
        "state": "ended" if ended else "in_progress",
        "counts": {
            "processing": 0 if ended else unanswered,
            "succeeded": completed,
            "errored": failed,
            "canceled": unanswered if batch.status == "cancelled" else 0,
            "expired": unanswered if batch.status == "expired" else 0,
        },
    }


def cancel_batch(base_url, batch_id):
    """Ask OpenAI to stop a batch; requests already answered stay collectable."""
    batch_client(base_url).batches.cancel(batch_id)


def read_file_rows(client, file_id):
    """The rows of one of a batch's result files, or none when the batch has no such file."""
    if not file_id:
        return []
    rows = []
    for line in client.files.content(file_id).text.splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def unanswered_reason(row):
    """Why OpenAI did not answer one request, from its row in the result or error file."""
    error = row.get("error") or {}
    if error.get("message"):
        return f"OpenAI did not answer: {error['message']}"
    body = (row.get("response") or {}).get("body") or {}
    body_error = body.get("error") or {}
    return f"OpenAI refused the request: {body_error.get('message', 'no reason given')}"


def collect_batch(base_url, batch_id):
    """The ended batch's answered `results`, the `truncated` ids cut off at the output limit, and the `problems`, one reason per request not answered."""
    client = batch_client(base_url)
    batch = client.batches.retrieve(batch_id)
    results = {}
    truncated = set()
    problems = []
    if batch.errors and batch.errors.data:
        for error in batch.errors.data:
            problems.append(f"OpenAI refused the batch file: {error.message}")
    rows = read_file_rows(client, batch.output_file_id) + read_file_rows(client, batch.error_file_id)
    for row in rows:
        response = row.get("response") or {}
        if response.get("status_code") != 200:
            problems.append(unanswered_reason(row))
            continue
        body = response["body"]
        count_usage(body.get("usage"), batch=True)
        message = body["choices"][0]["message"]
        if message.get("refusal"):
            problems.append("the model declined to answer")
            continue
        results[row["custom_id"]] = drop_thinking(message.get("content") or "")
        if body["choices"][0].get("finish_reason") == "length":
            truncated.add(row["custom_id"])
    return {"results": results, "truncated": truncated, "problems": problems}
