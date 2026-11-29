#!/usr/bin/env bash
# vogon-ollama: run the pinned Ollama server on loopback, reusing your existing
# model cache (~/.ollama/models) unless OLLAMA_MODELS is already set.
set -euo pipefail

export OLLAMA_MODELS="${OLLAMA_MODELS:-$HOME/.ollama/models}"
export OLLAMA_HOST="127.0.0.1:${VOGON_OLLAMA_PORT:-11434}"
mkdir -p "$OLLAMA_MODELS"

case "${1:-serve}" in
  serve)
    echo "Serving models from $OLLAMA_MODELS on $OLLAMA_HOST"
    exec ollama serve
    ;;
  models)
    ollama list
    ;;
  pull)
    shift
    if [[ "$#" -eq 0 ]]; then
      echo "Usage: vogon-ollama pull MODEL..." >&2
      exit 2
    fi
    if ! tags="$(curl -fsS --max-time 3 "http://127.0.0.1:${VOGON_OLLAMA_PORT:-11434}/api/tags")"; then
      echo "Ollama is not serving on ${VOGON_OLLAMA_PORT:-11434}. Start it with 'vogon-services up' or 'vogon-ollama' first." >&2
      exit 1
    fi
    for model in "$@"; do
      tag="$model"
      [[ "$tag" == *:* ]] || tag="$model:latest"
      if printf '%s' "$tags" | grep -q "\"name\":\"$tag\""; then
        echo "already cached: $tag"
      else
        echo "pulling $tag into $OLLAMA_MODELS ..."
        ollama pull "$tag"
      fi
    done
    ;;
  *)
    echo "Usage: vogon-ollama {serve|models|pull MODEL...}" >&2
    echo "  serve  run the server in the foreground on $OLLAMA_HOST" >&2
    echo "  models list cached models" >&2
    echo "  pull   fetch the given models if not already cached" >&2
    exit 2
    ;;
esac
