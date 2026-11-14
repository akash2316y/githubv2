"""Repository commands (koi repo-selection nahi: har command me repo ka naam do)."""
import asyncio

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from core import config as cfg, db, jobs, state
from core.archive import record
from core.guards import guarded, load
from core.ui import c, err_panel, link, panel, safe_edit, say, usage_panel, yes_no_kb
from github_api import files as gf, repos as gr
from github_api.client import GitHubError, resolve_repo
from handlers.common import spec_or_err
from utils.spec import parse_spec
from utils.zips import extract_zip, valid_repo_name

PAGE = 25


# ------------------------------------------------------------ /repos (sirf list, selection nahi)
async def get_repo_cache(uid, u, refresh=False):
    cache = state.staged.get((uid, "repos"))
    if cache is None or refresh:
        raw = await asyncio.to_thread(gr.list_repos, u["token"])
        cache = [{"full_name": r["full_name"], "private": r["private"], "archived": r["archived"]} for r in raw]
        state.staged[(uid, "repos")] = cache
    return cache


def repos_view(repos, page):
    pages = max(1, (len(repos) + PAGE - 1) // PAGE)
    page = max(0, min(page, pages - 1))
    lines = [f"{'📦' if r['archived'] else ('🔒' if r['private'] else '🌐')} {c(r['full_name'])}"
             for r in repos[page * PAGE:(page + 1) * PAGE]]
    text = panel("📁 Your Repositories",
                 [f"Total: {len(repos)} • Page {page + 1}/{pages}", "🌐 public  🔒 private  📦 archived", ""] + lines,
                 expand=True, footer="Naam par tap karke copy karo, phir commands me use karo.")
    kb = None
    if pages > 1:
        nav = []
        if page > 0:
            nav.append(InlineKeyboardButton("⬅️", callback_data=f"rp:{page - 1}"))
        nav.append(InlineKeyboardButton(f"{page + 1}/{pages}", callback_data="rp:noop"))
        if page < pages - 1:
            nav.append(InlineKeyboardButton("➡️", callback_data=f"rp:{page + 1}"))
        kb = InlineKeyboardMarkup([nav])
    return text, kb


@guarded
async def repos_cmd(update, ctx):
    uid, u, err = await load(update)
    msg = update.effective_message
    if err:
        return await say(msg, err)
    status = await say(msg, panel("⏳ Loading", ["Saari repos load ho rahi hain..."]))
    try:
        repos = await get_repo_cache(uid, u, refresh=True)
    except GitHubError as e:
        return await safe_edit(status, err_panel(e))
    if not repos:
        return await safe_edit(status, panel("📁 Repos", ["Koi repo nahi mili. /new se banao."]))
    text, kb = repos_view(repos, 0)
    await safe_edit(status, text, reply_markup=kb)


def _repo_name(u, text):
    """Text se owner/name (branch/folder ignore)."""
    return parse_spec(u, text).repo


# ------------------------------------------------------------ create / fork / clone
@guarded
async def new_cmd(update, ctx):
    uid, u, err = await load(update)
    msg = update.effective_message
    if err:
        return await say(msg, err)
    if not ctx.args or not valid_repo_name(ctx.args[0]):
        return await say(msg, usage_panel("🆕 New repo", "Nayi repo banao (default: private).",
                                          "/new repo-name", "/new repo-name public"))
    private = not (len(ctx.args) > 1 and ctx.args[1].lower() == "public")
    try:
        repo = await asyncio.to_thread(gr.create_repo, u["token"], ctx.args[0], private)
    except GitHubError as e:
        return await say(msg, err_panel(e))
    state.staged.pop((uid, "repos"), None)
    kind = "🔒 private" if private else "🌐 public"
    warn = await record(ctx.bot, update.effective_user, u, "repo_new", [kind],
                        repo=repo["full_name"], commit_url=repo["html_url"])
    await say(msg, panel("✅ Repo created", [f"📁 {c(repo['full_name'])}", kind],
                         footer=link(repo["html_url"], "🔗 Open on GitHub")
                         + "\n📦 ZIP bhejo, caption: " + c(repo["name"]) + warn))


@guarded
async def fork_cmd(update, ctx):
    uid, u, err = await load(update)
    msg = update.effective_message
    if err:
        return await say(msg, err)
    if not ctx.args or "/" not in ctx.args[0]:
        return await say(msg, usage_panel("🍴 Fork", "Kisi bhi repo ko apne account me fork karo.",
                                          "/fork owner/repo", "/fork owner/repo new-name"))
    name = ctx.args[1] if len(ctx.args) > 1 else None
    if name and not valid_repo_name(name):
        return await say(msg, err_panel("Naya naam galat hai."))
    try:
        fork = await asyncio.to_thread(gr.fork_repo, u["token"], ctx.args[0], name)
    except GitHubError as e:
        return await say(msg, err_panel(e))
    state.staged.pop((uid, "repos"), None)
    warn = await record(ctx.bot, update.effective_user, u, "fork", [f"🍴 from {c(ctx.args[0])}"],
                        repo=fork["full_name"], commit_url=fork["html_url"])
    await say(msg, panel("🍴 Fork ho gaya", [f"📁 {c(fork['full_name'])}", f"🍴 from {c(ctx.args[0])}"],
                         footer=link(fork["html_url"], "🔗 Open on GitHub")
                         + "\n⏳ GitHub ko fork poora karne me kuch seconds lag sakte hain." + warn))


@guarded
async def clone_cmd(update, ctx):
    uid, u, err = await load(update)
    msg = update.effective_message
    if err:
        return await say(msg, err)
    if not ctx.args:
        return await say(msg, usage_panel("🧬 Clone", "Repo ka code naye repo me copy karo (apni repo bhi chalegi). History/branches copy nahi hoti.",
                                          "/clone old-repo new-name", "/clone owner/repo new-name public"))
    try:
        src = _repo_name(u, ctx.args[0])
    except ValueError as e:
        return await say(msg, err_panel(e))
    new = ctx.args[1] if len(ctx.args) > 1 else f"{src.split('/')[-1]}-clone"
    if not valid_repo_name(new):
        return await say(msg, err_panel("Naye repo ka naam galat hai."))
    private = not (len(ctx.args) > 2 and ctx.args[2].lower() == "public")
    reason = jobs.try_acquire(uid, "clone")
    if reason:
        return await say(msg, jobs.busy_panel(reason))
    try:
        status = await say(msg, panel("⏳ Cloning", [f"{c(src)} → {c(new)}", "Download + upload ho raha hai..."]))
        try:
            info = await asyncio.to_thread(gr.get_repo, u["token"], src)
            data = await asyncio.to_thread(gr.repo_zip, u["token"], src, "", cfg.CLONE_MAX)
            files = await asyncio.to_thread(extract_zip, data, False)
            repo = await asyncio.to_thread(gr.create_repo, u["token"], new, private, info.get("description"))
            delete = [] if "README.md" in files else ["README.md"]   # auto_init README hatao
            res = await asyncio.to_thread(gf.commit, u["token"], repo["full_name"], "", files, delete,
                                          f"Clone of {src} via Telegram bot")
        except (GitHubError, ValueError) as e:
            return await safe_edit(status, err_panel(e))
        state.staged.pop((uid, "repos"), None)
        warn = await record(ctx.bot, update.effective_user, u, "clone",
                            [f"🧬 {c(src)} → {c(repo['full_name'])}", f"🗂 {len(files)} file(s)"],
                            repo=repo["full_name"], files=list(files), before=res["before"], after=res["after"],
                            commit_url=res["commit_url"])
        await safe_edit(status, panel("✅ Clone complete", [
            f"🧬 {c(src)} → {c(repo['full_name'])}", f"🗂 {len(files)} file(s)",
            "🔒 private" if private else "🌐 public"],
            footer=link(repo["html_url"], "🔗 Open on GitHub") + warn))
    finally:
        jobs.release(uid)


# ------------------------------------------------------------ rename / visibility / archive
@guarded
async def rename_cmd(update, ctx):
    uid, u, err = await load(update)
    msg = update.effective_message
    if err:
        return await say(msg, err)
    if len(ctx.args) != 2:
        return await say(msg, usage_panel("🔤 Rename", "Repo ka naam badlo.", "/rename old-name new-name"))
    try:
        old = _repo_name(u, ctx.args[0])
    except ValueError as e:
        return await say(msg, err_panel(e))
    new = ctx.args[1]
    if not valid_repo_name(new):
        return await say(msg, err_panel("Naya naam galat hai."))
    try:
        repo = await asyncio.to_thread(gr.rename_repo, u["token"], old, new)
    except GitHubError as e:
        return await say(msg, err_panel(e))
    state.staged.pop((uid, "repos"), None)
    warn = await record(ctx.bot, update.effective_user, u, "rename", [f"{c(old)} → {c(repo['full_name'])}"],
                        repo=repo["full_name"], commit_url=repo["html_url"])
    await say(msg, panel("✅ Renamed", [f"{c(old)} → {c(repo['full_name'])}"],
                         footer=link(repo["html_url"], "🔗 Open on GitHub") + warn))


@guarded
async def visibility_cmd(update, ctx):
    uid, u, err = await load(update)
    msg = update.effective_message
    if err:
        return await say(msg, err)
    if len(ctx.args) != 2 or ctx.args[1].lower() not in ("public", "private"):
        return await say(msg, usage_panel("👁 Visibility", "Repo public ya private karo.",
                                          "/visibility myrepo public", "/visibility myrepo private"))
    try:
        name = _repo_name(u, ctx.args[0])
        repo = await asyncio.to_thread(gr.set_visibility, u["token"], name, ctx.args[1].lower() == "private")
    except ValueError as e:
        return await say(msg, err_panel(e))
    except GitHubError as e:
        return await say(msg, err_panel(e))
    icon = "🔒 private" if repo["private"] else "🌐 public"
    state.staged.pop((uid, "repos"), None)
    warn = await record(ctx.bot, update.effective_user, u, "visibility", [icon],
                        repo=repo["full_name"], commit_url=repo["html_url"])
    await say(msg, panel("✅ Visibility updated", [f"📁 {c(repo['full_name'])}", icon],
                         footer=link(repo["html_url"], "🔗 Open on GitHub") + warn))


async def _set_archived(update, ctx, archived: bool):
    uid, u, err = await load(update)
    msg = update.effective_message
    if err:
        return await say(msg, err)
    word = "archive" if archived else "unarchive"
    if not ctx.args:
        return await say(msg, usage_panel("📦 " + word.title(), "Repo naam do.", f"/{word} myrepo"))
    try:
        name = _repo_name(u, ctx.args[0])
        repo = await asyncio.to_thread(gr.set_archived, u["token"], name, archived)
    except ValueError as e:
        return await say(msg, err_panel(e))
    except GitHubError as e:
        return await say(msg, err_panel(e))
    state.staged.pop((uid, "repos"), None)
    warn = await record(ctx.bot, update.effective_user, u, word,
                        ["📦 read-only ho gayi" if archived else "📤 wapas editable"],
                        repo=repo["full_name"], commit_url=repo["html_url"])
    await say(msg, panel("📦 Archived" if archived else "📤 Restored", [f"📁 {c(repo['full_name'])}"],
                         footer=link(repo["html_url"], "🔗 Open on GitHub") + warn))


@guarded
async def archive_cmd(update, ctx):
    await _set_archived(update, ctx, True)


@guarded
async def unarchive_cmd(update, ctx):
    await _set_archived(update, ctx, False)


@guarded
async def archivelist_cmd(update, ctx):
    uid, u, err = await load(update)
    msg = update.effective_message
    if err:
        return await say(msg, err)
    try:
        repos = await get_repo_cache(uid, u, refresh=True)
    except GitHubError as e:
        return await say(msg, err_panel(e))
    arch = [r for r in repos if r["archived"]]
    if not arch:
        return await say(msg, panel("📦 Archived repos", ["Koi archived repo nahi."]))
    lines = [f"📦 {c(r['full_name'])}" for r in arch[:60]]
    if len(arch) > 60:
        lines.append(f"… +{len(arch) - 60} aur")
    await say(msg, panel("📦 Archived repos", [f"Total: {len(arch)}"] + lines, expand=True,
                         footer="Restore: " + c("/unarchive repo-name")))


# ------------------------------------------------------------ transfer / delete
@guarded
async def transfer_cmd(update, ctx):
    uid, u, err = await load(update)
    msg = update.effective_message
    if err:
        return await say(msg, err)
    if len(ctx.args) != 2:
        return await say(msg, usage_panel("🚚 Transfer", "Repo ka ownership kisi aur ko do.", "/transfer myrepo username"))
    try:
        repo = _repo_name(u, ctx.args[0])
    except ValueError as e:
        return await say(msg, err_panel(e))
    owner = ctx.args[1].lstrip("@")
    state.staged[(uid, "tr")] = {"repo": repo, "owner": owner}
    await say(msg, panel("⚠️ Transfer confirm", [f"📁 {c(repo)}", f"👤 New owner: {c(owner)}",
                                                  "Naye owner ko GitHub par accept karna hoga."],
                         footer="Pakka transfer karna hai?"),
              reply_markup=yes_no_kb("tr", "🚚 Haan, transfer", "❌ Cancel"))


@guarded
async def delete_cmd(update, ctx):
    uid, u, err = await load(update)
    msg = update.effective_message
    if err:
        return await say(msg, err)
    if not ctx.args:
        return await say(msg, usage_panel("🗑 Delete repo", "Repo permanently delete (pehle ZIP backup DB channel me).",
                                          "/delete repo-name", "/delete repo-name force"))
    try:
        name = _repo_name(u, ctx.args[0])
    except ValueError as e:
        return await say(msg, err_panel(e))
    force = len(ctx.args) > 1 and ctx.args[1].lower() == "force"
    state.staged[(uid, "rd")] = {"repo": name, "force": force}
    await say(msg, panel("⚠️ Delete confirm", [
        f"📁 {c(name)} PERMANENTLY delete hogi.",
        "🚨 Force mode: backup ke bina!" if force else "🗄 Pehle poori repo ka ZIP backup DB channel me save hoga."],
        footer="Pakka delete karna hai?"),
        reply_markup=yes_no_kb("rd", "🗑 Haan, delete", "❌ Cancel"))


# ------------------------------------------------------------ collaborators
@guarded
async def collaborators_cmd(update, ctx):
    uid, u, err = await load(update)
    msg = update.effective_message
    if err:
        return await say(msg, err)
    if not ctx.args:
        return await say(msg, usage_panel("👥 Collaborators", "Repo ke collaborators dekho.", "/collaborators myrepo"))
    try:
        repo = _repo_name(u, ctx.args[0])
        items = await asyncio.to_thread(gr.collaborators, u["token"], repo)
    except ValueError as e:
        return await say(msg, err_panel(e))
    except GitHubError as e:
        return await say(msg, err_panel(e))
    lines = [f"{'👑' if x.get('role_name') == 'admin' else '👤'} {c(x['login'])} • {c(x.get('role_name') or 'n/a')}"
             for x in items[:50]]
    await say(msg, panel("👥 Collaborators", [f"📁 {c(repo)}", f"Total: {len(items)}"] + lines, expand=True))


@guarded
async def invite_cmd(update, ctx):
    uid, u, err = await load(update)
    msg = update.effective_message
    if err:
        return await say(msg, err)
    a = ctx.args
    if len(a) not in (2, 3):
        return await say(msg, usage_panel("📨 Invite", "Collaborator ko invite bhejo (permission: pull, triage, push, maintain, admin).",
                                          "/invite myrepo username", "/invite myrepo username admin"))
    perm = a[2].lower() if len(a) == 3 else "push"
    if perm not in ("pull", "triage", "push", "maintain", "admin"):
        return await say(msg, err_panel("Permission: pull, triage, push, maintain ya admin."))
    user = a[1].lstrip("@")
    try:
        repo = _repo_name(u, a[0])
        inv = await asyncio.to_thread(gr.invite, u["token"], repo, user, perm)
    except ValueError as e:
        return await say(msg, err_panel(e))
    except GitHubError as e:
        return await say(msg, err_panel(e))
    note = "📨 Invitation bhej di gayi." if inv.get("id") else "ℹ️ User pehle se collaborator hai."
    warn = await record(ctx.bot, update.effective_user, u, "invite", [f"👤 {c(user)} • {c(perm)}"],
                        repo=repo, commit_url=inv.get("html_url"))
    await say(msg, panel("📨 Invite", [f"📁 {c(repo)}", f"👤 {c(user)} • {c(perm)}", note], footer=warn.strip() or None))
