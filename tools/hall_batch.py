#!/usr/bin/env python3
"""Пакетная обработка одного зала AI Journey: аудио + расшифровка.

Скачивает все завершённые сессии выбранного зала за дату и прогоняет
faster-whisper. Структура результата:

    <out>/<зал>/<тема>/<тема>.m4a
    <out>/<зал>/<тема>/<тема>.txt
    <out>/<зал>/<тема>/<тема>.json

Примеры:
    python3 tools/hall_batch.py --date 2026-11-27 --hall 88 --list
    python3 tools/hall_batch.py --date 2026-11-27 --hall "Фиолетовый" --out AIJ_2026-11-27
    python3 tools/hall_batch.py --date 2026-11-27 --hall 88 --skip-audio
"""

import argparse
import shutil
import subprocess
import sys
from argparse import Namespace
from pathlib import Path

import aij_audio as A
import transcribe as T

SUBTOPIC_STATE_URL = "https://front.finevid.link/aij2026/subtopic/{id}/state"


def default_ffmpeg():
    local = Path(__file__).with_name("ffmpeg")
    if local.is_file():
        return str(local)
    return shutil.which("ffmpeg") or "ffmpeg"


def find_hall(schedule, date, hall_query):
    day = next((d for d in schedule if d.get("concreteDate") == date), None)
    if day is None:
        raise SystemExit("Нет программы на %s" % date)
    halls = day.get("halls") or []
    q = str(hall_query).casefold()
    matches = [h for h in halls if str(h.get("id")) == q or q in (h.get("name") or "").casefold()]
    if not matches:
        raise SystemExit("Зал не найден. Доступны: %s" % ", ".join(
            "%s (%s)" % (h.get("name"), h.get("id")) for h in halls))
    if len(matches) > 1:
        raise SystemExit("Несколько залов: %s" % ", ".join(h.get("name") for h in matches))
    return day, matches[0]


def session_topics(hall, only=None, exclude=None):
    topics = [t for t in hall.get("topics", []) if not t.get("isBreak")]
    if only:
        q = only.casefold()
        topics = [t for t in topics if q in (t.get("title") or "").casefold()]
    if exclude:
        topics = [t for t in topics
                  if not any(q.casefold() in (t.get("title") or "").casefold()
                             for q in exclude if q)]
    return sorted(topics, key=lambda t: t.get("startDate") or "")


def expand_subtopics(topics, enabled):
    items = []
    for topic in topics:
        subs = sorted(topic.get("subtitles") or [], key=lambda s: s.get("startDate") or "")
        if enabled and subs:
            for sub in subs:
                item = dict(sub)
                item["_subtopic"] = True
                item["_parent_title"] = topic.get("title")
                items.append(item)
        else:
            item = dict(topic)
            item["_subtopic"] = False
            items.append(item)
    return items


def download_audio(item, target, ffmpeg, lang):
    if item.get("_subtopic"):
        state = A.http_json(SUBTOPIC_STATE_URL.format(id=item["id"]))
    else:
        state = A.http_json(A.TOPIC_STATE_URL.format(topic_id=item["id"]))
    if state.get("phase") != "ended":
        return "not_ready"
    url = A.resolve_audio_playlist(A.pick_audio_url(state, lang))
    tmp = target.with_name(target.stem + ".part.m4a")
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "warning", "-y",
           "-i", url, "-vn", "-c:a", "copy", "-movflags", "+faststart", str(tmp)]
    try:
        subprocess.run(cmd, check=True)
        tmp.replace(target)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return "downloaded"


def main():
    root = Path(__file__).resolve().parent.parent
    ap = argparse.ArgumentParser(description="Пакетная обработка зала AI Journey")
    ap.add_argument("--date", required=True, help="дата, например 2026-11-27")
    ap.add_argument("--hall", required=True, help="id зала или часть названия")
    ap.add_argument("--out", default=None, help="корневая папка результата")
    ap.add_argument("--period", type=int, default=20)
    ap.add_argument("--lang", default="ru")
    ap.add_argument("--model", default=None)
    ap.add_argument("--device", default="cuda", choices=["cuda", "cpu", "auto"])
    ap.add_argument("--compute-type", default=None)
    ap.add_argument("--initial-prompt", default=None)
    ap.add_argument("--only", default=None, help="фильтр по части названия темы")
    ap.add_argument("--exclude", action="append", default=[],
                    help="исключить темы по подстроке; можно указать несколько раз")
    ap.add_argument("--subtopics", action="store_true",
                    help="развернуть сессии с subtitles в отдельные доклады")
    ap.add_argument("--skip-audio", action="store_true")
    ap.add_argument("--skip-transcribe", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()

    schedule = A.load_schedule(args.period)
    _, hall = find_hall(schedule, args.date, args.hall)
    exclude = [q.strip() for item in args.exclude for q in item.split(",") if q.strip()]
    topics = session_topics(hall, args.only, exclude)
    items = expand_subtopics(topics, args.subtopics)

    print("Зал: %s (%s), сессий: %d" % (hall.get("name"), hall.get("id"), len(items)))
    for t in items:
        parent = t.get("_parent_title")
        label = ("[%s] " % parent) if parent else ""
        print("  %s  %s%s" % ((t.get("startDate") or "")[11:16], label, t.get("title")))
    if args.list:
        return

    out_root = Path(args.out) if args.out else root / ("AIJ_" + args.date)
    out_root = out_root / A.sanitize(hall.get("name") or str(hall.get("id")))
    out_root.mkdir(parents=True, exist_ok=True)

    ffmpeg = default_ffmpeg()
    if args.model is None:
        args.model = T.default_model_path(root)
    if args.compute_type is None:
        if args.device == "auto":
            args.compute_type = "auto"
        else:
            args.compute_type = "int8_float16" if args.device == "cuda" else "int8"

    model_args = Namespace(model=args.model, device=args.device, compute_type=args.compute_type,
                           language=args.lang, beam=5, no_vad=False,
                           initial_prompt=args.initial_prompt, hotwords=None, srt=False)

    report = {"downloaded": 0, "skipped_audio": 0, "not_ready": 0,
              "transcribed": 0, "skipped_text": 0, "failed": 0}
    jobs = []

    # Фаза 1: скачивание. Сеть, GPU не занят.
    for topic in items:
        title = A.sanitize(topic.get("title") or ("topic-" + str(topic.get("id"))))
        work = out_root / title
        work.mkdir(parents=True, exist_ok=True)
        audio = work / (title + ".m4a")

        try:
            if args.skip_audio:
                pass
            elif audio.exists() and not args.force:
                report["skipped_audio"] += 1
            else:
                status = download_audio(topic, audio, ffmpeg, args.lang)
                if status == "not_ready":
                    print("  [не готова] %s" % title)
                    report["not_ready"] += 1
                    try:
                        work.rmdir()
                    except OSError:
                        pass
                    continue
                report["downloaded"] += 1
        except Exception as exc:  # noqa: BLE001
            print("  [ошибка скачивания] %s: %s" % (title, exc))
            report["failed"] += 1
            continue

        if args.skip_transcribe:
            continue
        if not audio.is_file():
            print("  [нет аудио] %s" % title)
            report["failed"] += 1
            continue
        jobs.append((title, work, audio))

    # Фаза 2: расшифровка строго по очереди, в хронологическом порядке.
    if jobs:
        with T.transcription_lock():
            print("Очередь расшифровки: %d сессий (последовательно)" % len(jobs))
            model = None
            for title, work, audio in jobs:
                text = work / (title + ".txt")
                meta = work / (title + ".json")
                if text.exists() and meta.exists() and not args.force:
                    report["skipped_text"] += 1
                    continue
                try:
                    if model is None:
                        print("Загрузка модели: %s (%s, %s)" % (
                            args.model, args.device, args.compute_type))
                        T.setup_cuda_libs()
                        from faster_whisper import WhisperModel
                        model = WhisperModel(args.model, device=args.device,
                                             compute_type=args.compute_type)
                    print("  [расшифровка] %s" % title)
                    T.transcribe_file(model, audio, work, model_args)
                    report["transcribed"] += 1
                except Exception as exc:  # noqa: BLE001
                    print("  [ошибка] %s: %s" % (title, exc))
                    report["failed"] += 1

    print("\nИтог: %s" % ", ".join("%s=%d" % kv for kv in report.items()))
    print("Результат: %s" % out_root)
    if report["not_ready"] or report["failed"]:
        sys.exit(2)


if __name__ == "__main__":
    main()
