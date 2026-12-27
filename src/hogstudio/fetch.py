"""Download one file, check it is exactly the expected one, then put it in place."""
from __future__ import annotations

import errno
import hashlib
import http.client
import shutil
import time
import urllib.request
from pathlib import Path


PAUSE = 3                                 # seconds before trying again


class FetchError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()


def room(folder: Path, need: int, name: str):
    """Say so before a download starts, rather than after an hour."""
    free = shutil.disk_usage(next(p for p in (folder, *folder.parents) if p.exists())).free
    if free < need + 200e6:
        raise FetchError(f"There isn't enough space for {name}. It needs {need / 1e9:.1f} GB and {free / 1e9:.1f} GB is free. Free some space, then try again.")


def together(progress, before: int, total: int):
    """Show several files as one download."""
    return lambda text, part=None, done=0, size=0, **more: progress(text, min(1, (before + done) / total) if size else part, done=before + done if size else 0, size=total if size else 0, **more)


def download(url: str, dest: Path, sha: str, size: int, progress=lambda text, part=None, **more: None, name: str = "the file", cancelled=lambda: False):
    """Fetch one file. A download that was stopped or lost its connection carries on where it was."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    digest, done = hashlib.sha256(), 0
    if tmp.exists():
        if tmp.stat().st_size < size:
            with open(tmp, "rb") as f:
                while block := f.read(1 << 20):
                    digest.update(block)
                    done += len(block)
        else:
            tmp.unlink()
    room(dest.parent, size - done, name)
    say = lambda: progress(f"Downloading {name}", min(1, done / size), done=done, size=size)
    say()
    for left in range(4, -1, -1):
        try:
            ask = urllib.request.Request(url, headers={"Range": f"bytes={done}-"} if done else {})
            with urllib.request.urlopen(ask, timeout=60) as r:
                if done and r.status != 206:                  # this server can't carry on, so start over
                    digest, done = hashlib.sha256(), 0
                with open(tmp, "ab" if done else "wb") as f:
                    while block := r.read(1 << 18):
                        if cancelled():
                            from .library import Cancelled
                            raise Cancelled
                        f.write(block)
                        digest.update(block)
                        done += len(block)
                        say()
            if done >= size:
                break
            why = "the connection closed early"
        except (OSError, http.client.HTTPException) as e:
            if getattr(e, "errno", None) == errno.ENOSPC:
                raise FetchError(f"The drive filled up while downloading {name}. Free some space, then try again. It will carry on from here.") from e
            why = str(e)
        if not left:
            raise FetchError(f"{name[:1].upper()}{name[1:]} could not be downloaded. Check your internet connection, then try again. It will carry on from here. ({why})")
        progress(f"The connection dropped. Trying {name} again", min(1, done / size), done=done, size=size)
        for _ in range(int(PAUSE * 10)):
            if cancelled():
                from .library import Cancelled
                raise Cancelled
            time.sleep(.1)
    if digest.hexdigest() != sha:
        tmp.unlink(missing_ok=True)
        raise FetchError(f"The download of {name} was damaged. Please try again.")
    tmp.replace(dest)
