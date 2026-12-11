set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
TOOLS=$ROOT/tools

VET_STATE=${VET_STATE:-${XDG_STATE_HOME:-$HOME/.local/state}/vetted-runpod-workers}
VET_RUNS=${VET_RUNS:-$VET_STATE/runs}
VET_BUILD_CPUS=${VET_BUILD_CPUS:-8}
VET_CPUS=${VET_CPUS:-4}
VET_KEEP=${VET_KEEP:-}

JQ_IMAGE=ghcr.io/jqlang/jq:1.7.1@sha256:096b83865ad59b5b02841f103f83f45c51318394331bf1995e187ea3be937432
UV_IMAGE=ghcr.io/astral-sh/uv:0.9.30-python3.12-bookworm-slim@sha256:e5b65587bce7de595f299855d7385fe7fca39b8a74baa261ba1b7147afa78e58
FFMPEG_IMAGE=mwader/static-ffmpeg:7.1@sha256:a8090df5f5608daef387e1b2e93b98aaacb4d92153ad904e7d715c725724fca4
BUILDKIT_IMAGE=moby/buildkit:v0.30.0@sha256:0168606be2315b7c807a03b3d8aa79beefdb31c98740cebdffdfeebf31190c9f
BUILDER=vetted

export DOCKER_CONFIG=$VET_STATE/docker

et() { TZ=America/New_York date "+%Y-%m-%d %H:%M:%S ET"; }
log() { printf '%s %s\n' "$(TZ=America/New_York date +%H:%M:%S)" "$*" >&2; }
die() { log "error: $*"; exit 1; }

require_env() {
  local missing=() v
  for v in "$@"; do [ -n "${!v:-}" ] || missing+=("$v"); done
  [ ${#missing[@]} -eq 0 ] || die "set ${missing[*]} (see README.md, Configuration)"
}

jqc() { docker run --rm -i --network none "$JQ_IMAGE" "$@"; }

py() {
  local script=$1; shift
  docker run --rm -i --network none --cpus "$VET_CPUS" --user "$(id -u):$(id -g)" -e HOME=/tmp \
    -v "$TOOLS/lib:/vet:ro" -v "$ROOT:/r" -w /r "$UV_IMAGE" python3 -I "/vet/$script" "$@"
}

API_CODE=
API_BODY=$VET_STATE/tmp/api.$$
trap 'rm -f "$API_BODY"' EXIT
api() {
  local method=$1 path=$2 data=${3:-}
  : > "$API_BODY"
  local args=(-sS -X "$method" -o "$API_BODY" -w '%{http_code}' --max-time 120)
  [ -n "$data" ] && args+=(-H 'Content-Type: application/json' --data-binary "@$data")
  API_CODE=$(curl "${args[@]}" -K <(printf 'header = "Authorization: Bearer %s"\n' "$LANGPU_ADMIN_KEY") "$LANGPU_URL$path") || API_CODE=000
}

registry() {
  local method=$1 path=$2; shift 2
  curl -sS -X "$method" "$@" -K <(printf 'user = "%s:%s"\n' "$LANGPU_REGISTRY_USER" "$LANGPU_ADMIN_KEY") "http://$REGISTRY_PUSH$path"
}

setup() {
  require_env LANGPU_URL LANGPU_ADMIN_KEY LANGPU_REGISTRY_USER REGISTRY_PUSH
  REGISTRY_PULL=${REGISTRY_PULL:-$REGISTRY_PUSH}
  mkdir -p "$VET_STATE/tmp" "$DOCKER_CONFIG" "$VET_RUNS"
  chmod 700 "$VET_STATE" "$DOCKER_CONFIG"
  if ! grep -qs "\"$REGISTRY_PUSH\"" "$DOCKER_CONFIG/config.json"; then
    printf %s "$LANGPU_ADMIN_KEY" | docker login "$REGISTRY_PUSH" -u "$LANGPU_REGISTRY_USER" --password-stdin >/dev/null 2>&1 ||
      die "docker login to $REGISTRY_PUSH failed"
  fi
  if ! docker buildx inspect "$BUILDER" >/dev/null 2>&1; then
    printf '[registry."%s"]\n  http = true\n  insecure = true\n' "$REGISTRY_PUSH" > "$VET_STATE/buildkitd.toml"
    docker buildx create --name "$BUILDER" --driver docker-container \
      --driver-opt "image=$BUILDKIT_IMAGE" --driver-opt network=host \
      --driver-opt cpu-period=100000 --driver-opt "cpu-quota=$((VET_BUILD_CPUS * 100000))" \
      --buildkitd-config "$VET_STATE/buildkitd.toml" --bootstrap >/dev/null 2>&1 ||
      docker buildx inspect "$BUILDER" >/dev/null || die "can't create the BuildKit builder $BUILDER"
  fi
}

folder_of() { printf '%s/%s' "$(printf %s "$1" | tr 'A-Z' 'a-z')" "$(printf %s "$2" | tr 'A-Z' 'a-z')"; }
upstream_get() { sed -n "s/^$2=//p" "$ROOT/$1/UPSTREAM"; }
dockerfile_of() { if [ -f "$ROOT/$1/.runpod/Dockerfile" ]; then echo "$1/.runpod/Dockerfile"; else echo "$1/Dockerfile"; fi; }
image_name() { printf 'vetted/%s' "$1"; }
kept() { case " $VET_KEEP " in *" $1 "*) return 0 ;; esac; return 1; }
