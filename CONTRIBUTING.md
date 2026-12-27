# Contributing

Bug reports are the most useful help right now. Say what book format you used (never attach a copyrighted book), what you expected and what happened.

For code:

1. `uv sync`, then `uv run pytest`. Tests don't need the voice model.
2. Keep changes small, and add a test for anything that was broken.
3. New dependencies must be free, open source, and work without an account or key.
4. Never commit books, voice recordings, narration, video or model files.

| File | Job |
| --- | --- |
| `epub.py` | EPUB or TXT to chapters |
| `text.py` | Sentences, lines and pronunciations |
| `voices.py` | Narration engines. A new one needs `voices`, `key`, `load` and `say` |
| `library.py` | Books on disk, narration, captions |
| `director.py` | Asks the local AI model to plan scenes, and checks its answers |
| `scenes.py` | Everything a scene can hold, the word-matching planner, and camera cuts |
| `web/three/` | Draws the 3D scenes with three.js. See [docs/SCENES.md](docs/SCENES.md) |
| `paint.py` | Draws the 2D scenes |
| `draw3d.py` | Sends 3D work to the app window and collects the frames |
| `video.py` | Captions, title card, MP4 |
| `server.py`, `web/` | The app's screens |
| `cli.py` | Starts the window, or runs from the command line |
| `packaging/` | Windows installer and Mac app |

To add a place, creature or object, or change the camera, read [docs/SCENES.md](docs/SCENES.md).

To release: raise the version in `src/hogstudio/__init__.py`, then push a tag such as `v0.2.0`. GitHub builds the installers, opens the real app to check it, and publishes them.

By sending a change you agree that it is your own work, and that the project owner may release it under AGPL-3.0 and under other licences, including paid ones.
