# libreoffice-live-mcp

[English version](README.md)

[MCP](https://modelcontextprotocol.io)-сервер, через который ИИ-агент (Claude Code, Claude Desktop или любой MCP-клиент)
**читает и правит документы, открытые в окне твоего LibreOffice, — вживую**. Изменения видны сразу в Writer, Calc
или Impress, и работать можно в том же окне.

- **Твой LibreOffice, а не скрытая копия.** Нет headless `soffice` и временных файлов: агент работает с открытыми
  документами.
- **Нет постоянного лишнего процесса.** LibreOffice — обычный, с окном; сервер (~50 МБ) запускает MCP-клиент по stdio,
  и он завершается вместе с клиентом.
- **Нет сетевых портов.** LibreOffice слушает приватный канал UNO (unix-сокет в `/tmp`, владелец — ты), а не TCP.
  Ни из локальной сети, ни со страниц в браузере до него не достучаться.
- **Маленький и читаемый.** Один файл на Python, ~300 строк; зависимости — официальный `mcp` SDK и модуль `uno`
  самого LibreOffice.

## Как устроено

```text
MCP-клиент ──stdio──▶ libreoffice-live-mcp (venv: системный python3 + uno, mcp 2.x)
                              │  UNO (urp) через unix-сокет /tmp/OSL_PIPE_<uid>_lo_mcp_<user>
                              ▼
            LibreOffice с окном — слушает канал при любом способе запуска,
            т.к. в профиле задан org.openoffice.Setup/Office/ooSetupConnectionURL
```

## Инструменты

| Инструмент | Что делает |
|---|---|
| `list_documents` | Открытые документы: индекс, заголовок, тип, URL, изменён ли, какой активный |
| `get_document_text` | Текст документа: Writer — абзацы и таблицы, Calc — занятая область листов (TSV), Impress/Draw — текст фигур |
| `run_uno` | Выполнить Python + UNO API вживую. Доступны: `doc`, `desktop`, `ctx`, `smgr`, `uno`, `props(**kw)`, `docs()`, `dispatch('.uno:Bold')` |
| `open_document` | Открыть файл или создать новый: `new:writer` / `new:calc` / `new:impress` / `new:draw` |
| `start_libreoffice` | Запустить LibreOffice, если закрыт, и дождаться канала |

`run_uno` сделан универсальным намеренно: современные модели хорошо знают UNO API, и один гибкий инструмент заменяет
десятки узких (форматирование, стили, таблицы, формулы, диаграммы, экспорт…). Инструкция сервера запрещает агенту
сохранять, закрывать и перезаписывать документы без твоей просьбы.

## Требования

- Linux, LibreOffice и мост Python-UNO из **пакетов дистрибутива** (Debian/Ubuntu: `apt install libreoffice python3-uno`).
  Snap/Flatpak не поддерживаются: у них свой Python и свой `/tmp`.
- [uv](https://docs.astral.sh/uv/)
- MCP-клиент. Проверено с Claude Code.

Проверено: Kubuntu 26.10, LibreOffice 26.8.2, Python 3.14, mcp 2.3.

## Установка

Сначала полностью закрой LibreOffice: при выходе он перезаписывает профиль.

```sh
git clone https://github.com/BullHunt/libreoffice-live-mcp
cd libreoffice-live-mcp
sh install.sh
```

Установщик:

1. создаёт venv на `/usr/bin/python3` с `--system-site-packages` (там лежит `uno`) и ставит пакет в
   `~/.local/share/libreoffice-live-mcp/venv`;
2. добавляет `ooSetupConnectionURL = pipe,name=lo_mcp_<user>;urp;StarOffice.ComponentContext` в
   `~/.config/libreoffice/4/user/registrymodifications.xcu` (резервная копия — `registrymodifications.xcu.bak-lo-mcp`);
3. регистрирует сервер в Claude Code (`claude mcp add -s user libreoffice …`) или печатает конфиг для других клиентов.

Повторный запуск безопасен: так же обновляется сервер и восстанавливается настройка после сброса профиля LibreOffice.

Другие MCP-клиенты (Claude Desktop и т.п.):

```json
{ "mcpServers": { "libreoffice": { "command": "/home/YOU/.local/share/libreoffice-live-mcp/venv/bin/libreoffice-live-mcp" } } }
```

## Проверка

1. Запусти LibreOffice → `ls -l /tmp/OSL_PIPE_$(id -u)_lo_mcp_$(id -un)` — сокет есть; `ss -ltnp | grep soffice` — пусто
   (TCP нет).
2. `claude mcp list | grep libreoffice` → `✔ Connected`.
3. В новой сессии Claude Code: «создай документ Writer и напиши в нём привет» — появится окно с текстом.

## Особенности

- «Активный документ» — окно с фокусом (`CurrentComponent`). Окно, открытое через UNO, может не получить фокус
  (например, на Wayland), поэтому при нескольких открытых документах называй нужный по имени.
- Имя канала можно переопределить переменной `LO_MCP_PIPE` (и задать то же имя в профиле).

## Безопасность

- Канал — unix-сокет, который LibreOffice создаёт с правами `srwxrwxr-x`: подключиться можешь только ты (и твоя
  основная группа). TCP-слушателей и HTTP нет.
- `run_uno` выполняет произвольный Python от твоего имени в процессе сервера. Это не больше, чем уже может агент с
  доступом к shell, но подключай сервер только к агентам, которым доверяешь свои документы.
- Макросы в документах не участвуют: сервер управляет LibreOffice только через UNO API.

## Удаление

```sh
claude mcp remove -s user libreoffice
rm -rf ~/.local/share/libreoffice-live-mcp
# при закрытом LibreOffice удалить строку с ooSetupConnectionURL из
# ~/.config/libreoffice/4/user/registrymodifications.xcu (или вернуть копию .bak-lo-mcp)
```

## Лицензия

[MIT](LICENSE)
