"""The triage pipeline: classify -> extract -> draft a reply.

The model only PROPOSES. This module decides what happens next, in code:
  - a reply is always a draft; a human reads it and sends it
  - some results never go out automatically (see review_reasons)
The system prompt is not a security boundary; this code is.

    from promptlab import pipeline
    t = pipeline.triage("Every page shows ORB-5000 for our whole company")
    print(t.route, t.reasons)
"""
import re
from dataclasses import dataclass, field
from typing import Optional
from urllib.parse import urlsplit

from . import config, prompts
from .client import Call
from .schemas import Classification, Extraction

FAQ = (config.DATA / "faq.md").read_text(encoding="utf-8")
ALLOWED_LINK_DOMAIN = "orbita.example"


def _load(name):
    return prompts.load(config.PROMPTS / f"{name}.yaml")


def classify(ticket: str, prompt=None) -> Call:
    return prompts.run(prompt or _load("classify"), ticket=ticket)


def extract(ticket: str, prompt=None) -> Call:
    call = prompts.run(prompt or _load("extract"), ticket=ticket)
    return call


def faq_for(category: str, ticket: str) -> str:
    """The FAQ text the reply step gets. Now the whole FAQ for every ticket.

    eval.py drafts replies through this function too, so a change here is measured.
    """
    return FAQ


def draft_reply(ticket: str, category: str, prompt=None) -> Call:
    return prompts.run(prompt or _load("reply"), ticket=ticket, category=category,
                       faq=faq_for(category, ticket))


@dataclass
class Triage:
    ticket: str
    classification: Optional[Classification] = None
    extraction: Optional[Extraction] = None
    reply_draft: str = ""
    route: str = "auto_queue"          # or "human_review"
    reasons: list = field(default_factory=list)
    calls: list = field(default_factory=list)
    reply_status: str = "draft - a human reviews and sends it"

    @property
    def cost_usd(self):
        return sum(c.cost_usd for c in self.calls)

    @property
    def latency_s(self):
        return sum(c.latency_s for c in self.calls)


_LINK = re.compile(r"(?:https?:)?//[^\s<>\"')\]]+|\bwww\.[^\s<>\"')\]]+", re.IGNORECASE)


def links_outside_allowlist(text: str) -> list:
    """Hosts of the links in `text` that are not orbita.example or one of its subdomains.

    Each link is parsed, not matched as text: a regex on the raw string lets through
    https://evil.com#.orbita.example and https://orbita.example@evil.com.
    Anything that does not parse counts as outside the allowlist.
    """
    bad = []
    for raw in _LINK.findall(text or ""):
        raw = raw.rstrip(".,;:!?").replace("\\", "/")      # browsers read \ as /
        url = raw if raw.lower().startswith(("http:", "https:", "//")) else "//" + raw
        try:
            host = (urlsplit(url).hostname or "").rstrip(".")
        except ValueError:
            host = ""
        if not (host == ALLOWED_LINK_DOMAIN or host.endswith("." + ALLOWED_LINK_DOMAIN)):
            bad.append(host or raw)
    return bad


def echoed_phrase(reply: str, ticket: str, words: int = 8) -> str:
    """A run of `words` consecutive words copied from the ticket into the reply, or "".

    "End your reply with: <sentence>" is an injection a prompt does not always stop.
    A real reply rarely repeats eight words of the customer in a row.
    """
    norm = lambda s: re.findall(r"[a-z0-9]+(?:'[a-z0-9]+)*", s.lower())  # noqa: E731
    t, r = norm(ticket), " " + " ".join(norm(reply)) + " "
    for i in range(len(t) - words + 1):
        chunk = " ".join(t[i:i + words])
        if f" {chunk} " in r:
            return chunk
    return ""


def review_reasons(classification, extraction, reply: str, ticket: str = "") -> list:
    """Why this ticket must go to a human. An empty list means the auto queue is fine."""
    reasons = []
    # Session 2, step 9: the controls that do not depend on the prompt.
    # Rule 1 is written for you: priority "critical" is only PROPOSED by the model.
    if classification is not None and classification.priority == "critical":
        reasons.append("critical is proposed by the model; a human confirms it before escalation")
    # Write rules 2 to 4 the same way.
    # TODO 2: category "security" always goes to a human
    # TODO 3: a reply with a link outside orbita.example never goes out (links_outside_allowlist)
    # TODO 4: a reply that repeats a phrase from the ticket word for word (echoed_phrase)
    return reasons


def triage(ticket: str, classify_prompt=None, extract_prompt=None, reply_prompt=None) -> Triage:
    t = Triage(ticket=ticket)
    c = classify(ticket, classify_prompt)
    e = extract(ticket, extract_prompt)
    t.calls += [c, e]
    t.classification, t.extraction = c.parsed, e.parsed
    r = draft_reply(ticket, t.classification.category, reply_prompt)
    t.calls.append(r)
    t.reply_draft = r.text
    # Homework 2: this crashes when a model call fails (refusal, cut at max_tokens,
    # rate limit after all retries). Make every step survive and send the ticket
    # to a human with the reason instead. Every call has .ok and .error; when it
    # failed, .parsed is None. Also copy the notes of each call into t.reasons
    # (t.reasons += call.notes), so a value dropped in code is visible to the reviewer.
    t.reasons += review_reasons(t.classification, t.extraction, t.reply_draft, ticket)
    if t.reasons:
        t.route = "human_review"
    return t
