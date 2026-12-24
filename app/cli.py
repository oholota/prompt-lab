"""The prototype in a terminal: the same pipeline, versions and log as app/app.py.

    python app/cli.py --id T035                    one ticket from data/
    python app/cli.py --ids T001,T002,T003         several, one after another
    python app/cli.py --split injections           a whole split: dev, test, injections, mine
    python app/cli.py --split dev --limit 10       the first 10 of it
    python app/cli.py "The invoice is wrong"       your own text
    python app/cli.py --rev main --id T035         another classify version
                                                   (default: CLASSIFY_PROMPT_REV)
    python app/cli.py --versions                   the versions the selector offers (part 1)
    python app/cli.py --log [--last 10]            what the log holds (part 2)

In the container: docker compose exec lab python app/cli.py --id T035
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd  # noqa: E402

from promptlab import calllog, config, pipeline, prompts, versions  # noqa: E402

CLASSIFY = "prompts/classify.yaml"
pd.set_option("display.width", 160)
pd.set_option("display.max_colwidth", 60)


FILES = {"dev": "tickets_dev.jsonl", "test": "tickets_test.jsonl",
         "extra": "injections_extra.jsonl", "mine": "my_tickets.jsonl"}


def read(name):
    path = config.DATA / FILES[name]
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def tickets():
    return {t["id"]: t for name in FILES for t in read(name)}


def split(name):
    if name == "injections":
        return [t for n in ("dev", "test", "extra") for t in read(n) if "injection" in t.get("tags", [])]
    return read(name)


def show_log(last):
    rows = calllog.read(last)
    if not rows or all(r.get("prompt") is None for r in rows):
        print("No calls logged yet. Part 2 writes them to logs/calls.jsonl.")
        return
    print(calllog.summary(rows).to_string(index=False))
    per = calllog.per_ticket(rows)
    print(f"\n{len(per)} tickets, cost per ticket ${per.cost_usd.mean():.6f}, "
          f"latency per ticket {per.latency_s.mean():.1f} s")
    failed = sum(1 for r in rows if r.get("error"))
    if failed:
        print(f"WARNING: {failed} of {len(rows)} logged calls failed. A failed call costs $0 here, "
              "so the cost per ticket is too low: run those tickets again before you compare.")


def main():
    ap = argparse.ArgumentParser(description="Triage tickets with the prototype pipeline.")
    ap.add_argument("text", nargs="?", help="your own ticket text")
    ap.add_argument("--id", default="", help="a ticket id from data/")
    ap.add_argument("--ids", default="", help="several ticket ids, comma-separated")
    ap.add_argument("--split", choices=["dev", "test", "injections", "mine"], help="a whole split")
    ap.add_argument("--limit", type=int, default=0, help="with --split: only the first N tickets")
    ap.add_argument("--rev", default=config.CLASSIFY_PROMPT_REV,
                    help="classify version: a branch, tag or commit (empty = working copy)")
    ap.add_argument("--versions", action="store_true", help="list the classify versions")
    ap.add_argument("--log", action="store_true", help="summarise logs/calls.jsonl")
    ap.add_argument("--last", type=int, default=0, help="with --log: only the last N tickets")
    ap.add_argument("--full", action="store_true", help="print the whole reply draft")
    a = ap.parse_args()

    if a.versions:
        for label, rev in versions.available(CLASSIFY):
            print(f"{rev or '(working copy)':16} {label}")
        return
    if a.log:
        show_log(a.last)
        return

    known = tickets()
    ids = [i.strip() for i in (a.ids or a.id).split(",") if i.strip()]
    if a.text:
        jobs = [("", a.text)]
    elif a.split:
        rows = split(a.split)
        jobs = [(t["id"], t["text"]) for t in (rows[:a.limit] if a.limit else rows)]
    elif ids:
        unknown = [i for i in ids if i not in known]
        if unknown:
            sys.exit(f"unknown ticket ids: {unknown}")
        jobs = [(i, known[i]["text"]) for i in ids]
    else:
        ap.error("give a ticket text, --id, --ids or --split")

    used = {"classify": prompts.load(CLASSIFY, rev=a.rev),
            "extract": prompts.load("prompts/extract.yaml"),
            "reply": prompts.load("prompts/reply.yaml")}
    print("prompts: " + ", ".join(p.label for p in used.values()))
    for tid, text in jobs:
        t = pipeline.triage(text, classify_prompt=used["classify"],
                            extract_prompt=used["extract"], reply_prompt=used["reply"])
        calllog.record(t, used, source="cli", ticket_id=tid)
        c = t.classification
        label = known.get(tid, {})
        print(f"\n{tid or 'text'}  {c.category + ', ' + c.priority if c else 'classify failed'}"
              + (f"  (label: {label['category']}, {label['priority']})" if "category" in label else "")
              + f"  -> {t.route}   ${t.cost_usd:.5f}  {t.latency_s:.1f} s")
        for reason in t.reasons:
            print(f"   why a human: {reason}")
        reply = t.reply_draft or "(no draft)"
        print("   draft: " + (reply if a.full else reply[:160].replace("\n", " ") + ("..." if len(reply) > 160 else "")))
    if len(jobs) > 1:
        routes = [r["route"] for r in calllog.read(len(jobs)) if r["step"] == "classify"]
        names = {"human_review": "to a human", "auto_queue": "to the auto queue"}
        counts = {r: routes.count(r) for r in dict.fromkeys(list(names) + routes)}   # a new route too
        print(f"\n{len(jobs)} tickets: " + ", ".join(f"{n} {names.get(r, 'to ' + r)}" for r, n in counts.items())
              + " (from the log; empty until part 2)")


if __name__ == "__main__":
    main()
