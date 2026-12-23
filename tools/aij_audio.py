#!/usr/bin/env python3
"""Скачивание аудиодорожки прошедшей сессии AI Journey (aij.ru).

Использует только стандартную библиотеку Python 3 и локальный бинарник ffmpeg
из этой же папки.

Примеры:
    python3 aij_audio.py --list --date 2026-11-26
    python3 aij_audio.py --date 2026-11-26 --topic "Разговор длиной в вечность"
    python3 aij_audio.py --topic-id 1646 --lang en
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path
from urllib.parse import urljoin

SITE = "https://aij.ru"
FINEVID = "https://front.finevid.link"
SCHEDULE_URL = SITE + "/proxy/services/dictionary/shared/api/v2/schedule/period/{period}?language=RU"
TOPIC_STATE_URL = FINEVID + "/aij2026/topic/{topic_id}/state"

WIN_BAD = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def default_ffmpeg():
    local = Path(__file__).with_name("ffmpeg")
    if local.is_file():
        return str(local)
    return shutil.which("ffmpeg") or "ffmpeg"


def http_json(url):
    req = urllib.request.Request(url, headers={"Accept": "application/json",
                                               "User-Agent": "aij-audio/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def load_schedule(period):
    return http_json(SCHEDULE_URL.format(period=period))


def iter_topics(schedule, date):
    for day in schedule:
        if date and day.get("concreteDate") != date:
            continue
        for hall in day.get("halls", []):
            for topic in hall.get("topics", []):
                yield day, hall, topic


def find_topics(schedule, date, query):
    q = query.casefold()
    return [(d, h, t) for d, h, t in iter_topics(schedule, date)
            if q in (t.get("title") or "").casefold()]


def sanitize(name):
    name = WIN_BAD.sub(" - ", name)
    name = re.sub(r"\s+", " ", name)
    name = re.sub(r"(\s+-\s*)+$", "", name)
    return name.strip(" .-") or "audio"


def http_text(url):
    req = urllib.request.Request(url, headers={"User-Agent": "aij-audio/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", "replace"), r.geturl()


def resolve_audio_playlist(url):
    """Если пришёл master-плейлист, вернуть ссылку на аудио-дорожку."""
    text, final_url = http_text(url)
    if "#EXT-X-STREAM-INF" not in text:
        return url
    fallback = None
    for line in text.splitlines():
        if not line.startswith("#EXT-X-MEDIA:"):
            continue
        m = re.search(r'URI="([^"]+)"', line)
        if not m or "TYPE=AUDIO" not in line:
            continue
        candidate = urljoin(final_url, m.group(1))
        if "DEFAULT=YES" in line:
            return candidate
        fallback = fallback or candidate
    return fallback or url


def pick_audio_url(state, lang):
    cut = state.get("cut") or {}
    sources = cut.get("languageSources") or {}
    if lang not in sources:
        raise RuntimeError("Нет дорожки '%s'. Доступны: %s" % (lang, ", ".join(sources) or "нет"))
    url = sources[lang]
    if url.startswith("/"):
        url = FINEVID + url
    return url


def main():
    ap = argparse.ArgumentParser(description="Скачать аудио прошедшей сессии AI Journey в m4a")
    ap.add_argument("--date", help="дата программы, например 2026-11-26")
    ap.add_argument("--topic", help="часть названия темы (без учёта регистра)")
    ap.add_argument("--topic-id", type=int, help="id темы, если известен")
    ap.add_argument("--period", type=int, default=20, help="id периода программы (по умолчанию 20)")
    ap.add_argument("--lang", default="ru", help="язык дорожки (по умолчанию ru)")
    ap.add_argument("--out", default=".", help="папка для файла (по умолчанию текущая)")
    ap.add_argument("--ffmpeg", default=default_ffmpeg(),
                    help="путь к ffmpeg (по умолчанию локальный или системный)")
    ap.add_argument("--list", action="store_true", help="только показать найденные темы")
    ap.add_argument("--force", action="store_true", help="перезаписать готовый файл")
    args = ap.parse_args()

    schedule = load_schedule(args.period)

    if args.topic_id:
        matches = [(d, h, t) for d, h, t in iter_topics(schedule, args.date)
                   if t.get("id") == args.topic_id]
    elif args.topic:
        matches = find_topics(schedule, args.date, args.topic)
    elif args.list:
        matches = list(iter_topics(schedule, args.date))
    else:
        ap.error("укажите --topic, --topic-id или --list")

    if not matches:
        raise SystemExit("Тема не найдена. Проверьте --date/--topic.")
    matches.sort(key=lambda m: (m[2].get("startDate") or ""))

    if args.list:
        for _, hall, t in matches:
            print("%s  %s–%s  %s  [%s]" % (
                t.get("id"), (t.get("startDate") or "")[11:16],
                (t.get("endDate") or "")[11:16], t.get("title"), hall.get("name")))
        return

    if len(matches) > 1:
        print("Найдено несколько тем, уточните запрос:")
        for _, hall, t in matches:
            print("  %s  %s  [зал %s]" % (t.get("id"), t.get("title"), hall.get("name")))
        raise SystemExit(1)

    day, hall, topic = matches[0]
    print("Тема: %s" % topic.get("title"))
    print("Зал: %s, время: %s - %s" % (hall.get("name"), topic.get("startDate"), topic.get("endDate")))

    state = http_json(TOPIC_STATE_URL.format(topic_id=topic["id"]))
    phase = state.get("phase")
    if phase != "ended":
        raise SystemExit("Запись ещё не готова (phase=%s)." % phase)

    url = resolve_audio_playlist(pick_audio_url(state, args.lang))
    print("Аудио: %s" % url)

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / (sanitize(topic["title"]) + ".m4a")
    tmp = target.with_name(target.stem + ".part.m4a")
    if target.exists() and not args.force:
        print("Пропуск (уже есть): %s" % target)
        return

    cmd = [args.ffmpeg, "-hide_banner", "-loglevel", "warning", "-y",
           "-i", url, "-vn", "-c:a", "copy", "-movflags", "+faststart", str(tmp)]
    print("Запись: %s" % target)
    try:
        subprocess.run(cmd, check=True)
        tmp.replace(target)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    print("Готово: %.1f МБ" % (target.stat().st_size / 1048576))


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as e:
        sys.exit("ffmpeg завершился с ошибкой: %s" % e)
    except RuntimeError as e:
        sys.exit(str(e))
