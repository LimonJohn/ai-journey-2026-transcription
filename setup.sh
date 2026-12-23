#!/usr/bin/env bash
# Установка окружения для обработки залов AI Journey.
set -euo pipefail

cd "$(dirname "$0")"

PY=${PYTHON:-python3}
if ! command -v "$PY" >/dev/null 2>&1; then
  echo "Не найден $PY. Нужен Python 3.13." >&2
  exit 1
fi

VERSION=$("$PY" -c 'import sys; print("%d.%d" % sys.version_info[:2])')
if [ "$VERSION" != "3.13" ]; then
  echo "Нужен Python 3.13: wheelhouse собран под cp313, найден $VERSION." >&2
  if [ "${ALLOW_ANY_PYTHON:-0}" != "1" ]; then
    echo "Обойти проверку: ALLOW_ANY_PYTHON=1 bash setup.sh" >&2
    exit 1
  fi
  echo "Продолжаю по ALLOW_ANY_PYTHON=1, установка может упасть." >&2
fi

echo "Создаю .venv..."
"$PY" -m venv --copies .venv

if [ -d wheelhouse ] && [ -n "$(ls -A wheelhouse 2>/dev/null)" ]; then
  echo "Ставлю зависимости из wheelhouse (без интернета)..."
  .venv/bin/python -m pip install --no-index --find-links wheelhouse -r requirements.txt
else
  echo "Wheelhouse нет, ставлю из PyPI..."
  .venv/bin/python -m pip install -r requirements.txt
fi

echo "Проверка импорта..."
.venv/bin/python -c "import faster_whisper, ctranslate2; print('ok', faster_whisper.__version__, ctranslate2.__version__)"

echo
echo "Готово. Дальше:"
echo "  .venv/bin/python tools/hall_batch.py --date 2026-11-27 --hall <id> --list"
