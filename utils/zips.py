"""ZIP extraction + path validation."""
import io
import re
import zipfile

from core import config as cfg

IGNORE_DIRS = {"node_modules", "__pycache__", ".idea", ".vscode", "venv", ".venv"}
IGNORE_FILES = {".DS_Store", "Thumbs.db"}
NAME_RE = re.compile(r"^[\w][\w./-]*$")


def _ignored(parts):
    if any(p in IGNORE_DIRS for p in parts[:-1]):
        return True
    n = parts[-1]
    return (n in IGNORE_FILES or n.endswith(".pyc")
            or (n.startswith(".env") and n not in (".env.example", ".env.sample")))


def extract_zip(data: bytes, ignore: bool = True) -> dict:
    """ZIP -> {path: bytes} (safe paths, size limits, single top folder strip)."""
    entries, total = [], 0
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            parts = [p for p in info.filename.replace("\\", "/").split("/") if p not in ("", ".")]
            if not parts or ".." in parts:
                continue
            if parts[0] == "__MACOSX" or ".git" in parts:
                continue
            if ignore and _ignored(parts):
                continue
            total += info.file_size
            if total > cfg.MAX_UNZIPPED_BYTES:
                raise ValueError("Unzip hone ke baad size 50MB se zyada hai.")
            if len(entries) >= cfg.MAX_FILES:
                raise ValueError(f"{cfg.MAX_FILES} se zyada files allowed nahi.")
            entries.append((parts, info))
        if not entries:
            raise ValueError("ZIP me koi (upload-yogya) file nahi mili.")
        first = {p[0] for p, _ in entries}
        strip = len(first) == 1 and all(len(p) > 1 for p, _ in entries)
        return {"/".join(parts[1:] if strip else parts): z.read(info) for parts, info in entries}


def clean_path(path: str) -> str:
    parts = [p for p in path.replace("\\", "/").split("/") if p not in ("", ".")]
    if ".." in parts:
        raise ValueError("Path me '..' allowed nahi.")
    return "/".join(parts)


def valid_branch(name: str) -> bool:
    return bool(NAME_RE.match(name)) and ".." not in name and not name.endswith(("/", ".lock"))


def valid_repo_name(name: str) -> bool:
    return bool(re.fullmatch(r"[\w.-]+", name))
