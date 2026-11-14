"""Upload pipeline + file commands (unzip, fetch, ls, get, download, edit, rm, mv, zip)."""
import os
import socket
import asyncio
import zipfile

import requests

from core import config as cfg, jobs, state
from core.archive import record
from core.guards import guarded, load
from core.ui import c, clip, err_panel, link, panel, safe_edit, say, say_doc, usage_panel, yes_no_kb
from github_api import files as gf, repos as gr
from github_api.client import GitHubError
from handlers.common import spec_or_err
from utils.net import safe_download
from utils.spec import Spec, parse_spec
from utils.zips import clean_path, extract_zip


def names_html(paths, n=8):
    text = ", ".join(clip(p, 40) for p in paths[:n])
    if len(paths) > n:
        text += f" (+{len(paths) - n})"
    return c(clip(text, 220))


def where(spec: Spec, branch: str = None) -> str:
    return f"📁 {c(spec.repo)} @ {c(branch or spec.branch or 'default')}" + (f" / {c(spec.folder)}" if spec.folder else "")


# ------------------------------------------------------------ upload pipeline
async def prepare_upload(update, ctx, u, spec, files, orig, orig_name, message, *,
                         sync=False, kind="upload", confirm=None, status=None):
    """Compare -> preview + buttons -> commit -> DB channel."""
    uid = update.effective_user.id
    msg = update.effective_message
    folder = spec.folder
    if folder:
        files = {f"{folder}/{p}": d for p, d in files.items()}
    working = panel("🔍 Compare", ["Repo se compare ho raha hai..."])
    if status is None:
        status = await say(msg, working)
    else:
        await safe_edit(status, working)

    try:
        plan = await asyncio.to_thread(gf.plan, u["token"], spec.repo, spec.branch, files, folder if sync else None)
    except GitHubError as e:
        return await safe_edit(status, err_panel(e))
    except Exception as e:
        cfg.log.exception("plan failed")
        return await safe_edit(status, err_panel(e))

    upload = {p: files[p] for p in plan["new"] + plan["changed"]}
    if not upload and not plan["delete"]:
        return await safe_edit(status, panel("ℹ️ Koi change nahi", ["Saari files repo me pehle se same hain."]))

    job = {"files": upload, "delete": plan["delete"], "plan": plan, "orig": orig, "orig_name": orig_name,
           "message": message, "repo": spec.repo, "branch": plan["branch"], "kind": kind}
    if not (u["confirm"] if confirm is None else confirm):
        return await run_upload(ctx.bot, update.effective_user, u, job, status)

    state.staged[(uid, "up")] = job
    p = plan
    lines = [where(spec, p["branch"]),
             f"🆕 New: {len(p['new'])}   ✏️ Changed: {len(p['changed'])}   ⏭ Same: {len(p['same'])}"]
    if sync:
        lines.append(f"🗑 Delete (sync): {len(p['delete'])}")
    sample = ([f"🆕 {c(clip(x, 45))}" for x in p["new"][:4]] + [f"✏️ {c(clip(x, 45))}" for x in p["changed"][:4]]
              + [f"🗑 {c(clip(x, 45))}" for x in p["delete"][:4]])
    await safe_edit(status, panel("📦 Upload preview", lines + sample, footer="Upload karu?"),
                    reply_markup=yes_no_kb("up", "✅ Upload", "❌ Cancel"))


async def run_upload(bot, tguser, u, job, status):
    uid = tguser.id
    n_up, n_del = len(job["files"]), len(job["delete"])
    big = n_up >= cfg.BIG_UPLOAD_FILES or sum(len(d) for d in job["files"].values()) >= cfg.BIG_UPLOAD_BYTES
    if big:
        reason = jobs.try_acquire(uid, "upload")
        if reason:
            return await safe_edit(status, jobs.busy_panel(reason))
    try:
        await safe_edit(status, panel("⏳ Uploading", [f"{n_up} file(s) upload ho rahi hain..."]))
        try:
            res = await asyncio.to_thread(gf.commit, u["token"], job["repo"], job["branch"],
                                          job["files"], job["delete"], job["message"])
        except GitHubError as e:
            return await safe_edit(status, err_panel(e))
        except Exception as e:
            cfg.log.exception("upload failed")
            return await safe_edit(status, err_panel(e))

        p = job["plan"]
        names = list(job["files"]) + [f"(deleted) {x}" for x in job["delete"]]
        warn = await record(
            bot, tguser, u, job["kind"],
            [f"🗂 {n_up} file(s): {len(p['new'])} new, {len(p['changed'])} changed"
             + (f", {n_del} deleted" if n_del else ""), f"📝 {names_html(names)}"],
            repo=job["repo"], branch=res["branch"], message=job["message"], files=names,
            before=res["before"], after=res["after"], commit_url=res["commit_url"],
            blob=job["orig"], blob_name=job["orig_name"])
        lines = [f"📁 {c(job['repo'])}", f"🗂 {n_up} file(s) upload" + (f", {n_del} delete" if n_del else ""),
                 f"🌿 Branch: {c(res['branch'])}"]
        if cfg.DB_CHANNEL_ID is not None and not warn:
            lines.append("🗄 DB channel me save ho gaya")
        await safe_edit(status, panel("✅ Upload complete", lines,
                                      footer=link(res["commit_url"], "🔗 Commit dekho") + warn))
    finally:
        if big:
            jobs.release(uid)


async def handle_document(update, ctx, u, doc, spec, *, message=None):
    msg = update.effective_message
    if doc.file_size and doc.file_size > cfg.MAX_ZIP_BYTES:
        return await say(msg, panel("❌ File badi hai", ["20MB se badi file ke liye /fetch use karo."]))
    status = await say(msg, panel("⏳ Download", ["File download ho rahi hai..."]))
    tg_file = await doc.get_file()
    data = bytes(await tg_file.download_as_bytearray())
    name = os.path.basename(doc.file_name or "file")
    sync = False
    if name.lower().endswith(".zip"):
        try:
            files = await asyncio.to_thread(extract_zip, data, u["ignore"])
        except (zipfile.BadZipFile, ValueError) as e:
            return await safe_edit(status, err_panel(e))
        sync = u["sync"]
    else:
        files = {name: data}
    await prepare_upload(update, ctx, u, spec, files, data, name, message or f"Upload {name} via Telegram bot",
                         sync=sync, kind="upload", status=status)


@guarded
async def unzip_cmd(update, ctx):
    uid, u, err = await load(update)
    msg = update.effective_message
    if err:
        return await say(msg, err)
    reply = msg.reply_to_message
    doc = reply.document if reply else None
    if not ctx.args or not doc or not (doc.file_name or "").lower().endswith(".zip"):
        return await say(msg, usage_panel("📦 Unzip", "ZIP file par reply karke repo ka naam likho.",
                                          "/unzip myrepo", "/unzip myrepo@dev:src/app"))
    spec = await spec_or_err(msg, u, ctx.args[0])
    if spec:
        await handle_document(update, ctx, u, doc, spec, message=(reply.caption or "").strip() or None)


@guarded
async def fetch_cmd(update, ctx):
    uid, u, err = await load(update)
    msg = update.effective_message
    if err:
        return await say(msg, err)
    if len(ctx.args) < 2:
        return await say(msg, usage_panel("🌐 Fetch", "URL se file/ZIP upload (50MB tak).",
                                          "/fetch myrepo https://site.com/file.zip", "/fetch myrepo https://site.com/a.bin data/a.bin"))
    spec = await spec_or_err(msg, u, ctx.args[0])
    if not spec:
        return
    status = await say(msg, panel("⏳ Download", ["URL se download ho raha hai..."]))
    try:
        data, fname = await asyncio.to_thread(safe_download, ctx.args[1])
        dest = clean_path(ctx.args[2]) if len(ctx.args) > 2 else None
        sync = False
        if dest:
            files, spec, fname = {dest: data}, Spec(spec.repo, spec.branch, ""), os.path.basename(dest)
        elif fname.lower().endswith(".zip"):
            files = await asyncio.to_thread(extract_zip, data, u["ignore"])
            sync = u["sync"]
        else:
            files = {fname: data}
    except (ValueError, zipfile.BadZipFile, requests.RequestException, socket.gaierror) as e:
        return await safe_edit(status, err_panel(e))
    await prepare_upload(update, ctx, u, spec, files, data, fname, f"Fetch {fname} via Telegram bot",
                         sync=sync, kind="fetch", status=status)


# ------------------------------------------------------------ browse / download
@guarded
async def ls_cmd(update, ctx):
    uid, u, err = await load(update)
    msg = update.effective_message
    if err:
        return await say(msg, err)
    if not ctx.args:
        return await say(msg, usage_panel("📂 List", "Repo ki files dekho.", "/ls myrepo", "/ls myrepo@dev src"))
    spec = await spec_or_err(msg, u, ctx.args[0])
    if not spec:
        return
    path = ctx.args[1] if len(ctx.args) > 1 else spec.folder
    try:
        items = await asyncio.to_thread(gf.list_dir, u["token"], spec.repo, spec.branch, path)
    except GitHubError as e:
        return await say(msg, err_panel(e))
    if isinstance(items, dict):
        return await say(msg, panel("📄 File", [c(items["path"]), f"{items['size']} bytes"],
                                    footer="Download: " + c(f"/get {spec.repo} {items['path']}")))
    items.sort(key=lambda i: (i["type"] != "dir", i["name"].lower()))
    lines = [f"{'📁' if i['type'] == 'dir' else '📄'} {c(i['name'])}" for i in items[:60]]
    if len(items) > 60:
        lines.append(f"… +{len(items) - 60} aur")
    await say(msg, panel("📂 " + (path.strip("/") or "root"), [where(spec)] + lines, expand=True))


@guarded
async def get_cmd(update, ctx):
    uid, u, err = await load(update)
    msg = update.effective_message
    if err:
        return await say(msg, err)
    if len(ctx.args) < 2:
        return await say(msg, usage_panel("📄 Get", "Repo se file download karo.", "/get myrepo path/to/file.py"))
    spec = await spec_or_err(msg, u, ctx.args[0])
    if not spec:
        return
    path = ctx.args[1]
    try:
        data = await asyncio.to_thread(gf.get_file, u["token"], spec.repo, spec.branch, path)
    except GitHubError as e:
        return await say(msg, err_panel(e))
    if len(data) > cfg.TG_SEND_LIMIT:
        return await say(msg, err_panel("File 49MB se badi hai."))
    await say_doc(msg, data, os.path.basename(path) or "file", f"📄 {c(path)}")


@guarded
async def download_cmd(update, ctx):
    uid, u, err = await load(update)
    msg = update.effective_message
    if err:
        return await say(msg, err)
    if len(ctx.args) < 2:
        return await say(msg, usage_panel("📥 Download", "Specific folder ka ZIP (DB channel me bhi save hoga).",
                                          "/download myrepo src/app"))
    spec = await spec_or_err(msg, u, ctx.args[0])
    if not spec:
        return
    try:
        folder = clean_path(ctx.args[1])
    except ValueError as e:
        return await say(msg, err_panel(e))
    reason = jobs.try_acquire(uid, "download")
    if reason:
        return await say(msg, jobs.busy_panel(reason))
    try:
        status = await say(msg, panel("⏳ Download", [f"{c(folder)} ka ZIP ban raha hai..."]))
        try:
            data, paths, branch, repo_url = await asyncio.to_thread(
                gf.folder_zip, u["token"], spec.repo, spec.branch, folder, cfg.DOWNLOAD_MAX_FILES, cfg.DOWNLOAD_MAX)
        except GitHubError as e:
            return await safe_edit(status, err_panel(e))
        if len(data) > cfg.TG_SEND_LIMIT:
            return await safe_edit(status, err_panel("ZIP Telegram limit (49MB) se badi hai."))
        name = f"{spec.repo.split('/')[-1]}-{folder.replace('/', '_')}.zip"
        await say_doc(msg, data, name, f"📥 {c(folder)} • {len(paths)} file(s)")
        warn = await record(
            ctx.bot, update.effective_user, u, "download",
            [f"📂 {c(folder)}", f"🗂 {len(paths)} file(s) • {len(data) / 1024 / 1024:.1f} MB"],
            repo=spec.repo, branch=branch, files=paths, blob=data, blob_name=name)
        lines = [f"📂 {c(folder)}", f"🗂 {len(paths)} file(s)"]
        if cfg.DB_CHANNEL_ID is not None and not warn:
            lines.append("🗄 DB channel me save ho gaya")
        await safe_edit(status, panel("✅ Download ready", lines, footer=warn.strip() or None))
    finally:
        jobs.release(uid)


@guarded
async def zip_cmd(update, ctx):
    uid, u, err = await load(update)
    msg = update.effective_message
    if err:
        return await say(msg, err)
    if not ctx.args:
        return await say(msg, usage_panel("📦 Zip", "Poori repo ka ZIP.", "/zip myrepo", "/zip myrepo@dev"))
    spec = await spec_or_err(msg, u, ctx.args[0])
    if not spec:
        return
    status = await say(msg, panel("⏳ Zip", ["Repo ZIP ban rahi hai..."]))
    try:
        data = await asyncio.to_thread(gr.repo_zip, u["token"], spec.repo, spec.branch)
    except GitHubError as e:
        return await safe_edit(status, err_panel(e))
    name = f"{spec.repo.replace('/', '-')}-{spec.branch or 'default'}.zip"
    await say_doc(msg, data, name, f"📦 {c(spec.repo)}")
    try:
        await status.delete()
    except Exception:
        pass


# ------------------------------------------------------------ edit / rm / mv
@guarded
async def edit_cmd(update, ctx):
    uid, u, err = await load(update)
    msg = update.effective_message
    if err:
        return await say(msg, err)
    if len(ctx.args) < 2:
        return await say(msg, usage_panel("✏️ Edit", "File ka content badlo.", "/edit myrepo path/to/file.py"))
    spec = await spec_or_err(msg, u, ctx.args[0])
    if not spec:
        return
    try:
        path = clean_path(ctx.args[1])
    except ValueError as e:
        return await say(msg, err_panel(e))
    state.pending[uid] = {"type": "edit", "spec": Spec(spec.repo, spec.branch, ""), "path": path}
    await say(msg, panel("✏️ Edit mode", [f"📁 {c(spec.repo)}", f"📄 {c(path)}",
                                          "Naya content text message ya file ke roop me bhejo.",
                                          "File nahi hogi to nayi ban jayegi."], footer="Cancel: /cancel"))


@guarded
async def rm_cmd(update, ctx):
    uid, u, err = await load(update)
    msg = update.effective_message
    if err:
        return await say(msg, err)
    if len(ctx.args) < 2:
        return await say(msg, usage_panel("🗑 Remove", "File ya folder delete (backup DB channel me).", "/rm myrepo path/to/file"))
    spec = await spec_or_err(msg, u, ctx.args[0])
    if not spec:
        return
    try:
        path = clean_path(ctx.args[1])
    except ValueError as e:
        return await say(msg, err_panel(e))
    message = f"Delete {path} via Telegram bot"
    try:
        res = await asyncio.to_thread(gf.delete_path, u["token"], spec.repo, spec.branch, path, message,
                                      cfg.BACKUP_MAX_FILES, cfg.BACKUP_MAX)
    except GitHubError as e:
        return await say(msg, err_panel(e))
    lines = [f"🗂 {res['count']} file(s) deleted", f"📝 {names_html(res['files'])}"]
    if not res["backup"]:
        lines.append("⚠️ Backup ZIP nahi ban paya (badi files)")
    warn = await record(
        ctx.bot, update.effective_user, u, "rm", lines, repo=spec.repo, branch=res["branch"], message=message,
        files=res["files"], before=res["before"], after=res["after"], commit_url=res["commit_url"],
        blob=res["backup"], blob_name=f"deleted_{os.path.basename(path) or 'files'}.zip")
    await say(msg, panel("🗑 Deleted", [f"📁 {c(spec.repo)}", f"🗂 {res['count']} file(s): {c(path)}"],
                         footer=f"↩️ Wapas lane ke liye {c('/undo ' + spec.repo)}" + warn))


@guarded
async def mv_cmd(update, ctx):
    uid, u, err = await load(update)
    msg = update.effective_message
    if err:
        return await say(msg, err)
    if len(ctx.args) != 3:
        return await say(msg, usage_panel("🔀 Move", "File/folder move ya rename.", "/mv myrepo old/path new/path"))
    spec = await spec_or_err(msg, u, ctx.args[0])
    if not spec:
        return
    try:
        src, dst = clean_path(ctx.args[1]), clean_path(ctx.args[2])
        message = f"Move {src} -> {dst} via Telegram bot"
        res = await asyncio.to_thread(gf.move, u["token"], spec.repo, spec.branch, src, dst, message)
    except ValueError as e:
        return await say(msg, err_panel(e))
    except GitHubError as e:
        return await say(msg, err_panel(e))
    warn = await record(
        ctx.bot, update.effective_user, u, "mv",
        [f"🗂 {res['count']} file(s) moved", f"📝 {names_html(res['files'], 5)}"],
        repo=spec.repo, branch=res["branch"], message=message, files=res["files"], before=res["before"],
        after=res["after"], commit_url=res["commit_url"])
    await say(msg, panel("🔀 Moved", [f"📁 {c(spec.repo)}", f"{c(src)} → {c(dst)}", f"🗂 {res['count']} file(s)"],
                         footer=warn.strip() or None))
