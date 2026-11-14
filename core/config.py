"""Environment variables + constants."""
import os
import re
import time
import logging

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:  # python-dotenv optional
    pass

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
# httpx INFO logs me bot token wali URL aati hai - band karo
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
log = logging.getLogger("ghbot")


def _ids(name: str) -> set:
    return {int(x) for x in os.getenv(name, "").split(",") if x.strip().lstrip("-").isdigit()}


def _list(name: str) -> list:
    return [x.strip() for x in re.split(r"[,\n]", os.getenv(name, "")) if x.strip()]


VERSION = "4.0"
START_TIME = time.time()

BOT_TOKEN = os.environ["BOT_TOKEN"]
MONGO_URI = os.environ["MONGO_URI"]
MONGO_DB = os.getenv("MONGO_DB", "ghbot")
ENCRYPT_KEY = os.getenv("ENCRYPT_KEY", "").strip()
_ch = os.getenv("DB_CHANNEL_ID", "").strip()
DB_CHANNEL_ID = int(_ch) if re.fullmatch(r"-?\d+", _ch) else (_ch or None)

OWNER_IDS = _ids("OWNER_ID")                  # ek ya zyada owner IDs (comma separated)
START_IMAGES = _list("START_IMAGES")          # /start image URLs ya file_ids (random pick)
UPDATES_URL = os.getenv("UPDATES_URL", "").strip()
SUPPORT_URL = os.getenv("SUPPORT_URL", "").strip()
OWNER_USERNAME = os.getenv("OWNER_USERNAME", "").strip().lstrip("@")
HOST_NAME = os.getenv("HOST_NAME", "Koyeb").strip() or "Koyeb"
TOKEN_NOTE = os.getenv("TOKEN_NOTE", "").strip()   # /token warning me owner ka extra note

# limits
MAX_ZIP_BYTES = 20 * 1024 * 1024        # Telegram bot download limit
MAX_UNZIPPED_BYTES = 50 * 1024 * 1024
MAX_FILES = 1000
FETCH_MAX = 50 * 1024 * 1024
TG_SEND_LIMIT = 49 * 1024 * 1024        # Telegram bot upload limit
CLONE_MAX = 60 * 1024 * 1024
BACKUP_MAX = 40 * 1024 * 1024
BACKUP_MAX_FILES = 300
DOWNLOAD_MAX = 45 * 1024 * 1024
DOWNLOAD_MAX_FILES = 1000
GLOBAL_JOB_LIMIT = int(os.getenv("GLOBAL_JOB_LIMIT", "5") or 5)   # server par ek saath max heavy jobs
BIG_UPLOAD_FILES = 30
BIG_UPLOAD_BYTES = 3 * 1024 * 1024

EMOJI = {
    "upload": "⬆️", "edit": "✏️", "fetch": "🌐", "rm": "🗑", "mv": "🔀", "undo": "↩️",
    "repo_new": "🆕", "repo_delete": "❌", "visibility": "👁", "branch": "🌿",
    "release": "🏷", "issue": "🐞", "run": "▶️", "fork": "🍴", "clone": "🧬",
    "archive": "📦", "unarchive": "📤", "rename": "🔤", "transfer": "🚚",
    "invite": "📨", "download": "📥", "backup": "🗄", "admin": "👑", "broadcast": "📢",
}

COMMANDS = [
    ("start", "Bot shuru karo"),
    ("cmd", "Saare commands"),
    ("myid", "Apni Telegram ID"),
    ("token", "GitHub login + guide"),
    ("privacy", "Privacy policy"),
    ("repos", "Saari repos"),
    ("new", "Nayi repo banao"),
    ("fork", "Repo fork karo"),
    ("clone", "Repo clone karo"),
    ("rename", "Repo rename"),
    ("visibility", "Public / private"),
    ("archive", "Repo archive"),
    ("unarchive", "Archive se restore"),
    ("archivelist", "Archived repos"),
    ("transfer", "Repo transfer"),
    ("delete", "Repo delete (backup ke sath)"),
    ("collaborators", "Collaborators list"),
    ("invite", "Collaborator invite"),
    ("branch", "Branches list"),
    ("newbranch", "Nayi branch"),
    ("settings", "Preview / sync / ignore"),
    ("unzip", "ZIP par reply karke unzip"),
    ("fetch", "URL se upload"),
    ("ls", "Files dekho"),
    ("get", "File download"),
    ("download", "Folder download"),
    ("edit", "File edit"),
    ("rm", "File / folder delete"),
    ("mv", "Move / rename"),
    ("zip", "Poori repo ZIP"),
    ("undo", "Last change undo"),
    ("log", "Commit history"),
    ("history", "Bot activity"),
    ("backup", "Repo / all backup"),
    ("run", "Workflow chalao"),
    ("release", "Release banao"),
    ("issue", "Issue banao"),
    ("issues", "Open issues"),
    ("status", "Current setup"),
    ("cancel", "Pending cancel"),
    ("logout", "Token delete"),
    ("deleteme", "Mera saara data delete"),
]

ADMIN_COMMANDS = [
    ("admins", "Admin list"),
    ("users", "Bot users"),
    ("userstats", "Bot statistics"),
    ("dbtest", "DB channel test"),
    ("addadmin", "Admin add (owner)"),
    ("removeadmin", "Admin remove (owner)"),
    ("broadcast", "Sabko message (owner)"),
    ("maintenance", "Maintenance mode (owner)"),
]
