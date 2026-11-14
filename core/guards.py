"""Decorators (maintenance + admin/owner checks) + load() helper."""
import functools

from . import config as cfg
from . import db
from .ui import panel, say


def maintenance_panel() -> str:
    text = db.maint["message"] or "Bot update ke liye thodi der band hai. Jaldi wapas aayenge! 🙏"
    from .ui import esc
    return panel("🛠 Maintenance", [esc(text)], footer="Thodi der baad dobara try karo.")


def guarded(fn):
    @functools.wraps(fn)
    async def wrapper(update, ctx):
        user = update.effective_user
        msg = update.effective_message
        if user is None or msg is None:
            return
        if db.maint["on"] and not await db.is_admin(user.id):
            if update.callback_query:
                try:
                    await update.callback_query.answer("🛠 Maintenance chal raha hai")
                except Exception:
                    pass
            return await say(msg, maintenance_panel())
        try:
            await db.touch_user(user)
        except Exception:
            cfg.log.exception("touch_user failed")
        return await fn(update, ctx)
    return wrapper


def admin_only(fn):
    @functools.wraps(fn)
    async def inner(update, ctx):
        if not await db.is_admin(update.effective_user.id):
            return await say(update.effective_message, panel("🚫 Admin only", ["Ye command sirf admins ke liye hai."]))
        return await fn(update, ctx)
    return guarded(inner)


def owner_only(fn):
    @functools.wraps(fn)
    async def inner(update, ctx):
        if not db.is_owner(update.effective_user.id):
            return await say(update.effective_message, panel("🚫 Owner only", ["Ye command sirf bot owner ke liye hai."]))
        return await fn(update, ctx)
    return guarded(inner)


async def load(update):
    """-> (uid, user_dict, error_html | None). Error = login nahi hai."""
    uid = update.effective_user.id
    u = await db.get_user(uid)
    err = None
    if not u.get("token"):
        err = panel("🔑 Login required", ["Pehle /token se GitHub login karo."])
    return uid, u, err
