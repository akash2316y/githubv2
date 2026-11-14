"""Plain text + document handlers (token entry, edit mode, upload target)."""
import os

from core import config as cfg, state
from core.guards import guarded, load
from core.ui import c, err_panel, panel, say, usage_panel
from handlers.basic import save_token
from handlers.files import handle_document, prepare_upload
from utils.spec import FORMAT_HELP, parse_spec, split_caption


def _target_prompt(extra=None):
    lines = ["Kis repo me upload karun? Repo ka naam likho (optional: commit message).",
             f"{c('myrepo')}   {c('myrepo | Fix bug')}   {c('myrepo@dev:src | msg')}"]
    if extra:
        lines.insert(0, f"⚠️ {c(extra)}")
    return panel("📦 Repo batao", lines, footer="Cancel: /cancel")


@guarded
async def text_handler(update, ctx):
    uid = update.effective_user.id
    msg = update.effective_message
    p = state.pending.get(uid)
    if not p:
        return
    if p["type"] == "token":
        return await save_token(update, msg.text.strip())

    uid, u, err = await load(update)
    if err:
        return await say(msg, err)

    if p["type"] == "edit":
        state.pending.pop(uid, None)
        data = msg.text.encode()
        path = p["path"]
        spec = p["spec"]
        return await prepare_upload(update, ctx, u, spec, {path: data}, data, os.path.basename(path),
                                    f"Edit {path} via Telegram bot", kind="edit", confirm=False)

    if p["type"] == "target":
        left, message = split_caption(msg.text)
        try:
            spec = parse_spec(u, left)
        except ValueError as e:
            return await say(msg, _target_prompt(str(e)))
        state.pending.pop(uid, None)
        await handle_document(update, ctx, u, p["doc"], spec, message=message)


@guarded
async def file_handler(update, ctx):
    uid = update.effective_user.id
    p = state.pending.get(uid)
    uid, u, err = await load(update)
    msg = update.effective_message
    if err:
        return await say(msg, err)
    doc = msg.document

    if p and p["type"] == "edit":
        state.pending.pop(uid, None)
        if doc.file_size and doc.file_size > cfg.MAX_ZIP_BYTES:
            return await say(msg, panel("❌ File badi hai", ["20MB se badi file allowed nahi."]))
        status = await say(msg, panel("⏳ Download", ["File download ho rahi hai..."]))
        data = bytes(await (await doc.get_file()).download_as_bytearray())
        path = p["path"]
        return await prepare_upload(update, ctx, u, p["spec"], {path: data}, data, os.path.basename(path),
                                    f"Edit {path} via Telegram bot", kind="edit", confirm=False, status=status)

    caption = (msg.caption or "").strip()
    if caption:
        left, message = split_caption(caption)
        try:
            spec = parse_spec(u, left)
        except ValueError as e:
            state.pending[uid] = {"type": "target", "doc": doc}
            return await say(msg, _target_prompt(str(e)))
        return await handle_document(update, ctx, u, doc, spec, message=message)

    state.pending[uid] = {"type": "target", "doc": doc}
    await say(msg, _target_prompt())
