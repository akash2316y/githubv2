"""Actions / releases / issues."""
from .client import gh, session


def workflows(token, repo):
    return gh(session(token), "GET", f"/repos/{repo}/actions/workflows")["workflows"]


def run_workflow(token, repo, branch, workflow):
    s = session(token)
    ref = branch or gh(s, "GET", f"/repos/{repo}")["default_branch"]
    gh(s, "POST", f"/repos/{repo}/actions/workflows/{workflow}/dispatches", json={"ref": ref})
    return ref


def create_release(token, repo, branch, tag, name):
    body = {"tag_name": tag, "name": name or tag, "generate_release_notes": True}
    if branch:
        body["target_commitish"] = branch
    return gh(session(token), "POST", f"/repos/{repo}/releases", json=body)


def create_issue(token, repo, title, body):
    return gh(session(token), "POST", f"/repos/{repo}/issues", json={"title": title, "body": body})


def list_issues(token, repo):
    items = gh(session(token), "GET", f"/repos/{repo}/issues", params={"state": "open", "per_page": 15})
    return [i for i in items if "pull_request" not in i]
