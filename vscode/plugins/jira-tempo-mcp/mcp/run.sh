#!/usr/bin/env bash
# jira-tempo-mcp plugin: лаунчер stdio MCP-сервера jira-tempo-mcp
# (self-hosted Jira + Tempo Timesheets). VS Code запускает его как
# stdio MCP-сервер (mcp.json: command = ./mcp/run.sh, без аргументов).
#
# Плагин самодостаточен: при отсутствии бинаря устанавливает
# jira-tempo-mcp==0.10.1 в $HOME/.local/share/jira-tempo-mcp/.venv
# (первый запуск 10–30 с), а сломанную установку (лаунчер заспавнен,
# пока pip ещё не доехал) — пересобирает на месте (--clear + точный пин).
# Лаунчер ресолвит установленную версию:
#   1. JTM_BIN (env-переопределение) — явный путь;
#   2. pipx-установка: ~/.local/pipx/venvs/jira-tempo-mcp/bin/jira-tempo-mcp;
#   3. официальный curl-инсталлер: ~/.local/share/jira-tempo-mcp/.venv/bin/jira-tempo-mcp;
#   4. PATH (pip install jira-tempo-mcp и т.п.).
# Если и автозагрузка не удалась — понятная ошибка и отсылка к скиллу jira-tempo-setup.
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

# --- пин и venv-каталог: нужны и проверке версии, и само-лечению, и автозагрузке ниже
PIN="0.10.1"
DEST="${HOME:-}/.local/share/jira-tempo-mcp/.venv"

# --- громкая ошибка с ручной инструкцией: единый путь выхода при неустранимой поломке
manual_install_error() {
  {
    echo "jira-tempo-mcp: не найден работающий бинарь jira-tempo-mcp — плагин не вендорит сервер."
    echo "Установка: pipx install jira-tempo-mcp   (или pip install jira-tempo-mcp),"
    echo "либо официальный инсталлер:"
    echo "  curl -fsSL https://raw.githubusercontent.com/Korrnals/jira-tempo-mcp/main/scripts/install.sh | bash"
    echo "Пошагово — скилл jira-tempo-setup. Явное переопределение пути — env-переменная JTM_BIN."
  } >&2
  exit 1
}

# --- мягкая проверка версии: работает и с другой версией, автообновления нет
warn_version_mismatch() {
  case "$1" in
    *"$PIN"*) ;;
    *) echo "jira-tempo-mcp: версия найденного бинаря (${1:-неизвестна}) отличается от закреплённой $PIN — работает, но при проблемах обнови установку (pipx upgrade jira-tempo-mcp / переустановка)." >&2 ;;
  esac
}

# --- здоровье найденного бинаря: `--version` должен отработать с rc 0 и непустой строкой.
# Сломанная установка (например, VS Code заспавнил лаунчер, пока pip ещё доустанавливал
# пакет: console-script на месте, а модули — нет) даёт ненулевой rc или пустой вывод.
if [ -n "$BIN" ]; then
  BIN_RC=0
  BIN_VER="$( "$BIN" --version 2>/dev/null )" || BIN_RC=$?
  if [ "$BIN_RC" -eq 0 ] && [ -n "$BIN_VER" ]; then
    # здоровый бинарь — мягкая проверка версии, как раньше
    warn_version_mismatch "$BIN_VER"
  else
    case "$BIN" in
      "$DEST"/*)
        # Наш venv — лечим на месте: --clear пересоздаёт venv, точный пин ставит пакет заново.
        echo "jira-tempo-mcp: найденный бинарь сломан — пересобираю venv…" >&2
        if command -v flock >/dev/null 2>&1; then
          exec 9>"${DEST}.lock"
          flock 9 || :
        fi
        # Пока ждали блокировку, параллельный запуск мог уже вылечить venv — перепроверяем.
        BIN_RC=0
        BIN_VER="$( "$BIN" --version 2>/dev/null )" || BIN_RC=$?
        if [ "$BIN_RC" -eq 0 ] && [ -n "$BIN_VER" ]; then
          warn_version_mismatch "$BIN_VER"
        elif python3 -m venv --clear "$DEST" \
           && "$DEST/bin/python" -m pip install --quiet --disable-pip-version-check "jira-tempo-mcp==$PIN" \
           && [ -x "$DEST/bin/jira-tempo-mcp" ] \
           && BIN_VER="$( "$DEST/bin/jira-tempo-mcp" --version 2>/dev/null )" && [ -n "$BIN_VER" ]; then
          # само-лечение удалось — продолжаем к exec
          BIN="$DEST/bin/jira-tempo-mcp"
          echo "jira-tempo-mcp: venv пересобран — само-лечение удалось (jira-tempo-mcp $PIN)." >&2
          warn_version_mismatch "$BIN_VER"
        else
          manual_install_error
        fi
        ;;
      *)
        # Чужая установка (pipx/system/user) — не трогаем то, чем не владеем:
        # лечить может только владелец установки; бинарь сломан — loud-ошибка.
        echo "jira-tempo-mcp: найденный бинарь ($BIN) сломан, а установка чужая — лаунчер её не лечит." >&2
        manual_install_error
        ;;
    esac
  fi
fi

if [ -z "$BIN" ]; then
  # --- автозагрузка: бинарь не найден → устанавливаем сервер сами (плагин самодостаточен)
  mkdir -p "$(dirname "$DEST")"
  # Сериализация параллельных стартов лаунчера (flock есть не везде — отсутствие просто не блокирует).
  if command -v flock >/dev/null 2>&1; then
    exec 9>"${DEST}.lock"
    flock 9 || :
  fi
  # Пока ждали блокировку, параллельный запуск мог уже всё установить — перепроверяем.
  if [ -x "$DEST/bin/jira-tempo-mcp" ]; then
    BIN="$DEST/bin/jira-tempo-mcp"
  fi
  if [ -z "$BIN" ]; then
    echo "jira-tempo-mcp: бинарь не найден — устанавливаю jira-tempo-mcp==$PIN в $DEST (первый запуск занимает ~10–30 секунд)..." >&2
    if python3 -m venv "$DEST" \
       && "$DEST/bin/python" -m pip install --quiet --disable-pip-version-check "jira-tempo-mcp==$PIN" \
       && [ -x "$DEST/bin/jira-tempo-mcp" ]; then
      BIN="$DEST/bin/jira-tempo-mcp"
    else
      echo "jira-tempo-mcp: venv-установка не удалась — пробую pipx install..." >&2
      if command -v pipx >/dev/null 2>&1 && pipx install "jira-tempo-mcp==$PIN"; then
        BIN="${HOME:-}/.local/pipx/venvs/jira-tempo-mcp/bin/jira-tempo-mcp"
        if [ ! -x "$BIN" ]; then
          BIN="$(command -v jira-tempo-mcp 2>/dev/null || true)"
        fi
      else
        echo "jira-tempo-mcp: pipx недоступен или не сработал — пробую pip install --user..." >&2
        if python3 -m pip install --user --break-system-packages "jira-tempo-mcp==$PIN"; then
          BIN="$(python3 -m site --user-base 2>/dev/null || true)/bin/jira-tempo-mcp"
          if [ ! -x "$BIN" ]; then
            BIN="$(command -v jira-tempo-mcp 2>/dev/null || true)"
          fi
        fi
      fi
    fi
  fi
fi

if [ -z "$BIN" ]; then
  manual_install_error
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
