"""MongoDB (motor) + token encryption + user/admin/settings helpers."""
from datetime import datetime, timedelta, timezone

from cryptography.fernet import Fernet, InvalidToken
from motor.motor_asyncio import AsyncIOMotorClient

from . import config as cfg

users_col = hist_col = admins_col = settings_col = None
fernet = Fernet(cfg.ENCRYPT_KEY.encode()) if cfg.ENCRYPT_KEY else None
if not fernet:
    cfg.log.warning("ENCRYPT_KEY set nahi hai - GitHub tokens DB me plain text me jayenge!")

DEFAULTS = {"confirm": True, "sync": False, "ignore": True}
maint = {"on": False, "message": ""}


def utcnow():
    return datetime.now(timezone.utc)


async def init():
    global users_col, hist_col, admins_col, settings_col
    mdb = AsyncIOMotorClient(cfg.MONGO_URI)[cfg.MONGO_DB]
    users_col, hist_col, admins_col, settings_col = mdb["users"], mdb["history"], mdb["admins"], mdb["settings"]
    await hist_col.create_index([("uid", 1), ("ts", -1)])
    await users_col.create_index("last_seen")
    doc = await settings_col.find_one({"_id": "maintenance"})
    if doc:
        maint.update(on=doc.get("on", False), message=doc.get("message", ""))
    cfg.log.info("MongoDB connected (maintenance=%s).", maint["on"])


# ---- crypto
def enc(text: str) -> str:
    return "enc:" + fernet.encrypt(text.encode()).decode() if fernet else text


def dec(text):
    if not text:
        return None
    if text.startswith("enc:"):
        if not fernet:
            return None
        try:
            return fernet.decrypt(text[4:].encode()).decode()
        except InvalidToken:
            return None
    return text


# ---- users
async def get_user(uid: int) -> dict:
    doc = await users_col.find_one({"_id": uid}) or {}
    u = {**DEFAULTS, **doc}
    u["token"] = dec(doc.get("token"))
    return u


async def upd(uid: int, u: dict, **fields):
    u.update(fields)
    to_save = dict(fields)
    if "token" in to_save:
        to_save["token"] = enc(to_save["token"])
    await users_col.update_one({"_id": uid}, {"$set": to_save}, upsert=True)


async def touch_user(tguser):
    now = utcnow()
    await users_col.update_one(
        {"_id": tguser.id},
        {"$set": {"name": tguser.full_name, "username": tguser.username, "last_seen": now},
         "$setOnInsert": {"first_seen": now}, "$inc": {"actions": 1}},
        upsert=True,
    )


async def forget_user(uid: int):
    """Logout: token hatao (stats/history safe rehti hai)."""
    await users_col.update_one(
        {"_id": uid}, {"$unset": {"token": "", "login": "", "repo": "", "branch": "", "folder": ""}})


async def delete_user_data(uid: int) -> list:
    """/deleteme: user + history delete. Return: DB channel ke message ids."""
    ids = [d["channel_msg_id"] async for d in
           hist_col.find({"uid": uid, "channel_msg_id": {"$ne": None}}, {"channel_msg_id": 1})]
    await hist_col.delete_many({"uid": uid})
    await users_col.delete_one({"_id": uid})
    return ids


async def all_user_ids() -> list:
    return [d["_id"] async for d in users_col.find({}, {"_id": 1})]


async def find_user_by_username(name: str):
    return await users_col.find_one({"username": {"$regex": f"^{name}$", "$options": "i"}})


# ---- admins
def is_owner(uid: int) -> bool:
    return uid in cfg.OWNER_IDS


async def is_admin(uid: int) -> bool:
    return is_owner(uid) or bool(await admins_col.find_one({"_id": uid}))


async def add_admin(uid: int, by: int):
    await admins_col.update_one({"_id": uid}, {"$set": {"added_by": by, "ts": utcnow()}}, upsert=True)


async def remove_admin(uid: int) -> bool:
    return (await admins_col.delete_one({"_id": uid})).deleted_count > 0


async def list_admin_ids() -> list:
    return [d["_id"] async for d in admins_col.find({})]


# ---- maintenance
async def set_maintenance(on: bool, message: str = ""):
    maint.update(on=on, message=message)
    await settings_col.update_one({"_id": "maintenance"}, {"$set": {"on": on, "message": message}}, upsert=True)


# ---- stats
async def global_stats() -> dict:
    now = utcnow()
    return {
        "users": await users_col.count_documents({}),
        "logged": await users_col.count_documents({"token": {"$exists": True, "$ne": None}}),
        "d1": await users_col.count_documents({"last_seen": {"$gte": now - timedelta(days=1)}}),
        "d7": await users_col.count_documents({"last_seen": {"$gte": now - timedelta(days=7)}}),
        "events": await hist_col.count_documents({}),
        "by_action": await hist_col.aggregate(
            [{"$group": {"_id": "$action", "n": {"$sum": 1}}}, {"$sort": {"n": -1}}]).to_list(40),
        "top": await hist_col.aggregate(
            [{"$group": {"_id": "$uid", "n": {"$sum": 1}}}, {"$sort": {"n": -1}}, {"$limit": 5}]).to_list(5),
    }


async def user_stats(uid: int) -> dict:
    return {
        "user": await users_col.find_one({"_id": uid}),
        "events": await hist_col.count_documents({"uid": uid}),
        "by_action": await hist_col.aggregate(
            [{"$match": {"uid": uid}}, {"$group": {"_id": "$action", "n": {"$sum": 1}}},
             {"$sort": {"n": -1}}]).to_list(40),
        "recent": await hist_col.find({"uid": uid}).sort("ts", -1).limit(5).to_list(5),
    }
