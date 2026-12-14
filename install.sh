#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

mkdir -p "$HOME/.local/bin" "$HOME/.local/share/applications"
chmod +x "$REPO_DIR/ollama_gui.py"
ln -sfn "$REPO_DIR/ollama_gui.py" "$HOME/.local/bin/ollama-gui"
ln -sfn "$REPO_DIR/ollama-gui.desktop" "$HOME/.local/share/applications/ollama-gui.desktop"

echo "Linked $HOME/.local/bin/ollama-gui -> $REPO_DIR/ollama_gui.py"
echo "Linked $HOME/.local/share/applications/ollama-gui.desktop -> $REPO_DIR/ollama-gui.desktop"
