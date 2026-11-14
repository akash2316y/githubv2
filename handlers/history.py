"""undo / log / history."""
import asyncio

from core import config as cfg, db, state
from core.guards import guarded, load
from core.ui import c, clip, err_panel, panel, say, usage_panel, yes_no_kb
from github_api import files as gf
from github_api.client import GitHubError
from handlers.common import spec_or_err


@guarded
async def undo_cmd(update, ctx):
    uid, u, err = await load(update)
    msg = update.effective_message
    if err:
        return await say(msg, err)
    if not ctx.args:
        return await say(msg, usage_panel("↩️ Undo", "Bot ka last change us repo me wapas lo.", "/undo myrepo", "/undo myrepo@dev"))
    spec = await spec_or_err(msg, u, ctx.args[0])
    if not spec:
        return
    q = {"uid": uid, "repo": spec.repo, "after_sha": {"$ne": None}, "undone": {"$ne": True}}
    if spec.branch:
        q["branch"] = spec.branch
    last = await db.hist_col.find_one(q, sort=[("ts", -1)])
    if not last:
        return await say(msg, panel("↩️ Undo", [f"{c(spec.repo)} me undo ke liye koi bot-commit nahi mila."]))
    state.staged[(uid, "un")] = {"doc_id": last["_id"], "repo": last["repo"], "branch": last["branch"],
                                 "after": last["after_sha"], "action": last["action"], "message": last.get("message")}
    await say(msg, panel("↩️ Undo confirm", [
        f"📁 {c(last['repo'])}",
        f"{cfg.EMOJI.get(last['action'], '')} {c(last['action'])}",
        f"💬 {c(clip(last.get('message') or '-', 80))}",
        f"🗂 {last.get('file_count', 0)} file(s) • 🌿 {c(last['branch'])}",
        f"🕒 {c(last['ts'].strftime('%Y-%m-%d %H:%M'))} UTC"], footer="Ye change wapas lun?"),
        reply_markup=yes_no_kb("un", "↩️ Undo", "❌ Cancel"))


@guarded
async def log_cmd(update, ctx):
    uid, u, err = await load(update)
    msg = update.effective_message
    if err:
        return await say(msg, err)
    if not ctx.args:
        return await say(msg, usage_panel("📜 Log", "Repo ke latest commits.", "/log myrepo", "/log myrepo@dev"))
    spec = await spec_or_err(msg, u, ctx.args[0])
    if not spec:
        return
    try:
        commits = await asyncio.to_thread(gf.commits, u["token"], spec.repo, spec.branch)
    except GitHubError as e:
        return await say(msg, err_panel(e))
    lines = []
    for cm in commits:
        first = (cm["commit"]["message"].splitlines() or [""])[0]
        lines.append(f"{c(cm['sha'][:7])} {c(clip(first, 45))}\n   {c(cm['commit']['author']['name'])} • {c(cm['commit']['author']['date'][:10])}")
    await say(msg, panel("📜 Latest commits", [f"📁 {c(spec.repo)}"] + lines, expand=True))


@guarded
async def history_cmd(update, ctx):
    uid = update.effective_user.id
    docs = await db.hist_col.find({"uid": uid}).sort("ts", -1).limit(12).to_list(12)
    if not docs:
        return await say(update.effective_message, panel("🗄 History", ["Abhi tak koi activity nahi."]))
    lines = [f"{c(d['ts'].strftime('%m-%d %H:%M'))} {cfg.EMOJI.get(d['action'], '🔔')} {c(d['action'])} • {c(clip(d.get('repo') or '-', 30))}"
             + (f" • {d['file_count']} files" if d.get("file_count") else "") + (" ↩️" if d.get("undone") else "")
             for d in docs]
    await say(update.effective_message, panel("🗄 Activity history", lines, expand=True))
