# What this is built on

Four parts are included in this repository: three.js, the Pixelify Sans and Atkinson Hyperlegible Next fonts, and the 3D people and animals. The rest is installed by uv or packed into the installers, and the voice and scene models are downloaded on first use.

| Part | Used for | Licence |
| --- | --- | --- |
| [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) | Voice model | Apache-2.0 |
| [ModernBookNLP](https://huggingface.co/gasmichel/ModernBookNLP) by Gaspard Michel | Finds who says each line, downloaded when you want it. The graph in `speakers.onnx` follows its design and holds no weights | MIT |
| [ModernBERT-large](https://huggingface.co/answerdotai/ModernBERT-large) | What ModernBookNLP is built on, and its word list | Apache-2.0 |
| [tokenizers](https://github.com/huggingface/tokenizers) | Cuts text into the pieces that model reads | Apache-2.0 |
| [kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx) | Runs Kokoro without PyTorch | MIT |
| [eSpeak NG](https://github.com/espeak-ng/espeak-ng), [phonemizer](https://github.com/bootphon/phonemizer) | Turns words into sounds | GPL-3.0 |
| [Qwen3.5](https://huggingface.co/Qwen) 2B and 4B, in [Unsloth's](https://huggingface.co/unsloth) GGUF files (optional) | Reads the story and plans scenes | Apache-2.0 |
| [llama.cpp](https://github.com/ggml-org/llama.cpp) (downloaded with it) | Runs the scene model, as a separate program | MIT |
| [FFmpeg](https://ffmpeg.org), through [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) | Audio and video files, run as a separate program | GPL build |
| [three.js](https://threejs.org) 0.181 (included) | 3D scenes | MIT |
| [Ultimate Animated Character Pack](https://quaternius.com/packs/ultimatedanimatedcharacter.html) (Nov 2019), [Ultimate Animated Animals](https://quaternius.com/packs/ultimateanimatedanimals.html) (July 2021), [Animated Monster Pack](https://quaternius.com/packs/animatedmonster.html) and Animated Robot, by Quaternius (included, simplified) | People, animals, robot | CC0-1.0 |
| [KayKit Skeletons](https://kaylousberg.itch.io/kaykit-skeletons) 1.0, by Kay Lousberg (included, simplified) | Skeletons | CC0-1.0 |
| Detailed 2D characters (included), made for this project with [FLUX.2 klein 4B](https://huggingface.co/black-forest-labs/FLUX.2-klein-4B) and [klein-4b-pixelart-lora](https://huggingface.co/minas2025/klein-4b-pixelart-lora). The models are not in the app. `packaging/build_people.py` packs the pictures | 2D people | Models: Apache-2.0 |
| [pywebview](https://pywebview.flowrl.com) | The app window | BSD-3-Clause |
| [Pixelify Sans](https://github.com/eifetx/Pixelify-Sans) (included) | Captions and titles | OFL-1.1 |
| [Atkinson Hyperlegible Next](https://github.com/googlefonts/atkinson-hyperlegible-next) (included) | The app's text | OFL-1.1 |
| FastAPI, Uvicorn, NumPy, Pillow, ONNX Runtime | App, drawing, model runtime | MIT, BSD, HPND, MIT |
| [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS), [faster-qwen3-tts](https://github.com/andimarafioti/faster-qwen3-tts) (optional) | Cloned voices | Apache-2.0, MIT |

Quaternius's packs released after August 2026 use a different licence. Only the older CC0 packs above are used, so check the licence before adding more. `packaging/build_models.mjs` makes the small files in `web/three/models/` from the originals. The licence texts are in `web/three/models/LICENSES.txt`.

Ideas learned from [abogen](https://github.com/denizsafak/abogen) (guessing which chapters are front matter), [ebook2audiobook](https://github.com/DrewThomasson/ebook2audiobook) (one file per sentence, fingerprints to spot edits) and [Story Claw](https://github.com/ZC89757/story-claw) (calm cameras, one idea per shot). No code was taken from them.
