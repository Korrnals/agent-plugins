<p align="center">
  <img src="assets/heroes/agent-plugins-hero.svg" alt="Agent Plugins — one marketplace, 7 plugins, 5 harnesses" width="100%">
</p>

# agent-plugins — единый хаб плагинов Korrnals

<p align="center">
  <a href="https://github.com/vesmaro/agent-plugins"><img src="https://img.shields.io/badge/marketplace-install-3D5A80" alt="marketplace: install"></a>
  <img src="https://img.shields.io/badge/zcode-supported-57606A" alt="zcode: supported">
  <img src="https://img.shields.io/badge/vscode-supported-3B6EA5" alt="vscode: supported">
  <img src="https://img.shields.io/badge/pi-supported-2F7E79" alt="pi: supported">
  <img src="https://img.shields.io/badge/hermes-supported-7D5C8F" alt="hermes: supported">
  <img src="https://img.shields.io/badge/qwen-supported-9C6B4F" alt="qwen: supported">
</p>

Один маркетплейс для всех интеграций Korrnals: семь плагинов, каждый — в
каналах тех харнесов, которые он поддерживает (**zcode**, **VS Code
Copilot**, **Pi**, **Hermes**, **Qwen Code**). Манифест каждого канала лежит по пути,
который фиксирует его контракт; раскладку, манифесты и паритет версий
проверяет гейт `tools/validate.py`.

## Каталог

Версии в этой таблице не захардкожены: колонка «Latest» — живые бейджи
апстрима; в самом репо версию фиксируют манифесты, паритет проверяет гейт.

| Плагин | Что это | Каналы | Лицензия | Апстрим | Latest |
|---|---|---|---|---|---|
| **gcw** | Полноценная ИТ-команда из агентов и навыков | zcode · vscode · pi · hermes · qwen | MIT | [vesmaro/GCW](https://github.com/vesmaro/GCW) | [![](https://img.shields.io/github/v/tag/vesmaro/GCW)](https://github.com/vesmaro/GCW/releases) ¹ |
| **vesma** | MCP-коннектор к self-hosted серверу памяти и знаний для ИИ-агентов + навыки `vesma-*` | zcode · vscode · pi · hermes · qwen | Apache-2.0 | [vesmaro/vesma](https://github.com/vesmaro/vesma) | [![](https://img.shields.io/npm/v/@vesmaro/vesma)](https://www.npmjs.com/package/@vesmaro/vesma) |
| **bathys** | Локальный сервис глубокого исследования: search → extraction → distillation → cache, MCP stdio | zcode · vscode · pi · hermes · qwen | MIT | [Korrnals/bathys](https://github.com/Korrnals/bathys) | [![](https://img.shields.io/github/v/tag/Korrnals/bathys)](https://github.com/Korrnals/bathys/releases) |
| **jira-tempo-mcp** | MCP для self-hosted Jira + Tempo: журналы работ, отчёты | zcode · vscode · pi · hermes · qwen | MIT | [Korrnals/jira-tempo-mcp](https://github.com/Korrnals/jira-tempo-mcp) | [![](https://img.shields.io/npm/v/jira-tempo-mcp)](https://www.npmjs.com/package/jira-tempo-mcp) ² |
| **google-workspace** | Gmail, Drive, Calendar, Docs, Sheets, Slides, Chat, Tasks и People через официальные удалённые MCP-серверы Google | zcode · vscode · pi · hermes · qwen | — | [гайд Google по MCP-серверам](https://developers.google.com/workspace/guides/configure-mcp-servers) ³ | — ³ |
| **a2a-orchestrator** | A2A-маршрутизация задач между агентами | zcode · vscode · pi · hermes · qwen | MIT | [Korrnals/a2a-orchestrator](https://github.com/Korrnals/a2a-orchestrator) | [![](https://img.shields.io/github/v/tag/Korrnals/a2a-orchestrator)](https://github.com/Korrnals/a2a-orchestrator/releases) |
| **sculta** | Тонкая обёртка над upstream-движком Sculta — чистый Rust 3D-движок моделирования для ИИ-агентов: B-rep, CLI + MCP-сервер | zcode · vscode · pi · hermes · qwen | GPL-3.0 ⁴ | [wrong-nebula/sculta](https://github.com/wrong-nebula/sculta) | [![](https://img.shields.io/npm/v/sculta-3d)](https://www.npmjs.com/package/sculta-3d) |

¹ `vesmaro/GCW` — публичное зеркало канона; может отставать от релизного
поезда.

² Версия на npm может опережать версию в хабе — до очередного синхронного
подъёма (см. правило паритета ниже).

³ Своего репозитория у плагина нет: апстрим — официальные удалённые
MCP-серверы Google (индекс — [google/mcp](https://github.com/google/mcp));
managed endpoints выпускаются без публикуемых версий, поэтому бейджа нет.
Настройка OAuth — в README инстансов (zcode: Configuration плагина,
sensitive; остальные каналы: env-file с OAuth-кредами).

⁴ Лицензия upstream-движка; обёртка хаба несёт MIT и не содержит кода
апстрима.

## Установка

Маркетплейс один для всех каналов: `https://github.com/vesmaro/agent-plugins`.

### zcode

Settings → Plugin Management → вкладка **Discover** → «**+**» → **Add Plugin
Marketplace** → URL `https://github.com/vesmaro/agent-plugins`.
Затем **Personal → Korrnals Community** → плагин → **Install**; настройки —
Plugin Management → плагин → advanced settings.

### VS Code (Copilot)

Command Palette (`Ctrl+Shift+P`) → **Chat: Open Customizations** →
**Plugins** → **Configure Marketplaces** → **Add Marketplace** → URL
`https://github.com/vesmaro/agent-plugins`.
Затем **Install** у нужного плагина и новый чат.

Если после установки плагина его MCP-серверы не появились (известная
нестыковка сборки VS Code: инсталлятор плагинов сносит точечный
`.mcp.json`, а discovery читает только его) — выполни шаг из README
плагина: `python3 ~/.copilot/installed-plugins/agent-plugins/<плагин>/mcp/vscode-mcp-bridge.py sync`
и перезагрузи окно (снятие — та же команда с `remove`).

### Pi

Канал есть у всех плагинов (skills + MCP, без агентов; у **gcw** — только
skills, MCP-сервера нет). Из клона хаба:

```
pi install ./plugins/<name>/pi
```

Основной путь — установка из клона хаба (команда выше). npm-форму
(`pi install npm:…`) pi поддерживает, но обёрточные пакеты хаба в npm
намеренно **не публикуются**: sculta — сторонняя утилита (её единственный
npm-дом — апстрим-пакет `sculta-3d`), vesma сам публикуется как
`@vesmaro/vesma`; остальные плагины распространяются из репозитория хаба.
Обновление локально установленного пакета — повторный
`pi install` из свежего клона. Pi-пакет не
умеет объявлять MCP-серверы: `mcp.json` инстанса — reference-артефакт, блок
`mcpServers` мержится в `~/.pi/agent/mcp.json` вручную. Детали установки и
обновления — README инстанса.

### Hermes

Канал есть у всех плагинов (portable Agent Plugins 1.0; без `agents/` и
`commands/` — их эквивалентов у portable-адаптера Hermes нет).
Прямая git-дистрибуция — основной путь:

```
hermes plugins install vesmaro/agent-plugins/plugins/<name>/hermes
hermes plugins enable <name>
```

Корневой `mcp.json` портативного пакета грузится сам при enable; секреты —
только `${NAME}`-passthrough. Детали — README инстанса.

### Qwen Code

Канал есть у всех плагинов — нативный формат расширений Qwen Code
(`qwen-extension.json` объявляет stdio MCP-сервер и каталог `skills/`;
ключи `commands`/`agents` не декларируются — в qwen-инстансы они не
поставляются, как и `skills` у плагинов без навыков).
Требуется Node.js **>= 22** для самого Qwen Code; грамматика тулзов
действует с v0.29 (имена поколения 0.28 отвергаются рантаймом). Из клона
хаба — локальная установка каталога расширения:

```
qwen extensions install ./plugins/<name>/qwen
```

Обновление: `qwen extensions update <имя>` (или `--all`). Селектор
маркетплейса (`qwen extensions install <marketplace-github-url>:<плагин>`) —
единственный документированный путь per-plugin установки из монорепо —
требует hub-side `marketplace.json`; это follow-up после верификации схемы
(доки постулируют совместимость с Claude Code Marketplace, но точные поля
не расписаны). Простой git-URL хаба не сработает: git-установка всегда
берёт корень репо, а в корне хаба манифеста расширения нет. Детали —
README инстанса.

## Поддержка ОС

Запуск MCP-серверов плагинов OS-aware (директива владельца 30.12.2026): все
bash-лаунчеры идут через резолвер `tools/mcp_chain.py`, который понимает четыре
хостовых окружения без ручных правок кэша и манифестов.

| Хост | Поведение |
|---|---|
| Linux | обычный `/bin/bash` скрипта плагина |
| macOS | обычный `/bin/bash`; коннектор не управляет службами (нет systemd) — сервер запускается пользователем (`vesma serve` / launchd) или указывается reachable `VESMA_URL` |
| Windows + WSL (bash.exe-shim или Git Bash) | Windows-путь плагина транслируется в `/mnt/...` (`wslpath`), серверная часть живёт в WSL; из Git Bash весь интерпретатор маршрутизируется через `wsl.exe` |
| Windows без WSL | громкий отказ `OSV-W1`/`OSV-W2` с указанием на эту матрицу — вместо тихой смерти спавна |

`.sh` в репозитории принудительно LF (`.gitattributes` + гейт `scripts-eol` в
`tools/validate.py`): клон с `core.autocrlf` больше не приносит bash-нечитаемые
CRLF-коннекторы. Матрица канал×ОС: zcode/vscode — полностью; лаунчеры
pi/hermes/qwen используют тот же резолвер, но сами харнесс-предки рассчитаны
на Linux/WSL.

**Статус верификации (на 31.12.2026):** Linux-ветка проверена живьём на машине
носителя; Windows/WSL- и Git Bash-ветки покрыты stub-сценариями
(`tools/tests/mcp_chain_selftest.py`, 9/9) и проверены на реальном железе
Windows/macOS **не** были — вопрос считается решённым в коде и документации,
аппаратная приёмка отложена на отдельную машину владельца (после прихода
обновления плагинов штатным autoUpdate).

## Раскладка

```
agent-plugins/
├── README.md
├── marketplace.json                  # манифест маркетплейса zcode — КОНТРАКТ: корень репо; source → ./plugins/<name>/zcode
├── plugins/                          # per-channel инстансы
│   └── <name>/
│       ├── zcode/                    # .zcode-plugin/plugin.json + артефакты канала (agents/, commands/, skills/, mcp/)
│       ├── vscode/                   # plugin.json 1.0 + com.github.copilot/, skills/, mcp/
│       ├── pi/                       # package.json с ключом `pi`, skills/, mcp.json-reference + mcp/ у MCP-плагинов
│       ├── hermes/                   # plugin.json 1.0, skills/, mcp.json + mcp/ у MCP-плагинов
│       └── qwen/                     # qwen-extension.json, skills/, mcp/ у MCP-плагинов
├── vscode/
│   └── plugins/<name>/               # деплой-обёртки VS Code-линии (зеркалят vscode-инстансы)
├── .github/
│   └── plugin/
│       └── marketplace.json          # манифест VS Code; metadata.pluginRoot → ./vscode/plugins
├── assets/
│   ├── icons/                        # канон иконок хаба; карта — assets/icons/README.md
│   └── heroes/                       # hero-изображения корневого манифеста
└── tools/
    └── validate.py                   # гейт: раскладка, манифесты, паритет, изоляция
```

- `plugins/<name>/` держит только зарегистрированные каналы — реестр
  закрытый: `{zcode, vscode, pi, hermes, qwen}`. Набор артефактов внутри канала
  зависит от плагина (whitelist гейта); юзер-доки — `README.md` внутри
  каждого инстанса.
- `vscode/plugins/<name>/` — обёртки для биндинга
  `.github/plugin/marketplace.json`; версии и роли зеркалят vscode-инстансы.
- Манифесты не конфликтуют: корневой `marketplace.json` (zcode) и
  `.github/plugin/marketplace.json` (VS Code) занимают разные пути; инстансы
  в `plugins/` и обёртки в `vscode/plugins/` не пересекаются.

## Правила хаба

1. **Паритет версий.** Версия плагина = версия продукта (директива владельца,
   08.12.2026): при релизе продукта все носители — инстансы всех каналов,
   обёртки и оба манифеста маркетплейсов — поднимают версию синхронно.
   Гейт проверяет паритет по всем носителям.
2. **Иконки.** Канон иконок — репо продукта; хаб синкает иконки в
   `assets/icons/` (карта канона — `assets/icons/README.md`) и не редактирует
   их самостоятельно.
3. **Изоляция каналов** (директива владельца, 15.12.2026). У каждого канала —
   свой изолированный каталог: реальные копии файлов. Побайтно идентичное
   содержимое копий допустимо; общие пути, симлинки и межканальные ссылки в
   манифестах — никогда. Гейт — fail-closed.
4. **Нейтральность.** Описания в манифестах harness-neutral: без имён
   конкретных харнесов в общем тексте; грамматика агентов каждого канала —
   нативная каналу (гейт проверяет purity).

## Гейт

```
python3 tools/validate.py
```

Проверяет: JSON-манифесты и frontmatter, раскладку инстансов (whitelist
артефактов, закрытый реестр каналов), pi-форму пакетов (`@korrnals`, ключ
`pi`, files-покрытие), hermes-честность (без `agents/`/`commands/`, секреты
в `mcp.json` запрещены), qwen-форму расширений (манифест `qwen-extension.json`:
имя+версия, без мёртвых деклараций ресурсов, секреты в env запрещены,
грамматика агентов v0.29+), изоляцию каналов, launch-пути MCP, паритет версий
и ролей по всем носителям, grammar purity и нейтральность манифестов.
Отдельные проверки работают в режиме WARN (rc не поднимают), но гейт обязан
оставаться зелёным: `rc=0`.

## Статус и история

Все семь плагинов — в паритете версий по инстансам, обёрткам и обоим
манифестам; гейт зелёный.

- **08.12.2026** — хаб собран из исходных репо `Korrnals/zcode-plugins` и
  `Korrnals/vscode-plugins` (архивированы); введено правило паритета.
- **09–11.12.2026** — дефекты реальных установок → появился гейт
  `tools/validate.py` (fail-closed).
- **15.12.2026** — добавлены каналы `pi` и `hermes` (sculta, vesma);
  директива изоляции каналов; sculta добавлен в каталог.
- **30.12.2026** — каналы `pi`, `hermes` и `qwen` добавлены остальным пяти
  плагинам (gcw, bathys, jira-tempo-mcp, google-workspace, a2a-orchestrator);
  полный набор из пяти каналов — у всех семи плагинов.
