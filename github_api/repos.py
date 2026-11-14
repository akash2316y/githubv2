"""Repository level API calls."""
from . import client
from .client import GitHubError, gh, session
from core import config as cfg


def create_repo(token, name, private, description=None):
    body = {"name": name, "private": private, "auto_init": True}
    if description:
        body["description"] = description[:300]
    return gh(session(token), "POST", "/user/repos", json=body)


def get_repo(token, full_name):
    return gh(session(token), "GET", f"/repos/{full_name}")


def list_repos(token, affiliation=None, max_pages=20):
    """Saari repos (pagination ke sath)."""
    s = session(token)
    out = []
    for page in range(1, max_pages + 1):
        params = {"per_page": 100, "page": page, "sort": "updated"}
        if affiliation:
            params["affiliation"] = affiliation
        batch = gh(s, "GET", "/user/repos", params=params)
        out += batch
        if len(batch) < 100:
            break
    return out


def set_visibility(token, full_name, private: bool):
    return gh(session(token), "PATCH", f"/repos/{full_name}", json={"private": private})


def set_archived(token, full_name, archived: bool):
    return gh(session(token), "PATCH", f"/repos/{full_name}", json={"archived": archived})


def rename_repo(token, full_name, new_name):
    return gh(session(token), "PATCH", f"/repos/{full_name}", json={"name": new_name})


def delete_repo(token, full_name):
    return gh(session(token), "DELETE", f"/repos/{full_name}")


def fork_repo(token, full_name, name=None):
    body = {"name": name} if name else {}
    return gh(session(token), "POST", f"/repos/{full_name}/forks", json=body)


def transfer_repo(token, full_name, new_owner):
    return gh(session(token), "POST", f"/repos/{full_name}/transfer", json={"new_owner": new_owner})


def repo_zip(token, repo, branch="", max_bytes=cfg.TG_SEND_LIMIT):
    s = session(token)
    url = f"{client.API}/repos/{repo}/zipball" + (f"/{branch}" if branch else "")
    r = s.get(url, stream=True, timeout=120)
    if r.status_code >= 400:
        raise GitHubError(f"{r.status_code}: {r.text[:200]}")
    buf = bytearray()
    for chunk in r.iter_content(256 * 1024):
        buf.extend(chunk)
        if len(buf) > max_bytes:
            r.close()
            raise GitHubError(f"Repo ZIP {max_bytes // 1024 // 1024}MB se badi hai.")
    return bytes(buf)


def list_branches(token, repo):
    s = session(token)
    names = [b["name"] for b in gh(s, "GET", f"/repos/{repo}/branches", params={"per_page": 50})]
    default = gh(s, "GET", f"/repos/{repo}")["default_branch"]
    return names, default


def check_branch(token, repo, name):
    gh(session(token), "GET", f"/repos/{repo}/git/ref/heads/{name}")


def new_branch(token, repo, name, from_branch):
    s = session(token)
    base = from_branch or gh(s, "GET", f"/repos/{repo}")["default_branch"]
    ref = gh(s, "GET", f"/repos/{repo}/git/ref/heads/{base}")
    gh(s, "POST", f"/repos/{repo}/git/refs",
       json={"ref": f"refs/heads/{name}", "sha": ref["object"]["sha"]})
    return base


def collaborators(token, repo):
    return gh(session(token), "GET", f"/repos/{repo}/collaborators", params={"per_page": 100})


def invite(token, repo, username, permission="push"):
    return gh(session(token), "PUT", f"/repos/{repo}/collaborators/{username}",
              json={"permission": permission})
