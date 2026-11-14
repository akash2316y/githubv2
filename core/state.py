"""In-memory state (short lived)."""
pending = {}   # uid -> {"type": "token"|"edit"|"target", ...}
staged = {}    # (uid, kind) -> job   kind: up / un / rd / tr / bc / repos
