#!/usr/bin/env bash
# Авторизация Google для плагина google-workspace (ручной триггер OAuth).
# VS Code-вариант: креды читаются из secrets env-файла (в VS Code нет UI
# настроек плагина). Скрипт запускает мост, дожидается токена в ~/.mcp-auth,
# глушит мост. Токен кэшируется — запущенный VS Code-сервером мост
# переиспользует его сам.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENVFILE="${GW_OAUTH_ENVFILE:-$HOME/.secrets/google-workspace-oauth.env}"
NODE=""
for cand in "${GW_NODE:-}" "$(command -v node 2>/dev/null || true)"; do
  [ -n "$cand" ] && [ -x "$cand" ] && { NODE="$cand"; break; }
done
[ -n "$NODE" ] || { echo "google-workspace: node не найден" >&2; exit 1; }
[ -f "$ENVFILE" ] || {
  echo "google-workspace: нет $ENVFILE — создай его по шаблону из README (chmod 600)" >&2
  exit 1
}

# Креды из secrets env-файла: GW_CLIENT_ID / GW_CLIENT_SECRET / GW_DISABLED_TOOLS
set -a
. "$ENVFILE"
set +a
if [ -z "${GW_CLIENT_ID:-}" ] || [ -z "${GW_CLIENT_SECRET:-}" ]; then
  cat >&2 <<'EOF'
google-workspace: креды не заполнены.
Добавь в secrets env-файл (~/.secrets/google-workspace-oauth.env, chmod 600):
  GW_CLIENT_ID     — из Google Cloud Console (OAuth client, Web application)
  GW_CLIENT_SECRET — той же пары
  GW_DISABLED_TOOLS=trash_*,mark_*_spam,create_filter   (опционально)
Redirect URI клиента: http://localhost:3334/oauth/callback
Галка «Use this client for an AI-powered agent» должна быть включена.
После заполнения — запусти этот скрипт снова или перезапусти сессию
(браузер откроется сам при старте моста).
EOF
  exit 1
fi

echo "google-workspace: запускаю OAuth — откроется браузер Google, заверши вход…"
bash "$SCRIPT_DIR/run.sh" gmail &
BRIDGE=$!
sleep 4
AUTHED=0
for i in $(seq 1 120); do
  if [ -n "$(find "$HOME/.mcp-auth/mcp-remote-v1" -type f -newermt '-10 minutes' 2>/dev/null | head -1)" ]; then
    AUTHED=1; echo "google-workspace: токен получен ✓ (кэш ~/.mcp-auth)"; break
  fi
  kill -0 "$BRIDGE" 2>/dev/null || break
  sleep 5
done
kill "$BRIDGE" 2>/dev/null || true
if [ "$AUTHED" != "1" ]; then
  echo "google-workspace: токен не получен за 5 минут — проверь, что вход в браузере завершён, и redirect URI http://localhost:3334/oauth/callback зарегистрирован" >&2
  exit 1
fi
echo "google-workspace: готово. Тулзы gmail доступны агенту (текущая и новые сессии)."
