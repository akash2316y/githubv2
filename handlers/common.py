"""Shared helpers for handlers."""
from core.ui import err_panel, say
from utils.spec import parse_spec


async def spec_or_err(msg, u, text):
    """Spec parse karo; galat ho to error bhejo aur None return karo."""
    try:
        return parse_spec(u, text)
    except ValueError as e:
        await say(msg, err_panel(e))
        return None
