#!/bin/bash
set -e

cd "$(dirname "$0")/.."

# Check for upstream API key.
if [ -z "$UPSTREAM_API_KEY" ]; then
    if [ -f .env ]; then
        echo "[*] Sourcing .env..."
        set -a
        source .env
        set +a
    fi
fi

if [ -z "$UPSTREAM_API_KEY" ]; then
    echo "ERROR: UPSTREAM_API_KEY is not set."
    echo "  Create a .env file:  cp .env.example .env"
    echo "  Then edit .env and set your Opencode Go API key."
    exit 1
fi

# Create venv if missing.
if [ ! -d "venv" ]; then
    echo "[*] Creating virtual environment..."
    python3 -m venv venv
fi

source venv/bin/activate

# Install if package not already installed.
if ! pip show opencode-go-reverse-proxy >/dev/null 2>&1; then
    echo "[*] Installing opencode-go-reverse-proxy..."
    pip install -e . --quiet
fi

echo "[*] Starting ocgo-proxy..."
ocgo-proxy start "$@"
