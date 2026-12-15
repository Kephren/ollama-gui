#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

mkdir -p "$HOME/.local/bin" \
  "$HOME/.local/share/applications" \
  "$HOME/.local/share/icons/hicolor/scalable/apps" \
  "$HOME/.local/share/icons/hicolor/256x256/apps"

chmod +x "$REPO_DIR/ollama_gui.py"
ln -sfn "$REPO_DIR/ollama_gui.py" "$HOME/.local/bin/ollama-gui"
ln -sfn "$REPO_DIR/ollama-gui.desktop" "$HOME/.local/share/applications/ollama-gui.desktop"

if [ -f "$REPO_DIR/assets/ollama-gui-icon.svg" ]; then
  ln -sfn "$REPO_DIR/assets/ollama-gui-icon.svg" "$HOME/.local/share/icons/hicolor/scalable/apps/ollama-gui.svg"
fi
if [ -f "$REPO_DIR/assets/ollama-gui-icon.png" ]; then
  ln -sfn "$REPO_DIR/assets/ollama-gui-icon.png" "$HOME/.local/share/icons/hicolor/256x256/apps/ollama-gui.png"
fi

if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$HOME/.local/share/applications" >/dev/null 2>&1 || true
fi

echo "Linked $HOME/.local/bin/ollama-gui -> $REPO_DIR/ollama_gui.py"
echo "Linked $HOME/.local/share/applications/ollama-gui.desktop -> $REPO_DIR/ollama-gui.desktop"
echo "Linked $HOME/.local/share/icons/hicolor/scalable/apps/ollama-gui.svg -> $REPO_DIR/assets/ollama-gui-icon.svg"
