"""Prompt files: plain YAML in git, one file per prompt.

A prompt file holds the messages with {{placeholders}} and the metadata that
decides the result as much as the wording does: the model, its pinned version
and the parameters. Example: prompts/classify.yaml.

    from promptlab import prompts
    p = prompts.load("prompts/classify.yaml")          # the file as it is now
    old = prompts.load("prompts/classify.yaml", rev="main")  # as it is on branch main
    call = prompts.run(p, ticket="I can't log in")
"""
import hashlib
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from . import client, config, schemas

PLACEHOLDER = re.compile(r"\{\{\s*(\w+)\s*\}\}")
REQUIRED = ("id", "version", "model", "model_version", "parameters", "output", "messages")


@dataclass
class Prompt:
    id: str
    version: str
    model: str
    model_version: str
    parameters: dict
    output: str
    messages: list
    description: str = ""
    path: str = ""
    rev: str = ""
    sha: str = ""
    extra: dict = field(default_factory=dict)

    @property
    def label(self) -> str:
        return f"{self.id} v{self.version}" + (f" @{self.rev}" if self.rev else "")

    def variables(self) -> set:
        return {v for m in self.messages for v in PLACEHOLDER.findall(m["content"])}

    def render(self, **values) -> list:
        """Messages with every {{name}} replaced. A missing value is an error, not an empty string."""
        missing = self.variables() - values.keys()
        if missing:
            raise KeyError(f"{self.label}: no value for {sorted(missing)}")
        return [{"role": m["role"],
                 "content": PLACEHOLDER.sub(lambda x: str(values[x.group(1)]), m["content"])}
                for m in self.messages]


def _read(path: Path, rev: str) -> str:
    if not rev:
        return path.read_text(encoding="utf-8")
    rel = path.resolve().relative_to(config.ROOT).as_posix()
    try:
        return subprocess.run(["git", "show", f"{rev}:{rel}"], cwd=config.ROOT, check=True,
                              capture_output=True, text=True).stdout
    except subprocess.CalledProcessError as e:
        raise FileNotFoundError(f"git show {rev}:{rel} failed: {e.stderr.strip()}") from None


def load(path, rev: str = "") -> Prompt:
    """Load a prompt file from the working tree, or from a git revision (branch, tag, commit)."""
    path = Path(path)
    if not path.is_absolute():
        path = config.ROOT / path
    text = _read(path, rev)
    try:
        data = yaml.safe_load(text) or {}
    except yaml.YAMLError as e:
        line = getattr(getattr(e, "problem_mark", None), "line", -1) + 1
        raise ValueError(f"{path.name}: broken YAML near line {line}. Usually the prompt text lost "
                         "its indentation: every line under 'content: |' starts 6 spaces from the left, "
                         "like the lines around it.") from None
    missing = [k for k in REQUIRED if k not in data]
    if missing:
        raise ValueError(f"{path.name}: missing {missing}")
    for m in data["messages"]:
        if m.get("role") not in ("system", "user", "assistant") or not str(m.get("content", "")).strip():
            raise ValueError(f"{path.name}: every message needs a role and non-empty content")
        if "TODO" in m["content"]:
            raise ValueError(f"{path.name}: the prompt still contains TODO - write it first")
    known = {k: data.pop(k) for k in list(data) if k in Prompt.__dataclass_fields__}
    return Prompt(**known, extra=data, path=str(path.relative_to(config.ROOT)), rev=rev,
                  sha=hashlib.sha256(text.encode()).hexdigest()[:12])


def run(prompt: Prompt, temperature=None, model=None, **values) -> client.Call:
    """Render the prompt and call the model with the parameters from the file.

    `temperature` overrides the file for experiments; the file stays the source of truth.
    """
    params = dict(prompt.parameters)
    if temperature is not None:
        params["temperature"] = temperature
    messages = prompt.render(**values)
    model = model or config.DEPLOYMENT_OVERRIDE or prompt.model
    if prompt.output == "text":
        return client.chat(messages, model=model, **params)
    return client.parse(messages, schemas.get(prompt.output), model=model, **params)


def version_drift(prompt: Prompt, model_seen: str) -> bool:
    """True if the model that answered is not the version pinned in the prompt file."""
    return bool(model_seen) and prompt.model_version not in model_seen
