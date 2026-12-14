# ollama-gui (Personal Fork)

Customized Python/Tkinter (`ttkbootstrap`) desktop UI for a local [Ollama](https://ollama.com/) server, originally based on [mehmetbayoglu/Ollama-gui](https://github.com/mehmetbayoglu/Ollama-gui).

## Customizations
- **HiDPI & Fonts:** Tk scaling (`ui_scaling`), system fontconfig matching (`sans-serif` / `monospace`), live font zoom (`Ctrl+=`/`Ctrl+-`/`Ctrl+0`), and font size controls in the Theme dialog.
- **Markdown Rendering:** Live Markdown formatting in the Response area (headings, bold/italic/strikethrough, inline code, fenced code blocks, lists, tables, blockquotes, clickable links, and brighter Markdown-formatted `[thinking]` blocks).
- **Hyprland/XWayland-Safe Dropdowns:** Custom in-window overlay dropdowns for Model, Context, Temperature, and Theme pickers with reliable mouse selection and full keyboard navigation.
- **Multi-turn Chat & Telemetry:** Uses `/api/chat` with per-session history, live & exact `tk/s` speed, context consumption counter & progress bar, live `GPU %` badge from `/api/ps` (with VRAM/CPU-spill tooltip), and editable `num_ctx` (`12k` shorthand supported) & `temperature` controls.
- **Sessions & Resizable Layout:** Drag-and-drop and arrow-button session reordering (top session = default on launch), auto-scroll to newest text on session switch, and persisted horizontal/vertical `PanedWindow` dividers with themed scrollbars.
- **Omarchy Theme Sync:** Auto-discovers installed Omarchy themes (`colors.toml`), supports one-click sync and live auto-sync, plus curated built-in themes and custom color pickers.

## Keyboard Shortcuts
- `Ctrl+Enter` — Submit prompt (clears prompt & resets cursor to top)
- `Ctrl+M` — Open Model picker
- `Ctrl+K` — Focus Context size (`Down` for list, or type e.g. `16k` + `Enter`)
- `Ctrl+T` — Focus Temperature (`Down` for list, or type e.g. `0.7` + `Enter`)
- `Ctrl+L` / `Esc` — Close dropdown & focus Prompt
- `Ctrl+=` / `Ctrl+-` / `Ctrl+0` — Zoom font in / out / reset
- `Alt+Up` / `Alt+Down` — Reorder selected session (when Sessions list is focused)

## Requirements (Arch Linux)
```sh
sudo pacman -S python tk python-ttkbootstrap
```

## Install / Symlink
```sh
./install.sh
```
Links `~/.local/bin/ollama-gui` → `ollama_gui.py` and `~/.local/share/applications/ollama-gui.desktop` → `ollama-gui.desktop`. User configuration is stored at `~/.ollama_gui.json`.
