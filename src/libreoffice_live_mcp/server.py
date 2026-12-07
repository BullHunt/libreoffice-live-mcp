"""libreoffice-live-mcp: an MCP server that drives the user's own (GUI) LibreOffice over a private UNO pipe.

LibreOffice listens on the pipe because its user profile sets
org.openoffice.Setup/Office/ooSetupConnectionURL = pipe,name=lo_mcp_<user>;urp;StarOffice.ComponentContext
(install.sh adds it). No TCP ports and no extra resident process: this server lives only while the
MCP client runs it (stdio).
"""

import contextlib
import functools
import getpass
import io
import os
import shutil
import subprocess
import time
import traceback

import uno
from com.sun.star.beans import PropertyValue
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

PIPE = os.environ.get("LO_MCP_PIPE") or f"lo_mcp_{getpass.getuser()}"
CONNECT = f"uno:pipe,name={PIPE};urp;StarOffice.ComponentContext"

mcp = MCPServer(
    "libreoffice",
    instructions=(
        "Controls the user's running LibreOffice (the windows they see). "
        "Start with list_documents; read with get_document_text; do any edit with run_uno "
        "(Python + UNO API, executes live in the open document, the user sees changes immediately). "
        "Do not save/close/overwrite documents unless the user asked. "
        "If LibreOffice is not running, call start_libreoffice."
    ),
)

_ctx = None


def _tool(fn):
    """Register a tool; report any failure to the agent as a readable ToolError.
    (MCP SDK 2.x hides the text of other exceptions from the client.)"""

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except ToolError:
            raise
        except Exception as e:
            raise ToolError(f"{type(e).__name__}: {e}") from e

    return mcp.tool()(wrapper)


def _connect():
    global _ctx
    if _ctx is not None:
        try:
            _ctx.ServiceManager.createInstanceWithContext("com.sun.star.frame.Desktop", _ctx)
            return _ctx
        except Exception:
            _ctx = None
    local = uno.getComponentContext()
    resolver = local.ServiceManager.createInstanceWithContext(
        "com.sun.star.bridge.UnoUrlResolver", local
    )
    try:
        _ctx = resolver.resolve(CONNECT)
    except Exception as e:
        raise ToolError(
            f"LibreOffice is not running or is not listening on UNO pipe '{PIPE}'. "
            f"Call start_libreoffice or open LibreOffice. ({e})"
        ) from None
    return _ctx


def _desktop():
    ctx = _connect()
    return ctx.ServiceManager.createInstanceWithContext("com.sun.star.frame.Desktop", ctx)


def _kind(doc):
    for svc, name in (
        ("com.sun.star.text.TextDocument", "writer"),
        ("com.sun.star.sheet.SpreadsheetDocument", "calc"),
        ("com.sun.star.presentation.PresentationDocument", "impress"),
        ("com.sun.star.drawing.DrawingDocument", "draw"),
        ("com.sun.star.formula.FormulaProperties", "math"),
    ):
        try:
            if doc.supportsService(svc):
                return name
        except Exception:
            pass
    return "other"


def _is_doc(d):
    # Filters out the Start Center and other non-document components.
    try:
        return bool(d) and d.supportsService("com.sun.star.document.OfficeDocument")
    except Exception:
        return False


def _docs():
    out = []
    enum = _desktop().Components.createEnumeration()
    while enum.hasMoreElements():
        d = enum.nextElement()
        if _is_doc(d):
            out.append(d)
    return out


def _title(d):
    try:
        return d.Title
    except Exception:
        return d.getURL() or "(untitled)"


def _pick(doc: str | None):
    docs = _docs()
    if not docs:
        raise ToolError("No documents are open.")
    if doc in (None, ""):
        cur = _desktop().CurrentComponent
        if _is_doc(cur):
            return cur
        return docs[0]
    if doc.isdigit() and int(doc) < len(docs):
        return docs[int(doc)]
    low = doc.lower()
    for d in docs:
        if low in _title(d).lower() or low in (d.getURL() or "").lower():
            return d
    raise ToolError(f"Document '{doc}' not found. Open: {[_title(d) for d in docs]}")


def _props(**kw):
    out = []
    for k, v in kw.items():
        p = PropertyValue()
        p.Name, p.Value = k, v
        out.append(p)
    return tuple(out)


def _col(n: int) -> str:
    s = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


@_tool
def list_documents() -> list[dict]:
    """List documents open in LibreOffice: index, title, type, file URL, modified flag, active."""
    cur = _desktop().CurrentComponent
    res = []
    for i, d in enumerate(_docs()):
        res.append(
            {
                "index": i,
                "title": _title(d),
                "type": _kind(d),
                "url": d.getURL(),
                "modified": bool(getattr(d, "Modified", False)),
                "active": cur is not None and d == cur,
            }
        )
    return res


@_tool
def get_document_text(doc: str | None = None, max_chars: int = 50000) -> str:
    """Read the content of an open document as text.
    doc: index or part of title/URL (default: active document).
    Writer: paragraphs (tables as tab-separated rows). Calc: used range of each sheet as TSV.
    Impress/Draw: text of shapes per slide."""
    d = _pick(doc)
    k = _kind(d)
    parts = [f"# {_title(d)} [{k}]"]
    if k == "writer":
        en = d.Text.createEnumeration()
        n = 0
        while en.hasMoreElements():
            el = en.nextElement()
            if el.supportsService("com.sun.star.text.TextTable"):
                parts.append(f"[table {el.Name}]")
                for row in el.getDataArray():
                    parts.append("\t".join(str(c) for c in row))
            else:
                parts.append(f"[{n}] {el.getString()}")
            n += 1
    elif k == "calc":
        for sh in d.Sheets:
            cur = sh.createCursor()
            cur.gotoEndOfUsedArea(False)
            rows, cols = cur.RangeAddress.EndRow, cur.RangeAddress.EndColumn
            parts.append(f"## Sheet '{sh.Name}' (A1:{_col(cols)}{rows + 1})")
            if rows > 2000:
                rows = 2000
                parts.append("(truncated to 2000 rows)")
            rng = sh.getCellRangeByPosition(0, 0, cols, rows)
            for r in rng.getDataArray():
                parts.append("\t".join("" if c is None else str(c) for c in r))
    elif k in ("impress", "draw"):
        for i in range(d.DrawPages.Count):
            pg = d.DrawPages.getByIndex(i)
            parts.append(f"## Slide {i + 1}")
            for j in range(pg.Count):
                sh = pg.getByIndex(j)
                if hasattr(sh, "getString") and sh.getString().strip():
                    parts.append(f"[{j}] {sh.getString()}")
    else:
        parts.append("(text extraction not supported for this type — use run_uno)")
    text = "\n".join(parts)
    return text if len(text) <= max_chars else text[:max_chars] + "\n…(truncated)"


@_tool
def run_uno(code: str, doc: str | None = None) -> str:
    """Execute Python code against the live LibreOffice via UNO. Changes appear in the user's window.
    Available names: ctx, smgr, desktop, doc (picked document, may be None), uno, props(**kw) ->
    tuple of PropertyValue, docs() -> list of open documents, dispatch(cmd, **args) -> runs a .uno:
    command on doc's frame (e.g. dispatch('.uno:Bold')).
    Use print() for output; or assign `result`. Saving: doc.store() / doc.storeToURL(url, props(...)).
    doc: index or part of title/URL (default: active document)."""
    ctx = _connect()
    desktop = _desktop()
    if doc in (None, ""):
        try:
            d = _pick(None)
        except ToolError:
            d = None  # no documents open: code may still use desktop, e.g. to create one
    else:
        d = _pick(doc)

    def dispatch(cmd, **args):
        helper = ctx.ServiceManager.createInstanceWithContext(
            "com.sun.star.frame.DispatchHelper", ctx
        )
        frame = d.CurrentController.Frame if d is not None else desktop.Frames.getByIndex(0)
        return helper.executeDispatch(frame, cmd, "", 0, _props(**args))

    env = {
        "ctx": ctx,
        "smgr": ctx.ServiceManager,
        "desktop": desktop,
        "doc": d,
        "uno": uno,
        "props": _props,
        "docs": _docs,
        "dispatch": dispatch,
    }
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            exec(compile(code, "<run_uno>", "exec"), env)
    except Exception:
        raise ToolError(buf.getvalue() + "\n" + traceback.format_exc(limit=5)) from None
    out = buf.getvalue()
    if "result" in env:
        out += ("\n" if out else "") + repr(env["result"])
    return out or "ok"


@_tool
def open_document(path: str) -> str:
    """Open a file (or create new: 'new:writer' | 'new:calc' | 'new:impress' | 'new:draw')
    in the user's LibreOffice window."""
    desk = _desktop()
    if path.startswith("new:"):
        url = "private:factory/" + {
            "writer": "swriter",
            "calc": "scalc",
            "impress": "simpress",
            "draw": "sdraw",
        }[path[4:]]
    else:
        url = uno.systemPathToFileUrl(os.path.abspath(os.path.expanduser(path)))
    d = desk.loadComponentFromURL(url, "_blank", 0, ())
    return f"opened: {_title(d)}"


@_tool
def start_libreoffice() -> str:
    """Start LibreOffice (normal window, Start Center) if it is not running, and wait for the UNO pipe."""
    try:
        _connect()
        return "LibreOffice is already running and reachable."
    except ToolError:
        pass
    exe = shutil.which("libreoffice") or shutil.which("soffice")
    if not exe:
        return "LibreOffice executable not found in PATH."
    subprocess.Popen(
        [exe],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    for _ in range(60):
        time.sleep(0.5)
        try:
            _connect()
            return "LibreOffice started."
        except ToolError:
            continue
    return (
        "LibreOffice started, but the UNO pipe did not answer within 30 s — "
        "check ooSetupConnectionURL in the LibreOffice profile (see README)."
    )


def main():
    mcp.run()


if __name__ == "__main__":
    main()
