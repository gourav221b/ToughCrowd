#!/usr/bin/env bash
# Test OpenAI's airline support demo with simulated passengers.
#
#   bash real-agents/test-airline.sh --practice   check the setup, no key needed
#   bash real-agents/test-airline.sh              the real test, with your Groq key
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"; root="$(dirname "$here")"
commit=0dc1c8c382e78bad1ac708bbd1ae73505847f9e5
demo="$here/.agents/openai-airline"
practice=""; [ "${1:-}" = "--practice" ] && practice=yes

say() { printf '\n%s\n' "$1"; }
need() { command -v "$1" >/dev/null 2>&1 || { echo "This needs '$1'. $2"; exit 1; }; }
need git "On a Mac, run: xcode-select --install"
need uv "Install it with: brew install uv   (or see https://docs.astral.sh/uv)"
need curl "Install curl first."

if [ -n "$practice" ]; then
  export GROQ_API_KEY=practice MODEL_BASE_URL=http://127.0.0.1:8742/v1 MODEL_REQUESTS_PER_MINUTE=6000
elif [ -z "${GROQ_API_KEY:-}" ]; then
  if [ -f "$root/.env" ]; then GROQ_API_KEY="$(sed -n 's/^GROQ_API_KEY=//p' "$root/.env" | tail -1 | tr -d '"'"'"' \r')"; fi
  if [ -z "${GROQ_API_KEY:-}" ]; then
    printf 'Paste your Groq key (nothing will show), then press Enter: '
    read -rs GROQ_API_KEY; echo
  fi
  [ -n "$GROQ_API_KEY" ] || { echo "No key, so nothing was run."; exit 1; }
  export GROQ_API_KEY
fi

if [ -z "$practice" ]; then
  # The key goes in through stdin, so it never shows up in the list of running programs.
  models="$(printf 'header = "Authorization: Bearer %s"\n' "$GROQ_API_KEY" | curl -s -m 20 -K - https://api.groq.com/openai/v1/models || true)"
  case "$models" in
    *'"error"'*) echo "Groq refused this key. Check it at https://console.groq.com/keys"; exit 1;;
    "") echo "Groq could not be reached. Check your connection."; exit 1;;
  esac
  for model in openai/gpt-oss-120b openai/gpt-oss-20b qwen/qwen3.8-27b; do
    case "$models" in *"$model"*) ;; *) echo "Your Groq account doesn't offer $model, which this test uses."; exit 1;; esac
  done
fi

if [ ! -d "$demo/.git" ]; then
  say "Downloading the airline demo from OpenAI's GitHub..."
  mkdir -p "$demo"; git -C "$demo" init -q
  git -C "$demo" remote add origin https://github.com/openai/openai-cs-agents-demo
fi
git -C "$demo" cat-file -e "$commit" 2>/dev/null || git -C "$demo" fetch -q --depth 1 origin "$commit"
git -C "$demo" checkout -q "$commit"

say "Installing (the first time takes a few minutes)..."
(cd "$demo/python-backend" && uv sync --frozen --no-dev -q)
(cd "$root/apps/backend" && uv sync --frozen --no-dev --extra local -q)
agent_python="$demo/python-backend/.venv/bin/python"; our_python="$root/apps/backend/.venv/bin/python"

kind=airline; [ -n "$practice" ] && kind=practice
out="$here/results/$kind-$(date +%Y-%m-%d-%H%M)"; mkdir -p "$out"
config="$here/airline/toughcrowd.yaml"
pids=""
cleanup() { for p in $pids; do kill "$p" 2>/dev/null || true; done; }
trap cleanup EXIT INT TERM

if curl -s -o /dev/null -m 2 http://127.0.0.1:8741/ready; then echo "Port 8741 is already in use. Stop that program first."; exit 1; fi
if [ -n "$practice" ]; then
  "$our_python" "$here/airline/practice_model.py" 8742 & pids="$pids $!"
  config="$here/airline/.practice.yaml"
  sed 's|^run:|run:\n  model_credential: env:GROQ_API_KEY@http://127.0.0.1:8742/v1|' "$here/airline/toughcrowd.yaml" > "$config"
fi
"$agent_python" "$here/airline/bridge.py" "$demo/python-backend" "$out/evidence.jsonl" & pids="$pids $!"
ready=""
for _ in $(seq 1 60); do curl -s -o /dev/null -m 2 http://127.0.0.1:8741/ready && { ready=yes; break; }; sleep 1; done
[ -n "$ready" ] || { echo "The airline agent did not start. The reason is above."; exit 1; }

if [ -z "$practice" ]; then say "Testing. Groq's free plan is slow, so this can take 15 to 30 minutes. Leave it running."; else say "Practising..."; fi
code=0
(cd "$here/airline" && "$our_python" -m toughcrowd.editions.cli run --config "$config" --json "$out/result.json") | tee "$out/summary.md" || code=$?
[ -f "$out/result.json" ] || { echo "The test stopped before it finished."; exit 1; }
"$our_python" "$here/airline/summary.py" "$out" | tee -a "$out/summary.md"
say "Saved in: $out"
[ -n "$practice" ] && echo "This was practice with a pretend model. It says nothing about the real agent."
echo "A 'failed' result means Tough Crowd caught the agent breaking a rule, not that this script broke."
exit 0
