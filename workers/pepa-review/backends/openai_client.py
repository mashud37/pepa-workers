"""Call any server that accepts OpenAI's chat format, such as DeepSeek, Kimi, Qwen, Ollama or vLLM, through OpenAI's own library."""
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
# OpenAI's models that answer without thinking first, and those that think at one fixed effort only.
ANSWERS_WITHOUT_THINKING = ("gpt-4",)
FIXED_EFFORT = "-pro"
SIGN_IN_SECONDS = 1800

_lock = threading.Lock()
_clients = {}
_sign_in = {"token": "", "fetched": 0.0}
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
    with room to think for a model that thinks, twice as much for more thinking."""
    if base_url.rstrip("/") != OPENAI_ADDRESS.rstrip("/"):
        return {"max_tokens": max_tokens}
    if model.startswith(ANSWERS_WITHOUT_THINKING):
        return {"max_completion_tokens": max_tokens}
    room = OPENAI_REASONING_TOKENS
    if config.THINKING == "more":
        room = 2 * OPENAI_REASONING_TOKENS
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
    """
    try:
        reply = client.chat.completions.create(
            model=model,
            messages=messages,
            **output_limit(connection["base_url"], model, max_tokens),
            extra_headers=cloud_run_headers(connection["base_url"]),
            extra_body=thinking_fields(connection["base_url"], model),
        )
    except openai.APIConnectionError as error:
        raise SystemExit(f"Could not reach the LLM server at {connection['base_url']}: {error}")
    except (openai.AuthenticationError, openai.PermissionDeniedError):
        raise SystemExit("The model server refused the API key: it may have expired or been revoked. Add a new key and run again.")
    except openai.APIStatusError as error:
        raise SystemExit(f"LLM server error {error.status_code}: {error}")
    count_usage(model, reply.usage)
    choice = reply.choices[0]
    if choice.message.refusal or choice.finish_reason == "content_filter":
        raise SystemExit("The model declined to answer this request.")
    return {
        "text": drop_thinking(choice.message.content or ""),
        "truncated": choice.finish_reason == "length",
    }


def complete(system, prompt, max_tokens, model):
    """Send one system and user message pair and return the whole answer, continuing it when it reaches max_tokens.

    Raises:
        SystemExit: the server stayed unreachable or refused the request.
    """
    connection = config.llm_connection()
    client = make_client(connection)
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
    if not "".join(parts).strip():
        raise SystemExit("The model returned no answer. Try again, or set thinking to off.")
    if reply["truncated"]:
        print("The model stopped at its length limit; the text ends where it stopped.", file=sys.stderr)
    return "\n\n".join(parts)


# ---- Tokens used ----

def count_usage(model, usage):
    """Add one answer's token counts to this model's totals; a server that reports none adds nothing."""
    if usage is None:
        return
    prompt_tokens = usage.prompt_tokens or 0
    completion_tokens = usage.completion_tokens or 0
    with _lock:
        totals = _usage.setdefault(model, {"input": 0, "output": 0, "calls": 0})
        totals["input"] += prompt_tokens
        totals["output"] += completion_tokens
        totals["calls"] += 1


def usage_snapshot():
    """Tokens used per model in this run, as the server reported them."""
    with _lock:
        return {model: dict(totals) for model, totals in _usage.items()}
