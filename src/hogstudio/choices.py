"""What the person chose on the "Voices and AI" screen, kept in setup.json, and where the studio keeps its files."""
from __future__ import annotations

import json
import shutil
from pathlib import Path


class Choices:
    """reader: a text model they already have. kokoro: voice files they already have. own: their own Qwen3-TTS."""

    def __init__(self, root: Path):
        self.path = root / "setup.json"
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {}

    def save(self, **more):
        self.data.update(more)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")

    def get(self, key: str):
        return self.data.get(key)

    @property
    def reader(self) -> dict | None:
        got = self.data.get("reader")
        return got if got and Path(got["path"]).is_file() else None


def asked_to_look(root: Path) -> bool:
    """The Windows installer leaves this note when its box was ticked."""
    return (root / "look.txt").exists()


def pointer(base: Path) -> Path:
    return base / "folder.txt"


def follow(base: Path) -> tuple[Path, str]:
    """The folder to use, and the chosen one if it can't be reached, such as a drive that isn't plugged in."""
    try:
        want = Path(pointer(base).read_text(encoding="utf-8").strip())
    except OSError:
        return base, ""
    if want.is_absolute() and want.is_dir():
        return want, ""
    return base, str(want)


def move(base: Path, folder: str) -> Path:
    """Use another folder. The studio always makes its own folder inside it, so nothing of yours is mixed in or cleaned up."""
    top = Path(folder.strip().strip('"')).expanduser()
    if not top.is_absolute() or not top.is_dir():
        raise ValueError("That folder doesn't exist. Make it first, then choose it.")
    new = top if top.name == "HogStudio" else top / "HogStudio"
    try:
        new.mkdir(exist_ok=True)
        (new / "write.test").write_text("x")
        (new / "write.test").unlink()
    except OSError as e:
        raise ValueError(f"The studio can't save files there. ({e})") from e
    base.mkdir(parents=True, exist_ok=True)
    if new.resolve() == base.resolve():
        pointer(base).unlink(missing_ok=True)
    else:
        pointer(base).write_text(str(new), encoding="utf-8")
    return new


def free(folder: Path) -> int:
    while not folder.exists() and folder != folder.parent:
        folder = folder.parent
    return shutil.disk_usage(folder).free
