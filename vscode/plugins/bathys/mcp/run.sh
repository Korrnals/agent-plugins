#!/usr/bin/env bash
# bathys plugin: launcher for the Bathys stdio MCP server (deep research).
# Invoked by VS Code as a stdio MCP server: run.sh (no arguments).
#
# The plugin does NOT vendor the server: the `bathys` binary (console
# script from the PyPI package `bathys`, entry point bathys.server:main)
# is itself the stdio MCP server. The launcher only resolves the
# installed binary:
#   1. BATHYS_BIN (env override) — explicit path;
#   2. the official venv installer: ~/.local/share/bathys/venv/bin/bathys;
#   3. PATH (pip install bathys and similar).
# If nothing is found — a clear error and a pointer to the bathys-setup skill.
set -euo pipefail

# Переменная окружения называется PLUGIN_DIR, чтобы не затирать PLUGIN_ROOT,
# который VS Code сам передаёт серверному процессу.
PLUGIN_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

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
  {
    echo "bathys: не найден бинарь bathys — плагин не вендорит сервер."
    echo "Установка официальным инсталлером (venv ~/.local/share/bathys/venv, без sudo):"
    echo "  curl -fsSL https://raw.githubusercontent.com/Korrnals/bathys/main/install.sh | bash"
    echo "Затем перезапусти VS Code; диагностика: bathys-doctor. Пошагово — скилл bathys-setup."
    echo "Явное переопределение пути — env-переменная BATHYS_BIN (см. README плагина)."
  } >&2
  exit 1
fi

# --- бинарь — сам stdio-сервер (bathys.server:main), аргументы не нужны.
# SearXNG-бэкенд поднимается автоматически при первом поиске (external → docker → native).
exec "$BIN"
