# AI Journey 2026 — local transcription and session notes

[Русская версия](README.ru.md)

Python pipeline that downloads public AI Journey 2026 session audio, transcribes it locally with `faster-whisper large-v3` on a 6 GB GPU, and turns 15.5 hours of talks into structured Markdown notes.

## Overview

An end-to-end media and local ML pipeline for conference recordings:

- finds topics in the `aij.ru` schedule and checks that a session has ended;
- resolves the VOD HLS master playlist and extracts the audio track with `ffmpeg` (no re-encoding);
- transcribes locally with `faster-whisper large-v3` / `CTranslate2` on CUDA, using `int8_float16` for a 6 GB GPU and VAD;
- supports batch processing by hall, idempotent reruns, subtitle export and keynote subtopics;
- produces structured Markdown notes through an agent instruction and a single template.

## Results

- **36 sessions** from **27–28 November 2026**.
- **15.5 hours** of Russian-language audio.
- Halls: Main Stage — 26 sessions, Green Hall — 8, Studio — 2.
- The pipeline produces per session: audio, plain transcript, JSON with timed segments and metrics, and a Markdown summary.
- All **36 ready summaries** are included: 16 under `AIJ_2026-11-27/` and 20 under `AIJ_2026-11-28/`.
- Transcription ran on CUDA with `int8_float16`; measured RTF across the 36 sessions is 0.12–0.29 (median 0.16).

Example: `examples/AI-to-Peer - человек и ИИ в одной команде/AI-to-Peer - человек и ИИ в одной команде.md`.

## How it works

```text
aij.ru schedule
       |
       v
aij_audio.py --> VOD finevid --> ffmpeg --> <title>.m4a
       |                                         |
       +------------- hall_batch.py -------------+
                                                 |
                                                 v
                                  transcribe.py (faster-whisper large-v3)
                                                 |
                                                 v
                                      <title>.txt + <title>.json
                                                 |
                                                 v
                         AGENT.md + summary template --> <title>.md
```

### Engineering decisions

- Only completed sessions (`phase: "ended"`) are downloaded; live streams are not recorded.
- Audio comes from the VOD `finevid` playlist rather than a short-lived live CDN.
- `ffmpeg` uses `-vn -c:a copy`: fast, lossless extraction.
- The model runs locally; `large-v3` on a 6 GB GPU uses `int8_float16`.
- A global file lock serializes transcription so parallel agents do not split GPU/VRAM.
- `--hotwords` is deliberately avoided (it loops on this material); `--initial-prompt` is used for names and terms.
- Keynote sessions with `subtitles` can be expanded into individual talks with `--subtopics`.

## Repository layout

```text
.
├── README.md
├── README.ru.md
├── LICENSE
├── NOTICE
├── requirements.txt
├── setup.sh
├── AIJ 2026-11-27 — распределение по залам.md
├── AIJ_2026-11-27/                 ready summaries (16 sessions)
├── AIJ_2026-11-28/                 ready summaries (20 sessions)
├── docs/
│   ├── CASE_STUDY.md               portfolio case study (EN)
│   └── CASE_STUDY.ru.md            portfolio case study (RU)
├── examples/                       reference summary
├── instructions/AGENT.md           executor instructions
└── tools/
    ├── aij_audio.py                download one session
    ├── transcribe.py               transcribe to txt/json/srt
    ├── hall_batch.py               batch-process a hall
    ├── templates/{{title}}.md      summary template
    └── README.md                   CLI reference
```

## Quick start

Requirements: Python 3.13 and system `ffmpeg` in `PATH` (or a local binary at `tools/ffmpeg`).

```bash
bash setup.sh
# If wheelhouse/ is absent, setup.sh installs dependencies from PyPI.
# Manual setup:
python3.13 -m venv .venv
.venv/bin/pip install -r requirements.txt

ffmpeg -version

# List sessions in a hall
.venv/bin/python tools/hall_batch.py --date 2026-11-27 --hall 88 --list

# Download and transcribe all completed sessions of a hall
.venv/bin/python tools/hall_batch.py --date 2026-11-27 --hall "Фиолетовый" --out AIJ_2026-11-27
```

By default `transcribe.py` looks for a local model in
`models/faster-whisper-large-v3`; if it is absent, it uses the `large-v3`
model via faster-whisper/Hugging Face. Pass `--model /path/to/model` to
override it.

CPU fallback:

```bash
.venv/bin/python tools/transcribe.py path/to/audio.m4a --device cpu --compute-type int8
```

More CLI examples and limitations: `tools/README.md` and `instructions/AGENT.md`.

## Not included in Git

Heavy and derived local data is intentionally ignored:

- `.venv/`, `wheelhouse/`, `models/` — local environment, wheels and model weights;
- `tools/ffmpeg` — local FFmpeg binary;
- `*.m4a` — conference audio;
- `*.txt`, `*.json` under results — raw transcripts and timed segments.

This keeps the repository lightweight and avoids publishing audio and raw transcripts. The files can be restored locally with the commands above.

## Limitations and rights

- The code works with public conference materials; audio, talk titles and quoted excerpts belong to their respective speakers and organizers. See [NOTICE](NOTICE).
- Audio recordings, full transcripts and model weights are not included in this repository; only the pipeline and summaries are provided.
- Summaries are AI-assisted, prepared from the executor instruction and template; they are not official AI Journey materials.
- Always verify names, numbers and quotes against the recording and the official program.

## License

MIT for the code. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
