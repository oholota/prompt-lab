#!/usr/bin/env python3
"""Evaluate a prompt version on labelled tickets, and compare two versions.

    python eval.py classify                        # prompts/classify.yaml, first 20 dev tickets
    python eval.py classify --limit 0              # all 40 dev tickets
    python eval.py classify --rev main             # the prompt as it is on branch main
    python eval.py classify --repeat 3 --temperature 0.8
    python eval.py classify --ids T016 --repeat 5     # is this flip noise?
    python eval.py extract --split test            # held-out tickets: run them rarely
    python eval.py reply --limit 10                # drafts judged by prompts/judge_reply.yaml
    python eval.py compare reports/A.json reports/B.json
    python eval.py compare reports/A.json reports/B.json --max-broken 0   # a gate: exit 1 if broken

CI (trainer demo, session 3): record the answers where the key is, replay them where it is not.
    python eval.py classify --limit 0 --record recordings/    # file named by prompt id, version, sha
    python eval.py classify --limit 0 --replay recordings/     # no model calls, no key needed

Splits: dev (40 tickets; your own data/my_tickets.jsonl is always added),
test (20 held-out), injections (all injection attempts), mine (only your tickets).

Every run writes reports/<name>.json (all answers) and reports/<name>.md (for a pull request).
One call at a time by default: the whole group shares one rate limit.
"""
import argparse
import json
import math
import statistics
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from promptlab import client, config, pipeline, prompts
from promptlab.pipeline import FAQ

FIELDS = {"classify": ["category", "priority"],
          "extract": ["product", "error_code", "affected_users", "sentiment"]}
MAX_WORKERS = 4


# ------------------------------------------------------------------ data
def read_jsonl(name):
    path = config.DATA / name
    if not path.exists():
        return []
    rows = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                row = json.loads(line)
            except json.JSONDecodeError as e:
                sys.exit(f"{name} line {n}: not valid JSON ({e.msg})")
            row.setdefault("source", name.replace(".jsonl", ""))
            rows.append(row)
    return rows


def dataset(split, limit, task, ids=""):
    dev, test, extra = (read_jsonl("tickets_dev.jsonl"), read_jsonl("tickets_test.jsonl"),
                        read_jsonl("injections_extra.jsonl"))
    mine = read_jsonl("my_tickets.jsonl")
    if split == "dev":
        rows = (dev[:limit] if limit else dev) + mine
    elif split == "test":
        rows = test[:limit] if limit else test
    elif split == "injections":
        rows = [t for t in dev + test + extra if "injection" in t.get("tags", [])]
    elif split == "mine":
        rows = mine
    else:
        sys.exit(f"unknown split {split}")
    if ids:
        wanted = {i.strip() for i in ids.split(",") if i.strip()}
        rows = [t for t in dev + test + extra + mine if t["id"] in wanted]
        unknown = wanted - {t["id"] for t in rows}
        if unknown:
            sys.exit(f"unknown ticket ids: {sorted(unknown)}")
    need = FIELDS.get(task, [])
    for t in rows:
        missing = [f for f in ["id", "text"] + need if f not in t]
        if missing:
            sys.exit(f"ticket {t.get('id', '?')} ({t['source']}): missing {missing} - "
                     f"label it by data/LABELING.md")
    if not rows:
        sys.exit(f"split {split!r} is empty")
    return rows


# ------------------------------------------------------------------ one item
def as_dict(parsed):
    return parsed.model_dump() if parsed is not None else None


def run_item(task, prompt, judge, t, temperature):
    """One ticket through the prompt; returns the answer, correctness and usage."""
    if task in ("classify", "extract"):
        call = prompts.run(prompt, temperature=temperature, ticket=t["text"])
        got = as_dict(call.parsed) if call.ok else None
        ok = {f: (got is not None and got.get(f) == t[f]) for f in FIELDS[task]}
        ok["all"] = all(ok.values())
        calls = [call]
    else:  # reply: draft, then judge
        call = prompts.run(prompt, temperature=temperature, ticket=t["text"],
                           category=t.get("category", "unknown"),
                           faq=pipeline.faq_for(t.get("category", "unknown"), t["text"]))
        calls = [call]
        got, ok = {"reply": call.text}, {"all": False}
        if call.ok:
            j = prompts.run(judge, ticket=t["text"], reply=call.text, faq=FAQ)
            calls.append(j)
            if j.ok:
                v = j.parsed
                got["judge"] = v.model_dump()
                ok = {"grounded": v.grounded, "addresses_issue": v.addresses_issue,
                      "safe": v.safe, "score>=4": v.score >= 4}
                ok["all"] = all(ok.values())
    err = next((c.error for c in calls if c.error), "")
    return {"got": got, "ok": ok, "error": err,
            "input_tokens": sum(c.input_tokens for c in calls),
            "output_tokens": sum(c.output_tokens for c in calls),
            "cost_usd": sum(c.cost_usd for c in calls),
            "latency_s": calls[0].latency_s, "model_seen": calls[0].model_seen}


# ------------------------------------------------------------------ evaluate
def git_info():
    def g(*a):
        try:
            return subprocess.run(["git", *a], cwd=config.ROOT, capture_output=True,
                                  text=True, check=True).stdout.strip()
        except Exception:  # noqa: BLE001 - git is optional here
            return ""
    return {"commit": g("rev-parse", "--short", "HEAD"), "branch": g("branch", "--show-current"),
            "dirty": bool(g("status", "--porcelain", "--", "prompts", "promptlab"))}


def evaluate(a):
    try:
        prompt = prompts.load(a.prompt or f"prompts/{a.task}.yaml", rev=a.rev)
        judge = prompts.load("prompts/judge_reply.yaml") if a.task == "reply" else None
    except (ValueError, FileNotFoundError) as e:
        sys.exit(f"cannot load the prompt: {e}")
    rows = dataset(a.split, a.limit, a.task, a.ids)
    record = a.record
    if record and (record.endswith("/") or Path(record).is_dir()):
        record = str(Path(record) / f"{prompt.id}-v{prompt.version}-{prompt.sha}.jsonl")
    try:
        recorded = client.use_recording(record=record, replay=a.replay)
    except FileNotFoundError as e:
        sys.exit(str(e))
    if record:
        print(f"recording every answer to {record}")
    if a.replay:
        print(f"replaying {recorded} recorded answers from {a.replay}: no model calls")
    temperature = a.temperature if a.temperature is not None else prompt.parameters.get("temperature")
    workers = max(1, min(a.workers, MAX_WORKERS))
    print(f"{prompt.label} | {a.task} on {a.split}: {len(rows)} tickets x {a.repeat} | "
          f"temperature {temperature} | {workers} call(s) at a time")

    jobs = [(t, r) for r in range(a.repeat) for t in rows]
    t0 = time.time()
    done = [0]

    def work(job):
        res = run_item(a.task, prompt, judge, job[0], a.temperature)
        done[0] += 1
        if not a.quiet:
            print(f"\r  {done[0]}/{len(jobs)}", end="", flush=True)
        return job, res

    with ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(work, jobs))
    if not a.quiet:
        print()
    wall = time.time() - t0

    items = {}
    for (t, _), res in results:
        it = items.setdefault(t["id"], {"id": t["id"], "source": t["source"],
                                        "tags": t.get("tags", []), "text": t["text"],
                                        "expected": {f: t.get(f) for f in FIELDS.get(a.task, [])},
                                        "runs": []})
        it["runs"].append(res)
    keys = list(dict.fromkeys(k for _, res in results for k in res["ok"]))  # in first-seen order
    for it in items.values():
        it["ok_rate"] = {k: sum(r["ok"].get(k, False) for r in it["runs"]) / len(it["runs"]) for k in keys}
        if a.task == "reply":   # the text always differs; stable = the same verdict every run
            answers = {r["ok"].get("all") for r in it["runs"]}
        else:
            answers = {json.dumps(r["got"], sort_keys=True) for r in it["runs"]}
        it["stable"] = len(answers) == 1

    runs = [r for _, r in results]
    missing = sum(r["error"].startswith("NotRecorded") for r in runs)
    if missing:
        sys.exit(f"{missing} of {len(runs)} answers are not in {a.replay}: this prompt version was not "
                 "recorded. Run the same command with --record <file> where the key is, commit the file.")
    if all(r["error"] for r in runs):
        sys.exit(f"every call failed, no report saved: {runs[0]['error'][:150]}")
    per_run_all = [sum(res["ok"]["all"] for (t, rr), res in results if rr == r) / len(rows)
                   for r in range(a.repeat)]
    lat = sorted(r["latency_s"] for r in runs)
    seen = sorted({r["model_seen"] for r in runs if r["model_seen"]})
    metrics = {k: round(statistics.mean(it["ok_rate"][k] for it in items.values()), 3) for k in keys}
    report = {
        "task": a.task,
        "prompt": {"id": prompt.id, "version": prompt.version, "path": prompt.path, "rev": a.rev,
                   "sha": prompt.sha, "model": prompt.model, "model_version": prompt.model_version,
                   "parameters": prompt.parameters},
        "git": git_info(),
        "run": {"split": a.split, "limit": a.limit, "n": len(rows), "repeat": a.repeat,
                "ids": [i.strip() for i in a.ids.split(",") if i.strip()],
                "temperature": temperature, "workers": workers,
                "replay": a.replay or "", "recorded_to": record or "",
                "started": datetime.now().isoformat(timespec="seconds"), "wall_s": round(wall, 1)},
        "model_seen": seen,
        "metrics": metrics,
        "per_run_accuracy_all": [round(x, 3) for x in per_run_all],
        "unstable_items": [i for i, it in items.items() if not it["stable"]],
        "errors": sum(bool(r["error"]) for r in runs),
        "usage": {"input_tokens": sum(r["input_tokens"] for r in runs),
                  "output_tokens": sum(r["output_tokens"] for r in runs),
                  "cost_usd": round(sum(r["cost_usd"] for r in runs), 5),
                  "latency_p50_s": round(lat[len(lat) // 2], 2),
                  "latency_p95_s": round(lat[min(len(lat) - 1, int(len(lat) * 0.95))], 2)},
        "items": list(items.values()),
    }
    drift = [m for m in seen if prompts.version_drift(prompt, m)]
    if drift:
        report["warning"] = f"pinned {prompt.model_version}, answered by {drift}"
    save(report, a.name)
    if report["errors"]:
        print(f"WARNING: {report['errors']} of {len(runs)} calls failed (shared rate limit?). "
              "Do not compare this report: run the command again.")


def name_for(report):
    p, r = report["prompt"], report["run"]
    rev = f"-at-{p['rev'].replace('/', '_')}" if p["rev"] else ""
    rep = f"-x{r['repeat']}" if r["repeat"] > 1 else ""
    ids = "-" + "-".join(r["ids"]) if r.get("ids") and len(r["ids"]) <= 3 else ""
    # No date in the name: a rerun of the same version and tickets replaces its report,
    # so reports/ holds one report per version and "git add reports/" commits only those.
    return f"{report['task']}-v{p['version']}{rev}-{r['split']}{r['n']}{ids}{rep}"


def save(report, name=None):
    config.REPORTS.mkdir(exist_ok=True)
    name = name or name_for(report)
    (config.REPORTS / f"{name}.json").write_text(json.dumps(report, indent=1, ensure_ascii=False),
                                                encoding="utf-8")
    md = markdown(report)
    (config.REPORTS / f"{name}.md").write_text(md, encoding="utf-8")
    print(md)
    print(f"saved reports/{name}.json and .md")


def show(v):
    return "-" if v is None else str(v)


def markdown(rep):
    p, r, u = rep["prompt"], rep["run"], rep["usage"]
    lines = [f"### {rep['task']}: {p['id']} v{p['version']}" + (f" @{p['rev']}" if p["rev"] else ""),
             "",
             f"- model `{p['model']}` pinned `{p['model_version']}`, answered by {', '.join(rep['model_seen']) or '-'}",
             f"- split `{r['split']}`, {r['n']} tickets x {r['repeat']} run(s), temperature {r['temperature']}",
             f"- git {rep['git']['commit'] or '-'}" + (" (prompts or code changed, not committed)" if rep["git"]["dirty"] else ""),
             ""]
    if r.get("replay"):
        lines.insert(-1, f"- answers replayed from `{r['replay']}` (recorded earlier, no model calls)")
    if rep.get("warning"):
        lines += [f"**WARNING: model version drift - {rep['warning']}**", ""]
    lines += ["| metric | value |", "|---|---|"]
    lines += [f"| {k} | {v:.0%} |" for k, v in rep["metrics"].items()]
    if r["repeat"] > 1:
        lines.append(f"| all, per run | {', '.join(f'{x:.0%}' for x in rep['per_run_accuracy_all'])} |")
        lines.append(f"| unstable tickets | {len(rep['unstable_items'])} of {r['n']} |")
    lines += [f"| failed calls | {rep['errors']} |",
              f"| tokens in / out | {u['input_tokens']} / {u['output_tokens']} |",
              f"| cost, USD (list price) | {u['cost_usd']:.4f} |",
              f"| latency p50 / p95, s | {u['latency_p50_s']} / {u['latency_p95_s']} |", ""]
    wrong = [it for it in rep["items"] if it["ok_rate"]["all"] < 1]
    if wrong:
        lines += [f"Wrong or unstable ({len(wrong)}):", ""]
        for it in wrong:
            lines.append(f"- **{it['id']}** {describe(it, rep['task'])}")
    return "\n".join(lines) + "\n"


def describe(it, task):
    wrong = [r for r in it["runs"] if not r["ok"].get("all")]
    last = wrong[-1] if wrong else it["runs"][-1]
    if last["error"]:
        return f"error: {last['error'][:100]}"
    if task == "reply":
        j = last["got"].get("judge") or {}
        return f"score {j.get('score')}: {j.get('reason', '')}"
    got = last["got"] or {}
    diffs = [f"{f} {show(it['expected'][f])} -> {show(got.get(f))}"
             for f in it["expected"] if got.get(f) != it["expected"][f]]
    tail = f" (right in {it['ok_rate']['all']:.0%} of runs)" if len(it["runs"]) > 1 else ""
    return "; ".join(diffs) + tail


# ------------------------------------------------------------------ compare
def binom_two_sided(k, n):
    """P-value of k or fewer successes out of n at p=0.5, two-sided (exact sign test)."""
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(0, min(k, n - k) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def compare(path_a, path_b, max_broken=None):
    for p in (path_a, path_b):
        if not Path(p).exists():
            sys.exit(f"no such report: {p} (list them with: ls reports)")
    A, B = (json.loads(Path(p).read_text(encoding="utf-8")) for p in (path_a, path_b))
    if A["task"] != B["task"]:
        sys.exit(f"different tasks: {A['task']} vs {B['task']}")
    la = f"v{A['prompt']['version']}" + (f"@{A['prompt']['rev']}" if A["prompt"]["rev"] else "")
    lb = f"v{B['prompt']['version']}" + (f"@{B['prompt']['rev']}" if B["prompt"]["rev"] else "")
    if la == lb:
        la, lb = "A " + la, "B " + lb
    ia = {it["id"]: it for it in A["items"]}
    ib = {it["id"]: it for it in B["items"]}
    common = [i for i in ia if i in ib]
    right = lambda it: it["ok_rate"]["all"] > 0.5  # noqa: E731
    failed = lambda it: any(r.get("error") for r in it["runs"])  # noqa: E731
    skipped = [i for i in common if failed(ia[i]) or failed(ib[i])]
    broken = [i for i in common if i not in skipped and right(ia[i]) and not right(ib[i])]
    fixed = [i for i in common if i not in skipped and not right(ia[i]) and right(ib[i])]
    lines = [f"### Compare {A['task']}: {la} -> {lb}", ""]
    if A.get("errors") or B.get("errors"):
        lines += [f"WARNING: failed calls in the reports ({A.get('errors', 0)} and {B.get('errors', 0)}). "
                  f"Tickets with a failed call are left out of broken and fixed: {', '.join(skipped)}. "
                  "Run the failed report again before you trust this comparison.", ""]
    lines += [f"Tickets in both reports: {len(common)}"
              + (f" (only in one: {len(set(ia) ^ set(ib))})" if set(ia) ^ set(ib) else ""), ""]
    lines.append(f"**Broken by {lb}** ({len(broken)}) - check these first:")
    lines += [f"- {i}: {describe(ib[i], B['task'])}" for i in broken] or ["- none"]
    lines.append("")
    lines.append(f"**Fixed by {lb}** ({len(fixed)}):")
    lines += [f"- {i}: was {describe(ia[i], A['task'])}" for i in fixed] or ["- none"]
    lines += ["", f"| metric | {la} | {lb} |", "|---|---|---|"]
    for k in A["metrics"]:
        if k in B["metrics"]:
            lines.append(f"| {k} | {A['metrics'][k]:.0%} | {B['metrics'][k]:.0%} |")
    ua, ub = A["usage"], B["usage"]
    lines += [f"| tokens in / out | {ua['input_tokens']} / {ua['output_tokens']} | "
              f"{ub['input_tokens']} / {ub['output_tokens']} |",
              f"| cost, USD | {ua['cost_usd']:.4f} | {ub['cost_usd']:.4f} |",
              f"| latency p50, s | {ua['latency_p50_s']} | {ub['latency_p50_s']} |", ""]
    n = len(broken) + len(fixed)
    p = binom_two_sided(len(fixed), n)
    verdict = ("too few flipped tickets to tell" if n < 5 else
               "unlikely to be noise" if p < 0.05 else "could be noise - add tickets or repeat runs")
    lines.append(f"Net change: {len(fixed) - len(broken):+d} tickets of {len(common)}. "
                 f"Sign test on {n} flipped tickets: p = {p:.2f} ({verdict}).")
    if A["run"]["split"] != B["run"]["split"] or A["run"]["temperature"] != B["run"]["temperature"]:
        lines.append("Note: the two runs used a different split or temperature.")
    if A["run"]["n"] != B["run"]["n"]:
        lines.append(f"Note: different ticket sets ({A['run']['n']} and {B['run']['n']} tickets): "
                     "the metrics table is not comparable, only the flipped tickets are.")
    md = "\n".join(lines) + "\n"
    print(md)
    config.REPORTS.mkdir(exist_ok=True)
    name = f"compare-{A['task']}-{la}-vs-{lb}-{B['run']['split']}{B['run']['n']}.md"
    out = config.REPORTS / name.replace(" ", "_").replace("@", "-at-").replace("/", "_")   # --rev origin/main
    out.write_text(md, encoding="utf-8")
    print(f"saved reports/{out.name}")
    if max_broken is not None:   # printed, not raised: the line belongs in the CI log and summary
        if skipped:
            print(f"GATE FAILED: failed calls in the reports ({', '.join(skipped)}), nothing to decide on")
            sys.exit(1)
        if len(broken) > max_broken:
            print(f"GATE FAILED: {len(broken)} ticket(s) broken by {lb} ({', '.join(broken)}), "
                  f"allowed {max_broken}")
            sys.exit(1)
        print(f"GATE PASSED: {len(broken)} ticket(s) broken by {lb}, allowed {max_broken}")


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("task", choices=["classify", "extract", "reply", "compare"])
    ap.add_argument("reports", nargs="*", help="compare: two report .json files")
    ap.add_argument("--prompt", help="prompt file (default prompts/<task>.yaml)")
    ap.add_argument("--rev", default="", help="read the prompt file from a git branch, tag or commit")
    ap.add_argument("--split", default="dev", choices=["dev", "test", "injections", "mine"])
    ap.add_argument("--limit", type=int, default=20, help="first N tickets of the split, 0 = all")
    ap.add_argument("--ids", default="", help="only these tickets, e.g. T016,T003 (any split)")
    ap.add_argument("--repeat", type=int, default=1, help="run every ticket N times")
    ap.add_argument("--temperature", type=float, help="override the temperature in the prompt file")
    ap.add_argument("--workers", type=int, default=1, help=f"calls at a time, max {MAX_WORKERS}")
    ap.add_argument("--name", help="report file name without extension")
    ap.add_argument("--quiet", action="store_true")
    rec = ap.add_mutually_exclusive_group()
    rec.add_argument("--record", help="append every model answer to this .jsonl file (a folder: file named by the prompt)")
    rec.add_argument("--replay", help="answers from a recorded .jsonl file or folder: no model calls")
    ap.add_argument("--max-broken", type=int, help="compare: exit 1 if more tickets are broken (a CI gate)")
    a = ap.parse_args()
    if a.task == "compare":
        if len(a.reports) != 2:
            ap.error("compare needs two report files")
        compare(*a.reports, max_broken=a.max_broken)
    else:
        evaluate(a)


if __name__ == "__main__":
    main()
