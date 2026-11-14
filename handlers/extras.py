"""Actions, releases, issues."""
import os
import asyncio

from core.archive import record
from core.guards import guarded, load
from core.ui import c, clip, err_panel, link, panel, say, usage_panel
from github_api import extras as ge
from github_api.client import GitHubError
from handlers.common import spec_or_err


@guarded
async def run_cmd(update, ctx):
    uid, u, err = await load(update)
    msg = update.effective_message
    if err:
        return await say(msg, err)
    if not ctx.args:
        return await say(msg, usage_panel("▶️ Run", "GitHub Actions workflow chalao (bina naam ke = list).",
                                          "/run myrepo", "/run myrepo ci.yml"))
    spec = await spec_or_err(msg, u, ctx.args[0])
    if not spec:
        return
    try:
        if len(ctx.args) < 2:
            wfs = await asyncio.to_thread(ge.workflows, u["token"], spec.repo)
            if not wfs:
                return await say(msg, panel("▶️ Workflows", [f"{c(spec.repo)} me koi workflow nahi."]))
            return await say(msg, panel("▶️ Workflows", [f"📁 {c(spec.repo)}"] + [f"▫️ {c(os.path.basename(w['path']))}" for w in wfs],
                                        footer="Chalane ke liye: " + c(f"/run {spec.repo.split('/')[-1]} ci.yml")))
        wf = ctx.args[1]
        ref = await asyncio.to_thread(ge.run_workflow, u["token"], spec.repo, spec.branch, wf)
    except GitHubError as e:
        return await say(msg, err_panel(e, "Workflow me workflow_dispatch trigger hona chahiye."))
    warn = await record(ctx.bot, update.effective_user, u, "run", [f"▶️ {c(wf)} @ {c(ref)}"], repo=spec.repo, branch=ref)
    await say(msg, panel("▶️ Workflow started", [f"📁 {c(spec.repo)}", f"{c(wf)} @ {c(ref)}"], footer=warn.strip() or None))


@guarded
async def release_cmd(update, ctx):
    uid, u, err = await load(update)
    msg = update.effective_message
    if err:
        return await say(msg, err)
    if len(ctx.args) < 2:
        return await say(msg, usage_panel("🏷 Release", "Naya release banao.", "/release myrepo v1.0", "/release myrepo v1.0 First release"))
    spec = await spec_or_err(msg, u, ctx.args[0])
    if not spec:
        return
    tag, title = ctx.args[1], " ".join(ctx.args[2:]) or None
    try:
        rel = await asyncio.to_thread(ge.create_release, u["token"], spec.repo, spec.branch, tag, title)
    except GitHubError as e:
        return await say(msg, err_panel(e))
    warn = await record(ctx.bot, update.effective_user, u, "release", [f"🏷 {c(tag)}"], repo=spec.repo,
                        commit_url=rel["html_url"])
    await say(msg, panel("🏷 Release created", [f"📁 {c(spec.repo)}", f"🏷 {c(tag)}"],
                         footer=link(rel["html_url"], "🔗 Open release") + warn))


@guarded
async def issue_cmd(update, ctx):
    uid, u, err = await load(update)
    msg = update.effective_message
    if err:
        return await say(msg, err)
    text = " ".join(ctx.args[1:]).strip()
    if len(ctx.args) < 2 or not text:
        return await say(msg, usage_panel("🐞 Issue", "Naya issue banao (| ke baad details optional).",
                                          "/issue myrepo Bug in login | steps..."))
    spec = await spec_or_err(msg, u, ctx.args[0])
    if not spec:
        return
    title, _, body = text.partition("|")
    try:
        issue = await asyncio.to_thread(ge.create_issue, u["token"], spec.repo, title.strip(), body.strip())
    except GitHubError as e:
        return await say(msg, err_panel(e))
    warn = await record(ctx.bot, update.effective_user, u, "issue", [f"🐞 #{issue['number']} {c(clip(title.strip(), 60))}"],
                        repo=spec.repo, commit_url=issue["html_url"])
    await say(msg, panel("🐞 Issue created", [f"📁 {c(spec.repo)}", f"#{issue['number']} {c(clip(title.strip(), 60))}"],
                         footer=link(issue["html_url"], "🔗 Open issue") + warn))


@guarded
async def issues_cmd(update, ctx):
    uid, u, err = await load(update)
    msg = update.effective_message
    if err:
        return await say(msg, err)
    if not ctx.args:
        return await say(msg, usage_panel("🐞 Issues", "Repo ke open issues.", "/issues myrepo"))
    spec = await spec_or_err(msg, u, ctx.args[0])
    if not spec:
        return
    try:
        items = await asyncio.to_thread(ge.list_issues, u["token"], spec.repo)
    except GitHubError as e:
        return await say(msg, err_panel(e))
    if not items:
        return await say(msg, panel("🐞 Issues", [f"📁 {c(spec.repo)}", "✅ Koi open issue nahi."]))
    await say(msg, panel("🐞 Open issues", [f"📁 {c(spec.repo)}"] + [f"#{i['number']} {c(clip(i['title'], 55))}" for i in items], expand=True))
