"""Branch commands."""
import asyncio

from core.archive import record
from core.guards import guarded, load
from core.ui import c, err_panel, panel, say, usage_panel
from github_api import repos as gr
from github_api.client import GitHubError
from handlers.common import spec_or_err
from utils.zips import valid_branch


@guarded
async def branch_cmd(update, ctx):
    uid, u, err = await load(update)
    msg = update.effective_message
    if err:
        return await say(msg, err)
    if not ctx.args:
        return await say(msg, usage_panel("🌿 Branches", "Repo ki branches dekho. Kisi branch me kaam karne ke liye repo@branch likho.",
                                          "/branch myrepo", "/ls myrepo@dev"))
    spec = await spec_or_err(msg, u, ctx.args[0])
    if not spec:
        return
    try:
        names, default = await asyncio.to_thread(gr.list_branches, u["token"], spec.repo)
    except GitHubError as e:
        return await say(msg, err_panel(e))
    lines = [f"{'⭐' if n == default else '▫️'} {c(n)}" + (" (default)" if n == default else "") for n in names]
    await say(msg, panel("🌿 Branches", [f"📁 {c(spec.repo)}"] + lines, expand=True,
                         footer="Use: " + c(f"{spec.repo.split('/')[-1]}@branch-name")))


@guarded
async def newbranch_cmd(update, ctx):
    uid, u, err = await load(update)
    msg = update.effective_message
    if err:
        return await say(msg, err)
    if len(ctx.args) < 2 or not valid_branch(ctx.args[1]):
        return await say(msg, usage_panel("🌿 New branch", "Nayi branch banao (optional: kis branch se).",
                                          "/newbranch myrepo feature-x", "/newbranch myrepo feature-x dev"))
    spec = await spec_or_err(msg, u, ctx.args[0])
    if not spec:
        return
    name = ctx.args[1]
    base_from = ctx.args[2] if len(ctx.args) > 2 else spec.branch
    try:
        base = await asyncio.to_thread(gr.new_branch, u["token"], spec.repo, name, base_from)
    except GitHubError as e:
        return await say(msg, err_panel(e))
    warn = await record(ctx.bot, update.effective_user, u, "branch", [f"🌿 {c(name)} (from {c(base)})"],
                        repo=spec.repo, branch=name)
    await say(msg, panel("✅ Branch created", [f"📁 {c(spec.repo)}", f"🌿 {c(name)} (from {c(base)})"],
                         footer="Use: " + c(f"{spec.repo.split('/')[-1]}@{name}") + warn))
