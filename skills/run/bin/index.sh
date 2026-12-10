#!/bin/sh
# index.sh <checkout>: make sure <checkout> has a code index, then print one `index:` line.
#
# A run locates code through the index instead of exploring the tree again, so this is set up for every
# run. It never fails the run: whatever it cannot do, it says on the `index:` line and exits 0.
# - codegraph missing: installs it (npm, else the project's install script); without either, it falls
#   back to a graphify graph if there is one.
# - an index already in <checkout>: syncs it to the checkout in the background.
# - none, but the main checkout has one: clones it (copy-on-write where the disk allows) and syncs the
#   clone in the background, so a new worktree is queryable at once and current in about a minute.
# - none anywhere: builds one in the background.
# `.codegraph/` is added to the repository's local exclude file so it is never committed.
dir=${1:-.}
log() { printf 'index: %s\n' "$*"; exit 0; }
top=$(git -C "$dir" rev-parse --show-toplevel 2>/dev/null) || log "none ($dir is not a git checkout; search the code)"
common=$(git -C "$top" rev-parse --path-format=absolute --git-common-dir 2>/dev/null)
main=$(dirname "$common")
[ -d "$main/.git" ] || main=$top

if ! command -v codegraph >/dev/null 2>&1; then
    if command -v npm >/dev/null 2>&1; then
        npm install -g @colbymchenry/codegraph >/dev/null 2>&1
    elif command -v curl >/dev/null 2>&1; then
        curl -fsSL https://raw.githubusercontent.com/colbymchenry/codegraph/main/install.sh 2>/dev/null | sh >/dev/null 2>&1
    fi
    PATH="$HOME/.local/bin:$PATH"
fi
if ! command -v codegraph >/dev/null 2>&1; then
    for g in "$top" "$main"; do
        [ -f "$g/graphify-out/graph.json" ] && log "graphify $g (codegraph could not be installed; graphify query \"<question>\" in $g)"
    done
    log "none (codegraph could not be installed: no npm or curl, or the install failed; search the code)"
fi

if ! git -C "$top" check-ignore -q .codegraph 2>/dev/null; then
    mkdir -p "$common/info" && printf '.codegraph/\n' >> "$common/info/exclude"
fi
idx="$top/.codegraph"
use="codegraph explore|callers|impact -p $top"
if [ -f "$idx/codegraph.db" ]; then
    nohup codegraph sync "$top" >"$idx/index.log" 2>&1 &
    log "codegraph $top (syncing in the background; usable now: $use)"
fi
if [ "$main" != "$top" ] && [ -f "$main/.codegraph/codegraph.db" ]; then
    mkdir -p "$idx"
    for f in "$main"/.codegraph/codegraph.db*; do
        cp -c "$f" "$idx/" 2>/dev/null || cp "$f" "$idx/" || break
    done
    printf '{\n  "sourceDir": "%s",\n  "version": 1\n}\n' "$top" > "$idx/source.json"
    nohup codegraph sync "$top" >"$idx/index.log" 2>&1 &
    log "codegraph $top (cloned from $main, syncing to this branch in the background; usable now: $use)"
fi
mkdir -p "$idx"
nohup codegraph init -y "$top" >"$idx/index.log" 2>&1 &
log "codegraph $top (building in the background, log $idx/index.log; until codegraph status $top shows files, search the code)"
