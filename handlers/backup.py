"""/backup all | /backup repo  ->  ZIP user ki chat me + owner ke DB channel me."""
import asyncio

from core import config as cfg, jobs
from core.archive import record
from core.guards import guarded, load
from core.ui import c, clip, err_panel, panel, safe_edit, say, say_doc, usage_panel
from github_api import repos as gr
from github_api.client import GitHubError
from handlers.common import spec_or_err


async def run_backup(bot, tguser, u, repos, status):
    uid = tguser.id
    ok, skipped = 0, []
    try:
        total = len(repos)
        for i, r in enumerate(repos, 1):
            name = r["full_name"]
            await safe_edit(status, panel("🗄 Backup chal raha hai", [f"{i}/{total}", f"📦 {c(name)}"]))
            try:
                data = await asyncio.to_thread(gr.repo_zip, u["token"], name, "", cfg.TG_SEND_LIMIT)
            except GitHubError as e:
                skipped.append((name, str(e)))
                continue
            fname = f"{name.replace('/', '-')}.zip"
            lines = ["🔒 private" if r.get("private") else "🌐 public",
                     f"🌿 default: {c(r.get('default_branch') or '-')}",
                     f"💾 {len(data) / 1024 / 1024:.1f} MB"]
            if r.get("description"):
                lines.append(f"📝 {c(clip(r['description'], 100))}")
            # 1) user ki chat me file
            try:
                await say_doc(status, data, fname, f"🗄 {c(name)} • {len(data) / 1024 / 1024:.1f} MB")
            except Exception as e:
                skipped.append((name, f"chat me send nahi hua: {e}"))
                continue
            # 2) owner ke DB channel me file + caption
            warn = await record(bot, tguser, u, "backup", lines, repo=name, blob=data, blob_name=fname)
            if warn:
                skipped.append((name, "DB channel me save nahi hua"))
            ok += 1
            await asyncio.sleep(3)   # Telegram flood limit
        lines = [f"✅ Aapki chat me: {ok}/{total}",
                 "🗄 DB channel: " + ("✅ saved" if cfg.DB_CHANNEL_ID is not None else "❌ set nahi"),
                 f"⚠️ Skipped / issues: {len(skipped)}"]
        lines += [f"▫️ {c(n)} — {c(clip(why, 50))}" for n, why in skipped[:15]]
        await safe_edit(status, panel("🗄 Backup complete", lines, expand=bool(skipped)))
    except Exception as e:
        cfg.log.exception("backup failed")
        await safe_edit(status, err_panel(e))
    finally:
        jobs.release(uid)


@guarded
async def backup_cmd(update, ctx):
    uid, u, err = await load(update)
    msg = update.effective_message
    if err:
        return await say(msg, err)
    if not ctx.args:
        return await say(msg, usage_panel("🗄 Backup", "ZIP aapki chat me aayegi aur owner ke DB channel me bhi save hogi.",
                                          "/backup all", "/backup myrepo"))
    reason = jobs.try_acquire(uid, "backup")
    if reason:
        return await say(msg, jobs.busy_panel(reason))
    try:
        status = await say(msg, panel("⏳ Backup", ["Tayyari ho rahi hai..."]))
        if ctx.args[0].lower() == "all":
            repos = await asyncio.to_thread(gr.list_repos, u["token"], "owner")
        else:
            spec = await spec_or_err(msg, u, ctx.args[0])
            if not spec:
                jobs.release(uid)
                return
            repos = [await asyncio.to_thread(gr.get_repo, u["token"], spec.repo)]
    except GitHubError as e:
        jobs.release(uid)
        return await say(msg, err_panel(e))
    except Exception:
        jobs.release(uid)
        raise
    if not repos:
        jobs.release(uid)
        return await safe_edit(status, panel("🗄 Backup", ["Backup ke liye koi repo nahi mili."]))
    ctx.application.create_task(run_backup(ctx.bot, update.effective_user, u, repos, status))
