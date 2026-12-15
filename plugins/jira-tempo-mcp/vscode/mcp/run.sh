#!/usr/bin/env bash
# jira-tempo-mcp plugin: лаунчер stdio MCP-сервера jira-tempo-mcp
# (self-hosted Jira + Tempo Timesheets). VS Code запускает его как
# stdio MCP-сервер (mcp.json: command = ./mcp/run.sh, без аргументов).
#
# Плагин НЕ вендорит сервер: лаунчер ресолвит установленную версию:
#   1. JTM_BIN (env-переопределение) — явный путь;
#   2. pipx-установка: ~/.local/pipx/venvs/jira-tempo-mcp/bin/jira-tempo-mcp;
#   3. официальный curl-инсталлер: ~/.local/share/jira-tempo-mcp/.venv/bin/jira-tempo-mcp;
#   4. PATH (pip install jira-tempo-mcp и т.п.).
# Если ничего не нашлось — понятная ошибка и отсылка к скиллу jira-tempo-setup.
set -euo pipefail

# Переменная окружения называется PLUGIN_DIR, чтобы не затирать PLUGIN_ROOT,
# который VS Code может передавать серверному процессу.
PLUGIN_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# --- ресолв бинаря: JTM_BIN → pipx → curl-инсталлер → PATH
BIN=""
for cand in "${JTM_BIN:-}" \
            "${HOME:-}/.local/pipx/venvs/jira-tempo-mcp/bin/jira-tempo-mcp" \
            "${HOME:-}/.local/share/jira-tempo-mcp/.venv/bin/jira-tempo-mcp"; do
  if [ -n "$cand" ] && [ -f "$cand" ] && [ -x "$cand" ]; then
    BIN="$cand"
    break
  fi
done
if [ -z "$BIN" ]; then
  BIN="$(command -v jira-tempo-mcp 2>/dev/null || true)"
fi

if [ -z "$BIN" ]; then
  {
    echo "jira-tempo-mcp: не найден бинарь jira-tempo-mcp — плагин не вендорит сервер."
    echo "Установка: pipx install jira-tempo-mcp   (или pip install jira-tempo-mcp),"
    echo "либо официальный инсталлер:"
    echo "  curl -fsSL https://raw.githubusercontent.com/Korrnals/jira-tempo-mcp/main/scripts/install.sh | bash"
    echo "Пошагово — скилл jira-tempo-setup. Явное переопределение пути — env-переменная JTM_BIN."
  } >&2
  exit 1
fi

# --- креды обязательны (приходят из окружения VS Code): fail-fast до старта сервера
[ -n "${JIRA_BASE_URL:-}" ] && [ -n "${JIRA_USER:-}" ] && [ -n "${JIRA_PAT:-}" ] || {
  {
    echo "jira-tempo-mcp: не заданы переменные окружения JIRA_BASE_URL / JIRA_USER / JIRA_PAT."
    echo "Задай их так, чтобы они были видны процессу VS Code (например, export в shell-профиле,"
    echo "которым запускается VS Code) — см. README плагина и скилл jira-tempo-setup."
    echo "Персональный токен Jira: Профиль → Personal Access Tokens; Tempo API token — опционален (TEMPO_API_TOKEN)."
  } >&2
  exit 1
}

# --- TEMPO_API_TOKEN пуст → предупреждение (не fail): Jira-ворклоги работают и без Tempo-тулзов
if [ -z "${TEMPO_API_TOKEN:-}" ]; then
  echo "jira-tempo-mcp: TEMPO_API_TOKEN пуст — tempo-специфичные тулзы будут недоступны (Jira-ворклоги и отчёты работают). Экспортируй TEMPO_API_TOKEN, если нужен Tempo API." >&2
fi

# --- бинарь стартует stdio-сервер в MCP-режиме (subcommand serve; CLI без аргументов делает то же)
exec "$BIN" serve
