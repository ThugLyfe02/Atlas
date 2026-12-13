#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p upstreams
clone_one() {
  local name="$1" url="$2" ref="$3"
  local dir="upstreams/$name"
  if [[ ! -d "$dir/.git" ]]; then
    git clone --no-checkout --filter=blob:none "$url" "$dir"
  fi
  [[ "$(git -C "$dir" remote get-url origin)" == "$url" ]] || { echo "Unexpected origin: $dir" >&2; exit 1; }
  [[ -z "$(git -C "$dir" status --porcelain)" || -z "$(git -C "$dir" ls-files)" ]] || { echo "Dirty checkout: $dir" >&2; exit 1; }
  git -C "$dir" fetch origin "$ref"
  git -C "$dir" checkout --detach FETCH_HEAD
  git -C "$dir" rev-parse HEAD
}
# Explicit revisions required: no silently moving main in repeatable builds.
: "${INFINITARY_REF:?Set INFINITARY_REF to a reviewed commit SHA or tag}"
: "${RAKAZO_REF:?Set RAKAZO_REF to a reviewed commit SHA or tag}"
a=$(clone_one infinitary-apps https://github.com/infinitary-labs/infinitary-apps.git "$INFINITARY_REF")
b=$(clone_one rakazo https://github.com/elie222/rakazo.git "$RAKAZO_REF")
printf 'infinitary-apps %s\nrakazo %s\n' "$a" "$b" > upstreams.lock
cat upstreams.lock
