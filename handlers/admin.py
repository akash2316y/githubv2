"""Admin system: addadmin/removeadmin/admins/users/userstats + broadcast + maintenance."""
import asyncio

from telegram import BotCommand, BotCommandScopeChat
from telegram.constants import ParseMode
from telegram.error import RetryAfter

from core import config as cfg, db, state
from core.guards import admin_only, owner_only
from core.ui import NOPREVIEW, c, clip, esc, panel, safe_edit, say, sc, usage_panel, yes_no_kb


async def sync_menu(bot, uid: int, admin: bool):
    """Admins ko extra commands ka menu dikhao, baaki sabko default."""
    try:
        if admin:
            cmds = cfg.COMMANDS + cfg.ADMIN_COMMANDS
            await bot.set_my_commands([BotCommand(n, sc(d)) for n, d in cmds], scope=BotCommandScopeChat(uid))
        else:
            await bot.delete_my_commands(scope=BotCommandScopeChat(uid))
    except Exception as e:  # user ne bot start nahi kiya ho to chat nahi milti
        cfg.log.info("menu sync skipped for %s: %s", uid, e)


async def sync_all_menus(bot):
    for uid in set(cfg.OWNER_IDS) | set(await db.list_admin_ids()):
        await sync_menu(bot, uid, True)


async def _target(update, ctx):
    msg = update.effective_message
    if ctx.args:
        a = ctx.args[0]
        if a.lstrip("-").isdigit():
            return int(a)
        if a.startswith("@"):
            doc = await db.find_user_by_username(a[1:])
            return doc["_id"] if doc else None
    if msg.reply_to_message and msg.reply_to_message.from_user:
        return msg.reply_to_message.from_user.id
    return None


@owner_only
async def addadmin_cmd(update, ctx):
    msg = update.effective_message
    uid = await _target(update, ctx)
    if uid is None:
        return await say(msg, usage_panel("👑 Add admin", "User id, @username ya kisi ke message par reply karo.", "/addadmin 123456789"))
    if await db.is_admin(uid):
        return await say(msg, panel("ℹ️ Admin", [f"{c(uid)} pehle se admin hai."]))
    await db.add_admin(uid, update.effective_user.id)
    await sync_menu(ctx.bot, uid, True)
    try:
        await say(await ctx.bot.get_chat(uid),
                  panel("👑 Admin access", ["Aapko is bot ka admin bana diya gaya hai.", "Naye commands: /cmd"]))
    except Exception:
        pass
    await say(msg, panel("✅ Admin added", [f"👑 {c(uid)}"]))


@owner_only
async def removeadmin_cmd(update, ctx):
    msg = update.effective_message
    uid = await _target(update, ctx)
    if uid is None:
        return await say(msg, usage_panel("👑 Remove admin", "User id, @username ya reply se.", "/removeadmin 123456789"))
    if db.is_owner(uid):
        return await say(msg, panel("🚫 Not allowed", ["Owner ko remove nahi kar sakte."]))
    if not await db.remove_admin(uid):
        return await say(msg, panel("ℹ️ Admin", [f"{c(uid)} admin nahi hai."]))
    await sync_menu(ctx.bot, uid, False)
    await say(msg, panel("✅ Admin removed", [f"👤 {c(uid)}"]))


async def _name(uid):
    d = await db.users_col.find_one({"_id": uid}) or {}
    tag = f"@{d['username']}" if d.get("username") else (d.get("name") or "-")
    return f"{c(uid)} {c(clip(tag, 30))}"


@admin_only
async def admins_cmd(update, ctx):
    owners = [f"👑 {await _name(i)} (owner)" for i in sorted(cfg.OWNER_IDS)]
    admins = [f"🛡 {await _name(i)}" for i in await db.list_admin_ids() if i not in cfg.OWNER_IDS]
    await say(update.effective_message, panel("👑 Admins", [f"Total: {len(owners) + len(admins)}"] + owners + admins))


@admin_only
async def users_cmd(update, ctx):
    total = await db.users_col.count_documents({})
    docs = await db.users_col.find({}).sort("last_seen", -1).limit(40).to_list(40)
    lines = []
    for d in docs:
        tag = f"@{d['username']}" if d.get("username") else clip(d.get("name") or "-", 20)
        seen = d["last_seen"].strftime("%m-%d %H:%M") if d.get("last_seen") else "-"
        gh = f" • GH {c(d['login'])}" if d.get("login") else ""
        lines.append(f"{c(d['_id'])} {c(tag)}{gh} • {c(seen)}")
    await say(update.effective_message, panel("👥 Bot users", [f"Total: {total} (latest 40 dikhaye)"] + lines, expand=True))


@admin_only
async def userstats_cmd(update, ctx):
    msg = update.effective_message
    if ctx.args and ctx.args[0].lstrip("-").isdigit():
        uid = int(ctx.args[0])
        s = await db.user_stats(uid)
        d = s["user"]
        if not d:
            return await say(msg, panel("📊 User stats", [f"{c(uid)} DB me nahi mila."]))
        lines = [f"👤 {await _name(uid)}",
                 f"🐙 GitHub: {c(d.get('login') or '—')}",
                 f"⚡ Actions: {d.get('actions', 0)}   🗄 Events: {s['events']}",
                 f"🕒 First: {c(d['first_seen'].strftime('%Y-%m-%d') if d.get('first_seen') else '-')}"
                 f"  Last: {c(d['last_seen'].strftime('%m-%d %H:%M') if d.get('last_seen') else '-')}"]
        lines += [f"{cfg.EMOJI.get(x['_id'], '🔔')} {c(x['_id'])}: {x['n']}" for x in s["by_action"][:10]]
        return await say(msg, panel("📊 User stats", lines, expand=True))
    s = await db.global_stats()
    lines = [f"👥 Users: {s['users']}", f"🔑 GitHub logged-in: {s['logged']}",
             f"🟢 Active 24h: {s['d1']}   7d: {s['d7']}", f"🗄 Events logged: {s['events']}"]
    lines += [f"{cfg.EMOJI.get(x['_id'], '🔔')} {c(x['_id'])}: {x['n']}" for x in s["by_action"][:12]]
    top = [f"🏆 {await _name(x['_id'])} — {x['n']}" for x in s["top"]]
    await say(msg, panel("📊 Bot statistics", lines + ([""] + top if top else []), expand=True,
                         footer="Per user: " + c("/userstats 123456789")))


# ------------------------------------------------------------ maintenance
@owner_only
async def maintenance_cmd(update, ctx):
    msg = update.effective_message
    arg = ctx.args[0].lower() if ctx.args else ""
    if arg == "on":
        text = " ".join(ctx.args[1:]).strip()
        await db.set_maintenance(True, text)
        return await say(msg, panel("🛠 Maintenance ON", [
            "Ab sirf admins bot use kar sakte hain.",
            "Baaki users ko ye message dikhega:",
            esc(text or "Bot update ke liye thodi der band hai. Jaldi wapas aayenge! 🙏")],
            footer="Band karne ke liye: " + c("/maintenance off")))
    if arg == "off":
        await db.set_maintenance(False, "")
        return await say(msg, panel("✅ Maintenance OFF", ["Bot sabke liye chalu hai."],
                                    footer="Users ko batane ke liye: " + c("/broadcast text")))
    state_txt = "🛠 ON" if db.maint["on"] else "✅ OFF"
    await say(msg, usage_panel("🛠 Maintenance", f"Abhi: {state_txt}. Chalu karne par normal users ko pause message dikhta hai (admins chala sakte hain).",
                               "/maintenance on Update chal raha hai, 10 min me wapas", "/maintenance off"))


# ------------------------------------------------------------ broadcast
@owner_only
async def broadcast_cmd(update, ctx):
    msg = update.effective_message
    uid = update.effective_user.id
    reply = msg.reply_to_message
    text = " ".join(ctx.args).strip()
    if not reply and not text:
        return await say(msg, usage_panel("📢 Broadcast", "Sab users ko message bhejo: text likho ya kisi message par reply karo (photo/video bhi chalega).",
                                          "/broadcast Naya update aa gaya!"))
    ids = await db.all_user_ids()
    state.staged[(uid, "bc")] = {"text": text, "from_chat": msg.chat_id,
                                 "msg_id": reply.message_id if reply else None}
    preview = "↪️ Replied message copy hoga" if reply else esc(clip(text, 300))
    await say(msg, panel("📢 Broadcast preview", [f"👥 Users: {len(ids)}", preview], footer="Sabko bhej du?"),
              reply_markup=yes_no_kb("bc", "📢 Haan, bhejo", "❌ Cancel"))


async def run_broadcast(bot, ids, job, status):
    sent = failed = 0
    text = sc(panel("📢 Update", [esc(job["text"])])) if not job["msg_id"] else None
    for i, uid in enumerate(ids, 1):
        for attempt in (1, 2):
            try:
                if job["msg_id"]:
                    await bot.copy_message(uid, job["from_chat"], job["msg_id"])
                else:
                    await bot.send_message(uid, text, parse_mode=ParseMode.HTML, link_preview_options=NOPREVIEW)
                sent += 1
                break
            except RetryAfter as e:
                await asyncio.sleep(e.retry_after + 1)
            except Exception:
                failed += 1
                break
        await asyncio.sleep(0.05)
        if i % 50 == 0:
            await safe_edit(status, panel("📢 Broadcast chal raha hai", [f"{i}/{len(ids)}", f"✅ {sent}  ❌ {failed}"]))
    await safe_edit(status, panel("📢 Broadcast complete", [f"👥 Total: {len(ids)}", f"✅ Sent: {sent}",
                                                           f"❌ Failed (blocked/deleted): {failed}"]))
