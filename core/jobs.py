"""Concurrent job limit: ek user = ek heavy job, aur server par global limit."""
from . import config as cfg
from .ui import panel

active = {}   # uid -> job name


def try_acquire(uid: int, name: str):
    """None = mil gaya. Warna ('user', running_job) ya ('server', None)."""
    if uid in active:
        return ("user", active[uid])
    if len(active) >= cfg.GLOBAL_JOB_LIMIT:
        return ("server", None)
    active[uid] = name
    return None


def release(uid: int):
    active.pop(uid, None)


def busy_panel(reason) -> str:
    kind, name = reason
    if kind == "user":
        return panel("⏳ Ek job pehle se chal raha hai",
                     [f"Aapka '{name}' job abhi chal raha hai.", "Ek time par ek hi bada kaam allowed hai."],
                     footer="Khatam hone ke baad dobara try karo.")
    return panel("🚦 Server busy", ["Abhi bahut saare bade kaam chal rahe hain.", "Thodi der baad try karo."])
