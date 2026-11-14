"""Repo spec parsing:  repo | owner/repo  [@branch]  [:folder]

Examples:  myrepo   myrepo@dev   myrepo:src/app   owner/repo@dev:docs
"""
import re
from dataclasses import dataclass

from github_api.client import resolve_repo
from utils.zips import clean_path, valid_branch

_SPEC = re.compile(r"^(?P<repo>[\w.-]+(?:/[\w.-]+)?)(?:@(?P<branch>[\w./-]+))?(?::(?P<folder>.*))?$")

FORMAT_HELP = "Repo format: repo ya owner/repo (optional: @branch aur :folder)"


@dataclass
class Spec:
    repo: str            # owner/name
    branch: str = ""     # "" = default branch
    folder: str = ""     # "" = repo root


def parse_spec(u: dict, text: str) -> Spec:
    m = _SPEC.match((text or "").strip())
    if not m:
        raise ValueError(FORMAT_HELP)
    branch = m.group("branch") or ""
    if branch and not valid_branch(branch):
        raise ValueError("Branch ka naam galat hai.")
    folder = clean_path(m.group("folder")) if m.group("folder") else ""
    if "/" not in m.group("repo") and not u.get("login"):
        raise ValueError("Pehle /token se login karo.")
    return Spec(resolve_repo(u, m.group("repo")), branch, folder)


def split_caption(text: str):
    """'repo@dev:src | commit message' -> ('repo@dev:src', 'commit message' | None)"""
    left, _, right = (text or "").partition("|")
    return left.strip(), (right.strip() or None)
