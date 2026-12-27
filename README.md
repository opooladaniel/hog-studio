# Hog Studio

Turn an EPUB into clean text, narration and pixel-art video. It is free, open source, and runs on your own computer. There are no accounts, API keys or fees.

![A chapter of the sample book as video](docs/screenshot.png)

**EPUB → chapters → narration and subtitles → 1080p video with a titled thumbnail**

This is an early version (0.8). Expect rough edges, and please report them.

## Get it

| Computer | Download from [Releases](https://github.com/opooladaniel/hog-studio/releases) | Then |
| --- | --- | --- |
| Windows 10 or 11 | `HogStudio-Setup.exe` | Run it. No administrator password is needed |
| Mac (Apple silicon) | `HogStudio-Mac.zip` | Unzip it and drag the app to Applications |
| Linux | The source code (**Code**, then **Download ZIP**) | Run `./start.sh`. It opens in your browser |

The app isn't signed yet, because signing costs money. Windows may say "Windows protected your PC": choose **More info**, then **Run anyway**. On a Mac, open **System Settings**, then **Privacy & Security**, and choose **Open Anyway**.

Open Hog Studio and drop in a book. Five steps take you through it: **Chapters**, **Voice** (every voice has a sample to play), **Look**, **Make** and **Watch**. Before anything starts, the Make step lists what will be downloaded and where your files go. While it works you see each step, the time left and the picture being drawn. After the first video it works offline.

**Already have AI models?** Tick the box in the Windows installer, or press **Look on this computer** under **Voices and AI**. The studio looks where Ollama, LM Studio, Jan, GPT4All, Hugging Face, ComfyUI and Qwen3-TTS keep theirs and uses them where they are. Nothing is copied, changed, deleted or sent anywhere, and it only looks when you ask. The same screen can keep books, videos and downloads on another drive.

No book to hand? Try [`examples/lantern-road.epub`](examples/lantern-road.epub), a tiny story written for testing.

![The app, with a chapter's scenes open](docs/app.png)

## What it does

- **Reads the book properly.** Chapters follow the book's own order and contents list. Copyright pages start unticked. Author's notes are taken out, and shown to you.
- **Narrates with free voices.** Kokoro runs on any computer, with no graphics card. Nine Qwen3-TTS voices are there too, as a 1 GB download. They run without a graphics card, but much more slowly.
- **Gives characters their own voices, if you want.** A small AI made for this (ModernBookNLP) finds who says each line, and each main character gets a voice you can change. About one line in ten goes to the wrong person. You can put those right in **Watch**. English books only. It downloads 1.6 GB once and keeps 0.3 GB of it.
- **Redoes only what changed.** Every line is its own file. Fix a word or a pronunciation and only the lines that use it are narrated again. Stop at any time and it carries on later.
- **Points out suspicious lines.** A line far too short or long for its text gets a gold mark, so you know where to listen.
- **Gets to know the book first.** A small AI model on your computer works out what kind of story it is, when it happens and how it feels, then meets the main characters, using what the whole book says about them. You can correct it in the **Look** step. Colours can follow the story by themselves.
- **Reads the story with a free local AI.** Before drawing, the same AI reads the chapter. It works out where each part really happens, who is there, what they are doing and the mood. Your book is never sent anywhere.
- **Builds the video in code.** Each part gets a moving 3D scene with its own people, creatures, weather and camera shots. Characters keep the same look all through the book. You can change any scene.
- **2D or 3D, in any mix.** Characters can be 3D figures, detailed 2D pixel art (44 characters with 15 pictures each, recoloured to fit each person in the book) or simple 2D pixel figures, and backgrounds can be 3D sets or 2D pictures (painted, flat, chunky pixels or pen and ink). There is also a simple drawing mode with thirteen places and generic figures, for computers that struggle with the rest.
- **Change how everything looks.** In the **Look** step you can dress each character (clothes, colours, hair, skin, height, hat, what they carry) and set the head size, outlines, brightness, colour, haze, sky, light, pixel size and more, for every place or just one. A live picture shows each change.
- **Cleans up after itself.** The start page shows the space used and can delete the voice and the scene AI. Uninstalling on Windows removes them too, and keeps your books and videos.

![The same scene in nine styles](docs/styles.png)

![Every place in the Storybook look](docs/places.png)

30 places, 67 creatures and objects, 17 outfits and nine actions, at four times of day and in five kinds of weather. People and animals are free CC0 models by [Quaternius](https://quaternius.com) and [Kay Lousberg](https://www.kaylousberg.com), recoloured for each character. Places and most objects are built in code. A place outside this list is shown as the closest match.

## Who chooses the scenes

| Choice | Download | Good for | Right place, in 16 test passages |
| --- | --- | --- | --- |
| AI, best (Qwen3.5 4B) | 2.7 GB, once | 12 GB of memory or more. Much faster with a graphics card | 14 |
| AI, smaller (Qwen3.5 2B) | 1.3 GB, once | 6 GB of memory or more. Fine for most laptops | 11 |
| Your own text model (GGUF) | none | People who already use Ollama, LM Studio or similar. **Test your AI model** checks that it can do the job | depends on the model |
| Word matching | none | any computer | 6 |

The app suggests one for your computer. The passages are in [`eval/`](eval), in styles from a submarine thriller to a wizard school, and were written after the AI's instructions. Whichever you use, look through the **Scenes** tab: it will sometimes be wrong.

## From the command line

The Windows install includes `hogstudio.exe`. From the source code, put `uv run` in front.

```
hogstudio chapters book.epub
hogstudio make book.epub --chapters 1-5 --voice bm_george
hogstudio make book.epub --people 2d --background 2d
hogstudio make book.epub --people art       # the detailed 2D characters
hogstudio make book.epub --look 2d          # the simple mode for slow computers
hogstudio make book.epub --tone grim --planner small
hogstudio make book.epub --no-video
hogstudio voices
```

3D scenes on the command line are drawn by Chrome or Edge in the background, so one of them must be installed.

Finished videos, audio and subtitles go to `HogStudio/Finished/<book title>` in your home folder. Set `HOGSTUDIO_HOME` to use another place.

## Your own voice (experimental)

With an NVIDIA card you can narrate in a cloned voice using [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS). If you already have it working with [faster-qwen3-tts](https://github.com/andimarafioti/faster-qwen3-tts), the installed app can use it: keep each voice in a `voices` folder beside its `.venv`, then use **Voices and AI**. Otherwise you need the source code and [uv](https://docs.astral.sh/uv/).

1. Run `uv sync --extra qwen`. On Windows, PyTorch also needs its [CUDA build](https://pytorch.org/get-started/locally/).
2. Make a folder `HogStudio/voices/My Voice/` holding `reference.wav` (10 to 20 seconds of clear speech) and `reference.txt` (exactly what is said in it).
3. Restart with `uv run --extra qwen hogstudio`. The voice appears at the top of the list.

Only clone your own voice, or one you have clear permission to use.

## Good to know

- Books locked with DRM won't open, and this project won't add a way around that.
- Only publish narration or video of books you have the right to use.
- YouTube limits ads on videos that only read out someone else's writing. This tool can't promise that a video will earn money.
- Characters are stylised figures, not portraits. Their clothes and hair follow the text where it says, and are chosen to fit where it doesn't.
- English works best. Spanish, French, Hindi, Italian and Portuguese voices are included but lightly tested.

## Next

- Unusual places built from a kit of parts, instead of the closest match
- Whole-book M4B audiobooks
- Vertical shorts
- Smaller downloads and signed apps

## Helping out

See [CONTRIBUTING.md](CONTRIBUTING.md). To run the tests: `uv run pytest`.

## Licence

The code is [AGPL-3.0](LICENSE): use, change and share it freely, and if you share or host a changed version, share its code too. What you make with it is yours. The parts it is built on are listed in [THIRD_PARTY.md](THIRD_PARTY.md).
