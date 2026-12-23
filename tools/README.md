# tools — скачивание аудио сессий AI Journey

Локальный набор для вытаскивания аудиодорожки прошедшей сессии с aij.ru.

## Состав

- `ffmpeg` — системный FFmpeg с поддержкой HLS + HTTPS или локальный бинарник
  `tools/ffmpeg`. В публичный репозиторий бинарник не входит.
- `aij_audio.py` — скрипт: находит тему в программе, проверяет готовность записи,
  вытягивает аудио-плейлист finevid и сохраняет `.m4a` без перекодирования.
- `transcribe.py` — транскрибация `.m4a`/любого аудио в `.txt`, `.json`
  (`.srt` — по флагу) через faster-whisper.
- `hall_batch.py` — пакетная обработка одного зала: все завершённые сессии
  за дату, аудио + расшифровка в отдельные папки.
- `templates/{{title}}.md` — шаблон итогового конспекта.

Окружение ставится из корня проекта: `bash setup.sh` (см. `requirements.txt`).
Все команды ниже выполняются из корня проекта.

## Использование

```bash
# активировать окружение (необязательно)
source .venv/bin/activate

# что есть по теме за дату
python3 tools/aij_audio.py --date 2026-11-26 --topic "Разговор длиной" --list

# скачать по части названия
python3 tools/aij_audio.py --date 2026-11-26 --topic "Разговор длиной" --out .

# скачать по id темы (id виден в --list/расписании)
python3 tools/aij_audio.py --topic-id 1646

# другая языковая дорожка
python3 tools/aij_audio.py --topic-id 1646 --lang en
```

Имя файла берётся из названия темы; символы, запрещённые в Windows
(`\ / : * ? " < > |`), заменяются на ` - `.

## Транскрибация

```bash
# модель large-v3 из models/, GPU; пишет .txt и .json
.venv/bin/python tools/transcribe.py "examples/AI-to-Peer - человек и ИИ в одной команде/AI-to-Peer - человек и ИИ в одной команде.m4a"

# несколько файлов и отдельная папка
.venv/bin/python tools/transcribe.py *.m4a --out transcripts

# CPU, если GPU недоступен
.venv/bin/python tools/transcribe.py audio.m4a --device cpu

# дополнительно субтитры .srt
.venv/bin/python tools/transcribe.py audio.m4a --srt
```

По умолчанию пишет `<имя>.txt` и `<имя>.json`; `.srt` включается флагом.
Без `--force` готовые файлы не перезаписывает. Модель по умолчанию —
`models/faster-whisper-large-v3`, иначе берётся `large-v3` из кэша Hugging Face.

`--initial-prompt` помогает с именами и терминами. `--hotwords` на этом
материале использовать нельзя: модель зацикливается на подсказках и теряет
часть текста.

## Пакетная обработка зала

```bash
# список сессий зала
.venv/bin/python tools/hall_batch.py --date 2026-11-27 --hall 88 --list

# скачать и расшифровать все завершённые сессии зала
.venv/bin/python tools/hall_batch.py --date 2026-11-27 --hall "Фиолетовый" --out AIJ_2026-11-27

# только скачать аудио
.venv/bin/python tools/hall_batch.py --date 2026-11-27 --hall 88 --skip-transcribe

# только расшифровать уже скачанное
.venv/bin/python tools/hall_batch.py --date 2026-11-27 --hall 88 --skip-audio

# keynote-блоки: развернуть на отдельные доклады
.venv/bin/python tools/hall_batch.py --date 2026-11-27 --hall 86 --only Keynote --subtopics
```

Результат: `<out>/<зал>/<тема>/<тема>.{m4a,txt,json}`. Скрипт идемпотентен:
готовое аудио и текст пропускает, `--force` перезаписывает. Незавершённые
сессии помечает `[не готова]` — их надо повторить позже.

Крупные блоки (keynote) в расписании состоят из подтем. Флаг `--subtopics`
разворачивает их в отдельные доклады: у каждого свой `id`, заголовок и VOD.

Сессии обрабатываются в хронологическом порядке. Расшифровка идёт строго по
одной: общий файловый lock не даёт двум процессам на одной машине грузить
модель и распознавать одновременно.

## Как это работает

1. `GET https://aij.ru/proxy/services/dictionary/shared/api/v2/schedule/period/20?language=RU`
   — расписание, поиск темы по названию.
2. `GET https://front.finevid.link/aij2026/topic/<topic_id>/state` — состояние.
   Нужны `phase: "ended"` и `cut.languageSources`.
3. Из master-плейлиста выбирается аудио-дорожка (`EXT-X-MEDIA TYPE=AUDIO`),
   затем `ffmpeg -vn -c:a copy -movflags +faststart`.

## Ограничения

- Работает только для завершённых сессий (`phase = ended`). Live-поток не пишется.
- Живой CDN `hls-fabrikanews-fl.cdnvideo.ru` хранит сегменты около 3 часов,
  для архива он не подходит — используется VOD-нарезка finevid.
- Период программы по умолчанию `20` (AI Journey 2026); при смене конференции
  задайте `--period`.
- Скачивайте только материалы, на которые у вас есть право доступа.
