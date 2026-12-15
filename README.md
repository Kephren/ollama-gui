# ollama-gui

A heavily customized Python/Tkinter (`ttkbootstrap`) desktop workbench for a local [Ollama](https://ollama.com/) server, built for **HiDPI Linux / Wayland / Hyprland / Omarchy** desktops.

Originally forked from [mehmetbayoglu/Ollama-gui](https://github.com/mehmetbayoglu/Ollama-gui) (`0.2.0`) and licensed under **GPL-3.0** (see [`LICENSE`](LICENSE)).

---

## Virtual Screenshots

### Main Window

```text
┌─────────────────────────────────────────────────────────────────────────────────────────────────┐
│ [«] API: [localhost:11434] [ Save API] [ Theme] [ Skills(2)]                                 │
├─────────────────┬───────────────────────────────────────────────────────────────────────────────┤
│ Sessions        │ [] [gemma4-26b-uncensored:latest ▾] ▤ [81,920 ▾] ° [0.8 ▾] ⇄ [1.15 ▾] [↻]    │
│ ┌─────────────┐ │ [●] Formatted                  [] Ctx: 4.2k/81.9k [█░░] GPU 100% 42.3 tk/s  │
│ │ Coding Chat │ │ ┌─────────────────────────────────────────────────────────────────────────┬─┐ │
│ │ ComfyUI     │ │ │ [model: gemma4-26b-uncensored:latest]                                   │▲│ │
│ │ Research    │ │ │ ▌ Explain KV cache quantization and compare q8_0 vs q4_0                │ │ │
│ │ Scratch     │ │ │                                                                         │ │ │
│ │             │ │ │   Thinking…                                                             │ │ │
│ │             │ │ │   Compare memory per 1K tokens (~11.4 MiB vs ~5.7 MiB) and fit on 16GB  │ │ │
│ │             │ │ │                                                                         │ │ │
│ │             │ │ │ KV Cache Quantization                                                   │█│ │
│ │             │ │ │ Lowering KV precision cuts VRAM per token: q8_0 → q4_0 halves memory.   │ │ │
│ │             │ │ │                                                                         │ │ │
│ │             │ │ │  Type │ MiB / 1K tok │ Max 100% GPU Ctx (16GB)                          │ │ │
│ │             │ │ │ ──────┼──────────────┼─────────────────────────                         │ │ │
│ │             │ │ │  q8_0 │ ~11.4 MiB    │ ~88K tokens                                      │ │ │
│ │             │ │ │  q4_0 │ ~5.7 MiB     │ ~160K–180K tokens                                │▼│ │
│ │             │ │ └─────────────────────────────────────────────────────────────────────────┴─┘ │
│ │             │ │ ───────────────────────────────────────────────────────────────────────────── │
│ │             │ │ [●] Thinking   [○]  Search                                       Coding Chat │
│ │             │ │ ┌─────────────────────────────────────────────────────────────────────────┬─┐ │
│ │             │ │ │ Ask a follow-up... (6 lines high by default)                            │█│ │
│ └─────────────┘ │ └─────────────────────────────────────────────────────────────────────────┴─┘ │
│  [ ↑ ][ ↓ ][ ✎ ]│  Auto-compressed 6 msgs (72k → ~1.1k)                               [  Send]  │
│  [ + ][ ❐ ][ − ]│                                                                               │
└─────────────────┴───────────────────────────────────────────────────────────────────────────────┘
```

### Focus Mode (Collapsed Sidebar via `Ctrl+B` & Active Generation)

```text
┌─────────────────────────────────────────────────────────────────────────────────────────────────┐
│ [»] API: [localhost:11434] [ Save API] [ Theme] [ Skills(1)]                                 │
├─────────────────────────────────────────────────────────────────────────────────────────────────┤
│ [] [gemma4-26b-uncensored:latest ▾] ▤ [81,920 ▾] ° [0.8 ▾] ⇄ [1.15 ▾] [↻]                      │
│ [●] Formatted                                    [] Ctx: 9.8k/81.9k [██░] GPU 100% 39.8 tk/s  │
│ ┌───────────────────────────────────────────────────────────────────────────────────────────┬─┐ │
│ │ > Draft a Qwen-Image 2.1 edit prompt keeping the original lighting intact                 │█│ │
│ │                                                                                           │ │ │
│ │ ┃ TIP: Keep Turbo LoRA at 0.8–0.9 and bump steps to 8 if outputs look overcooked.         │ │ │
│ └───────────────────────────────────────────────────────────────────────────────────────────┴─┘ │
│ ─────────────────────────────────────────────────────────────────────────────────────────────── │
│ [●] Thinking   [○]  Search                                                             ComfyUI │
│ ┌───────────────────────────────────────────────────────────────────────────────────────────┬─┐ │
│ │                                                                                           │█│ │
│ └───────────────────────────────────────────────────────────────────────────────────────────┴─┘ │
│ Generating with gemma4-26b-uncensored:latest...                                      [  Stop]  │
└─────────────────────────────────────────────────────────────────────────────────────────────────┘
```

### Skills Picker & Theme Editor Modals

```text
┌──────────── Skills — ComfyUI ─────────────┐   ┌────────── Theme & Font Editor ──────────┐
│  Active: 2 skills (~4,480 tok) • pinned   │   │  Font Size (Ctrl +/-/0):  [−]  11  [+]  │
│ ┌───────────────────────────────────────┐ │   │  [Sync Omarchy (Gruvbox)] [✓] Auto-sync │
│ │ [✓] qwen-image-2.1-edit (~3,010 tok)  │ │   │                                         │
│ │     ~/.agents/skills/qwen-image-2.1…  │ │   │  Omarchy Themes: [Gruvbox            ▾] │
│ │ [✓] moss (~1,470 tok)                 │ │   │  Extra Themes:   [Dracula            ▾] │
│ │     ~/.agents/skills/moss/SKILL.md    │ │   │                                         │
│ │ [ ] omarchy (~4,314 tok)              │ │   │  Background        [██]  #1e1e1e        │
│ │     ~/.gemini/config/skills/omarchy…  │ │   │  Panels / Fields   [██]  #282828        │
│ └───────────────────────────────────────┘ │   │  Text              [██]  #d4be98        │
│ [+ Add File…] [+ New Skill…] [Clear] [X]  │   │  Accent            [██]  #7daea3        │
└───────────────────────────────────────────┘   │  Muted / Labels    [██]  #7c6f64        │
                                                │     [Apply] [Reset Defaults] [Close]    │
                                                └─────────────────────────────────────────┘
```

---

## Features & Fixes

### Rich Markdown, LaTeX & Thinking Rendering
- **CommonMark + GFM AST renderer (`markdown-it-py`)** in the Response pane (throttled while streaming, flushed on completion, preserved raw in `~/.ollama_gui.json`):
  - Full CommonMark + GFM token AST: headings (`#`–`####`), arbitrary nested **bold**, *italic*, ***bold italic***, ~~strikethrough~~, literal `inline code` (and **`bold code`**), fenced code blocks (with language tag & recessed background), nested bullet & ordered lists, horizontal rules, and clickable `[links](url)`.
  - **Tables:** Aligned monospace columns computed from exact rendered character widths, column alignment (`:---`, `:---:`, `---:`), full inline Markdown/LaTeX inside header & body cells, plus multi-line `<br>` cell splitting.
  - **Blockquotes:** Full nested AST rendering inside `> ` blocks — nested quotes (`> >`), headings, lists, horizontal rules, GitHub callout alerts (`[!NOTE]`, `[!TIP]`, `[!IMPORTANT]`, `[!WARNING]`, `[!CAUTION]`), and fenced code blocks.
  - **LaTeX math to Unicode:** Integrated into the `markdown-it-py` block & inline parser — converts inline `$...$`, `\(...\)`, and display `$$...$$` / `\[...\]` into Unicode (arrows like `$\rightarrow$` → `→`, Greek alphabet, fractions, roots, operators/relations, superscripts/subscripts) while leaving currency (`$5 and $10`, `$5-$10`) and code spans strictly untouched.
  - **Thinking toggle & formatted `[thinking]` blocks (`● Thinking`):** Capability-aware `round-toggle` switch (auto-disabled for non-thinking models via `/api/show`) that sends Ollama's `think` parameter; reasoning traces render in a brighter tinted italic card through the same AST Markdown renderer.
  - **Formatted / Raw toggle (`● Formatted` / `Ctrl+Shift+R`):** Default-on `round-toggle` above the Response pane to switch between formatted Markdown and untouched raw monospace text while keeping your scroll position.

### Context Management & Real Auto-Compression
- **Multi-turn `/api/chat` history** stored per session with accurate token tracking (`prompt_eval_count + eval_count`).
- **Automatic context compression (`☑ Auto compress`, on by default):**
  - Triggers at **≥ 85% of active `num_ctx`** — both proactively before a large prompt crosses the threshold and automatically after a turn finishes.
  - Summarizes older turns (including rolling up prior summaries) via Ollama (`temperature=0.2`, `think=False`) while keeping the most recent user+assistant turn verbatim and leaving your full visible chat log untouched.
  - Reports live compression progress and summaries right in the universal green bottom status bar (e.g. ` Auto-compressed 6 msgs (72,400 → ~1,180 tok)`).
- **On-demand `` Compact button:** Icon button (`SymbolOutline.TButton`, matching Preload) placed right next to the `Ctx:` meter to compress older turns at any time.

### Loop Protection & Stream Control
- **Transforming `Send` / `Stop` button (`Ctrl+.`):** Fixed-width button aligned with the right edge of the Prompt/Response scrollbars; turns into a red **Stop** button while generating or preloading, immediately closing the HTTP stream so Ollama aborts GPU work.
- **Automatic repetition-loop circuit breaker:** Monitors both `[thinking]` and final output while streaming; automatically aborts if the same 16–300 char phrase repeats 4× consecutively or the same line repeats 5× consecutively.
- **`repeat_penalty` control (`\uf079`, `Ctrl+R`):** Defaults to `1.15` (with `repeat_last_n: 128`) and persists in `~/.ollama_gui.json`.

### Per-Session Skills (`SKILL.md` / `SKILLS.md`)
- **Top-bar `Skills` picker (`Skills (N)` when active):** Attach one or more Markdown skill files per session, with live token estimates and hover summary tooltip.
- **Pinned `role: "system"` injection:** Loaded skills are read fresh from disk on every submit (live edits apply immediately), stripped of YAML frontmatter, and pinned at message index `0` so Ollama reuses its KV cache across turns and auto-compression never summarizes your skills away.
- **Auto-discovery folders:**
  1. `~/.config/ollama-gui/skills/` (personal `ollama-gui` skills; also where **`+ New Skill…`** scaffolds new `SKILL.md` templates)
  2. `~/.agents/skills/` (shared agent skills)
  3. `~/.gemini/config/skills/` (Omarchy / Gemini skills)
  - Picks up both `*.md` and `<subfolder>/SKILL.md` / `SKILLS.md`, plus **`+ Add File…`** for any file anywhere on disk.

### Sessions & Resizable Layout
- **Collapsible Sessions sidebar (`«` / `»` or `Ctrl+B`):** Collapses and expands in a single layout pass without unmapping or shifting the Prompt/Response split, remembers width and collapsed state, and pairs with an inline **Session switcher dropdown** right-aligned above the Prompt area (showing `` on remotely open sessions and triggering the `Session Already Open` modal if selected).
- **Full session management:**
  - Reorder via drag-and-drop, `↑` / `↓` buttons, or `Alt+Up` / `Alt+Down` (**top session is always the default on launch**).
  - Create (`+`), duplicate (`\uf24d`, opens a themed modal to either **` Fork`** — cloning the session and automatically compressing its context history in the background — or start **` Fresh`** with empty context while keeping the session's model and attached skills), rename (`\uf040` / double-click / `F2`), and delete (`−`, with a themed `` warning confirmation modal showing message/token impact and defaulting focus to ` Cancel`).
  - **Per-session API URL & per-model settings persistence:** Each session remembers its own Ollama API endpoint (`session_apis`) and keys all model settings (`num_ctx`, `temperature`, `repeat_penalty`, `Thinking`, plus last-selected model) to `(session → API URL → model)` in `session_model_settings`. Switching sessions or models immediately restores that exact model's saved settings, and switching to a different API URL automatically resets stale telemetry and refreshes `/api/tags` + `/api/ps` (while switching between sessions on the same server stays instant).
  - **Multi-instance session locking & safe merge:** Running multiple `ollama-gui` windows tracks live session ownership via `$XDG_RUNTIME_DIR/ollama-gui-<uid>/instances/<pid>.json` (auto-cleaning stale PIDs), marks remotely open sessions in amber with **``** (`\uf023`), protects `~/.ollama_gui.json` with `fcntl.flock` + atomic per-session read-merge-write so windows never clobber each other, and opens a themed **`Session Already Open`** decision modal (on both 2nd-window launch when the default session is locked and when clicking any locked session) letting you **Close/Cancel** (default focus), **Switch** to an unlocked session, ** Fork** (with auto-compress), start ** Fresh**, or ** Force** open.
  - Borderless `ttk.Treeview` keeps the **active session** permanently highlighted in bold near-black text on your theme's accent color, and auto-scrolls Response to the newest text on switch.
- **Smooth resizable panes & scrollbars:** Flat 1-level `place()` splitters with stationary right-anchored controls/scrollbars and hover-highlighted horizontal/vertical sashes (positions persisted in `~/.ollama_gui.json` and auto-clamped cleanly on window resize/tiling), plus themed vertical scrollbars on both Prompt and Response.

### Live Telemetry & Model Controls
- **Top-right telemetry cluster:**
  - Context consumption readout + slim progress bar (accent → amber ≥ 75% → red ≥ 90%).
  - Compact **`GPU %`** badge polled every 3s from `/api/ps` (green `100%`, amber on CPU spill, red CPU-only, with hover tooltip showing exact `VRAM / Total GiB`, CPU spill, and loaded context length).
  - Live streaming **`tk/s`** speed, locking to Ollama's exact `eval_count / eval_duration` on completion.
- **Compact symbol bottom bar** (with hover tooltips):
  - **Preload (`\uf2db` microchip):** Warms the selected model into VRAM (`POST /api/generate` with `prompt: ""` and current `num_ctx`) and immediately refreshes `GPU %`.
  - **Model (`Ctrl+M`):** Expanding dropdown.
  - **Context (`\uf1c0` Auto-reset button, `Ctrl+K`):** Queries `/api/show` for `serving_context_length` and `max_ctx`, displaying `<ctx> ✦` when in Auto mode; clicking the icon button resets to Auto. Presets from `1,024` to `262,144` in fine increments (including `80K`, `112K`, `160K`, `192K`, `224K`, `262K`) plus direct typing with `k` shorthand (e.g. `12k`, `88k`).
  - **Temperature (`\uf2c9` Auto-reset button, `Ctrl+T`):** Queries `/api/show` `parameters` for the model's default temperature (or Ollama's `0.8` default), showing `<val> ✦` in Auto mode or `0.0`–`2.0`; clicking the icon button resets to Auto.
  - **Repeat penalty (`\uf079` Auto-reset button, `Ctrl+R`):** Queries `/api/show` `parameters` for the model's default repeat penalty (or Ollama's `1.1` default), showing `<val> ✦` in Auto mode or `0.5`–`2.0`; clicking the icon button resets to Auto.
  - **Refresh (`\uf021`):** Refreshes `/api/tags` and model metadata.

### HiDPI, Wayland/Hyprland & Omarchy Fixes
- **HiDPI scaling & fonts:** Initializes Tk with `scaling=2.13` (configurable via `ui_scaling`), resolves system `sans-serif` / `monospace` fonts, and supports live font zoom (`Ctrl+=` / `Ctrl+-` / `Ctrl+0`).
- **Hyprland/XWayland-safe UI overlays:**
  - Custom in-window `ThemedDropdown` replaces `ttk.Combobox` (eliminating X11 `override_redirect` + `globalGrab` click bugs under Hyprland).
  - Delayed (450 ms) in-window `place()` tooltips replace `tk.Toplevel` tooltips (eliminating Hyprland focus flicker and swallowed clicks).
- **Response auto-copy on selection:** Dragging, double-clicking, or triple-clicking in **Response** copies to both the Tk clipboard and Wayland (`wl-copy`), clears the selection, and confirms in the status bar (disabled in **Prompt** so normal text editing works).
- **Clean selection over Markdown:** Raises `"sel"` above all Markdown tags and defers streaming re-renders while actively dragging a selection.
- **Omarchy Theme Sync:** Auto-discovers all installed Omarchy themes from `/usr/share/omarchy/themes/` and `~/.config/omarchy/themes/` (`colors.toml`), supports one-click **Sync Omarchy** and live **Auto-sync** via `theme.generation`, plus 11 curated extra themes and custom color pickers.
- **Bug fixes over upstream:** Fixed `"end"` sentinel newline accumulation on session save/load, fixed thread-safe UI queue marshaling, bumped request timeouts (`30s` tags/show, `600s` chat/preload), and brightened status bar text.

---

## Keyboard Shortcuts

| Shortcut | Action |
| --- | --- |
| `Ctrl+Enter` | Send prompt (clears Prompt and resets cursor to top) |
| `Ctrl+.` | Stop active generation or preload |
| `Ctrl+B` | Collapse / expand Sessions sidebar |
| `Ctrl+Shift+R` | Toggle Raw / Formatted Markdown view |
| `Ctrl+M` | Open Model dropdown |
| `Ctrl+K` | Focus Context size (`Down` for list, or type e.g. `80k` + `Enter`) |
| `Ctrl+T` | Focus Temperature (`Down` for list, or type e.g. `0.8` + `Enter`) |
| `Ctrl+R` | Focus Repeat penalty (`Down` for list, or type e.g. `1.15` + `Enter`) |
| `Ctrl+L` / `Esc` | Close open dropdown and focus Prompt |
| `Ctrl+=` / `Ctrl+-` / `Ctrl+0` | Increase / decrease / reset font size |
| `F2` / Double-click | Rename selected session (in Sessions list) |
| `Alt+Up` / `Alt+Down` | Move selected session up / down (in Sessions list) |

---

## Requirements & Install (Arch Linux)

```sh
sudo pacman -S python tk python-ttkbootstrap python-markdown-it-py wl-clipboard
```

Symlink into `~/.local/bin` and `~/.local/share/applications`:

```sh
./install.sh
```

This creates:
- `~/.local/bin/ollama-gui` → `ollama_gui.py`
- `~/.local/share/applications/ollama-gui.desktop` → `ollama-gui.desktop`

User state and preferences are persisted in `~/.ollama_gui.json` (sessions, chat history, per-session API URLs, `(session → API URL → model)` settings for `num_ctx`/`temperature`/`repeat_penalty`/`thinking_enabled`, per-session skills/compression badges, theme, Omarchy auto-sync, font size, UI scaling, pane positions, sidebar state, and `auto_compress`).
