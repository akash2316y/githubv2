"""DB channel archive: har change ki file + caption channel me, record MongoDB me."""
import io

from telegram.constants import ParseMode
from telegram.error import BadRequest

from . import config as cfg
from . import db
from .ui import c, clip, link, panel, plain, sc


def now_str():
    return db.utcnow().strftime("%Y-%m-%d %H:%M UTC")


def build_caption(tguser, action, repo, branch, lines, message=None, commit_url=None):
    who = f"@{tguser.username}" if tguser.username else tguser.full_name
    body = [f"👤 {c(clip(who, 40))} ({c(tguser.id)})"]
    if repo:
        body.append(f"📁 {c(repo)}" + (f" @ {c(branch)}" if branch else ""))
    if message:
        body.append(f"💬 {c(clip(message, 120))}")
    body += list(lines)
    body.append(f"🕒 {c(now_str())}")
    title = f"{cfg.EMOJI.get(action, '🔔')} {action.replace('_', ' ').title()}"
    return panel(title, body, footer=link(commit_url, "🔗 Open on GitHub") if commit_url else None)


async def archive_send(bot, html_text, blob=None, blob_name=None):
    """-> (message_id, file_id, error). Channel set na ho to (None, None, None)."""
    if cfg.DB_CHANNEL_ID is None:
        return None, None, None
    big = blob is not None and len(blob) > cfg.TG_SEND_LIMIT
    if big:
        html_text += "\n⚠️ File badi thi, channel me nahi bheji."
    err = None
    for mode in ("html", "plain"):
        try:
            if mode == "html":
                text, kw = sc(html_text), {"parse_mode": ParseMode.HTML}
            else:
                text, kw = plain(sc(html_text))[:1000], {}
            if blob is not None and not big:
                m = await bot.send_document(
                    cfg.DB_CHANNEL_ID, document=io.BytesIO(blob),
                    filename=blob_name or "file", caption=text, **kw)
                return m.message_id, m.document.file_id, None
            m = await bot.send_message(cfg.DB_CHANNEL_ID, text[:4096], **kw)
            return m.message_id, None, None
        except BadRequest as e:
            err = e
            continue
        except Exception as e:
            cfg.log.warning("archive failed: %s", e)
            return None, None, str(e)
    cfg.log.warning("archive failed: %s", err)
    return None, None, str(err)


async def save_hist(doc: dict):
    doc.setdefault("ts", db.utcnow())
    doc.setdefault("undone", False)
    try:
        await db.hist_col.insert_one(doc)
    except Exception:
        cfg.log.exception("history save failed")


async def record(bot, tguser, u, action, lines=(), *, repo=None, branch=None, message=None,
                 files=None, before=None, after=None, commit_url=None, blob=None,
                 blob_name=None, extra=None):
    """Event ko DB channel (file + caption) aur MongoDB history me save karo.
    Return: warning html (channel backup fail hua ho) warna ''."""
    repo = repo or u.get("repo")
    caption = build_caption(tguser, action, repo, branch, lines, message, commit_url)
    msg_id, file_id, err = await archive_send(bot, caption, blob, blob_name)
    doc = {
        "uid": tguser.id, "action": action, "repo": repo, "branch": branch,
        "message": message, "summary": plain("\n".join(lines))[:500],
        "files": (files or [])[:100], "file_count": len(files or []),
        "before_sha": before, "after_sha": after, "commit_url": commit_url,
        "channel_msg_id": msg_id, "tg_file_id": file_id, "archive_error": err,
    }
    if extra:
        doc.update(extra)
    await save_hist(doc)
    return f"\n⚠️ DB channel backup fail: {c(clip(err, 120))}" if err else ""
