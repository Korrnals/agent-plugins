#!/usr/bin/env bash
# bathys plugin: лаунчер stdio MCP-сервера Bathys (глубокий ресёрч).
# Вызывается ZCode как stdio MCP-сервер: run.sh (без аргументов).
#
# Плагин НЕ вендорит сервер: бинарь `bathys` (консольный скрипт из PyPI-пакета
# `bathys`, entry point bathys.server:main) сам является stdio MCP-сервером.
# Лаунчер только ресолвит установленную версию:
#   1. BATHYS_BIN (настройка плагина) — явный путь;
#   2. официальный venv-инсталлер: ~/.local/share/bathys/venv/bin/bathys;
#   3. PATH (pip install bathys, npm-обёртка и т.п.).
# Если ничего не нашлось — понятная ошибка и отсылка к скиллу bathys-setup.
set -euo pipefail

# Без readlink -f: BSD/macOS его не поддерживает; установленные плагины — реальные каталоги.
PLUGIN_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# --- каскад ресолва бинаря: BATHYS_BIN → официальный venv → PATH
BIN=""
for cand in "${BATHYS_BIN:-}" "${HOME:-}/.local/share/bathys/venv/bin/bathys" \
           "${HOME:-}/.local/share/bathys/venv/Scripts/bathys.exe"; do
  if [ -n "$cand" ] && [ -f "$cand" ] && [ -x "$cand" ]; then
    BIN="$cand"
    break
  fi
done
if [ -z "$BIN" ]; then
  BIN="$(command -v bathys 2>/dev/null || true)"
fi

if [ -z "$BIN" ]; then
  echo "bathys: не найден бинарь bathys — плагин не вендорит сервер." >&2
  echo "Установка официальным инсталлером (venv ~/.local/share/bathys/venv, без sudo):" >&2
  echo "  curl -fsSL https://raw.githubusercontent.com/Korrnals/bathys/main/install.sh | bash" >&2
  echo "Затем перезапусти сессию; диагностика: bathys-doctor. Пошагово — скилл bathys-setup." >&2
  exit 1
fi

# --- бинарь — сам stdio-сервер (bathys.server:main), аргументы не нужны.
# SearXNG-бэкенд поднимается автоматически при первом поиске (external → docker → native).
exec "$BIN"
