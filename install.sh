#!/usr/bin/env bash
# Installs (or upgrades in place) the MCP gateway for the current user. No root needed.
#
#   ./install.sh                                   asks what this computer is (standalone / hub / device)
#   ./install.sh --role standalone [--name NAME]   this computer is the gateway AND the computer it controls
#   ./install.sh --role hub [--name NAME]          an always-on computer that fronts your other computers
#   ./install.sh --role node --hub URL --code CODE a computer controlled through a hub (URL + code: `mcp-gateway pair`)
#   ./install.sh --yes                             no questions (closes and reopens Claude Desktop without asking!)
#   ./install.sh --uninstall [--dry-run] [--yes] [--keep-data]
# If gortex is installed it is offered as a backend (question, default no; never with --yes).
# More: --url URL  --no-desktop  --no-funnel  --no-open-terminal  --no-backends
# Running it again upgrades in place and keeps trust, OAuth clients and the signing key (backed up first,
# restored automatically if the upgrade fails). Full log: ~/.mcp-gateway/logs/install-<time>.log
set -uo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEFAULT_HOME="$HOME/.mcp-gateway"
HOME_DIR="${MCPGW_HOME:-$DEFAULT_HOME}"
UPSTREAM="${MCPGW_UPSTREAM:-https://github.com/hoophq/mcpproxy}"   # MCPGW_UPSTREAM: local clone (offline)
UPSTREAM_COMMIT=5566d29d02165158a57164ff8c3c23dd895355cc
DCG_VERSION=v0.17.0
# One version for the whole system: the VERSION file (releases are tags vX.Y.Z; docs/UPDATES.md).
VERSION=$(tr -d ' \n\r' < "$REPO_DIR/VERSION" 2>/dev/null || true)
[ -n "$VERSION" ] || VERSION=0.0.0-dev
GO_LDFLAGS="-X github.com/hoophq/mcpproxy/gateway.Version=$VERSION"
# A release archive ships its gateway prebuilt (bin/mcpproxyd next to this script): nothing to build.
if [ -z "${MCPGW_PROXYD:-}" ] && [ -x "$REPO_DIR/bin/mcpproxyd" ]; then MCPGW_PROXYD="$REPO_DIR/bin/mcpproxyd"; fi
NAME=""; URL=""; ROLE=""; HUB=""; CODE=""; BACKENDS=1; YES=0; DESKTOP=1; FUNNEL=1; OPENTERM=1
while [ $# -gt 0 ]; do
  case "$1" in
    --name) NAME="${2:-}"; shift 2;;
    --url) URL="${2:-}"; shift 2;;
    --role) ROLE="${2:-}"; shift 2;;
    --hub) HUB="${2:-}"; shift 2;;
    --code) CODE="${2:-}"; shift 2;;
    --no-backends) BACKENDS=0; shift;;
    --yes|-y) YES=1; shift;;
    --uninstall) shift; exec "$HOME_DIR/bin/mcp-gateway" uninstall "$@";;
    --no-desktop) DESKTOP=0; shift;;
    --no-funnel) FUNNEL=0; shift;;
    --no-open-terminal) OPENTERM=0; shift;;
    -h|--help) sed -n 2,14p "$0"; exit 0;;
    *) echo "unknown option: $1   (see: ./install.sh --help)"; exit 1;;
  esac
done
case "$ROLE" in ""|standalone|hub|node) ;; *) echo "--role must be standalone, hub or node"; exit 1;; esac
if [ "$ROLE" = node ] && { [ -z "$HUB" ] || [ -z "$CODE" ]; }; then
  echo "--role node needs --hub URL --code CODE (on the hub run: mcp-gateway pair)"; exit 1
fi
[ -n "$HUB" ] && [ -z "$ROLE" ] && ROLE=node

# Only the default home gets services and the ~/.local/bin link. A test home (MCPGW_HOME=elsewhere) never
# touches the real units or CLI link, so it cannot hijack a running install.
SERVICES=1; [ "$HOME_DIR" = "$DEFAULT_HOME" ] || SERVICES=0

mkdir -p "$HOME_DIR/logs" && chmod 700 "$HOME_DIR"
LOG="$HOME_DIR/logs/install-$(date +%Y%m%d-%H%M%S).log"
: > "$LOG"; chmod 600 "$LOG"
CLI="$HOME_DIR/bin/mcp-gateway"
export MCPGW_HOME="$HOME_DIR"
TOTAL=8; N=0
BACKUP=""
TMPD=$(mktemp -d /tmp/w11c-sandbox.XXXXXX)
cleanup_tmp() { findmnt "$TMPD" >/dev/null 2>&1 || rm -rf "$TMPD"; }
trap cleanup_tmp EXIT

say() { printf '%s\n' "$*"; }
log() { printf '%s\n' "$*" >> "$LOG"; }
ask() { # ask "question" -> 0 for yes
  [ "$YES" = 1 ] && return 0
  [ -r /dev/tty ] || return 1
  printf '%s [y/N] ' "$1" > /dev/tty; read -r a < /dev/tty; case "$a" in y|Y|yes) return 0;; *) return 1;; esac
}

restore_backup() {
  [ -n "$BACKUP" ] && [ -d "$BACKUP" ] || return 0
  for f in "$BACKUP"/*; do
    [ -e "$f" ] || continue
    b=$(basename "$f"); dest="$HOME_DIR/$b"
    [ "$b" = mcpproxyd ] && dest="$HOME_DIR/bin/mcpproxyd"
    # copy + rename: works even while the binary runs ("Text file busy") and never leaves a torn file
    { cp -p "$f" "$dest.restore" && mv -f "$dest.restore" "$dest"; } || echo "could not restore $dest from $f" >&2
  done
  if [ "$SERVICES" = 1 ]; then systemctl --user restart mcp-gateway.service >> "$LOG" 2>&1 || true; fi
}

fail() { # fail "what failed" "the one command that fixes it"
  echo "FAILED"
  restore_backup
  say ""
  say "Install stopped: $1"
  [ -n "${2:-}" ] && say "Fix:  $2"
  [ -n "$BACKUP" ] && say "Your previous install was restored from $BACKUP (trust, OAuth clients, signing key, binary)."
  say "Full log: $LOG"
  exit 1
}

# run_step "what" cmd args...   ->  "[n/7] what ... ok", output into the log
run_step() {
  local what="$1"; shift
  N=$((N+1))
  printf '[%s/%s] %s ... ' "$N" "$TOTAL" "$what"
  log "==== [$N/$TOTAL] $what"
  if [ "${MCPGW_TEST_FAIL_STEP:-}" = "$N" ]; then log "forced failure (MCPGW_TEST_FAIL_STEP)"; fail "$what (forced by MCPGW_TEST_FAIL_STEP for testing)"; fi
  if "$@" >> "$LOG" 2>&1; then echo ok; else fail "$what" "${FIX:-see the log}"; fi
  FIX=""
}

# gortex (code search) is an optional backend: offered when it is on PATH, added only on a typed "y".
# Never with --yes, never with --no-backends, never without a terminal to ask on.
offer_gortex() {
  [ "$BACKENDS" = 1 ] && [ "$YES" = 0 ] || return 0
  command -v gortex >/dev/null 2>&1 || return 0
  { : < /dev/tty; } 2>/dev/null || return 0
  python3 -I -c 'import json,sys; sys.exit(0 if "gortex" in json.load(open(sys.argv[1])).get("backends",{}) else 1)' \
    "$HOME_DIR/settings.json" 2>/dev/null && return 0
  say ""
  say "gortex (code search over your tracked repositories) is installed here. It is not used unless you say yes."
  say "What it can do through the gateway, and its one-folder limit: docs/GORTEX.md"
  if ! ask "Add gortex as a backend?"; then
    say "Not added. Later: mcp-gateway backend add gortex --cwd FOLDER"; return 0
  fi
  local dir
  printf 'Folder it should work in, holding your tracked repositories (empty = do not add): ' > /dev/tty
  read -r dir < /dev/tty
  case "$dir" in "~") dir="$HOME";; "~/"*) dir="$HOME/${dir#??}";; esac
  if [ -z "$dir" ]; then say "Not added."; return 0; fi
  "$CLI" backend add gortex --cwd "$dir" || say "Not added. Later: mcp-gateway backend add gortex --cwd FOLDER"
}

# ------------------------------------------------------------------ role (first install only)
EXISTING_ROLE=""
[ -f "$HOME_DIR/settings.json" ] && EXISTING_ROLE=$(python3 -I -c 'import json,sys
try: print(json.load(open(sys.argv[1])).get("role","standalone"))
except Exception: print("")' "$HOME_DIR/settings.json")
if [ -n "$EXISTING_ROLE" ]; then
  say "Upgrading the existing install in place (role: $EXISTING_ROLE). Trust, OAuth clients and keys are kept."
elif [ -z "$ROLE" ] && [ "$YES" = 0 ] && [ -r /dev/tty ]; then
  say "What is this computer?"
  say "  1) Standalone: the gateway and the computer it controls are the same   (most people)"
  say "  2) Hub: an always-on computer (Pi, old laptop, server) that fronts your other computers"
  say "  3) Device of a hub: a computer you control through a hub you already set up"
  printf 'Choose 1, 2 or 3 [1]: ' > /dev/tty; read -r c < /dev/tty
  case "$c" in
    2) ROLE=hub;;
    3) ROLE=node
       printf 'Hub URL (printed by `mcp-gateway pair` on the hub): ' > /dev/tty; read -r HUB < /dev/tty
       printf 'Code (like ABCD-EFGH): ' > /dev/tty; read -r CODE < /dev/tty;;
    *) ROLE=standalone;;
  esac
fi
ROLE_TO_SET="$ROLE"; [ -z "$ROLE" ] && ROLE="${EXISTING_ROLE:-standalone}"

# ------------------------------------------------------------------ steps
check_tools() {
  local missing=""
  local need="git python3 curl tar"
  [ -n "${MCPGW_PROXYD:-}" ] && need="python3 curl"   # prebuilt gateway: nothing is fetched or built here
  for t in $need; do command -v "$t" >/dev/null 2>&1 || missing="$missing $t"; done
  [ "$SERVICES" = 1 ] && { command -v systemctl >/dev/null 2>&1 || missing="$missing systemctl"; }
  [ -z "$missing" ] || { echo "missing:$missing"; return 1; }
  command -v zenity >/dev/null 2>&1 || echo "WARNING: zenity not found - approval popups need it (sudo apt install zenity)"
  case "$(uname -m)" in
    x86_64) GOARCH=amd64; DCG_TARGET=x86_64-unknown-linux-musl;;
    aarch64|arm64) GOARCH=arm64; DCG_TARGET=aarch64-unknown-linux-gnu;;
    # 32-bit ARM (e.g. an old TV box as an always-on hub): Go builds for it, dcg has no build for it.
    # dcg only guards a terminal backend, so this is fine for a hub without one (--no-backends).
    armv7l|armv6l) GOARCH=arm; DCG_TARGET="";;
    *) echo "unsupported CPU $(uname -m)"; return 1;;
  esac
  mkdir -p "$HOME_DIR/bin" "$HOME_DIR/app" "$HOME/.local/bin"
}

backup_state() {
  # Upgrade in place: copy everything that must survive, so a failed upgrade puts it all back.
  local have=0
  for f in trusted.json oauth-clients.json oauth-signing-key.pem oauth-refresh.json settings.json gateway.env config.yaml; do
    [ -f "$HOME_DIR/$f" ] && have=1
  done
  [ -x "$HOME_DIR/bin/mcpproxyd" ] && have=1
  [ "$have" = 1 ] || { echo "fresh install: nothing to back up"; return 0; }
  BACKUP="$HOME_DIR/backups/pre-install-$(date +%Y%m%d-%H%M%S)"
  mkdir -p "$BACKUP" && chmod 700 "$HOME_DIR/backups" "$BACKUP"
  for f in trusted.json oauth-clients.json oauth-signing-key.pem oauth-refresh.json settings.json settings.json.bak gateway.env gateway.env.bak config.yaml; do
    [ -f "$HOME_DIR/$f" ] && cp -p "$HOME_DIR/$f" "$BACKUP/"
  done
  [ -x "$HOME_DIR/bin/mcpproxyd" ] && cp -p "$HOME_DIR/bin/mcpproxyd" "$BACKUP/mcpproxyd"
  echo "backup: $BACKUP"
}

go_toolchain() {
  local want=1.26.2 have
  if [ -n "${MCPGW_PROXYD:-}" ]; then echo "prebuilt gateway given (MCPGW_PROXYD): no Go needed"; return 0; fi
  ver_ge() { [ "$(printf '%s\n%s\n' "$2" "$1" | sort -V | head -1)" = "$2" ]; }
  if [ -n "${MCPGW_GO:-}" ]; then GO="$MCPGW_GO"; "$GO" version; return; fi
  have=$(go env GOVERSION 2>/dev/null | sed 's/^go//' || true)
  if [ -n "$have" ] && ver_ge "$have" "$want" && GO=$(command -v go); then echo "using system go $have"; return; fi
  if [ ! -x "$HOME_DIR/go/bin/go" ]; then
    local f fn sum t
    f=$(curl -fsSL 'https://go.dev/dl/?mode=json' | python3 -I -c "
import json,sys
for r in json.load(sys.stdin):
    for f in r['files']:
        if f['os']=='linux' and f['arch']=='$GOARCH' and f['kind']=='archive':
            print(f['filename'], f['sha256']); sys.exit()") || return 1
    fn=${f% *}; sum=${f#* }
    curl -fsSL "https://go.dev/dl/$fn" -o "$TMPD/$fn" || return 1
    echo "$sum  $TMPD/$fn" | sha256sum -c - || return 1
    tar -C "$HOME_DIR" -xzf "$TMPD/$fn" || return 1
  fi
  GO="$HOME_DIR/go/bin/go"
  "$GO" version
}

build_gateway() {
  local SRC="$HOME_DIR/src"
  if [ -n "${MCPGW_PROXYD:-}" ]; then
    # Built elsewhere from the same patch, e.g. on a laptop for a small ARM hub:
    #   GOOS=linux GOARCH=arm GOARM=7 CGO_ENABLED=0 go build -ldflags "-X github.com/hoophq/mcpproxy/gateway.Version=$(cat VERSION)" -o mcpproxyd ./cmd/mcpproxyd
    # (or a release archive: scripts/release.sh)
    install -m 755 "$MCPGW_PROXYD" "$HOME_DIR/bin/mcpproxyd.new" || return 1
    "$HOME_DIR/bin/mcpproxyd.new" -version || return 1
    mv -f "$HOME_DIR/bin/mcpproxyd.new" "$HOME_DIR/bin/mcpproxyd"
    return 0
  fi
  [ -d "$SRC/.git" ] || git clone "$UPSTREAM" "$SRC" || return 1
  git -C "$SRC" fetch -q origin 2>/dev/null || true
  git -C "$SRC" checkout -q -f "$UPSTREAM_COMMIT" || return 1
  git -C "$SRC" clean -fdq
  git -C "$SRC" apply --whitespace=nowarn "$REPO_DIR/patches/mcpproxy.patch" || return 1
  ( cd "$SRC" && "$GO" build -ldflags "$GO_LDFLAGS" -o "$HOME_DIR/bin/mcpproxyd.new" ./cmd/mcpproxyd ) || return 1
  "$HOME_DIR/bin/mcpproxyd.new" -version || return 1
  mv -f "$HOME_DIR/bin/mcpproxyd.new" "$HOME_DIR/bin/mcpproxyd"
}

install_dcg() {
  # download + verify checksum, never run its own installer
  [ -x "$HOME_DIR/bin/dcg" ] && { echo "dcg present"; return 0; }
  if [ -z "$DCG_TARGET" ] && [ -z "${MCPGW_DCG:-}" ]; then
    if [ "$BACKENDS" = 1 ] && [ "$OPENTERM" = 1 ]; then
      echo "no dcg build for $(uname -m): a terminal backend here would be unguarded. Use --no-backends (hub) or MCPGW_DCG=/path/to/dcg"; return 1
    fi
    echo "no dcg build for $(uname -m); not needed without a terminal backend"; return 0
  fi
  if [ -n "${MCPGW_DCG:-}" ]; then install -m 755 "$MCPGW_DCG" "$HOME_DIR/bin/dcg"; return; fi
  local t="$TMPD/dcg" b
  mkdir -p "$t"; b="https://github.com/Dicklesworthstone/destructive_command_guard/releases/download/$DCG_VERSION"
  curl -fsSL "$b/dcg-$DCG_TARGET.tar.xz" -o "$t/dcg.tar.xz" || return 1
  curl -fsSL "$b/dcg-$DCG_TARGET.tar.xz.sha256" -o "$t/dcg.sha256" || return 1
  [ "$(sha256sum "$t/dcg.tar.xz" | cut -d' ' -f1)" = "$(cut -d' ' -f1 "$t/dcg.sha256")" ] || { echo "dcg checksum mismatch"; return 1; }
  tar -C "$t" -xJf "$t/dcg.tar.xz" || return 1
  install -m 755 "$(find "$t" -type f -name dcg | head -1)" "$HOME_DIR/bin/dcg"
}

install_files() {
  install -m 755 "$REPO_DIR/bin/mcp-gateway" "$HOME_DIR/bin/mcp-gateway"
  install -m 644 "$REPO_DIR/gateway/approver.py" "$HOME_DIR/approver.py"
  install -m 644 "$REPO_DIR/gateway/devwatch.py" "$HOME_DIR/devwatch.py"
  if [ -f "$REPO_DIR/gateway/devwatch_proxy.py" ]; then install -m 644 "$REPO_DIR/gateway/devwatch_proxy.py" "$HOME_DIR/devwatch_proxy.py"; fi
  # Versioning: the version of every file installed here, and the updater (it keeps them on the system's release).
  # `install` replaces a link of the updater's versions/ layout with a plain file; the updater links them again
  # at its next update.
  install -m 644 "$REPO_DIR/gateway/updater.py" "$HOME_DIR/updater.py"
  install -m 644 "$REPO_DIR/gateway/platform_adapter.py" "$HOME_DIR/platform_adapter.py"
  # The phone app over adb (`mcp-gateway app`, the updater's plug-in watcher) and the one version scheme.
  for f in app_install.py apksig.py appversion.py; do install -m 644 "$REPO_DIR/gateway/$f" "$HOME_DIR/$f"; done
  printf '%s\n' "$VERSION" > "$HOME_DIR/VERSION.new" && chmod 644 "$HOME_DIR/VERSION.new" && mv -f "$HOME_DIR/VERSION.new" "$HOME_DIR/VERSION"
  mkdir -p "$HOME_DIR/app/tests" "$HOME_DIR/app/extension"
  cp -r "$REPO_DIR/tests/." "$HOME_DIR/app/tests/"
  cp -r "$REPO_DIR/extension/." "$HOME_DIR/app/extension/"
  if [ "$SERVICES" = 1 ]; then
    ln -sf "$HOME_DIR/bin/mcp-gateway" "$HOME/.local/bin/mcp-gateway"
    mkdir -p "$HOME/.config/systemd/user"
    sed "s|@HOME@|$HOME_DIR|g" "$REPO_DIR/templates/mcp-gateway.service" > "$HOME/.config/systemd/user/mcp-gateway.service"
    sed "s|@HOME@|$HOME_DIR|g" "$REPO_DIR/templates/mcp-gateway-approver.service" > "$HOME/.config/systemd/user/mcp-gateway-approver.service"
    sed "s|@HOME@|$HOME_DIR|g" "$REPO_DIR/templates/mcp-gateway-updater.service" > "$HOME/.config/systemd/user/mcp-gateway-updater.service"
    loginctl enable-linger "$USER" 2>/dev/null || echo "could not enable linger (gateway starts only after login): loginctl enable-linger $USER"
  else
    echo "test home ($HOME_DIR): services and ~/.local/bin link left alone"
  fi
}

configure() {
  [ -f "$HOME_DIR/settings.json" ] || echo '{"name":"","public_url":"","role":"standalone","backends":{},"clients":[]}' > "$HOME_DIR/settings.json"
  chmod 600 "$HOME_DIR/settings.json"
  python3 -I - "$HOME_DIR/settings.json" "$NAME" "$URL" "$ROLE_TO_SET" <<'PY'
import json, os, sys
p, n, u, r = sys.argv[1:]
s = json.load(open(p))
if n: s["name"] = n
if u: s["public_url"] = u.rstrip("/")
s.setdefault("role", "standalone")     # node: set by `join`
if r == "hub" and "hub" not in s["role"].split("+"):
    # A hub may have no backends of its own (only devices). The config check accepts that only with the
    # hub's pairing block, so the role is set before the first render; `mcp-gateway role hub` (run at the
    # end) then adds its tailnet address.
    s["role"] = "+".join(sorted((set(s["role"].split("+")) - {"standalone"}) | {"hub"}))
tmp = p + ".tmp"
with open(tmp, "w") as f:
    json.dump(s, f, indent=2); f.flush(); os.fsync(f.fileno())
os.replace(tmp, p)
PY
  [ $? = 0 ] || return 1
  export PATH="$HOME/.local/bin:$PATH"
  if [ "$BACKENDS" = 1 ] && [ "$OPENTERM" = 1 ]; then
    # open-terminal = the shell/files MCP server. It needs the [mcp] extra plus a one-line fix
    # (gateway/patch_open_terminal.py); a broken one is now isolated (marked down), not fatal.
    ot_ok() { command -v open-terminal >/dev/null 2>&1 && OPEN_TERMINAL_API_KEY=probe timeout 8 open-terminal mcp --cwd / </dev/null >/dev/null 2>&1; }
    if ! ot_ok; then command -v open-terminal >/dev/null 2>&1 && python3 -I "$REPO_DIR/gateway/patch_open_terminal.py" || true; fi
    if ! ot_ok; then
      if command -v uv >/dev/null 2>&1; then uv tool install --force 'open-terminal[mcp]'
      elif command -v pipx >/dev/null 2>&1; then pipx install --force 'open-terminal[mcp]'
      else python3 -m pip install --user --break-system-packages 'open-terminal[mcp]'; fi || echo "open-terminal install failed"
      python3 -I "$REPO_DIR/gateway/patch_open_terminal.py" || true
      ot_ok || echo "WARNING: 'open-terminal mcp' still fails to start; the gateway will mark it down and keep working"
    fi
  fi
  # Presets are added on the FIRST install only: on an upgrade the owner's backend list is theirs
  # (a backend they removed must not come back).
  if [ "$BACKENDS" = 1 ] && [ -z "$EXISTING_ROLE" ]; then
    if command -v open-terminal >/dev/null 2>&1 && ! python3 -I -c 'import json,sys; sys.exit(0 if "terminal" in json.load(open(sys.argv[1]))["backends"] else 1)' "$HOME_DIR/settings.json"; then
      MCPGW_RESTART_CMD=true "$CLI" backend add terminal || return 1
    fi
    if command -v figcraft-cli >/dev/null 2>&1 && ! python3 -I -c 'import json,sys; sys.exit(0 if "figcraft" in json.load(open(sys.argv[1]))["backends"] else 1)' "$HOME_DIR/settings.json"; then
      MCPGW_RESTART_CMD=true "$CLI" backend add figcraft || return 1    # preset is optional (needs the app)
    fi
  fi
  "$CLI" render || return 1
  "$HOME_DIR/bin/mcpproxyd" -config "$HOME_DIR/config.yaml" -env-file "$HOME_DIR/gateway.env" -check || return 1
  "$CLI" extension >/dev/null || true
}

start_services() {
  if [ "$SERVICES" = 0 ]; then echo "test home: not starting services"; return 0; fi
  export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
  systemctl --user daemon-reload || return 1
  systemctl --user enable mcp-gateway.service || return 1
  systemctl --user restart mcp-gateway.service || return 1
  if python3 -I -c 'import json,sys; sys.exit(0 if json.load(open(sys.argv[1])).get("approver") == "remote" else 1)' "$HOME_DIR/settings.json" 2>/dev/null; then
    # approvals are answered from another computer (mcp-gateway approver export --remote): no local popups
    systemctl --user disable --now mcp-gateway-approver.service 2>/dev/null || true
  else
    systemctl --user enable mcp-gateway-approver.service 2>/dev/null || true
    systemctl --user restart mcp-gateway-approver.service 2>/dev/null || echo "(the approval popups start with your desktop session)"
  fi
  # The updater keeps this computer on the system's release (MCPGW_NO_UPDATER=1: leave it off).
  if [ -z "${MCPGW_NO_UPDATER:-}" ]; then
    systemctl --user enable mcp-gateway-updater.service 2>/dev/null || true
    systemctl --user restart mcp-gateway-updater.service 2>/dev/null || echo "(the updater service did not start; later: systemctl --user restart mcp-gateway-updater)"
  fi
  for _ in $(seq 1 60); do curl -fsS -m 1 http://127.0.0.1:8765/healthz >/dev/null 2>&1 && return 0; sleep 0.5; done
  echo "gateway did not answer on 127.0.0.1:8765 within 30 s"; return 1
}

say "mcp-gateway installer, version $VERSION   (log: $LOG)"
# run_step runs each function in this shell, so the variables they set (GO, BACKUP, ...) persist.
FIX="install the missing tools (e.g. sudo apt install git python3 curl tar)"; run_step "Checking required tools" check_tools
FIX="check free disk space in $HOME_DIR"; run_step "Backing up the current install (trust, OAuth clients, keys)" backup_state
FIX="check your internet connection, then re-run ./install.sh"; run_step "Go toolchain" go_toolchain
FIX="re-run ./install.sh (the log shows the compiler error)"; run_step "Building the gateway (patched mcpproxy)" build_gateway
FIX="check your internet connection, then re-run ./install.sh"; run_step "Command guard (dcg $DCG_VERSION)" install_dcg
FIX="re-run ./install.sh"; run_step "Installing the CLI, approval popup and services" install_files
FIX="mcp-gateway render   (shows the error)"; run_step "Configuring (name, backends, config)" configure
FIX="mcp-gateway logs   (then: systemctl --user restart mcp-gateway)"; run_step "Starting the gateway and checking it answers" start_services
BACKUP_KEPT="$BACKUP"; BACKUP=""   # past this point nothing is rolled back
offer_gortex

# ------------------------------------------------------------------ optional, interactive parts
PUBLIC=$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1])).get("public_url",""))' "$HOME_DIR/settings.json")
if [ "$FUNNEL" = 1 ] && [ "$SERVICES" = 1 ] && [ -z "$PUBLIC" ] && [ "$ROLE" != node ]; then
  say ""
  say "Public access (Tailscale Funnel) is needed for Claude.ai and Gemini on the web; Claude Desktop/Code work without it."
  if ask "Set up public access now? (installs Tailscale if missing - needs sudo - and opens a login link)"; then
    if ! command -v tailscale >/dev/null 2>&1; then
      say "Installing Tailscale (official installer from tailscale.com; asks for your sudo password)..."
      curl -fsSL https://tailscale.com/install.sh | sh || say "Tailscale install failed; install it from https://tailscale.com/download"
    fi
    if command -v tailscale >/dev/null 2>&1; then
      if ! tailscale status --json 2>/dev/null | python3 -I -c 'import json,sys; sys.exit(0 if json.load(sys.stdin).get("BackendState")=="Running" else 1)'; then
        say "Log in to Tailscale: open the link below in your browser (use the SAME account on all your computers)."
        sudo tailscale up || say "tailscale up failed/cancelled"
      fi
      sudo tailscale set --operator="$USER" 2>/dev/null || true   # lets the CLI manage Funnel without sudo
      "$CLI" funnel --quiet >> "$LOG" 2>&1 || say "(public access not set; the log says why. Later: mcp-gateway funnel)"
    fi
  else
    say "Skipped. Later: mcp-gateway funnel"
  fi
fi
if [ "$ROLE_TO_SET" = hub ] || [ "$ROLE" = hub ]; then
  say ""; say "Hub: making this computer reachable by your devices over the tailnet (never public) ..."
  if [ "$SERVICES" = 1 ]; then
    "$CLI" role hub >> "$LOG" 2>&1 || say "Not done yet (needs Tailscale logged in). Fix: sudo tailscale up   then: mcp-gateway role hub"
  fi
fi
JOIN_OK=1
if [ "$ROLE" = node ] && [ -n "$HUB" ]; then
  say ""; say "Joining the hub:"
  MCPGW_NO_WHOAMI=1 "$CLI" join "$HUB" "$CODE" || JOIN_OK=0     # the Desktop step below wires device_whoami
fi
# After role/join, so the Desktop step knows what this computer is. A hub only gets device_whoami (and only
# when it has a screen); every other computer also gets the gateway entry.
if [ "$DESKTOP" = 1 ] && [ "$SERVICES" = 1 ]; then
  WHO=""; [ "$ROLE" = hub ] && WHO="--whoami-only"
  say ""; say "Claude apps:"
  if [ "$YES" = 1 ]; then "$CLI" desktop --yes $WHO || say "(skipped; later: mcp-gateway desktop $WHO)"
  else "$CLI" desktop $WHO || say "(skipped; later: mcp-gateway desktop $WHO)"; fi
fi

# ------------------------------------------------------------------ final summary (always last)
INFO=$("$CLI" connect --json 2>/dev/null)
URLJ=$(printf '%s' "$INFO" | python3 -I -c 'import json,sys
try: print(json.load(sys.stdin).get("connector_url") or "")
except Exception: print("")')
MACHINE=$(printf '%s' "$INFO" | python3 -I -c 'import json,sys
try: print(json.load(sys.stdin).get("machine",""))
except Exception: print("")')
BAR="=================================================================="
say ""; say "$BAR"
if [ "$ROLE" = node ]; then
  if [ "$JOIN_OK" = 1 ]; then
    say "  DONE: $MACHINE is a device of the hub."
    say "  Next: nothing on this computer. Use the HUB's connector in your apps"
    say "        (on the hub: mcp-gateway connect)."
  else
    say "  Installed, but joining the hub failed (reason above)."
    say "  Next: get a new code (hub website: Add device, or on the hub: mcp-gateway pair), then here:"
    say "        mcp-gateway join HUB_URL CODE"
  fi
elif [ "$ROLE" = hub ]; then
  say "  DONE: $MACHINE is a hub."
  say "  Next: add a device: run  mcp-gateway pair  here and follow it."
  if [ -n "$URLJ" ]; then say "  Then add ONE connector in Claude.ai / Gemini (it covers every device)."; say "  PASTE THIS as the connector URL:"; say ""; say "      $URLJ"
  else say "  For Claude.ai / Gemini on the web, first run: mcp-gateway funnel"; fi
elif [ -n "$URLJ" ]; then
  say "  DONE: mcp-gateway runs on $MACHINE."
  say "  Next: in Claude.ai or Gemini add a custom connector (step by step: mcp-gateway connect)."
  say "  PASTE THIS as the connector URL:"
  say ""
  say "      $URLJ"
else
  say "  DONE: mcp-gateway runs on $MACHINE (Claude Desktop/Code on this computer can use it now)."
  say "  Next: for Claude.ai / Gemini on the web run:  mcp-gateway funnel"
  say "        then:  mcp-gateway connect"
fi
say "$BAR"
[ -n "${BACKUP_KEPT:-}" ] && log "backup kept at $BACKUP_KEPT"
exit 0
