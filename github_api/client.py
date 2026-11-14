"""Low-level GitHub REST helpers."""
import hashlib

import requests

API = "https://api.github.com"


class GitHubError(Exception):
    pass


def session(token: str) -> requests.Session:
    s = requests.Session()
    s.headers.update({
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    return s


def gh(s, method, path, **kw):
    r = s.request(method, API + path, timeout=60, **kw)
    if r.status_code >= 400:
        try:
            msg = r.json().get("message", r.text)
        except ValueError:
            msg = r.text
        raise GitHubError(f"{r.status_code}: {msg}")
    if not r.content:
        return {}
    return r.json()


def git_blob_sha(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def whoami(token: str) -> str:
    return gh(session(token), "GET", "/user")["login"]


def resolve_repo(u: dict, name: str) -> str:
    """'repo' -> 'login/repo', 'owner/repo' -> same."""
    return name if "/" in name else f"{u['login']}/{name}"
