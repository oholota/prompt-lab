"""The prototype's call log: one JSON line per model call, in logs/calls.jsonl.

Without it a prototype cannot answer the first questions after a complaint:
which prompt version wrote this reply, which model version answered, what did it cost.
logs/ is in .gitignore: the log stays on your laptop.

    from promptlab import calllog
    calllog.record(t, used, ticket_id="T035")   # after pipeline.triage
    calllog.summary(calllog.read())               # cost and latency per prompt version
"""
import json
import uuid
from datetime import datetime

import pandas as pd

from . import config

LOG = config.ROOT / "logs" / "calls.jsonl"
STEPS = ("classify", "extract", "reply")


def record(t, used: dict, source: str = "app", ticket_id: str = "") -> list:
    """Write one line per model call of a triage to LOG and return the rows.

    t     the Triage that pipeline.triage returned; t.calls are its calls in step order
    used  which prompt each step ran: {"classify": Prompt, "extract": Prompt, "reply": Prompt}
    """
    run = uuid.uuid4().hex[:8]          # the calls of one triage share this id
    rows = []
    for step, call in zip(STEPS, t.calls):
        p = used[step]
        # Part 2 of the prototype: fill in the values marked TODO, then append the row to LOG.
        row = {
            "time": datetime.now().astimezone().isoformat(timespec="seconds"),
            "run": run,
            "source": source,
            "ticket_id": ticket_id,
            "ticket": t.ticket,
            "step": step,
            "prompt": None,          # TODO: which prompt and version ran: p.label
            "prompt_sha": None,      # TODO: p.sha (it changes with every edit of the file)
            "model_version": None,   # TODO: the model version that answered: call.model_seen
            "input_tokens": None,    # TODO: call.input_tokens
            "output_tokens": None,   # TODO: call.output_tokens
            "latency_s": None,       # TODO: round(call.latency_s, 2)
            "cost_usd": None,        # TODO: round(call.cost_usd, 6)
            "error": call.error,
            "route": t.route,
        }
        # TODO: append the row to LOG as one line: json.dumps(row, ensure_ascii=False) + "\n"
        #       Create the folder first (LOG.parent.mkdir(exist_ok=True)) and open LOG with mode "a" and encoding="utf-8".
        rows.append(row)
    return rows


def read(last: int = 0) -> list:
    """The logged rows, oldest first; `last` keeps only the calls of the last N triages."""
    if not LOG.exists():
        return []
    rows = [json.loads(line) for line in LOG.read_text(encoding="utf-8").splitlines() if line.strip()]
    if last:
        runs = list(dict.fromkeys(r.get("run") for r in rows))[-last:]
        rows = [r for r in rows if r.get("run") in runs]
    return rows


def summary(rows: list) -> pd.DataFrame:
    """Per step and prompt version: calls, failed calls, cost per call, mean latency."""
    df = pd.DataFrame(rows)
    if df.empty or df["prompt"].isna().all():
        return pd.DataFrame()
    df["failed"] = df["error"].fillna("").astype(bool)
    out = df.groupby(["step", "prompt", "prompt_sha"], sort=False).agg(
        calls=("step", "size"), failed=("failed", "sum"),
        cost_per_call=("cost_usd", "mean"), mean_latency_s=("latency_s", "mean"),
        model_version=("model_version", "last"))
    return out.round({"cost_per_call": 6, "mean_latency_s": 2}).reset_index()


def per_ticket(rows: list) -> pd.DataFrame:
    """One line per triage: ticket, route, the summed cost and latency of its calls."""
    df = pd.DataFrame(rows)
    if df.empty or df["cost_usd"].isna().all():
        return pd.DataFrame()
    out = df.groupby("run", sort=False).agg(
        time=("time", "first"), ticket_id=("ticket_id", "first"), route=("route", "last"),
        calls=("step", "size"), cost_usd=("cost_usd", "sum"), latency_s=("latency_s", "sum"))
    return out.round({"cost_usd": 6, "latency_s": 2}).reset_index(drop=True)
