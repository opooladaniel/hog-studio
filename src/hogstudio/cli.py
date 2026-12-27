"""Starts the app. `hogstudio` opens the window, `hogstudio make book.epub` works without it."""
from __future__ import annotations

import argparse
import atexit
import os
import signal
import socket
import sys
import threading
import time
import webbrowser

from . import __version__, styles


def pick_chapters(spec: str, project) -> list[int]:
    if spec == "all":
        return [i for i, c in enumerate(project.chapters, 1) if c["keep"]]
    out = []
    for part in spec.split(","):
        lo, _, hi = part.partition("-")
        out += range(int(lo), int(hi or lo) + 1)
    for n in out:
        project.chapter(n)
    return out


class Server:
    """The local web server, running in the background of this program."""

    def __init__(self, port: int = 0):
        import uvicorn
        from .server import create_app
        self.app = create_app()
        self.sock = socket.socket()
        try:
            self.sock.bind(("127.0.0.1", port))
        except OSError:                                      # taken: let the system choose
            self.sock.close()
            self.sock = socket.socket()
            self.sock.bind(("127.0.0.1", 0))
        self.url = f"http://127.0.0.1:{self.sock.getsockname()[1]}"
        self.uv = uvicorn.Server(uvicorn.Config(self.app, log_config=None, timeout_graceful_shutdown=1))
        threading.Thread(target=self.uv.run, kwargs=dict(sockets=[self.sock]), daemon=True).start()
        end = time.monotonic() + 30
        while not self.uv.started:
            if time.monotonic() > end:
                raise RuntimeError("Hog Studio could not start its local server.")
            time.sleep(.02)

    def busy(self) -> bool:
        return any(j["state"] in ("waiting", "working") for j in self.app.state.jobs.items)


def _has_web_view() -> bool:
    """Windows shows the app through Edge WebView2, which nearly every Windows 10 and 11 computer has."""
    if sys.platform != "win32":
        return True
    import winreg
    key = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    for root, path in ((winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\WOW6432Node\\" + key), (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\" + key), (winreg.HKEY_CURRENT_USER, "Software\\" + key)):
        try:
            with winreg.OpenKey(root, path) as k:
                if winreg.QueryValueEx(k, "pv")[0] not in ("", "0.0.0.0"):
                    return True
        except OSError:
            pass
    return False


def window(server: Server, test: str | None = None) -> bool:
    """Show the app in its own window. False if this computer can't, so the browser is used instead."""
    try:
        import webview
    except ImportError:
        return False
    if not _has_web_view():
        return False
    webview.settings["ALLOW_DOWNLOADS"] = True
    server.app.state.testing = bool(test)
    w = webview.create_window("Hog Studio", server.url, width=1240, height=860, min_size=(420, 480), background_color="#2b1d3f", text_select=True)

    def pick() -> str:
        kind = getattr(webview, "FileDialog", None)
        got = w.create_file_dialog(kind.FOLDER if kind else webview.FOLDER_DIALOG)
        return str(got[0] if isinstance(got, (list, tuple)) else got) if got else ""
    server.app.state.pick = pick

    def closing():
        w.confirm_close = server.busy()                      # asks the question below only while something is being made
    w.events.closing += closing
    try:
        webview.start(self_test if test else None, (server, w, test) if test else None, private_mode=False, storage_path=str(server.app.state.lib.root / "window"),
                      localization={"global.quitConfirmation": "A chapter is still being made. Close anyway? Finished lines are kept."})
        return True
    except Exception as e:                                   # no web view on this computer
        print(f"The app window could not open ({e}). Using your browser instead.")
        return False


def self_test(server: Server, w, out: str):
    """Used by the automatic builds: does the real window open, show the page and draw in 3D?"""
    import json
    from pathlib import Path
    from PIL import Image
    result = {}
    try:
        end = time.monotonic() + 60
        while not server.app.state.shown and time.monotonic() < end:      # the start page asks for this last
            time.sleep(.3)
        result["page"] = server.app.state.shown
        scene = dict(place="village", time="dusk", weather="clear", people=2, seed=1)
        pic = next(server.app.state.drawer.frames(scene, 1, 10))
        Image.fromarray(pic).save(out + ".png")
        result.update(spread=float(pic.std()), ok=server.app.state.shown and bool(pic.std() > 10))
        if os.environ.get("HOGSTUDIO_TEST_BOOK"):
            result["walk"] = walk(server, w, Path(os.environ["HOGSTUDIO_TEST_BOOK"]), out)
            result["ok"] = result["ok"] and result["walk"].get("played", 0) > .5
    except Exception as e:
        result.update(ok=False, problem=repr(e))
    Path(out).write_text(json.dumps(result))
    w.destroy()


def walk(server: Server, w, book, out: str) -> dict:
    """Go through the whole app in its own window like a person: open a book, press Next on every step, make it, watch it."""
    from PIL import Image
    js = w.evaluate_js
    seen: list[str] = []

    def until(what: str, code: str, seconds: float):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if js(f"Boolean({code})"):
                seen.append(what)
                return
            time.sleep(.5)
        raise RuntimeError(f"waited for {what}. The page says: {(js('document.querySelector("main").innerText') or '')[-900:]}")
    press = lambda label: js(f"[...document.querySelectorAll('button')].find((b) => b.textContent.startsWith('{label}'))?.click()")
    p = server.app.state.lib.add(book)
    js(f"showBook('{p.id}')")
    until("chapters", "document.querySelector('#chapters table')", 60)
    press("Next: choose a voice")
    until("voices", "document.querySelectorAll('.voice .play').length > 20", 30)
    js("document.querySelector('.voice .play').click()")
    if sys.platform == "win32":                               # a Mac only plays sound after a real click
        until("a voice sample playing", "player && player.currentTime > .3", 30)
    press("Next: choose the look")
    until("the look", "document.querySelector('.preview')?.naturalWidth > 0", 120)
    press("Next: make it")
    until("the plan", "document.querySelector('.go.big')", 30)
    js("document.querySelector('.go.big').click()")
    until("progress", "document.querySelector('.steps li.working progress')", 60)
    until("a download with its size", "/MB of/.test(document.querySelector('.steps')?.innerText ?? '')", 120)
    until("the picture being drawn", "document.querySelector('.board figure img')?.naturalWidth > 0", 2400)
    until("the finished video", "document.querySelector('video')?.readyState > 0", 1800)
    js("(() => { const v = document.querySelector('video'); v.muted = true; v.play(); })()")
    until("the video playing", "document.querySelector('video').currentTime > .6", 60)
    if p.path("video", 2, "png").exists():
        Image.open(p.path("video", 2, "png")).save(out + ".cover.png")
    return dict(seen=seen, played=js("document.querySelector('video').currentTime"), files=sorted(f.name for f in p.finished.iterdir()))


def app(args):
    server = Server(args.port)
    if not args.browser and window(server, args.self_test):
        return
    print(f"Hog Studio is running at {server.url}\nKeep this window open. Press Ctrl+C to quit.")
    if not args.no_open:
        webbrowser.open(server.url)
    opened = time.monotonic()
    while True:
        time.sleep(1)
        # The installed app has no console to close, so it quits once its page has been shut for a while.
        quiet = time.monotonic() - max(opened, server.app.state.drawer.seen)
        if getattr(sys, "frozen", False) and quiet > 90 and not server.busy():
            return


def make(args):
    from contextlib import nullcontext
    from .draw3d import HiddenWindow
    server = Server()
    lib, voices, drawer = server.app.state.lib, server.app.state.voices, server.app.state.drawer
    p = lib.add(args.book)
    if args.voice:
        voice = args.voice if ":" in args.voice else f"kokoro:{args.voice}"
        voices.pick(voice)
        p.data["voice"] = voice
    if args.speed:
        p.data["speed"] = min(2.0, max(.5, args.speed))
    if args.look:
        p.data["look"] = args.look
    if args.tone:
        p.data["tone"] = args.tone
    if args.people or args.background:
        style = p.data.setdefault("style", {})
        for part, want in (("people", args.people), ("back", args.background)):
            if want:
                style[part] = {**style.get(part, {}), "as": want}
        p.data["style"] = styles.style(style)
    if args.planner:
        p.data["planner"] = args.planner
    p.save()
    if args.characters and not voices.english(p.data["voice"]):
        sys.exit("Characters can have their own voices in English books only.")
    if args.characters:
        p.give_voices(True, {}, voices)
    todo = pick_chapters(args.chapters, p)
    def show(text, part=None, done=0, size=0, **_):
        text += f", {done / 1e6:,.0f} of {size / 1e6:,.0f} MB" if size else ""
        print(f"\r  {text[:76]:<76}", end="", flush=True)
    with HiddenWindow(server.url + "/draw") if p.look == "3d" and not args.no_video else nullcontext():
        for i, n in enumerate(todo, 1):
            print(f"[{i}/{len(todo)}] {p.chapter(n)['title']}")
            if p.acted(voices) and p.talk(n) is None:
                voices.who.fetch(show)
                p.listen(n, voices.who, show)
                voices.who.close()
            p.narrate(n, voices, show)
            if not args.no_video:
                p.study(server.app.state.ai, show)
                p.direct(n, server.app.state.ai, show)
                p.film(n, drawer, show)
            p.publish(n)
            print(f"\r  Done{'':<76}")
    print(f"\nYour files are in {p.finished}")


def sheet(args):
    """One picture of many 3D scenes, for checking changes to the scenery."""
    from PIL import Image
    from . import scenes
    from .draw3d import HiddenWindow
    looks = [dict(kind="woman", outfit="cloak", colour="red", hair="black", name="Ada"), dict(kind="man", outfit="casual", colour="teal", hair="brown", name="Bo")]
    base = lambda i, place: dict(place=place, time=args.time or scenes.TIMES[i % 4], weather=args.weather, people=args.people, tone=args.tone, mood=args.mood, seed=args.seed + i, cast=looks[:args.people], shot=0)
    if args.things:
        todo = [{**base(i, args.place or "garden"), "time": args.time or "day", "show": [t], "shot": 1} for i, t in enumerate(scenes.THINGS)]
    elif args.place:
        todo = [{**base(0, args.place), "time": t, "shot": n} for t in ([args.time] if args.time else scenes.TIMES) for n in range(5)]
    else:
        todo = [base(i, p) for i, p in enumerate(scenes.PLACES)]
    server, across = Server(), 5
    out = Image.new("RGB", (480 * across, 270 * -(-len(todo) // across)))
    with HiddenWindow(server.url + "/draw"):
        for i, s in enumerate(todo):
            out.paste(Image.fromarray(next(server.app.state.drawer.frames(s, 1, 10))), (480 * (i % across), 270 * (i // across)))
    out.save(args.out)
    print(f"{len(todo)} scenes drawn in {args.out}")


def show_chapters(args):
    from .epub import read_book
    b = read_book(args.book)
    print(f"{b.title}{' by ' + b.author if b.author else ''}")
    for i, c in enumerate(b.chapters, 1):
        print(f"{i:>4}  {'' if c.keep else '(skipped) '}{c.title}  [{c.words} words]")


def list_voices(_):
    from .library import home
    from .voices import Voices
    for v in Voices(home()).all():
        print(f"{v['id']:<24} {v['name']}")


def main(argv=None):
    if sys.stdout is None or sys.stderr is None:             # the windowed app has no console: keep a log instead
        from .library import home
        home().mkdir(parents=True, exist_ok=True)
        sys.stdout = sys.stderr = open(home() / "log.txt", "w", encoding="utf-8", buffering=1)
    ap = argparse.ArgumentParser(prog="hogstudio", description="Turn an EPUB into text, narration and video, free and on your own computer.")
    ap.add_argument("--version", action="version", version=__version__)
    ap.add_argument("--browser", action="store_true", help="use your web browser instead of the app window")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--no-open", action="store_true", help="with --browser: don't open a page")
    ap.add_argument("--self-test", help=argparse.SUPPRESS)
    ap.set_defaults(run=app)
    sub = ap.add_subparsers()
    m = sub.add_parser("sheet", help="draw one picture of many 3D scenes, to check changes to the scenery")
    m.add_argument("out", nargs="?", default="sheet.png")
    m.add_argument("--place", help="only this place, at each time of day, with its first five camera shots")
    m.add_argument("--things", action="store_true", help="every creature and object")
    m.add_argument("--time", choices=["night", "dawn", "day", "dusk"])
    m.add_argument("--weather", choices=["clear", "rain", "snow", "fog", "embers"], default="clear")
    m.add_argument("--people", type=int, choices=[0, 1, 2], default=2)
    m.add_argument("--tone", choices=["storybook", "grim"], default="storybook")
    m.add_argument("--mood", choices=["calm", "warm", "sad", "tense", "eerie", "grand"])
    m.add_argument("--seed", type=int, default=1)
    m.set_defaults(run=sheet)
    m = sub.add_parser("make", help="make audio and video for a book")
    m.add_argument("book")
    m.add_argument("--chapters", default="all", help="all, 3, 1-5 or 1,4,7-9 (default: every story chapter)")
    m.add_argument("--voice", help="see `hogstudio voices`")
    m.add_argument("--speed", type=float)
    m.add_argument("--characters", action="store_true", help="give the characters their own voices (English books, downloads a model once)")
    m.add_argument("--look", choices=["3d", "2d"], help="how scenes are drawn (default: 3d)")
    m.add_argument("--no-video", action="store_true", help="audio and subtitles only")
    m.add_argument("--people", choices=["3d", "2d", "art"], help="3D figures, simple 2D figures, or detailed 2D figures (default: 3d)")
    m.add_argument("--background", choices=["3d", "2d"], help="3D sets or 2D painted pictures (default: 3d)")
    m.add_argument("--tone", choices=["auto", "storybook", "grim"], help="the colours of 3D scenes (default: auto, which follows the story)")
    m.add_argument("--planner", choices=["auto", "good", "small", "own", "words"], help="who chooses the scenes: a local AI model, or word matching with no download (default: auto)")
    m.set_defaults(run=make)
    c = sub.add_parser("chapters", help="list what is in a book")
    c.add_argument("book")
    c.set_defaults(run=show_chapters)
    sub.add_parser("voices", help="list the voices").set_defaults(run=list_voices)
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):                   # book titles may not fit an old Windows code page
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    code = 0
    try:
        args.run(args)
    except KeyboardInterrupt:
        print("\nStopped. Finished lines are kept, so running it again carries on.")
        code = 130
    except (ValueError, RuntimeError, KeyError) as e:
        print(f"\n{e.args[0] if e.args else e}", file=sys.stderr)
        code = 1
    sys.stdout.flush()
    return code


def run():
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        code = main()
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else int(bool(e.code))
        if isinstance(e.code, str):
            print(e.code, file=sys.stderr)
    atexit._run_exitfuncs()                                  # closes the scene AI, which os._exit would leave running
    sys.stdout.flush()
    os._exit(code)                                           # don't wait for a half-finished line after the window closes


if __name__ == "__main__":
    run()
