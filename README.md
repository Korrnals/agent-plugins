# agent-plugins — единый хаб плагинов Korrnals

Один маркетплейс для всех интеграций: per-channel инстансы для **zcode** и
**VS Code** (спека v2) плюс деплой-обёртки VS Code-линии. Манифесты каждого
канала лежат по пути, который фиксирует его контракт.

Проверки раскладки и манифестов: `python3 tools/validate.py`.

## Каталог: плагин × версия

Версии — фактические, из манифестов; проверены по всем шести носителям:
zcode-инстанс (`.zcode-plugin/plugin.json`), vscode-инстанс (`plugin.json`),
обёртка (`vscode/plugins/<name>/plugin.json`), оба манифеста маркетплейсов
(корневой `marketplace.json` и `.github/plugin/marketplace.json`) и — где
канал присутствует — pi-инстанс (`pi/package.json`) и hermes-инстанс
(`hermes/plugin.json`). Все семь плагинов — в паритете.

| Плагин | Версия | Примечание |
|---|---|---|
| gcw | 0.52.0 | |
| vesma | 6.22.0 | |
| bathys | 0.15.0 | |
| jira-tempo-mcp | 0.9.0 | |
| google-workspace | 0.1.5 | OAuth-креды: zcode — Configuration плагина (sensitive), VS Code — env-file `~/.secrets/google-workspace-oauth.env`; callback-порты 3334–3342; токен-кэш `~/.mcp-auth` общий для обоих каналов |
| a2a-orchestrator | 1.2.0 | |
| sculta | 0.4.7 | тонкая обёртка над upstream npm `sculta-3d` (upstream логотипа не имеет) |

## Раскладка (спека v2)

```
agent-plugins/
├── README.md
├── marketplace.json                 # манифест zcode — КОНТРАКТ: корень репо; source → ./plugins/<name>/zcode
├── plugins/                         # per-channel инстансы (спека v2 §3)
│   └── <name>/
│       ├── zcode/                   # zcode-инстанс: .zcode-plugin/plugin.json, agents/, commands/, skills/, mcp/
│       ├── vscode/                  # vscode-инстанс: plugin.json, com.github.copilot/, skills/, mcp/
│       ├── pi/                      # pi-канал (npm-форма): package.json с ключом `pi`, skills/, mcp.json-reference
│       └── hermes/                  # hermes-канал (portable Agent Plugins 1.0): plugin.json, skills/, mcp.json
├── vscode/
│   └── plugins/                     # деплой-обёртки VS Code-линии
│       └── <name>/                  #   plugin.json, agents/, skills/, com.github.copilot/, ...
├── .github/
│   └── plugin/
│       └── marketplace.json         # манифест VS Code — читается биндингом как источник установки
├── assets/
│   ├── icons/                       # канон иконок; карта — assets/icons/README.md
│   └── heroes/                      # 5 hero-файлов; на них — heroImage корневого манифеста
└── tools/
    └── validate.py                  # гейт раскладки, манифестов, паритета и нейтральности
```

- **`plugins/<name>/{zcode,vscode,pi,hermes}`** — per-channel инстансы
  (реестр каналов закрытый: {zcode, vscode, pi, hermes}; директива владельца
  15.12 — у каждого канала свой изолированный каталог, без общих корней,
  симлинков и переиспользования раскладки; побайтно идентичное содержимое
  копий допустимо, общие пути — никогда). Каждый канал держит только свои
  артефакты (whitelist проверяет гейт), юзер-доки — `README.md` внутри
  каждого инстанса.
- **`vscode/plugins/<name>/`** — деплой-обёртки VS Code-линии; версии и
  роли зеркалят vscode-инстансы, путь закреплён за `pluginRoot` биндинга.
- **`.github/plugin/marketplace.json`** — маркет-биндинг VS Code: биндинг
  читает его как источник установки (`metadata.pluginRoot` → `./vscode/plugins`).
- **`marketplace.json`** (корень) — контракт zcode: манифест маркетплейса
  в корне репо, `source` каждого плагина → его zcode-инстанс.
- Каталог `canon/` из спеки v2 **отложен**; документация живёт per-instance —
  в инстансах и обёртках.

Манифесты не конфликтуют: корневой `marketplace.json` (zcode) и
`.github/plugin/marketplace.json` (VS Code) занимают разные пути; инстансы
в `plugins/` и обёртки в `vscode/plugins/` не пересекаются.

## Установка

### zcode

Settings → Plugin Management → вкладка **Discover** → «**+**» → **Add Plugin
Marketplace** → URL:

```
https://github.com/Korrnals/agent-plugins
```

Затем Personal → Korrnals Community → плагин → Install; настройки —
Plugin Management → плагин → advanced settings.

### VS Code

Command Palette (`Ctrl+Shift+P`) → **Chat: Open Customizations** → **Plugins** →
**Configure Marketplaces** → **Add Marketplace** → URL:

```
https://github.com/Korrnals/agent-plugins
```

Затем Install у нужного плагина и новый чат.

## Установка на Pi и Hermes

Каналы присутствуют у двух плагинов (skills+MCP, без агентов): **sculta** и
**vesma**; детали — в `README.md` внутри каждого инстанса.

### Pi (npm-форма — основной путь)

После публикации org `@korrnals` на npm (publish — отдельный акт, вне хаба):

```
pi install npm:@korrnals/<plugin>@<версия>     # versioned specs = pinned
```

MVP-путь из клона хаба (пока org не готова): `pi install ./plugins/<name>/pi`.
Pi-пакет не умеет объявлять MCP-серверы — `mcp.json` в инстансе это
**reference-артефакт** в pi-нативной форме: блок `mcpServers` мержится в
`~/.pi/agent/mcp.json` вручную (для vesma — с пересчётом пути к
`mcp/vesma-connector.sh` на установленный каталог пакета, см. `pi list`).
Обновление — `pi update --extensions`; пакеты только со скиллами (без
extensions) **не показываются** в UI «Extension Updates» — версию поднимаем в
манифесте, обновление запускаем командой явно.

### Hermes (прямая git-дистрибуция — основной путь)

Subdirectory-инсталл поддержан самим Hermes («A subdirectory install
(`owner/repo/path/to/plugin`) downloads only that folder's files»):

```
hermes plugins install Korrnals/agent-plugins/plugins/<name>/hermes
hermes plugins enable <name>
```

Local-dir-формы у `install` нет; локально — копия каталога в
`~/.hermes/plugins/<name>/` + `hermes plugins enable <name>` (self-cloned
трекается через `hermes plugins adopt`; headless-проверка дерева —
`hermes plugins validate <path>` / `hermes plugins doctor <path> --ci`).
Корневой `mcp.json` портативного пакета грузится сам при enable (stdio;
имена серверов сохраняются → `mcp__<server>__<tool>`). Инстанс честно несёт
только то, что канал умеет: **без `agents/` и `commands/`** — у portable-адаптера
Hermes их эквивалентов нет, гейт валидатора считает их ошибкой. Секреты в
портативном `mcp.json` запрещены доками Hermes: только `${NAME}`-passthrough
(unset — запись отсутствует), гейт валидатора — fail-closed.

## Правило паритета версий

Версия плагина = версия продукта (директива владельца, 08.12.2026): при релизе
продукта все носители обёртки поднимают версию синхронно. Текущее состояние —
таблица выше: все семь плагинов в паритете по инстансам, обёрткам и обоим
манифестам маркетплейсов.

## Правило иконок

Канон иконок — **репо продукта**; обёртки (и хаб) синкают иконки, не редактируют
их самостоятельно. Канонические иконки лежат в `assets/icons/`; карта канона —
`assets/icons/README.md`; поля `icon` корневого манифеста указывают на эти файлы.

## Гейт

```
python3 tools/validate.py
```

Проверяет: раскладку инстансов (whitelist артефаков, spec v2 §3), реестр
каналов {zcode, vscode, pi, hermes}, pi-манифесты (npm-форма @korrnals,
keyword pi-package, files-покрытие) и pi-грамматику агентов, hermes-честность
(agents//commands/ = ошибка) и секреты в mcp.json, изоляцию каналов (без
симлинков и межканальных ссылок в манифестах), манифесты и пути в них,
паритет версий по всем носителям, паритет ролей между каналами, grammar
purity и нейтральность манифестов. Гейт обязан оставаться зелёным.

## История (снимок до cutover, 08.12.2026)

Хаб собран из содержимого исходных репо (канон обёрток, иконки, ссылки
манифестов); репо архивированы, упоминания — исторические:

- `Korrnals/zcode-plugins` main `2069ea3fa9db4ec36b1a6a381099c55e4ffa829f`
  (2026-12-08T19:20:25Z)
- `Korrnals/vscode-plugins` main `919c716c89177b44233b03dcf773b894bd99cc94`
  (2026-12-08T19:20:40Z)
