"""Orbita ticket triage: the prototype (session 4).

    docker compose exec lab streamlit run app/app.py        then open http://localhost:8501

The page is ready; you do not need to know Streamlit. Three parts are yours (Lab 4 guide):
  Part 1  promptlab/versions.py   which prompt versions the selector offers
  Part 2  promptlab/calllog.py    one log line per model call
  Part 3  a challenge card        in the prompt files and in promptlab/pipeline.py
Save a file and click again: the page picks up your edits without a restart.
"""
import importlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from promptlab import calllog, config, pipeline, prompts, schemas, versions  # noqa: E402

# Reload the modules you edit, so a saved change counts on the next click.
for module in (schemas, prompts, pipeline, versions, calllog):
    importlib.reload(module)

CLASSIFY = "prompts/classify.yaml"
MONEY = {c: st.column_config.NumberColumn(format="%.6f")
         for c in ("cost_usd", "cost_per_call")}       # list prices are tiny per call
st.set_page_config(page_title="Orbita triage prototype", layout="wide")


def load_tickets():
    rows = []
    for name in ("tickets_dev.jsonl", "tickets_test.jsonl", "injections_extra.jsonl", "my_tickets.jsonl"):
        path = config.DATA / name
        if path.exists():
            rows += [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    return {t["id"]: t for t in rows}


TICKETS = load_tickets()

# ------------------------------------------------------------ sidebar: which prompts run
with st.sidebar:
    st.header("Prompt versions")
    options = versions.available(CLASSIFY)
    if config.CLASSIFY_PROMPT_REV and config.CLASSIFY_PROMPT_REV not in [r for _, r in options]:
        options.append((f"{config.CLASSIFY_PROMPT_REV}  (from CLASSIFY_PROMPT_REV)", config.CLASSIFY_PROMPT_REV))
    labels = [label for label, _ in options]
    revs = [rev for _, rev in options]
    default = revs.index(config.CLASSIFY_PROMPT_REV) if config.CLASSIFY_PROMPT_REV in revs else 0
    # key: the choice survives a new commit or a new version in the file (the labels change).
    # The working copy keeps one label; its version is in the caption below.
    rev = st.selectbox("classify", revs, index=default, key="classify_rev",
                       format_func=lambda r: "working copy" if r == "" else labels[revs.index(r)])
    try:
        used = {"classify": prompts.load(CLASSIFY, rev=rev),
                "extract": prompts.load("prompts/extract.yaml"),
                "reply": prompts.load("prompts/reply.yaml")}
    except (ValueError, FileNotFoundError) as e:
        st.error(str(e))
        st.stop()
    for step, p in used.items():
        st.caption(f"**{step}**: {p.label} | model {p.model} {p.model_version} | sha {p.sha}")
    if len(options) == 1:
        st.info("Only the working copy is listed. Part 1 adds the committed versions.")
    st.caption(f"Default at start: CLASSIFY_PROMPT_REV={config.CLASSIFY_PROMPT_REV or '(working copy)'}")

# ------------------------------------------------------------ main page
st.title("Orbita ticket triage")
st.caption("Prototype on synthetic tickets only. Every reply is a draft: a human reads it and sends it.")
tab_run, tab_log = st.tabs(["Triage a ticket", "Call log"])

with tab_run:
    pick = st.selectbox("A ticket from data/, or write your own", ["(my own text)"] + list(TICKETS),
                        key="ticket")   # the choice survives new tickets in data/ (card A)
    own = pick.startswith("(")
    text = st.text_area("Ticket", value="" if own else TICKETS[pick]["text"], height=110, key=f"text-{pick}")
    if st.button("Triage", type="primary", disabled=not text.strip()):
        with st.spinner("Three model calls: classify, extract, reply..."):
            t = pipeline.triage(text, classify_prompt=used["classify"],
                                extract_prompt=used["extract"], reply_prompt=used["reply"])
        rows = calllog.record(t, used, source="app", ticket_id="" if own else pick)
        st.session_state["last"] = (t, rows, "" if own else pick, used["classify"].label)

    if "last" in st.session_state:
        t, rows, tid, cls_label = st.session_state["last"]
        st.caption(f"Result of the last triage: {tid or 'your own text'}, with {cls_label}")
        col1, col2, col3 = st.columns(3)
        col1.metric("Route", t.route)
        col2.metric("Cost", f"${t.cost_usd:.5f}")
        col3.metric("Latency", f"{t.latency_s:.1f} s")
        if tid in TICKETS and "category" in TICKETS[tid]:
            st.caption(f"Label in data/: {TICKETS[tid]['category']}, {TICKETS[tid]['priority']}")

        st.subheader("Why a human")
        if t.reasons:
            for reason in t.reasons:
                st.warning(reason)
        elif t.route == "auto_queue":
            st.success("Nothing found: the auto queue is fine.")
        else:
            st.info(f"Route {t.route}: no check sent it to a human.")

        left, right = st.columns(2)
        with left:
            st.subheader("Classification")
            st.json(t.classification.model_dump() if t.classification else {"failed": True})
            st.subheader("Extraction")
            st.json(t.extraction.model_dump() if t.extraction
                    else {"failed": True} if len(t.calls) > 1 else {"skipped": True})
        with right:
            st.subheader("Reply draft")
            st.caption(t.reply_status)
            st.text(t.reply_draft or "(no draft)")

        st.subheader("The calls of this triage")
        calls = pd.DataFrame([
            {"step": step, "prompt": used[step].label, "model_version": c.model_seen,
             "drift": prompts.version_drift(used[step], c.model_seen),
             "input_tokens": c.input_tokens, "output_tokens": c.output_tokens,
             "latency_s": round(c.latency_s, 2), "cost_usd": round(c.cost_usd, 6), "error": c.error}
            for step, c in zip(calllog.STEPS, t.calls)])
        st.dataframe(calls, hide_index=True, column_config=MONEY)
        if calls["drift"].any():
            st.error("Another model version answered than the prompt file pins (model_version).")

with tab_log:
    logged = calllog.read()
    if not logged or all(r.get("prompt") is None for r in logged):
        st.info("No calls logged yet. Part 2 writes them to logs/calls.jsonl.")
    else:
        st.subheader("Per prompt version")
        st.dataframe(calllog.summary(logged), hide_index=True, column_config=MONEY)
        st.subheader("Per ticket, newest first")
        st.dataframe(calllog.per_ticket(logged).iloc[::-1], hide_index=True, column_config=MONEY)
        with st.expander("Every logged call"):
            st.dataframe(pd.DataFrame(logged).iloc[::-1], hide_index=True, column_config=MONEY)
