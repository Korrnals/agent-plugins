# agent-plugins — единый хаб плагинов Korrnals

Один маркетплейс для всех интеграций: обёртки для **zcode**, **VS Code** и будущих
harness'ов. Структура — per-integration roots: содержимое каждого харнесса живёт
в своей ветке раскладки, манифесты каждого харнесса лежат по пути, который
фиксирует его контракт.

> **Статус (11.12.2026).** Агенты в `plugins/` — гибридный фронтматтер (ключи zcode + массив `tools` в именовании VS Code); проверки: `python3 tools/validate.py`. Исторический статус cutover:
> **Статус (09.12.2026).** Cutover выполнен (волна `agent-plugins-hub-prep` +
> wave A, 08–09.12.2026): канон обёрток, канонические иконки и все ссылки
> манифестов перенесены в этот хаб; иконки — в `assets/icons/`. Исходные репо
> [Korrnals/zcode-plugins](https://github.com/Korrnals/zcode-plugins) и
> [Korrnals/vscode-plugins](https://github.com/Korrnals/vscode-plugins)
> архивируются — упоминания ниже (снимок источников) исторические.

## Каталог: плагин × интеграция × версия

Версии — по фактическому содержимому исходных репо (main, коммиты от 08.12.2026 19:20Z — parity bump vesma 6.18.0).

| Плагин | zcode | vscode | Примечание |
|---|---|---|---|
| gcw | 0.51.0 | 0.51.0 | паритет; пересобрано из тега v0.51.0 (2026-12-11) |
| vesma | 6.18.0 | 6.18.0 (plugin.json)¹ | в манифесте vscode-маркетплейса не заявлен |
| google-workspace | 0.1.5 | 0.1.5 | vscode-обёртка: креды через `~/.secrets/google-workspace-oauth.env` (GW_CLIENT_ID / GW_CLIENT_SECRET / GW_DISABLED_TOOLS), порты OAuth-callback 3334-3342; токен-кэш `~/.mcp-auth` общий с zcode-харнессом — один вход в браузере покрывает оба |
| bathys | 0.14.3 | 0.14.1 (plugin.json: 0.14.3)² | index vscode отстаёт от обёртки |
| jira-tempo-mcp | 0.8.3 | 0.8.1 (plugin.json: 0.8.3)² | аналогично |
| a2a-orchestrator | — | 1.1.1 (plugin.json)¹ | в zcode-хабе обёртки нет |

¹ Папка обёртки существует, но плагин не заявлен в `.github/plugin/marketplace.json` —
перенесено как есть; решение о публикации — на cutover.
² Сгенерированный index (`.github/plugin/marketplace.json`) не перегенерирован после
parity bump обёрток — перенесено как есть; регенерация — на cutover.

## Установка

### zcode

Settings → Plugin Management → вкладка **Discover** → «**+**» → **Add Plugin
Marketplace** → URL:

```
https://github.com/Korrnals/agent-plugins
```

Затем Personal → Korrnals Community → плагин → Install; настройки —
Plugin Management → плагин → advanced settings.

Контракт zcode: манифест `marketplace.json` находится **в корне репо** — хаб
удовлетворяет этому через корневой `marketplace.json` + плагины в `plugins/`.

### VS Code

Command Palette (`Ctrl+Shift+P`) → **Chat: Open Customizations** → **Plugins** →
**Configure Marketplaces** → **Add Marketplace** → URL:

```
https://github.com/Korrnals/agent-plugins
```

Затем Install у нужного плагина и новый чат.

Контракт VS Code: манифест лежит по фиксированному пути
`.github/plugin/marketplace.json`, `metadata.pluginRoot` → `./vscode/plugins`.

## Раскладка хаба (финальная)

```
agent-plugins/
├── README.md                        # этот каталог
├── marketplace.json                 # манифест zcode — КОНТРАКТ: корень репо
├── plugins/                         # zcode-обёртки (source "./plugins/<name>")
│   ├── gcw/
│   ├── vesma/
│   ├── google-workspace/
│   ├── bathys/
│   └── jira-tempo-mcp/
├── vscode/
│   └── plugins/                     # vscode-обёртки (pluginRoot "./vscode/plugins")
│       ├── gcw/
│       ├── vesma/
│       ├── google-workspace/
│       ├── bathys/
│       ├── jira-tempo-mcp/
│       └── a2a-orchestrator/
└── .github/
    └── plugin/
        └── marketplace.json         # манифест VS Code — путь фиксирован контрактом
```

Манифесты не конфликтуют: `marketplace.json` (корень, zcode) и
`.github/plugin/marketplace.json` (фиксированный путь, VS Code) занимают разные
пути; zcode-плагины в корневом `plugins/` и vscode-плагины в `vscode/plugins/`
не пересекаются.

## Правило паритета версий

Версия плагина = версия продукта (директива владельца, 08.12.2026): при релизе
продукта обёртка поднимает версию синхронно. Прецедент: parity bump vesma 6.18.0
(08.12.2026, коммиты «parity bump - vesma 6.18.0» в обоих исходных репо,
версия синхронизирована с тегом v6.18.0 продукта).

## Правило иконок

Канон иконок — **репо продукта**; обёртки (и хаб) синкают иконки, не редактируют
их самостоятельно. URL'ы иконок и hero-картинок в манифестах перенесены в хаб как
есть и перепривязываются на хаб при cutover (в prep-волне правки иконок не
вносятся).

Канонические иконки (волна 08.12.2026) лежат в `assets/icons/`; карта канона —
`assets/icons/README.md`, URL'ы `icon` корневого манифеста указывают на них.

## Источники (снимок, 08.12.2026)

- `Korrnals/zcode-plugins` main `2069ea3fa9db4ec36b1a6a381099c55e4ffa829f`
  (2026-12-08T19:20:25Z, «chore(plugins): parity bump - vesma 6.18.0 (sync from tag v6.18.0)»)
- `Korrnals/vscode-plugins` main `919c716c89177b44233b03dcf773b894bd99cc94`
  (2026-12-08T19:20:40Z, «chore(plugins): parity bump - vesma 6.18.0»)
