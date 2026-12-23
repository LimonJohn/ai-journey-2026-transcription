# Case study: AI Journey 2026 transcription and session notes

## Problem

Over two days of AI Journey 2026, 36 sessions were held across three halls — about 15.5 hours of audio. The goal was to turn the recordings into structured Markdown notes with consistent formatting and verifiable facts, using local processing instead of cloud transcription and staying within a 6 GB GPU limit.

## Solution

I built a small Python pipeline with three CLI tools:

1. **`aij_audio.py`** finds a topic in the `aij.ru` schedule, checks that the session is ready, resolves the `finevid` HLS master playlist into an audio track and downloads it with `ffmpeg` without re-encoding.
2. **`transcribe.py`** runs local `faster-whisper large-v3`, writes `.txt`, `.json` with timed segments and metrics, optionally `.srt`, and configures CUDA library paths from the virtual environment.
3. **`hall_batch.py`** processes a whole hall: lists sessions, performs idempotent downloads, serializes transcription under a shared file lock and expands keynote blocks into subtopics.

The fourth part is the agent workflow: `instructions/AGENT.md` and `tools/templates/{{title}}.md` define one summary structure — brief, key points, conclusions, recommendations, quotes, terms and transcription metadata.

## Results

- 36 sessions, 15.5 hours of Russian-language audio.
- Main Stage — 26 sessions, Green Hall — 8, Studio — 2.
- Each session produced local audio, a transcript, timed JSON segments and a Markdown summary.
- The repository includes all 36 Markdown summaries and a reference example; audio, raw transcripts, model weights and local environment are excluded from Git.

## Engineering decisions

- **Idempotency:** existing audio and transcripts are skipped; `--force` is required for intentional overwrites.
- **GPU queue:** a global file lock prevents two processes from loading the model and competing for VRAM.
- **Memory efficiency:** `large-v3` runs with `int8_float16` on a 6 GB GPU; CPU fallback uses `--device cpu --compute-type int8`.
- **VOD first:** the live CDN keeps segments for only about three hours, so the pipeline uses the `finevid` VOD playlist.
- **Deterministic names:** talk titles are sanitized for Windows-forbidden characters and stored without adding dates to file names.
- **Reproducibility:** `requirements.txt`, `setup.sh` and optional local `wheelhouse` support make the environment reproducible.

## What this project demonstrates

It is not only about speech recognition: it covers a realistic engineering chain from an external API through a media pipeline and local ML inference to human-readable artifacts. The work required balancing GPU constraints, network sources, reruns, document consistency and rights to source materials.

## What I would improve next

- Extract configuration and data models, add unit tests for schedule parsing and filename sanitization.
- Add `pyproject.toml`, one CLI entry point and clear progress metrics.
- Provide an optional Docker image with system `ffmpeg` and isolate model weights in a separate volume.
- Validate front matter and links in generated summaries automatically.
