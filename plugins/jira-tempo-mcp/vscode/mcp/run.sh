#!/usr/bin/env bash
# jira-tempo-mcp plugin: лаунчер stdio MCP-сервера jira-tempo-mcp
# (self-hosted Jira + Tempo Timesheets). Вызывается VS Code как stdio
# MCP-сервер: run.sh (без аргументов).
#
# Плагин НЕ вендорит сервер: лаунчер ресолвит установленную версию:
#   1. JTM_BIN (env-переопределение) — явный путь;
#   2. pipx-установка: ~/.local/pipx/venvs/jira-tempo-mcp/bin/jira-tempo-mcp;
#   3. официальный curl-инсталлер: ~/.local/share/jira-tempo-mcp/.venv/bin/jira-tempo-mcp;
#   4. PATH (pip install jira-tempo-mcp и т.п.).
# Если ничего не нашлось — понятная ошибка и отсылка к скиллу jira-tempo-setup.
set -euo pipefail

# Без readlink -f: BSD/macOS его не поддерживает; установленные плагины — реальные каталоги.
PLUGIN_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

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
  echo "jira-tempo-mcp: не найден бинарь jira-tempo-mcp — плагин не вендорит сервер." >&2
  echo "Установка: pipx install jira-tempo-mcp   (или pip install jira-tempo-mcp)," >&2
  echo "либо официальный инсталлер:" >&2
  echo "  curl -fsSL https://raw.githubusercontent.com/Korrnals/jira-tempo-mcp/main/scripts/install.sh | bash" >&2
  echo "Пошагово — скилл jira-tempo-setup." >&2
  exit 1
fi

# --- креды обязательны (приходят из настроек плагина): fail-fast до старта сервера
[ -n "${JIRA_BASE_URL:-}" ] && [ -n "${JIRA_USER:-}" ] && [ -n "${JIRA_PAT:-}" ] || {
  echo "jira-tempo-mcp: не заданы JIRA_BASE_URL / JIRA_USER / JIRA_PAT — заполни настройки плагина (Plugin Management → jira-tempo-mcp → Configuration)" >&2
  echo "Персональный токен Jira: Профиль → Personal Access Tokens; Tempo API token — опционален. Пошагово — скилл jira-tempo-setup." >&2
  exit 1
}

# --- TEMPO_API_TOKEN пуст → предупреждение (не fail): Jira-ворклоги работают и без Tempo-тулзов
if [ -z "${TEMPO_API_TOKEN:-}" ]; then
  echo "jira-tempo-mcp: TEMPO_API_TOKEN пуст — tempo-специфичные тулзы будут недоступны (Jira-ворклоги и отчёты работают). Задай токен в настройках плагина, если нужен Tempo API." >&2
fi

# --- бинарь стартует stdio-сервер в MCP-режиме (subcommand serve; CLI без аргументов делает то же)
exec "$BIN" serve
