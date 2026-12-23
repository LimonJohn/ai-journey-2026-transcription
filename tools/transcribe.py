#!/usr/bin/env python3
"""Транскрибация аудио в текст через faster-whisper.

Пишет два файла рядом с аудио (или в --out):
    <имя>.txt   — сплошной текст
    <имя>.json  — сегменты и метаданные
С --srt дополнительно пишется <имя>.srt с таймкодами.

Примеры:
    python3 tools/transcribe.py "audio.m4a"
    python3 tools/transcribe.py a.m4a b.m4a --out transcripts --force
    python3 tools/transcribe.py a.m4a --model large-v3-turbo --device cpu --srt
"""

import argparse
import contextlib
import json
import os
import sys
import tempfile
import time
from pathlib import Path


def setup_cuda_libs():
    """Добавить библиотеки cuBLAS/cuDNN из .venv в LD_LIBRARY_PATH.

    LD_LIBRARY_PATH читается загрузчиком при старте процесса, поэтому при
    необходимости скрипт перезапускает сам себя с нужным окружением.
    """
    try:
        import site
        libs = []
        for p in site.getsitepackages():
            root = Path(p) / "nvidia"
            if root.is_dir():
                libs.extend(str(lib) for lib in root.glob("*/lib"))
        if not libs:
            return
        current = os.environ.get("LD_LIBRARY_PATH", "").split(":")
        if all(lib in current for lib in libs):
            return
        os.environ["LD_LIBRARY_PATH"] = ":".join(libs + [x for x in current if x])
        if not os.environ.get("AIJ_LIBS_READY"):
            os.environ["AIJ_LIBS_READY"] = "1"
            os.execv(sys.executable, [sys.executable] + sys.argv)
    except OSError:
        pass
    except Exception:
        pass


@contextlib.contextmanager
def transcription_lock():
    """Не дать двум процессам расшифровывать одновременно."""
    try:
        import fcntl
    except ImportError:
        yield
        return
    path = Path(tempfile.gettempdir()) / "aij-2026-transcribe.lock"
    with open(path, "w", encoding="utf-8") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def fmt_srt_time(seconds):
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return "%02d:%02d:%02d,%03d" % (h, m, s, ms)


def write_outputs(base, segments, meta, with_srt=False):
    txt = "\n".join(s["text"].strip() for s in segments).strip() + "\n"
    (base.with_suffix(".txt")).write_text(txt, encoding="utf-8")

    if with_srt:
        lines = []
        for i, seg in enumerate(segments, 1):
            lines.append(str(i))
            lines.append("%s --> %s" % (fmt_srt_time(seg["start"]), fmt_srt_time(seg["end"])))
            lines.append(seg["text"].strip())
            lines.append("")
        (base.with_suffix(".srt")).write_text("\n".join(lines), encoding="utf-8")

    payload = dict(meta)
    payload["segments"] = segments
    (base.with_suffix(".json")).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def default_model_path(root):
    local = root / "models" / "faster-whisper-large-v3"
    if (local / "model.bin").is_file() and (local / "tokenizer.json").is_file():
        return str(local)
    return "large-v3"


def transcribe_file(model, audio, out_dir, args):
    base = out_dir / audio.stem
    t0 = time.time()
    segments_iter, info = model.transcribe(
        str(audio),
        language=None if (args.language or "").lower() in ("", "auto") else args.language,
        beam_size=args.beam,
        vad_filter=not args.no_vad,
        condition_on_previous_text=False,
        initial_prompt=args.initial_prompt or None,
        hotwords=args.hotwords or None,
    )

    segments = []
    last_report = 0.0
    for seg in segments_iter:
        segments.append({"start": round(seg.start, 3), "end": round(seg.end, 3),
                         "text": seg.text.strip()})
        if seg.end - last_report >= 60:
            last_report = seg.end
            elapsed = time.time() - t0
            rtf = elapsed / max(seg.end, 0.1)
            print("  %5.1f с аудио, прошло %5.1f с, RTF %.2f" % (seg.end, elapsed, rtf),
                  file=sys.stderr, flush=True)

    elapsed = time.time() - t0
    duration = float(getattr(info, "duration", 0) or 0) or (segments[-1]["end"] if segments else 0.0)
    meta = {
        "source": str(audio),
        "model": args.model,
        "device": args.device,
        "compute_type": args.compute_type,
        "language": info.language,
        "language_probability": round(info.language_probability, 4),
        "audio_duration": round(duration, 3),
        "processing_time": round(elapsed, 2),
        "rtf": round(elapsed / duration, 3) if duration else None,
        "segments_count": len(segments),
    }
    write_outputs(base, segments, meta, with_srt=args.srt)
    print("Готово: %s  (%.1f мин аудио, %.1f мин обработки, RTF %.2f)" % (
        base, duration / 60, elapsed / 60, meta["rtf"] or 0))


def main():
    root = Path(__file__).resolve().parent.parent
    ap = argparse.ArgumentParser(description="Транскрибация аудио в txt/srt/json")
    ap.add_argument("audio", nargs="+", help="аудиофайлы")
    ap.add_argument("--out", default=None, help="папка вывода (по умолчанию рядом с аудио)")
    ap.add_argument("--model", default=None, help="имя модели или путь к каталогу")
    ap.add_argument("--device", default="cuda", choices=["cuda", "cpu", "auto"])
    ap.add_argument("--compute-type", default=None, help="например int8_float16, int8, float16")
    ap.add_argument("--language", default="ru", help="язык или auto")
    ap.add_argument("--beam", type=int, default=5)
    ap.add_argument("--initial-prompt", default=None, help="подсказка с терминами и именами")
    ap.add_argument("--hotwords", default=None, help="слова-подсказки через пробел")
    ap.add_argument("--srt", action="store_true", help="дополнительно писать субтитры .srt")
    ap.add_argument("--no-vad", action="store_true", help="отключить VAD")
    ap.add_argument("--force", action="store_true", help="перезаписать готовые файлы")
    args = ap.parse_args()

    if args.hotwords:
        print("ВНИМАНИЕ: --hotwords на этом материале ломает текст; "
              "используйте --initial-prompt", file=sys.stderr)

    setup_cuda_libs()
    from faster_whisper import WhisperModel

    if not args.model:
        args.model = default_model_path(root)
    if not args.compute_type:
        if args.device == "auto":
            args.compute_type = "auto"
        else:
            args.compute_type = "int8_float16" if args.device == "cuda" else "int8"

    with transcription_lock():
        print("Модель: %s (%s, %s)" % (args.model, args.device, args.compute_type))
        print("Очередь: расшифровка идёт последовательно")
        model = WhisperModel(args.model, device=args.device, compute_type=args.compute_type)

        for name in args.audio:
            audio = Path(name)
            if not audio.is_file():
                sys.exit("Нет файла: %s" % audio)
            out_dir = Path(args.out) if args.out else audio.parent
            out_dir.mkdir(parents=True, exist_ok=True)
            if (out_dir.joinpath(audio.stem + ".txt").exists()
                    and out_dir.joinpath(audio.stem + ".json").exists()
                    and (not args.srt or out_dir.joinpath(audio.stem + ".srt").exists())
                    and not args.force):
                print("Пропуск (уже есть): %s" % audio.stem)
                continue
            print("Обработка: %s" % audio)
            transcribe_file(model, audio, out_dir, args)


if __name__ == "__main__":
    main()
