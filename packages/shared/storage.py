import uuid
from pathlib import Path

from PIL import Image


def save_bytes(file_bytes: bytes, suffix: str, target_dir: Path) -> Path:
    target_dir.mkdir(parents=True, exist_ok=True)
    suffix = suffix or ".bin"
    if not suffix.startswith("."):
        suffix = "." + suffix
    path = target_dir / f"{uuid.uuid4().hex}{suffix}"
    path.write_bytes(file_bytes)
    return path


def save_pil(img: Image.Image, target_dir: Path, suffix: str = ".png") -> Path:
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / f"{uuid.uuid4().hex}{suffix}"
    if suffix.lower() in (".jpg", ".jpeg"):
        img.convert("RGB").save(path, format="JPEG", quality=92)
    else:
        img.save(path)
    return path


def upsert_env(env_path: Path, key: str, value: str) -> None:
    """Insert or replace KEY=VALUE in a .env file, preserving other lines and comments."""
    env_path.parent.mkdir(parents=True, exist_ok=True)
    lines = env_path.read_text().splitlines() if env_path.exists() else []
    out: list[str] = []
    found = False
    for line in lines:
        stripped = line.lstrip()
        if not stripped.startswith("#") and "=" in stripped:
            existing = stripped.split("=", 1)[0].strip()
            if existing == key:
                out.append(f"{key}={value}")
                found = True
                continue
        out.append(line)
    if not found:
        out.append(f"{key}={value}")
    env_path.write_text("\n".join(out) + "\n")
