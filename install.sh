#!/bin/sh
# libreoffice-live-mcp installer (current user, no sudo).
# Usage: sh install.sh            — from a clone of the repository
# Env:   LO_MCP_PREFIX (default ~/.local/share/libreoffice-live-mcp)
#        LO_PROFILE     (default ~/.config/libreoffice/4/user)
#        LO_MCP_NO_CLAUDE=1 — do not register in Claude Code, only print the config
set -eu

SRC=$(cd "$(dirname "$0")" && pwd)
DEST="${LO_MCP_PREFIX:-$HOME/.local/share/libreoffice-live-mcp}"
PROFILE="${LO_PROFILE:-$HOME/.config/libreoffice/4/user}"
XCU="$PROFILE/registrymodifications.xcu"
PIPE="lo_mcp_$(id -un)"
SYSPY=/usr/bin/python3

die() { echo "ERROR: $*" >&2; exit 1; }

# 1. Requirements
command -v soffice >/dev/null || die "LibreOffice not found (e.g. apt install libreoffice)"
"$SYSPY" -c 'import uno' 2>/dev/null || die "Python-UNO bridge not found for $SYSPY (e.g. apt install python3-uno)"
command -v uv >/dev/null || die "uv not found: https://docs.astral.sh/uv/"

# 2. LibreOffice must be closed: it rewrites registrymodifications.xcu on exit
if pgrep -x soffice.bin >/dev/null; then die "close LibreOffice completely (incl. Quickstarter) and run again"; fi

# 3. venv on the system Python (it has 'uno') + this package
[ -x "$DEST/venv/bin/python" ] || uv venv -q --python "$SYSPY" --system-site-packages "$DEST/venv"
uv pip install -q --python "$DEST/venv/bin/python" --reinstall-package libreoffice-live-mcp "$SRC"
"$DEST/venv/bin/python" -c 'import uno, libreoffice_live_mcp.server' || die "venv cannot import uno/server"
BIN="$DEST/venv/bin/libreoffice-live-mcp"

# 4. UNO pipe in the LibreOffice profile (idempotent)
mkdir -p "$PROFILE"
ITEM="<item oor:path=\"/org.openoffice.Setup/Office\"><prop oor:name=\"ooSetupConnectionURL\" oor:op=\"fuse\"><value>pipe,name=$PIPE;urp;StarOffice.ComponentContext</value></prop></item>"
if [ ! -f "$XCU" ]; then
  printf '%s\n' '<?xml version="1.0" encoding="UTF-8"?>' \
    '<oor:items xmlns:oor="http://openoffice.org/2001/registry" xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">' \
    "$ITEM" '</oor:items>' > "$XCU"
elif grep -q 'ooSetupConnectionURL' "$XCU"; then
  grep -q "pipe,name=$PIPE;" "$XCU" || die "$XCU already has a different ooSetupConnectionURL — fix it manually"
else
  cp -p "$XCU" "$XCU.bak-lo-mcp"
  ITEM="$ITEM" "$SYSPY" -c '
import os, sys
p = sys.argv[1]; s = open(p, encoding="utf-8").read()
i = s.rindex("</oor:items>")
open(p, "w", encoding="utf-8").write(s[:i] + os.environ["ITEM"] + "\n" + s[i:])' "$XCU"
fi

# 5. Register with the MCP client
if [ -z "${LO_MCP_NO_CLAUDE:-}" ] && command -v claude >/dev/null; then
  claude mcp remove -s user libreoffice >/dev/null 2>&1 || true
  claude mcp add -s user libreoffice -- "$BIN"
  echo "Registered in Claude Code as 'libreoffice' (user scope)."
else
  echo "Add to your MCP client config:"
  echo "  {\"mcpServers\": {\"libreoffice\": {\"command\": \"$BIN\"}}}"
fi

echo "Done. Start LibreOffice; the pipe is /tmp/OSL_PIPE_$(id -u)_$PIPE"
