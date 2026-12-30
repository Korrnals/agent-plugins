#!/usr/bin/env bash
# a2a-orchestrator plugin: лаунчер stdio MCP-сервера a2a-orchestrator
# (A2A agent-to-agent роутинг между агентами: R1-R6 проверки, сага,
# подписанные сообщения, мультиарендность). Запускается как stdio
# MCP-сервер. Реальный старт — .zcode-plugin/plugin.json:
# command = bash ${ZCODE_PLUGIN_ROOT}/mcp/run.sh (без аргументов);
# инстансовый mcp.json параллельно объявляет "./mcp/run.sh".
#
# Плагин НЕ вендорит сервер: сервер запускается как `python -m a2a_orchestrator`,
# поэтому лаунчер ресолвит НЕ бинарь, а python-интерпретатор, в окружении
# которого пакет a2a_orchestrator импортируется:
#   1. A2A_PYTHON (env-переопределение) — явный путь к интерпретатору;
#   2. официальный venv-инсталлер: ~/.a2a-orchestrator/venv/bin/python3
#      (дефолт VENV_PATH в scripts/install.sh продукта; --venv меняет его);
#   3. python3 на PATH (--no-venv / ручная pip-установка).
# Кандидат, где пакет не импортируется, пропускается; явный A2A_PYTHON при
# провале проверки каскад не роняет, но пишет предупреждение в stderr.
#
# ВАЖНО: a2a-cli (лаунчер ~/.local/bin/a2a-cli, который создаёт инсталлер) —
# это консольный CLI (python -m a2a_orchestrator.cli), а НЕ MCP-сервер.
# В каскаде он не участвует и в лаунчере не используется.
#
# Если ничего не нашлось — понятная ошибка и отсылка к официальному инсталлеру.
set -euo pipefail

# --- проверка кандидата: интерпретатор существует и импортирует a2a_orchestrator
check() {
  [ -n "$1" ] && [ -f "$1" ] && [ -x "$1" ] \
    && "$1" -c "import a2a_orchestrator" >/dev/null 2>&1
}

# --- каскад ресолва интерпретатора: A2A_PYTHON → официальный venv → PATH
PY=""
for cand in "${A2A_PYTHON:-}" \
            "${HOME:-}/.a2a-orchestrator/venv/bin/python3" \
            "${HOME:-}/.a2a-orchestrator/venv/Scripts/python.exe" \
            "$(command -v python3 2>/dev/null || true)"; do
  if check "$cand"; then
    PY="$cand"
    break
  fi
done

# --- явный оверрайд не сработал → предупреждение (каскад продолжился выше)
if [ -n "${A2A_PYTHON:-}" ] && [ "$PY" != "$A2A_PYTHON" ]; then
  echo "a2a-orchestrator: A2A_PYTHON задан (${A2A_PYTHON}), но пакет a2a_orchestrator в этом интерпретаторе не импортируется — использован другой кандидат каскада." >&2
fi

if [ -z "$PY" ]; then
  {
    echo "a2a-orchestrator: не найден python-интерпретатор с пакетом a2a_orchestrator — плагин не вендорит сервер."
    echo "Установка официальным инсталлером (venv ~/.a2a-orchestrator/venv, без sudo):"
    echo "  curl -fsSL https://raw.githubusercontent.com/Korrnals/a2a-orchestrator/main/scripts/install.sh | bash"
    echo "Затем перезапусти сессию. Нестандартное окружение — env-переменная A2A_PYTHON"
    echo "(путь к интерпретатору, видному процессу ZCode; см. README плагина)."
    echo "Подробности: README продукта, docs/en/getting-started.md."
  } >&2
  exit 1
fi

# --- сервер — это модуль a2a_orchestrator.__main__, аргументы не нужны
exec "$PY" -m a2a_orchestrator
