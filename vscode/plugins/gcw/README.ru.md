<div align="center">

<img src="assets/icons/gcw.svg" width="96" alt="GCW — General Coding Workflow"/>

# GCW — General Coding Workflow

Полноценная IT-команда внутри VS Code Copilot: 51 агентов-специалистов и 136 скиллов рабочих процессов в одном плагине.

`v0.51.0` · MIT · [Korrnals](https://github.com/Korrnals)

Агенты: 51 · Скиллы: 136 · Слэш-скиллы: 9

</div>

GCW (General Coding Workflow) — инженерная команда в виде файловой
конфигурации агентов: диспетчер-точка входа плюс senior-специалисты по бэкенду,
фронтенду, тестированию, безопасности, эксплуатации, данным, продукту, дизайну,
исследованиям и документации — с общей библиотекой workflow-скиллов. Плагин
собирается из канонического репозитория GCW.

## Установка

1. Откройте **VS Code**.
2. Command Palette (`Ctrl+Shift+P`) → **Chat: Open Customizations** → **Plugins**.
3. **Configure Marketplaces** → **Add Marketplace** → добавьте:
   `https://github.com/Korrnals/vscode-plugins`
4. Найдите **gcw** в списке маркетплейса → **Install**.
5. Откройте свежую сессию чата: агенты появятся в пикере как `GCW: …`.

## Состав

| Тип | Кол-во | Примечание |
|---|---|---|
| Агенты (`agents/`) | 51 | кастомные агенты Copilot (файлы `gcw-*`); диспетчер — `gcw-concierge` |
| Скиллы (`skills/`) | 136 | 127 workflow-скиллов, которые агенты применяют по имени, и 9 слэш-скиллов (ниже); каждый — `<name>/SKILL.md`, дедуп по имени |

Точка входа — **GCW: Chief of Staff** (`gcw-concierge`): опишите задачу обычным
текстом, он направит нужному senior'у — как subagent-вызов или как
рекомендацию без вызова.

## Слэш-скиллы

| Скилл | Назначение |
|---|---|
| `/gcw:gcw-checkpoint` | Save a checkpoint of the current project and session state without ending the session. |
| `/gcw:gcw-docs` | Run the documentation workflow for the requested target and report what changed, why, how to verify it, and the risks. |
| `/gcw:gcw-execute` | Execute a concrete implementation task through the GCW executor workflow and report Focus / Output / Next. |
| `/gcw:gcw-handoff` | Prepare execution-ready handoff context for the next session or developer. |
| `/gcw:gcw-research` | Run a focused research workflow on a topic and return evidence-backed findings with assumptions and confidence. |
| `/gcw:gcw-review` | Run the GCW code-review workflow for the current changes — security, architecture, quality, performance and tests. |
| `/gcw:gcw-session-start` | Run the session bootstrap and return a compact project status brief. |
| `/gcw:gcw-tasks` | Operate the engineering backlog through the Task Manager — status, list, create, update, close or drop tasks. |
| `/gcw:gcw-troubleshoot` | Run hypothesis-driven troubleshooting for a problem and return the likely root cause and remediation steps. |

Это workflow GCW, которые в других харнессах едут файлами промптов. VS Code
запускает файлы промптов только в Local-сессиях и помечает харнесс Local как
устаревший — вывод планируется в феврале 2027 года, — поэтому плагин везёт их
скиллами. В плагине VS Code добавляет скиллу префикс с именем плагина: наберите
`/gcw:` в поле чата, выберите скилл и допишите аргументы после имени. Каждый
скилл с `user-invocable: true` (значение по умолчанию, если ключа нет) попадает
в то же меню.

## Сосуществование с плоской установкой

GCW можно установить и плоско — файлами в пользовательском профиле. VS Code
просматривает личные файлы раньше файлов плагинов и держит первое совпадение,
поэтому одноимённая плоская копия молча заслоняет копию из плагина:

| Тип | Плоская копия | Столкновение по |
|---|---|---|
| Скиллы | `~/.copilot/skills/<name>/` | `name` из `SKILL.md` |
| Агенты | `~/.copilot/agents/<stem>.agent.md` | отображаемому имени — в списке будут обе копии |

Чтобы перевести машину с плоской установки на плагин:

1. Сделайте резервную копию `~/.copilot/agents`, `~/.copilot/skills` и `~/.copilot/prompts`.
2. Удалите плоские копии **по имени**: агенты GCW, скиллы из списка `skills/`
   этого плагина и файлы промптов `gcw-*.prompt.md` (они работают только в
   Local-сессиях — плагин везёт эти workflow скиллами). Не опустошайте каталоги
   целиком — там могут лежать агенты и скиллы, не относящиеся к GCW.
3. `~/.copilot/instructions/` не трогайте: файлы инструкций с плагином не приходят.

Точные команды — в репозитории GCW, `docs/ru/vscode_plugin_integration.md`
(английская версия — в `docs/en/`).

## Необязательные MCP-зависимости

Плагин не объявляет ни одного MCP-сервера. Часть агентов перечисляет
инструменты серверов, которые есть только там, где они настроены;
недоступный инструмент игнорируется.

| Сервер | Кто использует | Без него |
|---|---|---|
| `vesma/*` | большинство агентов — слой общей памяти | нет постоянной памяти между сессиями |
| `a2a-orchestrator/*` | оркестраторы и специалисты — маршрутизация агент-агент | передавайте задачи в чате руками |
| `blender/*` | 3D Animator и 3D Artist | 3D-задачи недоступны |

## Обновление

Плагин пересобирается из канонического репозитория GCW; его версия следует за
версией релиза GCW. После обновления маркетплейс-репо обновите плагин в VS
Code: **Chat: Update Plugins**.

## Примечания

- Ни один агент не закрепляет модель: каждый берёт модель, выбранную в пикере.
- Frontmatter агентов содержит только ключи, документированные VS Code для кастомных агентов.
- Файлы инструкций (`.instructions.md`) в плагин не входят: у используемого
  формата плагина нет документированного способа везти правила. Агенты ссылаются
  на некоторые из этих правил по имени; без них агент опирается на собственное
  тело и скиллы.

## Лицензия

MIT — см. [LICENSE](LICENSE). Сторонние источники и тексты лицензий, из
которых дистиллированы design-скиллы:
[docs/en/third-party-credits.md](docs/en/third-party-credits.md).
