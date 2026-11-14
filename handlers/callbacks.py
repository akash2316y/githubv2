"""Inline button callbacks: start/about, settings, repo pages, confirms (upload/undo/delete/transfer/broadcast/deleteme)."""
import asyncio

from core import config as cfg, db, state
from core.archive import archive_send, build_caption, record, save_hist
from core.guards import guarded
from core.ui import c, err_panel, panel, safe_edit, say
from github_api import files as gf, repos as gr
from github_api.client import GitHubError
from handlers import admin
from handlers.basic import (about_kb, about_text, cmd_text, privacy_text, settings_kb, settings_text,
                            start_kb, start_text)
from handlers.files import run_upload
from handlers.repos import get_repo_cache, repos_view


@guarded
async def cb_handler(update, ctx):
    q = update.callback_query
    uid = update.effective_user.id
    data = q.data or ""
    msg = q.message

    if data == "ab:updates":
        return await q.answer("📢 Abhi koi updates channel set nahi hai.", show_alert=True)
    await q.answer()
    u = await db.get_user(uid)

    # ---- start / about / commands / privacy
    if data == "ab:about":
        return await safe_edit(msg, await about_text(), reply_markup=about_kb())
    if data == "ab:start":
        return await safe_edit(msg, start_text(), reply_markup=start_kb())
    if data == "ab:cmds":
        return await say(msg, await cmd_text(uid))
    if data == "ab:privacy":
        return await say(msg, privacy_text())

    # ---- settings toggles
    if data.startswith("set:"):
        key = data[4:]
        if key in ("confirm", "sync", "ignore"):
            await db.upd(uid, u, **{key: not u[key]})
            await safe_edit(msg, settings_text(u), reply_markup=settings_kb(u))
        return

    # ---- repos pages
    if data.startswith("rp:"):
        if data == "rp:noop":
            return
        if not u.get("token"):
            return await safe_edit(msg, panel("🔑 Login required", ["Pehle /token se login karo."]))
        try:
            repos = await get_repo_cache(uid, u)
        except GitHubError as e:
            return await safe_edit(msg, err_panel(e))
        text, kb = repos_view(repos, int(data[3:]))
        return await safe_edit(msg, text, reply_markup=kb)

    # ---- cancel buttons
    if data.endswith(":no"):
        state.staged.pop((uid, data[:2]), None)
        return await safe_edit(msg, panel("🚫 Cancelled", ["Action cancel ho gaya."]))

    # ---- delete my data (login ki zarurat nahi)
    if data == "dm:ok":
        await safe_edit(msg, panel("⏳ Deleting", ["Aapka data delete ho raha hai..."]))
        ids = await db.delete_user_data(uid)
        state.pending.pop(uid, None)
        for k in [k for k in state.staged if k[0] == uid]:
            state.staged.pop(k, None)
        deleted = 0
        if cfg.DB_CHANNEL_ID is not None:
            for mid in ids:
                try:
                    await ctx.bot.delete_message(cfg.DB_CHANNEL_ID, mid)
                    deleted += 1
                except Exception:
                    pass
                await asyncio.sleep(0.05)
        lines = ["✅ Account data, token aur history DB se delete ho gayi."]
        if ids:
            lines.append(f"🗄 Channel copies: {deleted}/{len(ids)} delete hui.")
            if deleted < len(ids):
                lines.append("⚠️ Purani copies Telegram limits ki wajah se nahi hatt payi; owner manually hata sakta hai.")
        return await safe_edit(msg, panel("🗑 Data deleted", lines, footer="GitHub me token revoke karna na bhoolo."))

    # ---- broadcast confirm (sirf owner)
    if data == "bc:ok":
        job = state.staged.pop((uid, "bc"), None)
        if not job or not db.is_owner(uid):
            return await safe_edit(msg, panel("⌛ Expired", ["/broadcast dobara chalao."]))
        ids = await db.all_user_ids()
        await safe_edit(msg, panel("📢 Broadcast chal raha hai", [f"0/{len(ids)}"]))
        ctx.application.create_task(admin.run_broadcast(ctx.bot, ids, job, msg))
        return

    if not u.get("token"):
        return await safe_edit(msg, panel("🔑 Login required", ["Pehle /token se login karo."]))

    # ---- upload confirm
    if data == "up:ok":
        job = state.staged.pop((uid, "up"), None)
        if not job:
            return await safe_edit(msg, panel("⌛ Expired", ["Request expire ho gayi, file dobara bhejo."]))
        return await run_upload(ctx.bot, update.effective_user, u, job, msg)

    # ---- undo confirm
    if data == "un:ok":
        job = state.staged.pop((uid, "un"), None)
        if not job:
            return await safe_edit(msg, panel("⌛ Expired", ["/undo dobara chalao."]))
        await safe_edit(msg, panel("⏳ Undo", ["Undo ho raha hai..."]))
        try:
            frm, to = await asyncio.to_thread(gf.undo, u["token"], job["repo"], job["branch"], job["after"])
        except GitHubError as e:
            return await safe_edit(msg, err_panel(e))
        await db.hist_col.update_one({"_id": job["doc_id"]}, {"$set": {"undone": True}})
        warn = await record(ctx.bot, update.effective_user, u, "undo",
                            [f"↩️ {c(job['action'])} revert: {c(frm[:7])} → {c(to[:7])}"],
                            repo=job["repo"], branch=job["branch"], message=job.get("message"),
                            extra={"from_sha": frm, "to_sha": to})
        return await safe_edit(msg, panel("↩️ Undo done", [f"📁 {c(job['repo'])}", f"🌿 {c(job['branch'])} → {c(to[:7])}"],
                                          footer=warn.strip() or None))

    # ---- transfer confirm
    if data == "tr:ok":
        job = state.staged.pop((uid, "tr"), None)
        if not job:
            return await safe_edit(msg, panel("⌛ Expired", ["/transfer dobara chalao."]))
        try:
            await asyncio.to_thread(gr.transfer_repo, u["token"], job["repo"], job["owner"])
        except GitHubError as e:
            return await safe_edit(msg, err_panel(e))
        state.staged.pop((uid, "repos"), None)
        warn = await record(ctx.bot, update.effective_user, u, "transfer",
                            [f"🚚 → {c(job['owner'])}"], repo=job["repo"])
        return await safe_edit(msg, panel("🚚 Transfer started", [f"📁 {c(job['repo'])}", f"👤 {c(job['owner'])}",
                                                                   "Naye owner ko GitHub par accept karna hoga."],
                                          footer=warn.strip() or None))

    # ---- repo delete confirm (backup pehle, phir delete)
    if data == "rd:ok":
        job = state.staged.pop((uid, "rd"), None)
        if not job:
            return await safe_edit(msg, panel("⌛ Expired", ["/delete dobara chalao."]))
        name, force = job["repo"], job["force"]
        await safe_edit(msg, panel("⏳ Backup", ["Backup ban raha hai..."]))
        archived, msg_id, file_id = False, None, None
        try:
            info = await asyncio.to_thread(gr.get_repo, u["token"], name)
            if not force:
                if cfg.DB_CHANNEL_ID is None:
                    return await safe_edit(msg, panel("❌ Backup nahi", [
                        f"{c('DB_CHANNEL_ID')} set nahi — backup ke bina delete nahi karunga."],
                        footer=c(f"/delete {name.split('/')[-1]} force") + " se bina backup delete hota hai."))
                backup = await asyncio.to_thread(gr.repo_zip, u["token"], name, "", cfg.TG_SEND_LIMIT)
                caption = build_caption(update.effective_user, "repo_delete", name, None,
                                        ["📦 Poori repo ka backup ZIP"], commit_url=info["html_url"])
                msg_id, file_id, err = await archive_send(ctx.bot, caption, backup, f"{name.replace('/', '-')}-backup.zip")
                if err or msg_id is None:
                    return await safe_edit(msg, panel("❌ Backup fail", [c((err or "unknown")[:150]), "Delete cancel kar diya."]))
                archived = True
            await asyncio.to_thread(gr.delete_repo, u["token"], name)
        except GitHubError as e:
            return await safe_edit(msg, err_panel(e))
        state.staged.pop((uid, "repos"), None)
        if not archived:
            caption = build_caption(update.effective_user, "repo_delete", name, None, ["⚠️ Backup ke bina delete (force)"])
            msg_id, file_id, _ = await archive_send(ctx.bot, caption)
        await save_hist({"uid": uid, "action": "repo_delete", "repo": name, "channel_msg_id": msg_id,
                         "tg_file_id": file_id, "file_count": 0, "files": []})
        return await safe_edit(msg, panel("🗑 Repo deleted", [f"📁 {c(name)}"]
                                          + (["🗄 Backup DB channel me save hai"] if archived else [])))
