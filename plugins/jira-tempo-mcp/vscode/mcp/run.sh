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
# Секреты можно передавать файлами: JIRA_PAT_FILE / TEMPO_API_TOKEN_FILE — пути к
# файлам 0600; значения читаются в переменные процесса и никогда не попадают в argv/логи.
# Личный конфиг (переживает обновления плагина, в отличие от файлов payload):
#   ~/.config/jira-tempo-mcp/mcp.env — строки KEY=VALUE, #комментарии, значения в кавычках;
#   парсится без eval/source, экспортируется в окружение до проверки кредов.
set -euo pipefail

# --- санитайзер окружения python (archcom D9, условие 3): host-слои не должны
# протекать в серверный процесс и в self-bootstrap venv; PYTHONNOUSERSITE=1
# отсекает сломанный user-site слой python3.14 на этой машине.
unset PYTHONHOME PYTHONPATH VIRTUAL_ENV
export PYTHONNOUSERSITE=1

# Переменная окружения называется PLUGIN_DIR, чтобы не затирать PLUGIN_ROOT,
# который VS Code может передавать серверному процессу.
PLUGIN_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# --- личный env-файл: ~/.config/jira-tempo-mcp/mcp.env — конфиг, ПЕРЕЖИВАЮЩИЙ обновления
# плагина (файлы payload перезаписываются при обновлении, личный конфиг живёт вне payload).
# Формат: строки KEY=VALUE; пустые строки и #комментарии пропускаются; VALUE может быть
# в двойных/одинарных кавычках; неизвестные ключи просто экспортируются дальше.
# Парс вручную (while read), БЕЗ eval и БЕЗ source — файл не может исполнить код.
PERSONAL_ENV="${HOME:-}/.config/jira-tempo-mcp/mcp.env"
if [ -e "$PERSONAL_ENV" ]; then
  if [ ! -r "$PERSONAL_ENV" ]; then
    echo "jira-tempo-mcp: личный env-файл существует, но нечитаем: $PERSONAL_ENV — проверь права доступа." >&2
    exit 1
  fi
  while IFS='=' read -r pkey pvalue; do
    pkey="${pkey#"${pkey%%[![:space:]]*}"}"
    pkey="${pkey%"${pkey##*[![:space:]]}"}"
    case "$pkey" in
      ''|'#'*) continue ;;              # пустая строка или комментарий
      [0-9]*) continue ;;               # не валидный идентификатор bash
      *[![:alnum:]_]*) continue ;;      # KEY=VALUE-формат не соблюдён — строка пропускается
    esac
    if [ -n "$pvalue" ]; then
      pvalue="${pvalue#"${pvalue%%[![:space:]]*}"}"
      pvalue="${pvalue%"${pvalue##*[![:space:]]}"}"
      if [ "${#pvalue}" -ge 2 ]; then
        case "$pvalue" in
          \"*\") pvalue="${pvalue#\"}"; pvalue="${pvalue%\"}" ;;
          \'*\') pvalue="${pvalue#\'}"; pvalue="${pvalue%\'}" ;;
        esac
      fi
    fi
    export "$pkey=$pvalue"
  done < "$PERSONAL_ENV"
fi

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
      fi
      # pip install --user --break-system-packages удалён (archcom D9, условие 4): писал
      # вне границы плагина и дал сломанный shim на PEP-668 externally-managed python3.14.
      # Цепочка автозагрузки теперь: venv → pipx → громкая ручная ошибка (manual_install_error).
    fi
  fi
fi

if [ -z "$BIN" ]; then
  manual_install_error
fi

# --- секреты через файлы (_FILE-паттерн): JIRA_PAT_FILE / TEMPO_API_TOKEN_FILE — пути
# к файлам 0600 с сырым значением токена; значение читается cat прямо в переменную
# процесса и никогда не попадает в argv или логи. Явное env-значение имеет приоритет.
load_token_file() {  # $1 = базовая переменная, $2 = соответствующая _FILE переменная
  local base_name="$1" file_name="$2"
  local base_val="${!base_name:-}"
  local file_val="${!file_name:-}"
  if [ -z "$file_val" ]; then
    return 0  # _FILE не задан — работает базовая переменная (или creds-gate отловит пустоту)
  fi
  if [ -n "$base_val" ]; then
    echo "jira-tempo-mcp: заданы и $base_name, и $file_name — используется значение из $base_name (токен-файл проигнорирован)." >&2
    return 0
  fi
  if [ ! -r "$file_val" ]; then
    echo "jira-tempo-mcp: токен-файл $file_name указывает на несуществующий/нечитаемый путь: $file_val — проверь путь и права (0600)." >&2
    exit 1
  fi
  local token=""
  token="$( { cat "$file_val" 2>/dev/null || true; } | tr -d '\r\n' )"
  # обрезать ведущие/хвостовые пробелы
  token="${token#"${token%%[![:space:]]*}"}"
  token="${token%"${token##*[![:space:]]}"}"
  if [ -z "$token" ]; then
    echo "jira-tempo-mcp: токен-файл $file_val пуст после обрезки переводов строк/пробелов — ожидается непустое значение." >&2
    exit 1
  fi
  export "$base_name=$token"
}
load_token_file JIRA_PAT JIRA_PAT_FILE
load_token_file TEMPO_API_TOKEN TEMPO_API_TOKEN_FILE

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

# --- самопроверка контейнера (archcom D9, условие 2): при инжектированном PLUGIN_ROOT
# лаунчер обязан лежать внутри него — иначе симлинк/переезд/чужой харнес, громкий отказ.
# PLUGIN_ROOT не задан (например, dot-файл с :-фолбэком) — проверка молча пропускается.
if [ -n "${PLUGIN_ROOT:-}" ]; then
  SELF="$(realpath "${BASH_SOURCE[0]}")"
  case "${SELF}/" in
    "$(realpath "${PLUGIN_ROOT}")"/*) ;;
    *)
      echo "jira-tempo-mcp: лаунчер (${SELF}) вне PLUGIN_ROOT=$(realpath "${PLUGIN_ROOT}") — отказ: симлинк/переезд/чужой харнес (D9, vendor bug #3, docs/adr/0005)." >&2
      exit 1
      ;;
  esac
fi

# --- бинарь стартует stdio-сервер в MCP-режиме (subcommand serve; CLI без аргументов делает то же)
exec "$BIN" serve
