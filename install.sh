#!/usr/bin/env bash
# The mcp-gateway installer. Two ways to run it:
#
#   curl -fsSL https://raw.githubusercontent.com/harshp2008/mcp-gateway/main/install.sh | bash
#   curl -fsSL .../install.sh | bash -s -- laptop --hub rk3188-box --code ABCD-EFGH     (answers: mcp-gateway setup --help)
#       BOOTSTRAP: downloads the latest release for this computer (x86-64 or 32-bit ARM Linux) with retries, resume
#       and a progress bar, checks its SHA-256, then runs `mcp-gateway setup` from it (asks: hub, laptop or app).
#       Its own options: --version X.Y.Z (that release), --bootstrap (force this mode). Everything else goes to setup.
#       Slow GitHub: MCPGW_DL_ATTEMPTS (default 8), MCPGW_MIRROR=https://... (the archive from there; SHA256SUMS is
#       always read from GitHub), GITHUB_TOKEN (higher API limit). Downloads are kept in ~/.cache/mcp-gateway and
#       resumed by the next run.
#
#   ./install.sh  (inside a clone or an unpacked release)   installs or upgrades THESE files, as before:
#   ./install.sh                                   asks what this computer is (standalone / hub / device)
#   ./install.sh --role standalone [--name NAME]   this computer is the gateway AND the computer it controls
#   ./install.sh --role hub [--name NAME]          an always-on computer that fronts your other computers
#   ./install.sh --role node --hub URL --code CODE a computer controlled through a hub (URL + code: `mcp-gateway pair`)
#   ./install.sh --yes                             no questions (closes and reopens Claude Desktop without asking!)
#   ./install.sh --uninstall [--dry-run] [--yes] [--keep-data]
#   ./install.sh --from-setup ...                  used by `mcp-gateway setup`: install only, it asks the rest
# If gortex is installed it is offered as a backend (question, default no; never with --yes).
# More: --url URL  --no-desktop  --no-funnel  --no-open-terminal  --no-backends
# Running it again upgrades in place and keeps trust, OAuth clients and the signing key (backed up first,
# restored automatically if the upgrade fails). Full log: ~/.mcp-gateway/logs/install-<time>.log
# This line works in any sh, so `curl ... | sh` says what to do instead of failing on bash syntax:
if [ -z "${BASH_VERSION:-}" ]; then echo "Please run this with bash:  curl -fsSL https://raw.githubusercontent.com/harshp2008/mcp-gateway/main/install.sh | bash" >&2; exit 1; fi
set -uo pipefail

# ------------------------------------------------------------------ bootstrap (curl ... | bash)
# Run on its own (piped, or downloaded without the rest of the repository): fetch the release and run
# `mcp-gateway setup` from it. Everything here is in functions, so a download cut halfway runs nothing.
b_say() { printf '%s\n' "$*"; }
# Progress notes of a download: to the terminal (fd B_NOTES) when the installer's steps send stdout to the log.
b_note() { if [ -n "${B_NOTES:-}" ]; then printf '%s\n' "$*" >&"$B_NOTES"; else printf '%s\n' "$*"; fi; }
b_h() { awk -v b="${1:-0}" 'BEGIN { if (b >= 1048576) printf "%.1f MB", b/1048576; else if (b >= 1024) printf "%.0f KB", b/1024; else printf "%d B", b }'; }
b_size() { if [ -f "$1" ]; then wc -c < "$1" | tr -d ' '; else echo 0; fi; }
b_okurl() {   # https only; plain http only to this computer (tests)
  case "$1" in
    https://*) return 0;;
    http://127.0.0.1|http://127.0.0.1[:/]*|http://localhost|http://localhost[:/]*) return 0;;
    *) return 1;;
  esac
}
b_stop() {    # b_stop "what happened" "next step"...
  b_say ""
  b_say "Install stopped: $1"
  shift
  for l in "$@"; do b_say "  $l"; done
  return 1
}

# b_fetch URL OUT WHAT [quiet]: download with a progress bar (on a terminal), stall detection, retries with backoff
# and resume (OUT.part is kept between attempts and between runs). Plain words for slow or broken connections.
b_fetch() {
  local url="$1" out="$2" what="$3" quiet="${4:-}" part="$2.part"
  local max="${MCPGW_DL_ATTEMPTS:-8}" stall_s="${MCPGW_DL_STALL_SECONDS:-30}" stall_b="${MCPGW_DL_STALL_BYTES:-1024}"
  local ct="${MCPGW_DL_CONNECT_TIMEOUT:-20}" slow_after="${MCPGW_DL_SLOW_AFTER:-20}" slow_rate="${MCPGW_DL_SLOW_RATE:-102400}"
  local fails=0 total=0 rc code have now t0 pid why wait_s=2 slow_said=0 started=$SECONDS last_note
  local prog="-sS"
  if [ -z "$quiet" ] && [ -t 2 ]; then prog="--progress-bar"; fi
  [ -n "$quiet" ] || b_say "Downloading $what ..."
  while :; do
    total=$((total + 1))
    have=$(b_size "$part")
    local resume=()
    [ "$have" -gt 0 ] && resume=(-C -)
    t0=$SECONDS; last_note=$SECONDS
    local c=(curl "$prog" -L --fail --connect-timeout "$ct" --speed-limit "$stall_b" --speed-time "$stall_s"
             --proto '=https,http' -H 'User-Agent: mcp-gateway-installer' ${resume[@]+"${resume[@]}"}
             -o "$part" -w '%{http_code}' "$url")
    : > "$part.err"
    if [ "$prog" = "-sS" ]; then "${c[@]}" > "$part.code" 2> "$part.err" &
    else "${c[@]}" > "$part.code" & fi     # the progress bar goes to the terminal
    pid=$!
    while kill -0 "$pid" 2>/dev/null; do
      sleep 1
      [ -n "$quiet" ] && continue
      now=$(b_size "$part")
      local el=$((SECONDS - t0)) rate=0
      [ "$el" -gt 0 ] && rate=$(( (now - have) / el ))
      if [ "$slow_said" = 0 ] && [ "$el" -ge "$slow_after" ] && [ "$rate" -lt "$slow_rate" ]; then
        b_note ""
        b_note "  GitHub is slow from here right now (about $(b_h "$rate")/s). The download keeps going and resumes by itself if it stops."
        slow_said=1
      fi
      if [ "$prog" = "-sS" ] && [ $((SECONDS - last_note)) -ge 15 ]; then
        b_note "  ... $(b_h "$now") so far ($(b_h "$rate")/s)"
        last_note=$SECONDS
      fi
    done
    wait "$pid"; rc=$?
    code=$(tr -dc '0-9' < "$part.code" 2>/dev/null | cut -c1-3)
    if [ "$rc" = 0 ]; then
      mv -f "$part" "$out"; rm -f "$part.code" "$part.err"
      local el=$((SECONDS - started)) sz
      sz=$(b_size "$out")
      if [ -z "$quiet" ] && [ "$el" -ge 15 ]; then
        local avg=$((sz / (el > 0 ? el : 1)))
        b_note "  Downloaded $(b_h "$sz") in ${el}s (about $(b_h "$avg")/s): GitHub was slow; that happens, nothing is wrong here."
      fi
      return 0
    fi
    case "$rc" in
      33) rm -f "$part"; why="the server cannot resume a download";;
      22)
        case "$code" in
          416) mv -f "$part" "$out"; rm -f "$part.code" "$part.err"; return 0;;   # already complete: the checksum decides
          404) b_say "  $what: not found (HTTP 404) at $url"; return 1;;
          408|425|429|500|502|503|504) why="GitHub answered HTTP $code";;
          403) if grep -qi 'rate limit' "$part" 2>/dev/null; then b_say "  $what: GitHub's rate limit (HTTP 403). Wait a few minutes or set GITHUB_TOKEN."; else b_say "  $what: refused (HTTP 403) at $url"; fi; rm -f "$part"; return 1;;
          *) b_say "  $what: HTTP ${code:-error} at $url"; return 1;;
        esac;;
      28) why="the download stalled (under $(b_h "$stall_b")/s for ${stall_s}s)";;
      18) why="the connection dropped";;
      16|52|55|56|92) why="the connection broke";;
      6) why="the name could not be looked up (no internet, or DNS trouble)";;
      7) why="could not connect";;
      35) why="the secure connection failed to start";;
      60|77) b_say "  $what: the server's certificate could not be checked (curl $rc). Is the date right, are CA certificates installed (sudo apt install ca-certificates)?"; return 1;;
      *) why="curl error $rc$(tail -c 200 "$part.err" 2>/dev/null | tr '\n' ' ' | sed 's/^/: /')";;
    esac
    now=$(b_size "$part")
    if [ "$now" -gt "$have" ]; then fails=0; else fails=$((fails + 1)); fi   # progress made: not a wasted attempt
    if [ "$fails" -ge "$max" ] || [ "$total" -ge $((max * 6)) ]; then
      b_note "  $what: gave up after $total attempts ($why)."
      [ "$now" -gt 0 ] && b_note "  The $(b_h "$now") downloaded so far are kept; running the installer again resumes there."
      return 1
    fi
    b_note ""
    b_note "  $why at $(b_h "$now"). Trying again in ${wait_s}s (attempt $((total + 1))), resuming where it stopped ..."
    sleep "$wait_s"
    wait_s=$((wait_s * 2)); [ "$wait_s" -gt "${MCPGW_DL_BACKOFF_MAX:-30}" ] && wait_s="${MCPGW_DL_BACKOFF_MAX:-30}"
  done
}

# The newest release's version: GitHub's API, else the releases/latest redirect (no API limit).
b_latest() {
  local api="$1" web="$2" repo="$3" tmp v n
  tmp=$(mktemp)
  for n in 1 2 3; do
    local auth=()
    [ -n "${GITHUB_TOKEN:-}" ] && auth=(-H "Authorization: Bearer $GITHUB_TOKEN")
    if curl -sS -L --connect-timeout 15 --max-time 40 -H 'Accept: application/vnd.github+json' \
         -H 'User-Agent: mcp-gateway-installer' ${auth[@]+"${auth[@]}"} -o "$tmp" "$api/repos/$repo/releases/latest" 2>/dev/null; then
      v=$(python3 -I -c 'import json,sys
try: print(json.load(open(sys.argv[1])).get("tag_name") or "")
except Exception: print("")' "$tmp")
      if [ -n "$v" ]; then rm -f "$tmp"; printf '%s\n' "$v"; return 0; fi
      if grep -qi 'rate limit' "$tmp"; then b_say "  GitHub's API rate limit was reached; asking the release page instead ..." >&2; break; fi
    fi
    sleep "$n"
  done
  rm -f "$tmp"
  for n in 1 2 3; do
    v=$(curl -sS -L --connect-timeout 15 --max-time 40 -o /dev/null -w '%{url_effective}' "$web/$repo/releases/latest" 2>/dev/null)
    case "$v" in */releases/tag/*) printf '%s\n' "${v##*/releases/tag/}"; return 0;; esac
    sleep "$n"
  done
  return 1
}

mcpgw_bootstrap() {
  local repo="${MCPGW_REPO:-harshp2008/mcp-gateway}" ver="${MCPGW_VERSION:-}" args=()
  while [ $# -gt 0 ]; do
    case "$1" in
      --bootstrap) shift;;
      --version|--release) ver="${2:-}"; shift; [ $# -gt 0 ] && shift;;
      --version=*|--release=*) ver="${1#*=}"; shift;;
      *) args+=("$1"); shift;;
    esac
  done
  local api="${MCPGW_API_BASE:-https://api.github.com}" web="${MCPGW_WEB_BASE:-https://github.com}"
  local dl="${MCPGW_RELEASE_BASE:-$web/$repo/releases/download}" mirror="${MCPGW_MIRROR:-}" arch t
  for t in "$api" "$web" "$dl" ${mirror:+"$mirror"}; do
    b_okurl "$t" || { b_stop "$t is not an https:// address" "Downloads are https only."; return 1; }
  done
  b_say "mcp-gateway installer"
  for t in curl tar gzip python3; do
    command -v "$t" >/dev/null 2>&1 || { b_stop "'$t' is missing on this computer" "Install it, e.g.:  sudo apt install curl tar gzip python3   then run this again."; return 1; }
  done
  command -v sha256sum >/dev/null 2>&1 || { b_stop "'sha256sum' is missing" "sudo apt install coreutils"; return 1; }
  [ "$(uname -s)" = Linux ] || { b_stop "this is $(uname -s): only Linux has a release so far" "Windows and macOS are not built yet (README, Supported systems)."; return 1; }
  case "${MCPGW_ARCH:-$(uname -m)}" in
    x86_64|amd64) arch=amd64;;
    armv7l|armv6l|armv7|armhf) arch=armv7;;
    aarch64|arm64) b_stop "64-bit ARM has no prebuilt release yet" \
        "Install from the source instead (needs git, about 5 minutes with Go downloaded for you):" \
        "  git clone https://github.com/$repo && cd mcp-gateway && ./install.sh"; return 1;;
    *) b_stop "this CPU ($(uname -m)) has no release" "Supported: x86-64 and 32-bit ARM (armv7) Linux."; return 1;;
  esac
  if [ -z "$ver" ]; then
    b_say "Finding the latest release ..."
    ver=$(b_latest "$api" "$web" "$repo") || { b_stop "could not ask GitHub which release is the latest" \
        "Check the internet connection, then run this again. Or name one:  ... | bash -s -- --version 0.6.0"; return 1; }
  fi
  ver="${ver#v}"
  printf '%s' "$ver" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$' || { b_stop "'$ver' is not a release version" "Use one listed at $web/$repo/releases"; return 1; }
  local asset="mcp-gateway-$ver-linux-$arch.tar.gz"
  local cache="${XDG_CACHE_HOME:-$HOME/.cache}/mcp-gateway/downloads/v$ver"
  mkdir -p "$cache" || { b_stop "cannot write $cache" "Check the free space and permissions of your home folder."; return 1; }
  b_say "Release $ver for linux-$arch"
  rm -f "$cache/SHA256SUMS"
  b_fetch "$dl/v$ver/SHA256SUMS" "$cache/SHA256SUMS" "the checksums" quiet || { b_stop "could not download the release's checksums" \
      "Check the internet connection, then run this again (finished downloads are kept)."; return 1; }
  local want got
  want=$(awk -v f="$asset" '$2 == f || $2 == "*" f { print $1 }' "$cache/SHA256SUMS" | head -1)
  [ -n "$want" ] || { b_stop "release $ver has no file for linux-$arch" "See $web/$repo/releases/tag/v$ver"; return 1; }
  local src="$dl/v$ver/$asset"
  [ -n "$mirror" ] && { src="${mirror%/}/v$ver/$asset"; b_say "Archive from the mirror ${mirror%/} (checked against GitHub's SHA256SUMS)"; }
  local tries
  for tries in 1 2; do
    if [ -f "$cache/$asset" ] && [ "$(sha256sum "$cache/$asset" | cut -d' ' -f1)" = "$want" ]; then
      b_say "Downloaded and checked: $asset ($(b_h "$(b_size "$cache/$asset")"), SHA-256 ok)"
      break
    fi
    if [ -f "$cache/$asset" ]; then
      b_say "  The file does not match the release's checksum; downloading it again from the start."
      rm -f "$cache/$asset" "$cache/$asset.part"
    fi
    b_fetch "$src" "$cache/$asset" "$asset" || { b_stop "the download did not finish" \
        "Run the same command again: it resumes where it stopped." \
        "Slow or blocked GitHub: set MCPGW_MIRROR to a copy of the release files, or download $asset by hand" \
        "from $web/$repo/releases/tag/v$ver, unpack it and run ./install.sh in it."; return 1; }
    got=$(sha256sum "$cache/$asset" | cut -d' ' -f1)
    if [ "$got" = "$want" ]; then b_say "Checked: SHA-256 matches the release."; break; fi
    if [ "$tries" = 2 ]; then
      rm -f "$cache/$asset"
      b_stop "the downloaded file does not match the release's SHA-256 (twice). Nothing was installed." \
        "Try again later or from another network; report it if it keeps happening."
      return 1
    fi
  done
  local work tree rc
  work=$(mktemp -d "${TMPDIR:-/tmp}/mcpgw-bootstrap.XXXXXX") || return 1
  tar -C "$work" -xzf "$cache/$asset" || { rm -rf "$work"; b_stop "could not unpack $asset" "Check the free space in ${TMPDIR:-/tmp}."; return 1; }
  tree="$work/mcp-gateway-$ver-linux-$arch"
  [ -f "$tree/bin/mcp-gateway" ] && [ -f "$tree/install.sh" ] || { rm -rf "$work"; b_stop "the archive does not hold mcp-gateway" "Report this release."; return 1; }
  local input=/dev/null
  { : < /dev/tty; } 2>/dev/null && input=/dev/tty
  if grep -q 'def cmd_setup' "$tree/bin/mcp-gateway"; then
    b_say ""
    python3 -I "$tree/bin/mcp-gateway" setup ${args[@]+"${args[@]}"} < "$input"; rc=$?
  else
    # Before 0.6.0 there was no `setup`: its installer takes --role, not setup's answers.
    local old=()
    case "${args[0]:-}" in
      hub) old=(--role hub);;
      --*) old=(${args[@]+"${args[@]}"});;
    esac
    b_say "Release $ver is older than 'mcp-gateway setup': running its installer (it asks what this computer is)."
    b_say "Once it has updated itself to a newer release, 'mcp-gateway setup' does the rest."
    bash "$tree/install.sh" ${old[@]+"${old[@]}"} < "$input"; rc=$?
  fi
  rm -rf "$work"
  if [ "$rc" = 0 ] || [ "$rc" = 3 ]; then rm -rf "$cache"; fi    # installed: the download is not needed any more
  return "$rc"
}

_mcpgw_self="${BASH_SOURCE[0]:-}"
_mcpgw_boot=0
if [ -z "$_mcpgw_self" ] || [ ! -f "$_mcpgw_self" ] || [ ! -f "$(dirname "$_mcpgw_self")/bin/mcp-gateway" ]; then _mcpgw_boot=1; fi
for _a in "$@"; do [ "$_a" = --bootstrap ] && _mcpgw_boot=1; done
if [ "$_mcpgw_boot" = 1 ]; then mcpgw_bootstrap "$@"; exit $?; fi
unset _mcpgw_self _mcpgw_boot _a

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
NAME=""; URL=""; ROLE=""; HUB=""; CODE=""; BACKENDS=1; YES=0; DESKTOP=1; FUNNEL=1; OPENTERM=1; FROM_SETUP=0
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
    # `mcp-gateway setup` runs the install steps only and asks everything else itself (no questions here,
    # no Funnel/tailnet/join/Claude Desktop steps, no summary).
    --from-setup) FROM_SETUP=1; shift;;
    -h|--help) sed -n 2,27p "$0"; exit 0;;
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
  [ "$BACKENDS" = 1 ] && [ "$YES" = 0 ] && [ "${FROM_SETUP:-0}" = 0 ] || return 0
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
elif [ -z "$ROLE" ] && [ "$YES" = 0 ] && [ "$FROM_SETUP" = 0 ] && [ -r /dev/tty ]; then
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
    local gc="${XDG_CACHE_HOME:-$HOME/.cache}/mcp-gateway/downloads"
    mkdir -p "$gc" || return 1
    b_note ""
    b_note "      downloading Go ($fn, about 70 MB) ..."
    b_fetch "https://go.dev/dl/$fn" "$gc/$fn" "Go ($fn)" || return 1
    echo "$sum  $gc/$fn" | sha256sum -c - || { rm -f "$gc/$fn"; return 1; }
    tar -C "$HOME_DIR" -xzf "$gc/$fn" || return 1
    rm -f "$gc/$fn"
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
  # Retries, stall detection and resume (b_fetch); kept in the download cache so a later run resumes it.
  local dc="${XDG_CACHE_HOME:-$HOME/.cache}/mcp-gateway/downloads/dcg-$DCG_VERSION"
  mkdir -p "$dc" || return 1
  b_fetch "$b/dcg-$DCG_TARGET.tar.xz.sha256" "$t/dcg.sha256" "the command guard's checksum" quiet || return 1
  if ! { [ -f "$dc/dcg.tar.xz" ] && [ "$(sha256sum "$dc/dcg.tar.xz" | cut -d' ' -f1)" = "$(cut -d' ' -f1 "$t/dcg.sha256")" ]; }; then
    rm -f "$dc/dcg.tar.xz"
    b_note ""
    b_note "      downloading the command guard from GitHub ..."
    b_fetch "$b/dcg-$DCG_TARGET.tar.xz" "$dc/dcg.tar.xz" "the command guard (dcg $DCG_VERSION)" || return 1
  fi
  cp "$dc/dcg.tar.xz" "$t/dcg.tar.xz" || return 1
  [ "$(sha256sum "$t/dcg.tar.xz" | cut -d' ' -f1)" = "$(cut -d' ' -f1 "$t/dcg.sha256")" ] || { echo "dcg checksum mismatch"; return 1; }
  tar -C "$t" -xJf "$t/dcg.tar.xz" || return 1
  install -m 755 "$(find "$t" -type f -name dcg | head -1)" "$HOME_DIR/bin/dcg" || return 1
  rm -f "$dc/dcg.tar.xz"; rmdir "$dc" 2>/dev/null || true
}

install_files() {
  # The CLI's modules first, so bin/mcp-gateway never runs without them. A release tree keeps them in gateway/.
  mkdir -p "$HOME_DIR/mcpgw_commands"
  install -m 644 "$REPO_DIR"/gateway/mcpgw_commands/*.py "$HOME_DIR/mcpgw_commands/"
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
  # `mcp-gateway setup` (easysetup.py + tui.py) and the files it installs on request: the sudo broker, its
  # service template and the opt-in reboot-once helper. After the first update the CLI reads them from the
  # version folder instead (current/gateway/, current/templates/, current/scripts/linux/).
  for f in easysetup.py tui.py helper_update.py sudo_broker.py sudo_mcp.py crash_login.py ts_hubkey.py; do
    if [ -f "$REPO_DIR/gateway/$f" ]; then install -m 644 "$REPO_DIR/gateway/$f" "$HOME_DIR/$f"; fi
  done
  mkdir -p "$HOME_DIR/app/templates"
  cp "$REPO_DIR/templates/"*.service "$HOME_DIR/app/templates/"
  if [ -d "$REPO_DIR/scripts/linux/reboot-once" ]; then
    mkdir -p "$HOME_DIR/app/reboot-once"
    for f in "$REPO_DIR/scripts/linux/reboot-once/"*; do      # files only: a checkout may hold __pycache__
      if [ -f "$f" ]; then cp "$f" "$HOME_DIR/app/reboot-once/"; fi
    done
    chmod 755 "$HOME_DIR/app/reboot-once/install.sh" "$HOME_DIR/app/reboot-once/mcpgw-reboot-once" "$HOME_DIR/app/reboot-once/mcpgw-autologin-reset"
  fi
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
exec 3>&1; B_NOTES=3     # download notes reach the terminal even though each step's output goes to the log
GO_STEP="Go toolchain"; BUILD_STEP="Building the gateway (patched mcpproxy)"
if [ -n "${MCPGW_PROXYD:-}" ]; then GO_STEP="Go toolchain (not needed: the gateway is prebuilt)"; BUILD_STEP="Installing the prebuilt gateway"; fi
# run_step runs each function in this shell, so the variables they set (GO, BACKUP, ...) persist.
FIX="install the missing tools (e.g. sudo apt install git python3 curl tar)"; run_step "Checking required tools" check_tools
FIX="check free disk space in $HOME_DIR"; run_step "Backing up the current install (trust, OAuth clients, keys)" backup_state
FIX="check your internet connection, then re-run ./install.sh"; run_step "$GO_STEP" go_toolchain
FIX="re-run ./install.sh (the log shows the compiler error)"; run_step "$BUILD_STEP" build_gateway
FIX="check your internet connection, then re-run ./install.sh"; run_step "Command guard (dcg $DCG_VERSION)" install_dcg
FIX="re-run ./install.sh"; run_step "Installing the CLI, approval popup and services" install_files
FIX="mcp-gateway render   (shows the error)"; run_step "Configuring (name, backends, config)" configure
FIX="mcp-gateway logs   (then: systemctl --user restart mcp-gateway)"; run_step "Starting the gateway and checking it answers" start_services
BACKUP_KEPT="$BACKUP"; BACKUP=""   # past this point nothing is rolled back
offer_gortex

# ------------------------------------------------------------------ optional, interactive parts
if [ "$FROM_SETUP" = 1 ]; then
  [ -n "${BACKUP_KEPT:-}" ] && log "backup kept at $BACKUP_KEPT"
  say "Installed mcp-gateway $VERSION."
  exit 0
fi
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
