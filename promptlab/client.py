"""One place that talks to Azure OpenAI.

Rate limits: the SDK retries 429 and 5xx responses by itself and honours the
Retry-After header Azure sends. We only set how many times (`max_retries`).
There is no second retry layer on top - it would multiply the attempts.

Every call returns a `Call` with the answer, token usage and latency, so the
same numbers can be logged, compared and costed.

Recorded answers (the CI demo): `use_recording(record=file)` appends every answer to a
file; `use_recording(replay=file_or_folder)` serves answers from such files and never
calls the model, so a pipeline runs without the key. An answer is found by a hash of
the model, the rendered messages, the schema and the parameters: change one word of
the prompt and the old recording no longer fits.
"""
import hashlib
import json
import logging
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from openai import AzureOpenAI

from . import config

_client = None
_record_to = None            # Path: append every answer here
_replay = None               # dict key -> recorded answer: never call the model
_lock = threading.Lock()


def get_client(max_retries: int = 6) -> AzureOpenAI:
    global _client
    if _client is None:
        if not config.ENDPOINT or not config.API_KEY:
            raise RuntimeError("AZURE_OPENAI_ENDPOINT / AZURE_OPENAI_API_KEY are not set - "
                               "copy .env.example to .env and fill it in.")
        _client = AzureOpenAI(azure_endpoint=config.ENDPOINT, api_key=config.API_KEY,
                              api_version=config.API_VERSION, max_retries=max_retries)
        show_retries()   # the group shares one limit: every retry prints a line
    return _client


def show_retries():
    """Print a line every time the SDK retries a request (for example on 429)."""
    logging.basicConfig(format="%(asctime)s %(name)s %(message)s")
    logging.getLogger("openai").setLevel(logging.INFO)


def use_recording(record=None, replay=None):
    """Record answers to a .jsonl file, or replay them from a file or a folder of files."""
    global _record_to, _replay
    _record_to = Path(record) if record else None
    _replay = None
    if replay:
        p = Path(replay)
        files = sorted(p.glob("*.jsonl")) if p.is_dir() else [p]
        if not files or not all(f.is_file() for f in files):
            raise FileNotFoundError(f"no recorded answers in {replay}")
        _replay = {}
        for f in files:
            for line in f.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    row = json.loads(line)
                    _replay[row["key"]] = row
    return len(_replay) if _replay is not None else 0


def _key(kind, model, messages, schema, params):
    blob = json.dumps({"kind": kind, "model": model, "messages": messages, "params": params,
                       "schema": schema.__name__ if schema else None}, sort_keys=True, ensure_ascii=False,
                      default=str)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def _replayed(key, schema):
    row = _replay.get(key)
    if row is None:
        return Call(error="NotRecorded: no recorded answer for this prompt and ticket")
    parsed = schema.model_validate(row["parsed"]) if schema and row.get("parsed") is not None else None
    return Call(text=row["text"], parsed=parsed, input_tokens=row["input_tokens"],
                output_tokens=row["output_tokens"], latency_s=row["latency_s"],
                model_seen=row["model_seen"], error=row.get("error", ""))


def _record(key, kind, call):
    """Only answers are recorded (a refusal or a cut answer too); a failed request never gets here."""
    if _record_to is None:
        return
    row ={"key": key, "kind": kind, "text": call.text,
           "parsed": call.parsed.model_dump() if call.parsed is not None else None,
           "input_tokens": call.input_tokens, "output_tokens": call.output_tokens,
           "latency_s": round(call.latency_s, 3), "model_seen": call.model_seen, "error": call.error}
    with _lock:
        _record_to.parent.mkdir(parents=True, exist_ok=True)
        with _record_to.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


@dataclass
class Call:
    text: str = ""
    parsed: Any = None
    input_tokens: int = 0
    output_tokens: int = 0
    latency_s: float = 0.0
    model_seen: str = ""        # the model version that actually answered
    error: str = ""
    notes: list = field(default_factory=list)   # checks done in code after the call
    raw: Any = field(default=None, repr=False)

    @property
    def ok(self) -> bool:
        return not self.error

    @property
    def cost_usd(self) -> float:
        return (self.input_tokens * config.PRICE_IN + self.output_tokens * config.PRICE_OUT) / 1e6


def chat(messages, temperature=0.0, max_tokens=300, seed=None, model=None, **kw) -> Call:
    """Plain text answer."""
    model = model or config.DEPLOYMENT
    key = _key("chat", model, messages, None, dict(temperature=temperature, max_tokens=max_tokens,
                                                   seed=seed, **kw))
    if _replay is not None:
        return _replayed(key, None)
    t0 = time.time()
    try:
        r = get_client().chat.completions.create(
            model=model, messages=messages, temperature=temperature,
            max_tokens=max_tokens, seed=seed, **kw)
    except Exception as e:  # noqa: BLE001 - the caller decides what to do with errors
        return Call(error=f"{type(e).__name__}: {e}", latency_s=time.time() - t0)
    call = Call(text=r.choices[0].message.content or "", input_tokens=r.usage.prompt_tokens,
                output_tokens=r.usage.completion_tokens, latency_s=time.time() - t0,
                model_seen=r.model, raw=r)
    _record(key, "chat", call)
    return call


def parse(messages, schema, temperature=0.0, max_tokens=300, seed=None, model=None) -> Call:
    """Answer that must follow a pydantic schema (JSON schema, strict mode).

    Strict mode guarantees the SHAPE of the answer, not that the values are right.
    What can still go wrong: the model refuses, the answer is cut at max_tokens,
    or the values are valid but wrong.
    """
    model = model or config.DEPLOYMENT
    key = _key("parse", model, messages, schema, dict(temperature=temperature, max_tokens=max_tokens,
                                                      seed=seed))
    if _replay is not None:
        return _replayed(key, schema)
    t0 = time.time()
    try:
        r = get_client().chat.completions.parse(
            model=model, messages=messages, response_format=schema,
            temperature=temperature, max_tokens=max_tokens, seed=seed)
    except Exception as e:  # noqa: BLE001
        return Call(error=f"{type(e).__name__}: {e}", latency_s=time.time() - t0)
    msg = r.choices[0].message
    call = Call(text=msg.content or "", parsed=msg.parsed, input_tokens=r.usage.prompt_tokens,
                output_tokens=r.usage.completion_tokens, latency_s=time.time() - t0,
                model_seen=r.model, raw=r)
    if getattr(msg, "refusal", None):
        call.error = f"refusal: {msg.refusal}"
    elif r.choices[0].finish_reason == "length":
        call.error = "truncated at max_tokens"
    elif msg.parsed is None:
        call.error = "no parsed output"
    _record(key, "parse", call)
    return call
