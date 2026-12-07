# libreoffice-live-mcp

[Русская версия](README.ru.md)

An [MCP](https://modelcontextprotocol.io) server that lets an AI agent (Claude Code, Claude Desktop or any MCP client)
**read and edit the documents open in your LibreOffice window — live**. You watch the changes happen in Writer, Calc
or Impress, and keep working in the same window.

- **Your LibreOffice, not a hidden copy.** No headless `soffice`, no scratch files: the agent works in the
  documents you have open.
- **No extra resident process.** LibreOffice is your normal GUI instance; the server (~50 MB) is started by the MCP
  client over stdio and exits with it.
- **No network ports.** LibreOffice listens on a private UNO *pipe* (a Unix socket in `/tmp` owned by you), not on TCP.
  Nothing is reachable from the LAN or from web pages in your browser.
- **Small and readable.** One Python file, ~300 lines, depends only on the official `mcp` SDK and LibreOffice's own
  `uno` module.

## How it works

```text
MCP client ──stdio──▶ libreoffice-live-mcp (Python venv: system python3 + uno, mcp 2.x)
                              │  UNO (urp) over Unix socket /tmp/OSL_PIPE_<uid>_lo_mcp_<user>
                              ▼
            LibreOffice with its window — listens on the pipe however it was started,
            because its profile sets org.openoffice.Setup/Office/ooSetupConnectionURL
```

## Tools

| Tool | What it does |
|---|---|
| `list_documents` | Open documents: index, title, type, URL, modified flag, which one is active |
| `get_document_text` | Document content as text: Writer paragraphs and tables, Calc used range per sheet (TSV), Impress/Draw shape text |
| `run_uno` | Run Python + UNO API code live. Pre-bound: `doc`, `desktop`, `ctx`, `smgr`, `uno`, `props(**kw)`, `docs()`, `dispatch('.uno:Bold')` |
| `open_document` | Open a file, or create a new one: `new:writer` / `new:calc` / `new:impress` / `new:draw` |
| `start_libreoffice` | Start LibreOffice if it is closed and wait for the pipe |

`run_uno` is deliberately generic: modern models know the UNO API well, so one flexible tool replaces dozens of narrow
ones (formatting, styles, tables, formulas, charts, export…). The server instructions tell the agent not to save, close
or overwrite documents unless you ask.

## Requirements

- Linux with LibreOffice and its Python-UNO bridge from the **distribution packages** (e.g. Debian/Ubuntu:
  `apt install libreoffice python3-uno`). Snap/Flatpak builds are not supported: they have their own Python and `/tmp`.
- [uv](https://docs.astral.sh/uv/)
- An MCP client. Tested with Claude Code.

Tested on Kubuntu 26.10, LibreOffice 26.8.2, Python 3.14, mcp 2.3.

## Install

Close LibreOffice completely first: it rewrites its profile on exit.

```sh
git clone https://github.com/BullHunt/libreoffice-live-mcp
cd libreoffice-live-mcp
sh install.sh
```

The installer:

1. creates a venv on `/usr/bin/python3` with `--system-site-packages` (that is where `uno` lives) and installs the
   package into `~/.local/share/libreoffice-live-mcp/venv`;
2. adds `ooSetupConnectionURL = pipe,name=lo_mcp_<user>;urp;StarOffice.ComponentContext` to
   `~/.config/libreoffice/4/user/registrymodifications.xcu` (backup: `registrymodifications.xcu.bak-lo-mcp`);
3. registers the server in Claude Code (`claude mcp add -s user libreoffice …`), or prints a config snippet for
   other clients.

It is idempotent: run it again after a LibreOffice profile reset or to update.

Other MCP clients (Claude Desktop etc.):

```json
{ "mcpServers": { "libreoffice": { "command": "/home/YOU/.local/share/libreoffice-live-mcp/venv/bin/libreoffice-live-mcp" } } }
```

## Check

1. Start LibreOffice → `ls -l /tmp/OSL_PIPE_$(id -u)_lo_mcp_$(id -un)` shows the socket;
   `ss -ltnp | grep soffice` shows nothing (no TCP).
2. `claude mcp list | grep libreoffice` → `✔ Connected`.
3. In a new Claude Code session: *"create a Writer document and write hello in it"*. A window with the text appears.

## Notes

- The "active document" is the window that has focus (`CurrentComponent`). A window opened through UNO may not receive
  focus (e.g. on Wayland), so with several documents open, refer to the one you want by name.
- The pipe name can be overridden with `LO_MCP_PIPE` (set the same name in the profile).

## Security

- The pipe is a Unix socket created by LibreOffice with mode `srwxrwxr-x`: only you (and your primary group) can
  connect. There is no TCP listener and no HTTP endpoint.
- `run_uno` executes arbitrary Python as your user, in the server process. That is no more than an agent with shell
  access can already do, but treat it accordingly: connect this server only to agents you trust with your documents.
- Macros in documents are not involved; the server drives LibreOffice through the UNO API only.

## Uninstall

```sh
claude mcp remove -s user libreoffice
rm -rf ~/.local/share/libreoffice-live-mcp
# with LibreOffice closed, remove the ooSetupConnectionURL line from
# ~/.config/libreoffice/4/user/registrymodifications.xcu (or restore the .bak-lo-mcp copy)
```

## License

[MIT](LICENSE)
