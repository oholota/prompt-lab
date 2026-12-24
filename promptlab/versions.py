"""Which versions of a prompt the prototype can run.

A version is the prompt file as it was in one commit, so git already keeps them all.
The selector in the prototype lists the working copy first, then the commits that
changed the file. The default comes from CLASSIFY_PROMPT_REV, set when the prototype
starts (docker compose exec -e CLASSIFY_PROMPT_REV=<hash> ...).

    from promptlab import versions
    versions.available("prompts/classify.yaml")
    # [('working copy  v1.3.0', ''), ('v1.3.0  3f2c1ab  classify 1.3.0: ...', '3f2c1ab'), ...]
"""
import subprocess

from . import config, prompts


def commits(path: str, limit: int = 10) -> list:
    """(short hash, subject) of the last commits that changed the file, newest first."""
    out = subprocess.run(["git", "log", f"-n{limit}", "--format=%h %s", "--", path],
                         cwd=config.ROOT, capture_output=True, text=True)
    rows = []
    for line in out.stdout.splitlines():
        rev, _, subject = line.partition(" ")
        if rev:
            rows.append((rev, subject))
    return rows


def available(path: str = "prompts/classify.yaml", limit: int = 10) -> list:
    """(label, rev) pairs for the selector: the working copy, then the committed versions."""
    try:
        rows = [(f"working copy  v{prompts.load(path).version}", "")]
    except (ValueError, FileNotFoundError):
        rows = [("working copy  (does not load)", "")]
    # Part 1 of the prototype: add one (label, rev) pair per commit in commits(path, limit).
    # The version is inside the file at that commit: prompts.load(path, rev=rev).version
    # Label example: "v1.2.0  3f2c1ab  classify 1.2.0: T016 rule"
    # Skip a commit where the file does not load (still a TODO, broken YAML):
    # prompts.load raises ValueError or FileNotFoundError then.
    return rows
