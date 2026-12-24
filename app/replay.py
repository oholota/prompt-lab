"""Stretch: replay the logged tickets through two classify versions and compare.

The log holds what the prototype really saw. Before you switch the default version,
run those same tickets through the old and the new prompt and read what flips.

    python app/replay.py --a main --b HEAD                the last 10 logged tickets
    python app/replay.py --a 3f2c1ab --b working --last 20  working = the working copy

Costs two classify calls per ticket.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from promptlab import calllog, pipeline, prompts  # noqa: E402

CLASSIFY = "prompts/classify.yaml"


def rev_of(x):
    """'working' (or an empty string) is the working copy; PowerShell 5.1 drops an empty "" argument."""
    return "" if x.strip().lower() in ("", "working") else x


def logged_tickets(last):
    """The distinct tickets of the last N logged triages: (ticket_id, text), oldest first."""
    seen = {}
    for row in calllog.read(last):
        seen.setdefault(row["ticket"], row.get("ticket_id", ""))
    return [(tid, text) for text, tid in seen.items()]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--a", required=True, help="classify version A: branch, tag, commit, or 'working' = the working copy")
    ap.add_argument("--b", required=True, help="classify version B")
    ap.add_argument("--last", type=int, default=10, help="how many logged tickets")
    a = ap.parse_args()

    pa, pb = prompts.load(CLASSIFY, rev=rev_of(a.a)), prompts.load(CLASSIFY, rev=rev_of(a.b))
    jobs = logged_tickets(a.last)
    if not jobs:
        sys.exit("the log is empty: triage some tickets in the prototype first (part 2 writes the log)")
    # Stretch: for every (tid, text) in jobs classify the text with pa and with pb
    # (pipeline.classify(text, prompt) returns a Call; .parsed is None when the call failed),
    # print one line per ticket with both answers and mark the ones that differ,
    # then a total: how many tickets flipped out of how many, and one line saying that the log
    # holds no labels, so it cannot tell which version was right. Show a failed call as failed
    # (call.error says why): a failure is a difference too. The same text twice is one ticket.
    print(f"{len(jobs)} tickets to replay through {pa.label} and {pb.label}: write the loop (TODO)")


if __name__ == "__main__":
    main()
