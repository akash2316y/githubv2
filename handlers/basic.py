"""Start / about / privacy / token guide / cmd list / settings / status / logout / deleteme / myid."""
import asyncio
import random
import time

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode

from core import config as cfg, db, jobs, state
from core.archive import archive_send, now_str
from core.guards import admin_only, guarded, load
from core.ui import c, esc, link, panel, say, sc, yes_no_kb
from github_api import client


# ------------------------------------------------------------ start / about
def start_text() -> str:
    return panel("👋 GitHub Manager", [
        "⚡ Telegram se apni GitHub repos manage karo",
        "",
        "1️⃣ /token — GitHub login",
        "2️⃣ /repos — apni repos dekho",
        "3️⃣ ZIP bhejo, caption me repo ka naam likho",
    ], footer="📖 Saare commands: /cmd")


def start_kb() -> InlineKeyboardMarkup:
    updates = (InlineKeyboardButton(sc("📢 Updates"), url=cfg.UPDATES_URL) if cfg.UPDATES_URL
               else InlineKeyboardButton(sc("📢 Updates"), callback_data="ab:updates"))
    return InlineKeyboardMarkup([
        [updates, InlineKeyboardButton(sc("ℹ️ About"), callback_data="ab:about")],
        [InlineKeyboardButton(sc("📖 Commands"), callback_data="ab:cmds"),
         InlineKeyboardButton(sc("🔐 Privacy"), callback_data="ab:privacy")],
    ])


def _uptime() -> str:
    s = int(time.time() - cfg.START_TIME)
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m = s // 60
    return (f"{d}d " if d else "") + f"{h}h {m}m"


async def about_text() -> str:
    users = await db.users_col.count_documents({})
    lines = [
        f"🤖 {c('GitHub Manager')} v{cfg.VERSION}",
        f"☁️ Server: {c(cfg.HOST_NAME)} ⚡",
        "🗄 Database: MongoDB",
        "🔐 Security: tokens encrypted at rest",
        f"👥 Users: {users}",
        f"⏱ Uptime: {c(_uptime())}",
    ]
    if cfg.OWNER_USERNAME:
        lines.append(f"👑 Owner: {link('https://t.me/' + cfg.OWNER_USERNAME, '@' + cfg.OWNER_USERNAME, raw=True)}")
    return panel("ℹ️ About", lines, footer="Made with ❤️ for GitHub lovers")


def about_kb() -> InlineKeyboardMarkup:
    row = [InlineKeyboardButton(sc("⬅️ Back"), callback_data="ab:start")]
    if cfg.SUPPORT_URL:
        row.append(InlineKeyboardButton(sc("💬 Support"), url=cfg.SUPPORT_URL))
    return InlineKeyboardMarkup([row])


@guarded
async def start(update, ctx):
    msg = update.effective_message
    kb = start_kb()
    if cfg.START_IMAGES:
        try:
            await ctx.bot.send_photo(msg.chat_id, photo=random.choice(cfg.START_IMAGES),
                                     caption=sc(start_text()), parse_mode=ParseMode.HTML, reply_markup=kb)
            return
        except Exception as e:
            cfg.log.warning("start image failed: %s", e)
    await say(msg, start_text(), reply_markup=kb)


@guarded
async def myid_cmd(update, ctx):
    uid = update.effective_user.id
    role = "👑 Owner" if db.is_owner(uid) else ("🛡 Admin" if await db.is_admin(uid) else "👤 User")
    await say(update.effective_message, panel("🆔 Your ID", [f"ID: {c(uid)}", f"Role: {role}"],
                                              footer="Owner banne ke liye ye ID .env me OWNER_ID me daalo."))


# ------------------------------------------------------------ token guide + privacy
def token_guide() -> str:
    guide = panel("🔑 GitHub Token Guide", [
        "1️⃣ GitHub → Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token",
        "2️⃣ Expiration: 30–90 din rakho",
        "3️⃣ Repository access: Only select repositories (jin repos ko bot se manage karna hai)",
        "4️⃣ Repository permissions:",
        f"• {c('Contents')}: {c('Read and write')} — upload, edit, delete, download, branches, undo",
        f"• {c('Metadata')}: {c('Read')} — repos list",
        f"• {c('Administration')}: {c('Read and write')} — visibility, archive, rename, delete, transfer, collaborators (optional)",
        f"• {c('Issues')}: {c('Read and write')} — /issue (optional)",
        f"• {c('Actions')}: {c('Read and write')} — /run (optional)",
        f"• {c('Workflows')}: {c('Read and write')} — .github/workflows files (optional)",
        "ℹ️ /new, /fork, /clone ke liye classic token (scope: repo) sabse aasan hai. Fine-grained me ye kaam na kare to classic use karo.",
    ])
    safety = [
        "🔐 Token database me encrypted (Fernet/AES) store hota hai aur aapka message turant delete kar diya jata hai.",
        "⚠️ Par koi bhi system 100% safe nahi hota. Bot owner ke paas encryption key hoti hai, aur server hack hone par risk rehta hai.",
        "✅ Isliye test / secondary GitHub account ya limited fine-grained token use karo. Main account ka full-access token mat do.",
    ]
    if cfg.TOKEN_NOTE:
        safety.append(f"📝 {esc(cfg.TOKEN_NOTE)}")
    return guide + "\n" + panel("🛡 Token Safety", safety, footer="Ab apna token yahi bhejo 👇   (cancel: /cancel)")


def privacy_text() -> str:
    return "\n".join([
        panel("🔐 Privacy Policy", ["Ye bot aapke GitHub token se aapki repos manage karta hai. Yaha saaf likha hai ki kya store hota hai."]),
        panel("📦 Kya store hota hai", [
            "• Telegram ID, name, username, last seen",
            "• GitHub username + token (encrypted)",
            "• Settings (preview / sync / ignore)",
            "• Activity history: action, repo naam, files ke naam, commit link, time"]),
        panel("🗄 DB channel", [
            "Upload, edit, backup, download aur delete se pehle ki files ki copy bot owner ke private Telegram channel me save hoti hai.",
            "Owner aur channel admins ye dekh sakte hain."]),
        panel("👀 Kaun dekh sakta hai", [
            "• Owner / admins: users list, stats, DB channel",
            "• Bot owner technically encrypted token decrypt kar sakta hai (key uske paas hai)"]),
        panel("🚫 Kya nahi karta", [
            "• GitHub password nahi maangta",
            "• Data GitHub, Telegram aur MongoDB ke alawa kisi third party ko nahi bhejta",
            "• Repos ka code apne database me nahi rakhta (sirf DB channel wali copies)"]),
        panel("🗑 Data delete kaise karein", [
            "/logout — token + login hata do",
            "/deleteme — saara data + channel copies delete (jitni ho sake)",
            "Aur GitHub me token revoke bhi kar do"]),
    ])


@guarded
async def privacy_cmd(update, ctx):
    await say(update.effective_message, privacy_text())


@guarded
async def token_cmd(update, ctx):
    uid = update.effective_user.id
    if ctx.args:
        return await save_token(update, ctx.args[0])
    state.pending[uid] = {"type": "token"}
    await say(update.effective_message, token_guide())


async def save_token(update, token: str):
    uid = update.effective_user.id
    state.pending.pop(uid, None)
    try:
        await update.message.delete()
    except Exception:
        pass
    chat = update.effective_chat
    try:
        login = await asyncio.to_thread(client.whoami, token)
    except Exception as e:
        return await say(chat, panel("❌ Token galat hai", [c(str(e)[:200])]))
    u = await db.get_user(uid)
    await db.upd(uid, u, token=token, login=login)
    await say(chat, panel("✅ Login successful", [f"👤 {c(login)}"],
                          footer="Ab /repos se repos dekho, ya /new se nayi banao."))


# ------------------------------------------------------------ /cmd
def _row(command, args="", desc=""):
    a = f" {c(args)}" if args else ""
    return f"{command}{a} — {desc}"


async def cmd_text(uid: int) -> str:
    r = _row
    sections = [
        ("ℹ️ Repo format", [
            f"{c('repo')} ya {c('owner/repo')}",
            f"Branch: {c('repo@dev')}   Folder: {c('repo:src/app')}",
            f"Dono: {c('repo@dev:src/app')}",
            "[ ] wale arguments optional hain."]),
        ("🔑 Account", [
            r("/token", "[ghp_xxx]", "login + token guide"), r("/privacy", "", "privacy policy"),
            r("/status", "", "current setup"), r("/settings", "", "preview, sync, ignore"),
            r("/myid", "", "apni Telegram ID"), r("/logout", "", "token delete"),
            r("/deleteme", "", "mera saara data delete")]),
        ("📁 Repositories", [
            r("/repos", "", "saari repos"),
            r("/new", "name [public]", "nayi repo"),
            r("/fork", "owner/repo [name]", "repo fork"),
            r("/clone", "old new [public]", "repo clone"),
            r("/rename", "old new", "repo rename"),
            r("/visibility", "repo public|private", "visibility"),
            r("/archive", "repo", "archive karo"), r("/unarchive", "repo", "archive se restore"),
            r("/archivelist", "", "archived repos"),
            r("/transfer", "repo username", "ownership transfer"),
            r("/delete", "repo [force]", "delete + backup")]),
        ("👥 Team", [
            r("/collaborators", "repo", "collaborators list"),
            r("/invite", "repo username [perm]", "collaborator invite")]),
        ("🌿 Branch", [
            r("/branch", "repo", "branches list"), r("/newbranch", "repo name [from]", "nayi branch")]),
        ("📦 Upload", [
            f"ZIP / file bhejo, caption: {c('repo | commit msg')}",
            r("/unzip", "repo[:folder]", "ZIP par reply karke"),
            r("/fetch", "repo url [path]", "URL se upload (50MB tak)")]),
        ("📄 Files", [
            r("/ls", "repo [path]", "files dekho"), r("/get", "repo path", "file download"),
            r("/download", "repo folder", "folder ZIP + DB channel"),
            r("/edit", "repo path", "content badlo"), r("/rm", "repo path", "delete"),
            r("/mv", "repo old new", "move / rename"), r("/zip", "repo", "poori repo ZIP")]),
        ("↩️ History", [
            r("/undo", "repo", "last bot change wapas"), r("/log", "repo", "github commits"),
            r("/history", "", "bot activity")]),
        ("🗄 Backup", [
            r("/backup", "all", "saari repos: aapko + DB channel"),
            r("/backup", "repo", "ek repo ka backup")]),
        ("🛠 Extra", [
            r("/run", "repo [workflow]", "github actions"),
            r("/release", "repo tag [title]", "release banao"),
            r("/issue", "repo title | text", "issue banao"), r("/issues", "repo", "open issues")]),
    ]
    if await db.is_admin(uid):
        sections.append(("👑 Admin", [
            r("/admins", "", "admin list"), r("/users", "", "bot users"),
            r("/userstats", "[id]", "statistics"), r("/dbtest", "", "DB channel check"),
            r("/addadmin", "id|@user", "admin add (owner)"),
            r("/removeadmin", "id|@user", "admin remove (owner)"),
            r("/broadcast", "text", "sabko message (owner)"),
            r("/maintenance", "on|off [msg]", "bot pause (owner)")]))
    out = ["<b>📖 Command Center</b>"]
    for title, rows in sections:
        out.append(f"\n<b>{title}</b>\n<blockquote>" + "\n".join(rows) + "</blockquote>")
    return "\n".join(out)


@guarded
async def cmd_list(update, ctx):
    await say(update.effective_message, await cmd_text(update.effective_user.id))


# ------------------------------------------------------------ misc
@guarded
async def cancel_cmd(update, ctx):
    uid = update.effective_user.id
    state.pending.pop(uid, None)
    for k in [k for k in state.staged if k[0] == uid and k[1] != "repos"]:
        state.staged.pop(k, None)
    await say(update.effective_message, panel("🚫 Cancelled", ["Pending action cancel ho gaya."]))


def _on(b):
    return "✅ ON" if b else "❌ OFF"


def settings_text(u):
    return panel("⚙️ Settings", [
        f"Preview: {_on(u['confirm'])}  — upload se pehle preview + buttons",
        f"Sync: {_on(u['sync'])}  — ZIP me jo files nahi, repo se delete",
        f"Auto-ignore: {_on(u['ignore'])}  — node_modules, .env, __pycache__ skip",
    ], footer="Toggle ke liye button dabao.")


def settings_kb(u):
    def b(label, key):
        return [InlineKeyboardButton(sc(f"{label}: {'ON' if u[key] else 'OFF'}"), callback_data=f"set:{key}")]
    return InlineKeyboardMarkup([b("Preview", "confirm"), b("Sync", "sync"), b("Auto-ignore", "ignore")])


@guarded
async def settings_cmd(update, ctx):
    uid, u, _ = await load(update)
    await say(update.effective_message, settings_text(u), reply_markup=settings_kb(u))


@guarded
async def status_cmd(update, ctx):
    uid, u, _ = await load(update)
    running = jobs.active.get(uid)
    await say(update.effective_message, panel("📊 Status", [
        f"👤 Login: {c(u.get('login') or '—')}",
        f"Preview: {_on(u['confirm'])} | Sync: {_on(u['sync'])} | Ignore: {_on(u['ignore'])}",
        f"⚙️ Job: {c(running) if running else 'koi nahi'}",
        "🗄 DB channel: " + ("✅ set" if cfg.DB_CHANNEL_ID is not None else "❌ set nahi"),
        "🔐 Token encryption: " + ("✅" if db.fernet else "❌ off"),
    ]))


@guarded
async def logout_cmd(update, ctx):
    await db.forget_user(update.effective_user.id)
    await say(update.effective_message, panel("🗑 Logged out", ["Token delete ho gaya. History DB me safe hai."],
                                              footer="Poora data hatana ho to /deleteme"))


@guarded
async def deleteme_cmd(update, ctx):
    await say(update.effective_message, panel("⚠️ Delete my data", [
        "Ye aapka saara data hata dega:",
        "• GitHub token + login + settings",
        "• Activity history",
        "• DB channel me save ki gayi aapki file copies (jitni delete ho sakein)"],
        footer="Ye wapas nahi hoga. Pakka?"),
        reply_markup=yes_no_kb("dm", "🗑 Haan, sab delete", "❌ Cancel"))


@admin_only
async def dbtest_cmd(update, ctx):
    msg = update.effective_message
    if cfg.DB_CHANNEL_ID is None:
        return await say(msg, panel("❌ DB channel", [f"{c('DB_CHANNEL_ID')} environment variable set nahi hai."]))
    _, _, err = await archive_send(ctx.bot, panel("✅ DB channel test", [f"🕒 {c(now_str())}"]))
    if err:
        return await say(msg, panel("❌ DB channel", [c(err[:200]), "Bot ko channel me admin banao (post permission)."]))
    await say(msg, panel("✅ DB channel", ["Channel kaam kar raha hai."]))
