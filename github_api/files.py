"""Git Data API: tree / commit / plan / delete / move / undo / download."""
import io
import base64
import zipfile

from .client import GitHubError, gh, git_blob_sha, session, API


def list_dir(token, repo, branch, path=""):
    params = {"ref": branch} if branch else None
    return gh(session(token), "GET", f"/repos/{repo}/contents/{path.strip('/')}", params=params)


def get_file(token, repo, branch, path):
    r = session(token).get(
        f"{API}/repos/{repo}/contents/{path.strip('/')}",
        headers={"Accept": "application/vnd.github.raw+json"},
        params={"ref": branch} if branch else None, timeout=60)
    if r.status_code >= 400:
        try:
            msg = r.json().get("message", r.text)
        except ValueError:
            msg = r.text
        raise GitHubError(f"{r.status_code}: {msg}")
    if r.headers.get("Content-Type", "").startswith("application/json"):
        raise GitHubError("Ye folder hai, /ls ya /download use karo.")
    return r.content


def _head(s, repo, branch):
    info = gh(s, "GET", f"/repos/{repo}")
    branch = branch or info["default_branch"]
    ref = gh(s, "GET", f"/repos/{repo}/git/ref/heads/{branch}")
    head_sha = ref["object"]["sha"]
    head = gh(s, "GET", f"/repos/{repo}/git/commits/{head_sha}")
    return info, branch, head_sha, head


def _full_tree(s, repo, tree_sha):
    t = gh(s, "GET", f"/repos/{repo}/git/trees/{tree_sha}", params={"recursive": "1"})
    return [x for x in t["tree"] if x["type"] == "blob"], t.get("truncated", False)


def _commit_tree(s, repo, branch, head_sha, head, tree, message):
    new_tree = gh(s, "POST", f"/repos/{repo}/git/trees",
                  json={"base_tree": head["tree"]["sha"], "tree": tree})
    commit = gh(s, "POST", f"/repos/{repo}/git/commits",
                json={"message": message, "tree": new_tree["sha"], "parents": [head_sha]})
    gh(s, "PATCH", f"/repos/{repo}/git/refs/heads/{branch}", json={"sha": commit["sha"]})
    return commit["sha"]


def _result(info, branch, before, after, **extra):
    return {"branch": branch, "before": before, "after": after,
            "commit_url": f"{info['html_url']}/commit/{after}",
            "repo_url": info["html_url"], **extra}


def plan(token, repo, branch, files, sync_prefix=None):
    """Compare: new / changed / same, aur sync me kya delete hoga."""
    s = session(token)
    info, branch, head_sha, head = _head(s, repo, branch)
    blobs, truncated = _full_tree(s, repo, head["tree"]["sha"])
    existing = {b["path"]: b for b in blobs}
    new, changed, same = [], [], []
    for p, d in files.items():
        e = existing.get(p)
        if not e:
            new.append(p)
        elif e["sha"] == git_blob_sha(d):
            same.append(p)
        else:
            changed.append(p)
    delete = []
    if sync_prefix is not None:
        if truncated:
            raise GitHubError("Repo bahut badi hai, sync mode support nahi.")
        pre = sync_prefix.strip("/")
        delete = [p for p in existing if (not pre or p.startswith(pre + "/")) and p not in files]
    return {"branch": branch, "new": new, "changed": changed, "same": same, "delete": delete}


def commit(token, repo, branch, files, delete, message):
    """Add/update + delete, sab ek hi commit me."""
    s = session(token)
    info, branch, head_sha, head = _head(s, repo, branch)
    blobs, _ = _full_tree(s, repo, head["tree"]["sha"])
    modes = {b["path"]: b["mode"] for b in blobs}
    tree = []
    for path, data in files.items():
        blob = gh(s, "POST", f"/repos/{repo}/git/blobs",
                  json={"content": base64.b64encode(data).decode(), "encoding": "base64"})
        tree.append({"path": path, "mode": modes.get(path, "100644"), "type": "blob", "sha": blob["sha"]})
    for path in delete:
        tree.append({"path": path, "mode": modes.get(path, "100644"), "type": "blob", "sha": None})
    new_sha = _commit_tree(s, repo, branch, head_sha, head, tree, message)
    return _result(info, branch, head_sha, new_sha)


def _zip_blobs(s, repo, targets, max_files, max_bytes):
    if len(targets) > max_files or sum(t.get("size", 0) for t in targets) > max_bytes:
        return None
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for t in targets:
            b = gh(s, "GET", f"/repos/{repo}/git/blobs/{t['sha']}")
            data = base64.b64decode(b["content"]) if b["encoding"] == "base64" else b["content"].encode()
            z.writestr(t["path"], data)
    return buf.getvalue()


def delete_path(token, repo, branch, path, message, max_files, max_bytes):
    s = session(token)
    info, branch, head_sha, head = _head(s, repo, branch)
    blobs, _ = _full_tree(s, repo, head["tree"]["sha"])
    path = path.strip("/")
    targets = [b for b in blobs if b["path"] == path or b["path"].startswith(path + "/")]
    if not targets:
        raise GitHubError("404: Ye path repo me nahi mila.")
    backup = _zip_blobs(s, repo, targets, max_files, max_bytes)
    tree = [{"path": b["path"], "mode": b["mode"], "type": "blob", "sha": None} for b in targets]
    new_sha = _commit_tree(s, repo, branch, head_sha, head, tree, message)
    return _result(info, branch, head_sha, new_sha, count=len(targets), backup=backup,
                   files=[b["path"] for b in targets])


def folder_zip(token, repo, branch, folder, max_files, max_bytes):
    """Specific folder (ya file) ka ZIP. -> (bytes, file_paths, branch, repo_url)"""
    s = session(token)
    info, branch, head_sha, head = _head(s, repo, branch)
    blobs, _ = _full_tree(s, repo, head["tree"]["sha"])
    folder = folder.strip("/")
    targets = [b for b in blobs if b["path"] == folder or b["path"].startswith(folder + "/")]
    if not targets:
        raise GitHubError("404: Ye folder repo me nahi mila.")
    data = _zip_blobs(s, repo, targets, max_files, max_bytes)
    if data is None:
        raise GitHubError(f"Folder bahut bada hai (limit {max_files} files / {max_bytes // 1024 // 1024}MB).")
    return data, [b["path"] for b in targets], branch, info["html_url"]


def move(token, repo, branch, src, dst, message):
    src, dst = src.strip("/"), dst.strip("/")
    if src == dst or dst.startswith(src + "/"):
        raise GitHubError("Destination galat hai.")
    s = session(token)
    info, branch, head_sha, head = _head(s, repo, branch)
    blobs, _ = _full_tree(s, repo, head["tree"]["sha"])
    tree, moved = [], []
    for b in blobs:
        p = b["path"]
        if p == src:
            newp = dst
        elif p.startswith(src + "/"):
            newp = dst + p[len(src):]
        else:
            continue
        tree.append({"path": p, "mode": b["mode"], "type": "blob", "sha": None})
        tree.append({"path": newp, "mode": b["mode"], "type": "blob", "sha": b["sha"]})
        moved.append(f"{p} -> {newp}")
    if not moved:
        raise GitHubError("404: Source path repo me nahi mila.")
    new_sha = _commit_tree(s, repo, branch, head_sha, head, tree, message)
    return _result(info, branch, head_sha, new_sha, count=len(moved), files=moved)


def undo(token, repo, branch, expected_sha):
    s = session(token)
    info, branch, head_sha, head = _head(s, repo, branch)
    if head_sha != expected_sha:
        raise GitHubError("Branch ka last commit bot ka nahi hai (kisi aur ne badla), undo safe nahi.")
    if not head["parents"]:
        raise GitHubError("Ye pehla commit hai, undo nahi ho sakta.")
    parent_sha = head["parents"][0]["sha"]
    gh(s, "PATCH", f"/repos/{repo}/git/refs/heads/{branch}", json={"sha": parent_sha, "force": True})
    return head_sha, parent_sha


def commits(token, repo, branch):
    params = {"per_page": 10}
    if branch:
        params["sha"] = branch
    return gh(session(token), "GET", f"/repos/{repo}/commits", params=params)
