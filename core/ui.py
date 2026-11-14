"""UI helpers: small-caps text, HTML panels with blockquote, safe send / edit.

Rule: static text is written normally and converted to small caps at send time.
Dynamic values (repo names, paths, usernames...) must be wrapped with c() so they
stay untouched (monospace, tap-to-copy).
"""
import io
import html
import re

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, LinkPreviewOptions
from telegram.constants import ParseMode
from telegram.error import BadRequest

from .config import log

_LOWER = "abcdefghijklmnopqrstuvwxyz"
_SMALL = "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀꜱᴛᴜᴠᴡxʏᴢ"
_TABLE = str.maketrans(_LOWER + _LOWER.upper(), _SMALL + _SMALL)

# Ye hisse small caps me convert NAHI hote: code/pre/links, html tags, entities, URLs, /commands
_PROTECT = re.compile(
    r"(<code>.*?</code>|<pre>.*?</pre>|<a\s[^>]*>.*?</a>|<[^>]+>|&#?\w+;"
    r"|https?://[^\s<>\"]+|(?<![\w/<])/[A-Za-z0-9_][A-Za-z0-9_./-]*)",
    re.S,
)

NOPREVIEW = LinkPreviewOptions(is_disabled=True)


def sc(text: str) -> str:
    parts = _PROTECT.split(text)
    return "".join(p if i % 2 else p.translate(_TABLE) for i, p in enumerate(parts))


def esc(x) -> str:
    return html.escape(str(x), quote=False)


def c(x) -> str:
    """Dynamic value -> <code> (small caps se bacha rehta hai)."""
    return f"<code>{esc(x)}</code>"


def link(url, label: str, raw: bool = False) -> str:
    return f'<a href="{html.escape(str(url), quote=True)}">{esc(label) if raw else sc(label)}</a>'


def clip(x, n: int = 80) -> str:
    s = str(x)
    return s if len(s) <= n else s[: n - 1] + "…"


def plain(text: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", text))


def panel(title: str, lines=(), footer: str = None, expand: bool = False) -> str:
    out = f"<b>{title}</b>"
    body = "\n".join(l for l in lines if l is not None)
    if body:
        tag = "blockquote expandable" if expand else "blockquote"
        out += f"\n<{tag}>{body}</{tag}>"
    if footer:
        out += f"\n{footer}"
    return out


def err_panel(e, hint: str = None) -> str:
    lines = [c(clip(e, 300))]
    if "empty" in str(e).lower():
        lines.append("💡 Repo khali ho to GitHub par README add karke try karo.")
    if hint:
        lines.append(hint)
    return panel("❌ Error", lines)


def usage_panel(title: str, desc: str, *examples: str) -> str:
    return panel(title, [desc], footer="\n".join(c(e) for e in examples) or None)


def yes_no_kb(prefix: str, yes: str = "✅ Haan", no: str = "❌ Cancel"):
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton(sc(yes), callback_data=f"{prefix}:ok"),
          InlineKeyboardButton(sc(no), callback_data=f"{prefix}:no")]]
    )


async def say(target, text: str, **kw):
    """target: Message ya Chat. Text -> small caps + HTML."""
    kw.setdefault("link_preview_options", NOPREVIEW)
    fn = getattr(target, "reply_text", None) or target.send_message
    try:
        return await fn(sc(text), parse_mode=ParseMode.HTML, **kw)
    except BadRequest as e:
        if "parse" not in str(e).lower() and "entit" not in str(e).lower():
            raise
        log.warning("HTML parse failed, plain fallback: %s", e)
        return await fn(plain(sc(text))[:4096], **kw)


async def safe_edit(msg, text: str, **kw):
    """Text ya photo-caption message edit karo (HTML + small caps)."""
    is_photo = bool(getattr(msg, "photo", None))
    if is_photo:
        kw.pop("link_preview_options", None)
        send = lambda t, **k: msg.edit_caption(caption=t, **k)
    else:
        kw.setdefault("link_preview_options", NOPREVIEW)
        send = lambda t, **k: msg.edit_text(t, **k)
    try:
        return await send(sc(text), parse_mode=ParseMode.HTML, **kw)
    except BadRequest as e:
        s = str(e).lower()
        if "not modified" in s:
            return None
        if "parse" in s or "entit" in s:
            try:
                return await send(plain(sc(text))[:1000 if is_photo else 4096], **kw)
            except Exception:
                return None
        log.warning("edit failed: %s", e)
    except Exception as e:
        log.warning("edit failed: %s", e)
    return None


async def say_doc(msg, data: bytes, filename: str, caption: str = ""):
    try:
        return await msg.reply_document(
            document=io.BytesIO(data), filename=filename,
            caption=sc(caption)[:1024] or None, parse_mode=ParseMode.HTML)
    except BadRequest:
        return await msg.reply_document(
            document=io.BytesIO(data), filename=filename,
            caption=plain(sc(caption))[:1000] or None)
