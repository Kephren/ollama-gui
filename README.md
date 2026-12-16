<p align="center">
  <img src="assets/ollama-gui.png" alt="ollama-gui" width="720" />
</p>

<div align="center">
  <blockquote><em>It really whips the Ollama's @$$!</em></blockquote>
</div>

# ollama-gui

**A mature, daily-driver native desktop workbench for local and remote [Ollama](https://ollama.com/) LLMs** — built in lightweight Python/Tkinter (`ttkbootstrap`) with zero Electron bloat and tuned specifically for **HiDPI Linux / Wayland / Hyprland / Omarchy** desktops.

What started as a fork of [mehmetbayoglu/Ollama-gui](https://github.com/mehmetbayoglu/Ollama-gui) (`0.2.0`, **GPL-3.0**, see [`LICENSE`](LICENSE)) has grown into a full-featured local LLM studio engineered for serious multi-session workflows:

- **Deep, granular configuration & persistence:** Every session owns its own Ollama API endpoint, chat history, skills, and nested `(session → API URL → model)` tuning (`num_ctx`, `temperature`, `repeat_penalty`, `Thinking`) with automatic `/api/show` default detection (`✦`) and explicit `— saved` status confirmation on every UI change.
- **True multi-window concurrency:** Run as many windows side by side as you like — live PID presence tracking flags remotely open sessions in amber (``), `fcntl.flock` atomic merge-saves prevent cross-window data loss, and an interactive **`Session Already Open`** modal lets you switch, **`Fork`**, start **`Fresh`**, or **`Force`** open cleanly.
- **Long-context & GPU mastery:** Real background auto-compression at 85% `num_ctx` (plus on-demand compaction and auto-compressed session forking), one-click VRAM preloading, live `Ctx:` / `GPU %` / `tk/s` telemetry, instant stream cancellation, and an automatic repetition-loop circuit breaker.
- **Full AST Markdown, LaTeX, Search & Entry Controls:** Powered by `markdown-it-py` for exact-width GFM tables, nested blockquotes & GitHub alerts, Unicode LaTeX math, formatted `[thinking]` cards, instant **` Markdown`** (`Ctrl+M`) / Raw toggling, in-session Results Search (`Ctrl+F`), Global Search across all sessions (`Ctrl+Shift+F`), per-entry in-place **Edit (`✎` / `Alt+E`) & Delete (``)**, and drag-to-copy selection in Response.
- **Private-first Hybrid Online Mode, Local Planning Workspaces & LAN ComfyUI (zero API keys, zero Docker):** Local/offline by default (`  Send`). Attach a per-session **` Workspace`** (`Alt+W`) to read, discuss, edit in Prompt (with full Vim & spellcheck), and save Markdown, plain-text, and data planning documents (`.md`, `.txt`, `.json`, `.yaml`, `.toml`, `.csv`, etc.) with configurable **Approval / Diff** vs **YOLO** write modes. Flip **` Diffusion`** (`Ctrl+Shift+G`, completely independent of `Online`) to draft ```` ```prompt ```` cards and generate images on your own local/remote ComfyUI server using exported API workflows (`~/.config/ollama-gui/comfy-workflows/`), with full-res PNGs saved to `~/Pictures/ollama-gui/` and rendered inline automatically. Flip **` Online`** (saved per session) for AI-first native tool-calling (web search, webpage reading with `og:image`, and Wikipedia/Wikimedia photo lookup) plus **`[]`** direct web search + AI summaries. Toggle **` Images`** in the Response header anytime to show inline thumbnails or collapse all images to compact clickable links.
- **Reusable per-session Skills & desktop-native polish:** Pin live-reloaded `SKILL.md` prompts at index `0` for KV-cache reuse, enjoy flicker-free single-pass resizing with a collapsible sidebar, inline Session switcher, sticky Response auto-scroll (`` jump-to-bottom), Hyprland-safe dropdowns/tooltips, 3-plane keyboard shortcuts (`Ctrl+/`), custom SVG app icon, and live Omarchy theme syncing.

---

## Screenshots

### Main Window

<p align="center">
  <img src="assets/screenshot-main.png" alt="ollama-gui main window" width="820" />
</p>

<p align="center">
  <sub><em>Live capture on Arch / Hyprland / Omarchy (Gruvbox Material) — showing top model controls with <code>✦</code> Auto defaults, clickable Online web-search citations, inline side-by-side ComfyUI batch renders (<code>moss-turbo ×2</code>), the <code>Thinking</code> / <code>Diffusion</code> / <code>Online</code> / <code>Images</code> toggles, inline Session switcher, and direct <code>[]</code> / <code>[]</code> buttons next to <code>Send</code>.</em></sub>
</p>

### Focus Mode & Modal Diagrams

#### Focus Mode (Collapsed Sidebar via `Ctrl+Shift+S` & Active Generation)

```text
┌─────────────────────────────────────────────────────────────────────────────────────────────────┐
│ [»] API: [http://192.168.1.50:11434] [ Save API] [ Theme] [ Skills] [ ComfyUI] [ Workspace]│
├─────────────────────────────────────────────────────────────────────────────────────────────────┤
│ [] [gemma4:26b                            ▾] [][65,536 ✦ ▾] [][1 ✦ ▾] [][1.15 ▾] [↻]        │
│ [●]   Markdown   [○]   Brief   [●]   Images  []  [] Ctx: 9.8k/65.5k [██░] GPU 100% 39.8 tk/s │
│ ┌───────────────────────────────────────────────────────────────────────────────────────────┬─┐ │
│ │ > Draft a Qwen-Image 2.1 edit prompt keeping the original lighting intact                 │█│ │
│ │                                                                                           │ │ │
│ │ ┃ TIP: Keep Turbo LoRA at 0.8–0.9 and bump steps to 8 if outputs look overcooked.         │ │ │
│ └───────────────────────────────────────────────────────────────────────────────────────────┴─┘ │
│ ─────────────────────────────────────────────────────────────────────────────────────────────── │
│ [●]   Thinking   [○]   Diffusion   [○]   Online                          [ComfyUI         ▾] │
│ ┌───────────────────────────────────────────────────────────────────────────────────────────┬─┐ │
│ │                                                                                           │█│ │
│ └───────────────────────────────────────────────────────────────────────────────────────────┴─┘ │
│ Generating with gemma4:26b...                                                         [  Stop] │
└─────────────────────────────────────────────────────────────────────────────────────────────────┘
```

#### Multi-Instance Lock & Confirmation Modals

```text
┌──────────── Session Already Open ─────────────┐   ┌──────────── Duplicate Session ────────────┐
│    'Coding Chat' is open in another window   │   │  Duplicate 'Coding Chat'                  │
│     Running in PID 4182                       │   │  Name: [Coding Chat (copy)              ] │
│ ┌───────────────────────────────────────────┐ │   │                                           │
│ │ Switch to an unlocked session             │ │   │  [  Cancel]        [  Fresh] [  Fork]  │
│ │ [Research                  ▾]  [  Open]  │ │   └───────────────────────────────────────────┘
│ └───────────────────────────────────────────┘ │
│ ┌───────────────────────────────────────────┐ │   ┌───────────── Delete Session ──────────────┐
│ │ Or start a copy of 'Coding Chat'          │ │   │    Delete 'Scratch'?                     │
│ │ Name: [Coding Chat (copy)              ]  │ │   │  Permanently deletes transcript & 8 msgs  │
│ │                       [  Fresh] [  Fork]│ │   │  (~4,120 tok). This cannot be undone.     │
│ └───────────────────────────────────────────┘ │   │                                           │
│  [  Close]                        [  Force] │   │  [  Cancel]                 [  Delete]  │
└───────────────────────────────────────────────┘   └───────────────────────────────────────────┘
```

#### Skills Picker & Theme Editor Modals

```text
┌──────────── Skills — ComfyUI ───────────────┐   ┌────────── Theme & Font Editor ────────────┐
│  Active: 2 skills (~4,480 tok) • pinned     │   │  Font Size (Ctrl +/-/0):  [−]  11  [+]    │
│ ┌─────────────────────────────────────────┐ │   │  [Sync Omarchy (Gruvbox)] [✓] Auto-sync   │
│ │ [✓] qwen-image-2.1-edit (~3,010 tok)    │ │   │                                           │
│ │     ~/.agents/skills/qwen-image-2.1…    │ │   │  Omarchy Themes: [Gruvbox              ▾] │
│ │ [✓] moss (~1,470 tok)                   │ │   │  Extra Themes:   [Dracula              ▾] │
│ │     ~/.agents/skills/moss/SKILL.md      │ │   │                                           │
│ │ [ ] omarchy (~4,314 tok)                │ │   │  Background        [██]  #1e1e1e          │
│ │     ~/.gemini/config/skills/omarchy…    │ │   │  Panels / Fields   [██]  #282828          │
│ └─────────────────────────────────────────┘ │   │  Text              [██]  #d4be98          │
│ [+ Add File…][+ New Skill…][Clear][  Close]│   │  Accent            [██]  #7daea3          │
└─────────────────────────────────────────────┘   │  Muted / Labels    [██]  #7c6f64          │
                                                  │   [Apply]  [Reset Defaults]  [  Close]   │
                                                  └───────────────────────────────────────────┘
```

---

## Features & Fixes

### Rich Markdown, LaTeX & Thinking Rendering
- **CommonMark + GFM AST renderer (`markdown-it-py`)** in the Response pane (throttled while streaming, flushed on completion, preserved raw in `~/.ollama_gui.json`):
  - Full CommonMark + GFM token AST: headings (`#`–`####`), arbitrary nested **bold**, *italic*, ***bold italic***, ~~strikethrough~~, literal `inline code` (and **`bold code`**), fenced code blocks (with language tag & recessed background), nested bullet & ordered lists, horizontal rules, and clickable `[links](url)`.
  - **Tables:** Aligned monospace columns computed from exact rendered character widths, column alignment (`:---`, `:---:`, `---:`), full inline Markdown/LaTeX inside header & body cells, plus multi-line `<br>` cell splitting.
  - **Blockquotes:** Full nested AST rendering inside `> ` blocks — nested quotes (`> >`), headings, lists, horizontal rules, GitHub callout alerts (`[!NOTE]`, `[!TIP]`, `[!IMPORTANT]`, `[!WARNING]`, `[!CAUTION]`), and fenced code blocks.
  - **LaTeX math to Unicode:** Integrated into the `markdown-it-py` block & inline parser — converts inline `$...$`, `\(...\)`, and display `$$...$$` / `\[...\]` into Unicode (arrows like `$\rightarrow$` → `→`, Greek alphabet, fractions, roots, operators/relations, superscripts/subscripts) while leaving currency (`$5 and $10`, `$5-$10`) and code spans strictly untouched.
  - **Thinking toggle & formatted `[thinking]` blocks (` Thinking` / `Ctrl+Shift+T`):** Capability-aware `round-toggle` switch (auto-disabled for non-thinking models via `/api/show`) that sends Ollama's `think` parameter and persists per `(session → API URL → model)`; reasoning traces render in a brighter tinted italic card through the same AST Markdown renderer.
  - **Response Display Controls (` Markdown` `Ctrl+M`, ` Brief` `Ctrl+Shift+H`, ` Images` `Ctrl+Shift+I`):** Grouped cleanly on the left of the Response header bar:
    - **` Markdown`** (default ON) toggles between rendered Markdown and raw monospace text while keeping scroll position.
    - **` Brief`** collapses `[thinking]` blocks to a slim 1-line clickable header (`▸  Thinking (142 words)`), folds tool-activity `[!NOTE]` search/lookup boxes into 1-line clickable summaries (`▸  Web search — 5 links`) while keeping `[!WARNING]` errors visible, trims decorative `---` rules, and tightens vertical spacing — click any collapsed header to expand or collapse it individually.
    - **` Images`** (default ON, saved per session) toggles inline image rendering across Response for **both** local ComfyUI/Diffusion renders and web/Wikimedia images — turning it OFF collapses all images to compact clickable `[ caption]` links. Privacy-safe: when `Online` is OFF, local ComfyUI images and disk-cached thumbnails render normally while uncached `http(s)` URLs never hit the network.
  - **Results Search (`Ctrl+F`) & Global Search (`Ctrl+Shift+F`):**
    - **Find in Results (`Ctrl+F` or `` button in Response header):** Opens a compact bar above Results with **Regex (`.*`)** and **Match case (`Aa`)** toggles, live amber highlights, `Enter`/`Shift+Enter` navigation, and an `All…` button to jump straight into Global Search.
    - **Global Search across all sessions (`Ctrl+Shift+F`):** Searches Results across every session (with optional Regex `.*` and Match case `Aa`), a live highlighted preview pane, and one-click/`Enter` jump directly to that session and matched line (respecting multi-window locks). Includes an optional **`All session data`** checkbox (OFF by default) that expands search to everything inside every session: Results, session name, API URL, active & per-model settings, model names, skills, ComfyUI config, mode toggles, compression info, prompt history, and unsent drafts.

### Context Management & Real Auto-Compression
- **Multi-turn `/api/chat` history** stored per session with accurate token tracking (`prompt_eval_count + eval_count`).
- **Automatic context compression (enabled by default):**
  - Triggers at **≥ 85% of active `num_ctx`** — both proactively before a large prompt crosses the threshold and automatically after a turn finishes.
  - Summarizes older turns (including rolling up prior summaries) via Ollama (`temperature=0.2`, `think=False`) while keeping the most recent user+assistant turn verbatim and leaving your full visible chat log untouched.
  - Reports live compression progress and summaries right in the universal green bottom status bar (e.g. `  Auto-compressed 6 msgs (72,400 → ~1,180 tok)`).
- **On-demand `` Compact button (`Ctrl+Shift+A`):** Icon button (`SymbolOutline.TButton`, matching Preload) placed right next to the `Ctx:` meter to compress older turns at any time.
- **Per-entry In-Place Edit (`✎` / `Alt+E`) & Delete (``):** Every `[model: ...]` entry header in Results (normal chat, Online, direct web searches, and direct ComfyUI renders) includes two decoupled hoverable icons:
  - **`✎` Edit in place (or `Alt+E` for the latest entry):** Loads that entry's prompt into the composer (`Update` button, `Esc` cancels and restores your previous draft), re-runs using the context up to that entry (or directly in ComfyUI for ComfyUI entries), and splices both the streamed reply and the updated `(user, assistant)` context pair right back into its original slot while keeping later entries intact.
  - **`` Delete entry:** Opens a themed confirmation modal (`Enter` confirms, `Esc` cancels) that removes the entry from Results and active LLM context (`session_messages`, adjusting `Ctx:`), leaves already-compressed summaries untouched, and offers a checked-by-default option to also delete saved ComfyUI PNG file(s) from disk.
- **Hybrid Offline / ` Online` mode (`Ctrl+Shift+W`, saved per session, default OFF):**
  - **Private & local by default:** When `Online` is OFF, `ollama-gui` makes zero web calls and sends zero tool schemas (`  Send`).
  - **AI-first Online mode (`  Send`):** Turning `Online` ON switches the Send button to **`  Send`** and equips tool-capable models (auto-detected via `/api/show`) with pure-stdlib live web search (DuckDuckGo Lite snippets), SSRF-safe webpage reading (HTML-to-text + `og:image`/`twitter:image` preview extraction), and official **Wikipedia `pageimages` + Wikimedia Commons JSON API** photo lookup (canonical lead portraits + filtered JPEG/PNG/WebP photos with `utm_*` tracking stripped — zero fragile scraping, capped at 3 tool rounds, natural replies without internal tool jargon). The model thinks first and answers locally whenever possible, calling the web only when live/uncertain facts or visual references are needed, streaming clickable `[Title](url)` citations (opening in your default browser via `xdg-open`), and prefetching image thumbnails asynchronously in the background (SSRF-validated, 8 MB cap, EXIF-oriented, bounded LRU RAM + `~/.cache/ollama-gui/images/` disk cache). Models without tool support gracefully fall back to direct search.
  - **Direct Web Search + AI Summary (`[]` next to `Send`, `Ctrl+Shift+Enter`):** Visible only when `Online` is ON; immediately runs a fast DuckDuckGo Lite snippet search (plus Wikimedia photo lookup on visual prompts) and asks the model to organize and summarize the results with clickable source links. Rate-limit / anti-bot challenges are clearly reported in the status bar and Response callout without crashing.
- **Per-Session Planning Workspace & Side-by-Side Document Column (` Workspace` `Alt+W`, `Alt+D`, default OFF):**
  - **Local, sandboxed & per-session:** Attach any local folder (or create one directly via **`+ Folder…`** inside the Workspace modal) to a session (folder, write mode, open/closed column state, and active document all persist per session in `~/.ollama_gui.json`, completely independent of `Online`). Strictly jailed to that canonical folder (blocks `..`, symlink escapes, hidden dotfiles/dotdirs, binaries, and code files) and focused on planning documents: **Markdown, plain text, and common data files** (`.md`, `.markdown`, `.txt`, `.rst`, `.org`, `.log`, `.json`, `.yaml`, `.yml`, `.toml`, `.csv`, `.tsv`, `.ini`, `.conf`, `.xml`).
  - **Full-height Document Column (`Alt+D` or `` button in Response header):** Spans from the top of Results (right below the shared `Markdown`/`Brief`/`Images`/`Ctx` bar) all the way to the bottom of the app with a draggable vertical sash (double-click resets 50/50) and its own bottom **Document Info Bar** (format, lines, words, `~tokens`, size, write mode, and live unsaved/diff status). Always pretty-formatted through the same Markdown/LaTeX/GFM-table engine (data files render in clean fenced blocks) and controlled in lockstep by the same **` Markdown`** (`Ctrl+M`) toggle! Includes a document switcher dropdown, **`Diff`/`Doc`** toggle (works for both recent LLM edits and unsaved Prompt edits), **`✎`** to pull into Prompt, **``** to open externally, and **`×`** to hide.
  - **Source-aware horizontal scroll alignment:** When the LLM updates a document, Column 2 aligns the first changed hunk horizontally beside the **Results** pane; when you edit a document yourself in **Prompt**, Column 2 aligns the rendered line horizontally beside your **Prompt cursor**.
  - **Configurable write modes (inline Approval / Diff vs YOLO):** Choose **`Approval / Diff`** (default — displays a color-coded unified diff and inline **`Approve`** (`Alt+Y`) / **`Reject`** (`Alt+N`) bar right inside the Document column while keeping your full conversation visible) or **`YOLO`** (writes immediately on your explicit directive, refreshes Column 2 in real time, and still saves rolling timestamped backups in `.ollama-gui-backups/` on every overwrite).
  - **Native Ollama document tools, fast preloading & auto-disarming writes:** Equips tool-capable models (e.g. Gemma 4) with `list_workspace_files`, `read_workspace_file`, `write_workspace_file`, `edit_workspace_file`, and `append_workspace_file` (plus auto-pinned [`skills/workspace/SKILL.md`](skills/workspace/SKILL.md), zero tokens when OFF). Pre-injects the active open document in Column 2 so Gemma applies surgical `edit_workspace_file` changes in 1 round (skipping redundant read round-trips and verbose post-edit thinking), arms write tools on explicit file directives (*"Save this to `roadmap.md`"*, **`/write <instruction>`**) or—when Column 2 is open and you aren't drafting an image prompt—natural document edit phrases (*"Update the Executive Summary title..."*), and **auto-disarms immediately after each edit** (just like ComfyUI) so follow-up messages return cleanly to read-only chat.
  - **Shortened clickable links + clean Commit/Cancel Prompt file editor:** Saved/read workspace files render in Results as shortened clickable links (e.g. `roadmap.md` pointing to the full canonical `file://` path, opening in your default OS editor) with an inline **`✎`** pill right beside each link. Pulling a document into Prompt (`✎` pill, Column 2 `✎` button, Workspace modal, or **`/edit <file>`**) gives you full Vim + spellcheck editing with horizontally aligned live Markdown preview (plus live unsaved **`Diff`** toggle), preserves your chat draft, shows a slim file header (` <file>`, `● modified`, checkpoint ``, ` Commit & Discuss`), and turns the bottom Chat row into **` Cancel`** (`Esc` / `:q`; **`Ctrl+L`** / `:q!` force-discard) + **` Commit`** (`Ctrl+Enter` / `:wq` / `:x` saves & returns cleanly to LLM chat; `:w` saves without exiting). Create empty files anytime from the Workspace file browser (**`+ New File…`**), by LLM directive (*"create an empty `notes.md`"*), or via **`/new <file.md>`**, alongside zero-LLM-roundtrip **`/save <file.md>`**, **`/read <file>`**, **`/open <file>`**, and **`/ws`** with live filename autocomplete.
- **Private LAN ComfyUI Text-to-Image (` Diffusion` toggle `Ctrl+Shift+G` & ` ComfyUI` modal `Alt+G`, default OFF):**
  - **Optional & off by default:** Setting up a ComfyUI server and exporting API workflows is non-trivial, so **` Diffusion`** defaults to OFF (zero overhead, zero extra tool schemas or skill tokens until you opt in). Completely independent of **` Online`** — talks only to your own local/LAN ComfyUI HTTP API (`/prompt`, `/queue`, `/history`, `/view`, `/interrupt`, `/system_stats`, `/object_info`) with zero internet access required.
  - **Workflow templates (`~/.config/ollama-gui/comfy-workflows/*.json`):** Drop any ComfyUI **Export (API)** workflow JSONs (e.g. `moss-turbo.json`, `moss-quality.json`, `qwen-turbo.json`, `qwen-quality.json`). Auto-detects Positive/Negative `CLIPTextEncode`, `SeedNode` / `KSampler` seed, `ResolutionSelector` (`megapixels` + `aspect_ratio`) or `EmptyLatentImage` (`width`/`height`), `KSampler` defaults, and `CacheCleaner` nodes.
  - **ComfyUI Settings modal (top-bar `  ComfyUI`, `Alt+G`):** Configure server URL (with async **Test** button showing remote GPU/VRAM and pulling live V1/V3 `ResolutionSelector` & `KSampler` dropdown choices — also auto-synced before first render, with automatic closest-ratio snapping so non-standard ratios like `4:5` never fail validation), per-session workflow selection, **Batch (`1`–`4`, default `1`)**, configurable **Thumbnail height (`Thumb px`, default `320` px, presets `224`–`768` or custom `120`–`1200` px — live-resizes existing ComfyUI previews on Save)**, optional initial overrides (`✦` = workflow default) for **Megapixels** (with a Max MP safety cap), **Aspect Ratio**, **Steps**, **CFG**, **Sampler**, **Scheduler**, and local output directory (`~/Pictures/ollama-gui`).
  - **Smart sequential batches & `CacheCleaner` handling:** Setting Batch `2`–`4` (or asking the AI for multiple variations) runs the workflow sequentially with fresh random seeds without mutating latent `batch_size`, automatically turns `CacheCleaner.clean_cache` **off** for intermediate batch runs and **back on** for the final run to avoid cache-artifact issues, and displays all results side-by-side in a compact strip.
  - **Prompt Cards (` ```prompt `), live `/` slash commands & per-message tool gating:**
    - When drafting or iterating on image prompts with Ollama, normal conversation automatically keeps `generate_image` **disarmed** so you can refine wording freely without accidental renders; both **` ```prompt ` cards** and labeled prompt blockquotes (e.g. `**The Prompt:**` followed by `> ...`) automatically get 1-click **` Render`** and **` Copy`** action pills (regular code blocks also get **` Copy`**).
    - **Zero-copy-paste rendering:** Click **` Render`** on *any* prompt card/blockquote in history, press **`Alt+Shift+Enter`**, or type **`/render`** (optionally with inline overrides like `/render 2mp 16:9 x4 moss-quality`) to send that exact prompt straight to ComfyUI verbatim with zero LLM round-trip (and if no formatted prompt block exists yet—or you add extra tweak words—`/render` seamlessly routes through Ollama as `/draw`).
    - **Live `/` slash-command menu:** Typing **`/`** in Prompt opens a Hyprland-safe autocomplete popup filtering live as you type (`/render`, `/comfy`, `/draw`, `/prompt`, `/pic`, `/web`, `/copy`, `/workflow <name>`, `/compact`), showing a live snippet preview of the latest `prompt` card for `/render`.
    - **Per-message tool gating (disarms automatically after each turn):** Lookup phrases (*"look up..."*, *"what does X look like"*) or `/pic` / `/web` withhold `generate_image` so the model never draws when you ask for a real photo; explicit render phrases (*"draw..."*, *"render..."*, *"test it"*) or `/draw` arm `generate_image` for that turn only (and skip verbose second thinking blocks on the post-ComfyUI confirmation). Clicking **`[]`** (`Alt+Enter`) still fires whatever literal text is in Prompt directly to ComfyUI, and **Stop (`Ctrl+.`)** sends `/interrupt` (preserving completed batch images). Finished full-res PNGs save to `~/Pictures/ollama-gui/<session>/`, render inline immediately (even with `Online`/`Images` OFF), and open in your default image viewer on click.

### Loop Protection & Stream Control
- **Transforming `  Send` / `  Stop` button (`Ctrl+.`):** Fixed-width button aligned with the right edge of the Prompt/Response scrollbars; turns into a red **Stop** button while generating or preloading, immediately closing the HTTP stream so Ollama aborts GPU work.
- **Automatic repetition-loop circuit breaker:** Monitors both `[thinking]` and final output while streaming; automatically aborts if the same 16–300 char phrase repeats 4× consecutively or the same line repeats 5× consecutively.
- **`repeat_penalty` control (``, `Alt+R` / `Alt+Shift+R`):** Supports per-model Auto detection (`<val> ✦`) or manual `0.5`–`2.0` override (with `repeat_last_n: 128`), persisted per `(session → API URL → model)`.

### Per-Session Skills (`SKILL.md` / `SKILLS.md`)
- **Top-bar `  Skills` picker (`Skills (N)` when active, `Alt+K`):** Attach one or more Markdown skill files per session, with live token estimates and hover summary tooltip.
- **Bundled auto-enabled feature skills (`skills/`):** Ships self-contained [`skills/web-search/SKILL.md`](skills/web-search/SKILL.md), [`skills/image-search/SKILL.md`](skills/image-search/SKILL.md), [`skills/comfyui/SKILL.md`](skills/comfyui/SKILL.md), and [`skills/workspace/SKILL.md`](skills/workspace/SKILL.md) inside the repo — `web-search` and `image-search` auto-pin whenever **` Online`** is ON, `comfyui` auto-pins whenever **` Diffusion`** is ON, and `workspace` auto-pins whenever a session has an enabled **` Workspace`** folder (zero tokens when OFF), shown with `[auto: ...]` badges in the Skills tooltip and picker. Attaching your own custom skill with the same name cleanly overrides the bundled copy without duplicating.
- **Pinned `role: "system"` injection:** Loaded skills are read fresh from disk on every submit (live edits apply immediately), stripped of YAML frontmatter, and pinned at message index `0` so Ollama reuses its KV cache across turns and auto-compression never summarizes your skills away.
- **Auto-discovery folders:**
  1. `~/.config/ollama-gui/skills/` (personal `ollama-gui` skills; also where **`+ New Skill…`** scaffolds new `SKILL.md` templates)
  2. `~/.agents/skills/` (shared agent skills)
  3. `~/.gemini/config/skills/` (Omarchy / Gemini skills)
  - Picks up both `*.md` and `<subfolder>/SKILL.md` / `SKILLS.md`, plus **`+ Add File…`** for any file anywhere on disk.

### Sessions & Resizable Layout
- **Collapsible Sessions sidebar (`«` / `»` or `Ctrl+Shift+S`):** Collapses and expands in a single layout pass without unmapping or shifting the Prompt/Response split, remembers width and collapsed state, and pairs with an inline **Session switcher dropdown (`Alt+S`)** right-aligned above the Prompt area (showing amber `` on remotely open sessions and triggering the `Session Already Open` modal if selected).
- **Full session management:**
  - Reorder via drag-and-drop, `↑` / `↓` buttons, or `Alt+Up` / `Alt+Down` (**top session is always the default on launch**).
  - Create (`+`), duplicate (`❐` — opens a themed modal to either **`  Fork`**, cloning the session and automatically compressing its context history in the background, or start **`  Fresh`** with empty context while keeping the session's API URL, per-model settings, and attached skills), rename (`✎` / double-click / `F2`), and delete (`−`, with a themed `` warning confirmation modal showing message/token impact).
  - All popup modals default keyboard focus to neutral bold **`  Cancel`** / **`  Close`** (`Esc` closes) so accidental `Enter` presses are always safe.
  - **Per-session API URL & `(session → API URL → model)` settings persistence:** Each session remembers its own Ollama API endpoint (`session_apis`, press `Enter` or click `  Save API`) and keys all model settings (`num_ctx`, `temperature`, `repeat_penalty`, `Thinking`, plus last-selected model) to `(session → API URL → model)` in `session_model_settings`. Switching sessions or models immediately restores that exact model's saved settings, and switching to a different API URL automatically resets stale telemetry and refreshes `/api/tags` + `/api/ps` (while switching between sessions on the same server stays instant).
  - **Multi-instance session locking & safe merge:** Running multiple `ollama-gui` windows tracks live session ownership via `$XDG_RUNTIME_DIR/ollama-gui-<uid>/instances/<pid>.json` (auto-cleaning stale PIDs), marks remotely open sessions in amber with **``**, protects `~/.ollama_gui.json` with `fcntl.flock` + atomic per-session read-merge-write so windows never clobber each other, and opens a themed **`Session Already Open`** decision modal (on both 2nd-window launch when the default session is locked and when clicking any locked session) letting you **Close/Cancel** (default focus), **Switch** to an unlocked session, **`  Fork`** (with auto-compress), start **`  Fresh`**, or **`  Force`** open.
  - Borderless `ttk.Treeview` keeps the **active session** permanently highlighted in bold near-black text on your theme's accent color, and auto-scrolls Response to the newest text on switch.
- **Smooth resizable panes, scrollbars & sticky auto-scroll:** Chat-first layout (Model bar → Response → draggable sash → 6-line default Prompt → universal status bar + Send/Stop) built on a flat 1-level `place()` host with stationary right-anchored controls/scrollbars, hover-highlighted sashes (double-click the horizontal divider to reset Prompt to 6 lines; positions persisted and auto-clamped on resize/tiling), and themed vertical scrollbars on both Prompt and Response. Scrolling up during streaming pins your exact reading line without pulling you back down and surfaces a compact **``** jump-to-bottom button flush inside the bottom-right of Response; clicking it or scrolling back to the bottom seamlessly resumes auto-scroll.

### Prompt Composer (Vim Mode, Spellcheck & History)
- **Compact vertical icon rail** tucked inside the Prompt area immediately left of the scrollbar:
  - **`` Expanded Vim mode (`/vim`, default OFF, persisted; `?` in Normal or `:help` opens the dedicated Vim Reference):** `INSERT`, `NORMAL` (block cursor + accent badge), and `VISUAL` / `VISUAL LINE` (`v` / `V`, amber badge, `o` swaps anchor) with its own slim status, live pending-command (`showcmd`), clickable **``** help button & `:` command bar tucked along the bottom of Prompt (keeping the universal app status bar clean). Supports **numeric count prefixes** (`2dd`, `3yy`, `2cc`, `5j`, `3w`, `2W`, `2B`, `d2w`, `d2W`, `2x`, `3p`, `5G`, `5gg`, `2f,`, `2>>`, `2.`, etc.), **word & WORD motions** (`hjkl`, `w`/`W`, `b`/`B`, `e`/`E`, `ge`/`gE`, `0`/`^`/`$`/`_`/`+`/`-`, `gg`/`G`, `{`/`}` paragraphs, `%` matching brackets, `f`/`t`/`F`/`T` + `;`/`,` repeat), **operators & edits** (`i/a/I/A/o/O/s/S`, `x/X/r/D/C/Y/J/~`, `dd/yy/cc/>>/<<`, `dw/dW/cw/cW/df.../d%`, `p/P`, `.` dot-repeat, `u`/`U` undo/redo, Visual `>`/`<`/`~`/`u`/`U`), **text objects** (`iw`/`aw`, `iW`/`aW`, `ip`/`ap`, `i"`/`a"`, `i'`/`a'`, ``i` ``/``a` ``, `i(`/`)`/`b`, `i[`/`]`, `i{`/`}`/`B`, `i<`/`>` in both Normal and Visual), and **`:` Ex commands** (`:w`/`:wq`/`:send`, `:q`/`:clear`, `:s/old/new/[gi]`, `:%s/old/new/[gi]`, `:<line>`, `:noh`, `:set spell`/`nospell`/`novim`, `:help`/`:h`, plus `:render`/`:copy`/`:compact`/`:workflow`). Vim `y`/`d`/`p` sync with the system clipboard, and standard `Ctrl+C`/`V`/`X`/`A`, `Ctrl+Shift+V` paste, smart `Ctrl+Shift+C`, `Ctrl+Z`/`Ctrl+Shift+Z`, `Ctrl+R`, and `Ctrl+Enter` keep working in every mode.
  - **`` Live Hunspell spellcheck & Fish-style inline autocomplete (`/spell`, persisted):** Zero-dependency persistent `hunspell -a` pipe + `bisect` prefix index over `en_US-large`/`en_US` (gracefully disables when `hunspell` is absent) with Damerau-Levenshtein suggestion re-ranking (so real single-word fixes like `Helo → Hello` rank #1 above split-word noise), skipping URLs, `/commands`, `snake_case`, `ALL_CAPS`, numbers, and common AI/tech terms. Right-click any underlined word for instant fix suggestions, **Add to dictionary** (`~/.config/ollama-gui/dictionary.txt`), or session ignore. While typing at the end of a line, Fish-shell style **inline ghost text** predicts whole-prompt continuations from the active session's history as well as active-session terms (3+ chars) and English words (4+ chars) with zero popups or flicker—press **`Tab`** or **`Right`** to accept, or keep typing to ignore; press **`Ctrl+Space`** anytime to open the compact multi-choice + typo-fix menu (`Tab`, `Right`, or `Enter` accepts).
  - **`` Reverse prompt history search (`Ctrl+R`) & persisted history:** Terminal-style in-window lookup filtering the active session's sent prompts live (multi-token case-insensitive match), persisted per session across restarts in `~/.ollama_gui.json` (and backfilled from existing chat/ComfyUI transcripts), plus **`Up`/`Down`** (at line 1 / empty) and **`Ctrl+Up`/`Ctrl+Down`** step recall. Clearing Prompt via **`Ctrl+L`** (or Vim `:clear`/`:q`) automatically saves the cleared text into the session's prompt history so **`↑`** or **`Ctrl+Z`** restores it anytime.
  - **`` Steady / Blinking cursor toggle (default steady/OFF, persisted):** Keeps the text cursor steady by default (`insertofftime=0`) with one-click toggle in the vertical Prompt rail.
- **Modern editor ergonomics:** Full `Undo`/`Redo` (`Ctrl+Z` / `Ctrl+Shift+Z`), word delete (`Ctrl+BackSpace` / `Ctrl+Delete`), **per-session draft preservation** across session switches, and a clean Hyprland-safe in-window **right-click context menu** (spell fixes, Undo/Redo, Cut/Copy/Paste/Select All/Clear — dismisses immediately on outside click, `Esc`, or focus loss).

### Live Telemetry & Model Controls
- **Response-header telemetry cluster:**
  - On-demand **``** Compact button + context consumption readout + slim progress bar (accent → amber ≥ 75% → red ≥ 90%).
  - Compact **`GPU %`** badge polled every 3s from `/api/ps` (green `100%`, amber on CPU spill, red CPU-only, with hover tooltip showing exact `VRAM / Total GiB`, CPU spill, and loaded context length).
  - Live streaming **`tk/s`** speed, locking to Ollama's exact `eval_count / eval_duration` on completion.
- **Compact symbol top bar** (above Response, with hover tooltips and `✦` Auto suffix):
  - **Preload (`` microchip, `Alt+P`):** Warms the selected model into VRAM (`POST /api/generate` with `prompt: ""` and current `num_ctx`) and immediately refreshes `GPU %`.
  - **Model (`Alt+M`):** Expanding dropdown that automatically widens its popup to fit full model names.
  - **Context (`` Auto-reset button, `Alt+C` / `Alt+Shift+C`):** Queries `/api/show` for `serving_context_length` and `max_ctx`, displaying `<ctx> ✦` in Auto mode; clicking the icon button (or `Alt+Shift+C`) resets to Auto. Presets from `1,024` to `262,144` (including `80K`, `112K`, `160K`, `192K`, `224K`, `262K`) plus direct typing with `k` shorthand (e.g. `12k`, `88k`).
  - **Temperature (`` Auto-reset button, `Alt+T` / `Alt+Shift+T`):** Queries `/api/show` `parameters` for the model's default temperature (falling back to Ollama's `0.8` default), showing `<val> ✦` in Auto mode or `0.0`–`2.0`; clicking the icon button (or `Alt+Shift+T`) resets to Auto.
  - **Repeat penalty (`` Auto-reset button, `Alt+R` / `Alt+Shift+R`):** Queries `/api/show` `parameters` for the model's default repeat penalty (falling back to Ollama's `1.1` default), showing `<val> ✦` in Auto mode or `0.5`–`2.0`; clicking the icon button (or `Alt+Shift+R`) resets to Auto.
  - **Refresh (`↻`, `F5`):** Refreshes `/api/tags` and model metadata.
- **Universal green status bar:** Shares the bottom row with `Send`/`Stop`, displays compression progress/summaries and stream metrics, and confirms every persisted UI change (`— saved`).

### HiDPI, Wayland/Hyprland & Omarchy Fixes
- **HiDPI scaling & fonts:** Initializes Tk with `scaling=2.13` (configurable via `ui_scaling`), resolves system `sans-serif` / `monospace` fonts, and supports live font zoom (`Ctrl+=` / `Ctrl+-` / `Ctrl+0`).
- **Hyprland/XWayland-safe UI overlays:**
  - Custom in-window `ThemedDropdown` replaces `ttk.Combobox` (eliminating X11 `override_redirect` + `globalGrab` click bugs under Hyprland), styled to match the Sessions sidebar with near-black `dark_fg` on accent highlight and amber `` on remotely locked entries.
  - Delayed (450 ms) in-window `place()` tooltips replace `tk.Toplevel` tooltips (eliminating Hyprland focus flicker and swallowed clicks).
- **Response auto-copy on selection:** Dragging, double-clicking, or triple-clicking in **Response** copies to both the Tk clipboard and Wayland (`wl-copy`), clears the selection, and confirms in the status bar (disabled in **Prompt** so normal text editing works).
- **Clean selection over Markdown:** Raises `"sel"` above all Markdown tags and defers streaming re-renders while actively dragging a selection.
- **Omarchy Theme Sync:** Auto-discovers all installed Omarchy themes from `/usr/share/omarchy/themes/` and `~/.config/omarchy/themes/` (`colors.toml`), supports one-click **Sync Omarchy** and live **Auto-sync** via `theme.generation`, plus 11 curated extra themes and custom color pickers (gracefully hidden on non-Omarchy systems).
- **Bug fixes over upstream:** Fixed `"end"` sentinel newline accumulation on session save/load, fixed thread-safe UI queue marshaling, fixed inverted Tk focus highlight borders on text areas, bumped request timeouts (`30s` tags/show, `600s` chat/preload), and made async `/api/tags`, `/api/show`, and `/api/ps` callbacks race-safe across API endpoint switches.

---

## Keyboard Shortcuts

Organized into **3 conflict-free modifier planes** designed to avoid **Omarchy**, **CachyOS** (Hyprland & KDE Plasma), **`Super/Meta`**, **`Ctrl+Alt`**, and standard clipboard/text-editing shortcuts. Press **`Ctrl+/`** inside the app at any time to view the live cheat sheet.

### Core Chat & Universal
| Shortcut | Action |
| --- | --- |
| `Ctrl+Enter` | Send prompt (or **Commit & return to chat** when editing a Workspace doc in Prompt) |
| `Ctrl+Shift+Enter` | Direct web search + AI summary (when ` Online` is enabled — keeps Prompt text for quick tweaks) |
| `Alt+Enter` | Send exact literal prompt directly to ComfyUI — skips LLM (when ` Diffusion` is enabled — keeps Prompt text for quick tweaks) |
| `Alt+Shift+Enter` | Render latest ` ```prompt ` card directly in ComfyUI — skips LLM (`/render`) |
| `/` (in Prompt box) | Open live slash-command autocomplete menu (`/ws`, `/write`, `/new`, `/read`, `/edit`, `/save`, `/open`, `/render`, `/draw`, `/comfy`, `/prompt`, `/pic`, `/web`, `/copy`, `/workflow`, `/compact`, `/vim`, `/spell`) |
| `Tab` / `Right` (`Ctrl+Space`) | Accept Fish-style inline ghost / history suggestion; `Ctrl+Space` opens multi-choice menu (`Tab`/`Right`/`Enter` accepts) |
| `Ctrl+R` | Open terminal-style reverse prompt history search (active session) |
| `Ctrl+L` | Clear Prompt text (saved to history; undoable with `Ctrl+Z`/`↑`) — or force-discard (`:q!`) when editing a Workspace doc |
| `Up` / `Down` (`Ctrl+Up`/`Down`) | Recall previous / next prompt in active session |
| `Ctrl+Z` / `Ctrl+Shift+Z` | Undo / Redo in Prompt (Vim Normal: `u` / `U`) |
| `Ctrl+BackSpace` / `Ctrl+Delete` | Delete word left / right in Prompt |
| `Ctrl+C`/`V`/`X` & `Ctrl+Shift+V` | Copy / Paste / Cut in Prompt (works in all Vim modes) |
| `Ctrl+M` | Toggle **` Markdown`** / Raw text view |
| `Ctrl+F` | Find in Results — active session (`Enter`/`F3` next, `Shift+Enter`/`Shift+F3` prev, optional `.*` Regex / `Aa` Match case) |
| `Ctrl+Shift+F` | Global Search across all sessions (optional `.*` Regex / `Aa` Match case / `All session data`) |
| `Ctrl+.` | Stop active generation or preload |
| `Esc` | Close bar/popup / cancel in-place edit / enter Vim Normal mode / focus Prompt |
| `Ctrl+/` | Open / close in-app Keyboard Shortcuts cheat sheet (includes **Vim Help** button) |
| `?` / `:help` (in Vim) | Open / close dedicated **Prompt Vim Mode Reference** modal |
| `Ctrl+,` | Open Theme & Font editor |
| `Ctrl+=` / `Ctrl+-` / `Ctrl+0` | Increase / decrease / reset font size |
| `F2` | Rename active session (works anywhere in the window) |
| `F5` | Refresh model list from Ollama (`/api/tags`) |
| `Ctrl+PageUp` / `Ctrl+PageDown` | Switch to previous / next unlocked session |
| `Enter` (in `API:` box) | Save API URL for current session & refresh models if changed |
| Double-click horizontal sash | Reset Prompt height to default 6 lines |

### Model Bar, Server & Pickers (`Alt`)
| Shortcut | Action |
| --- | --- |
| `Alt+M` | Open **M**odel dropdown |
| `Alt+P` | **P**reload model into VRAM (``) |
| `Alt+C` / `Alt+Shift+C` | Focus **C**ontext (`num_ctx`) / Reset Context to Auto (`✦`) |
| `Alt+T` / `Alt+Shift+T` | Focus **T**emperature / Reset Temperature to Auto (`✦`) |
| `Alt+R` / `Alt+Shift+R` | Focus **R**epeat penalty / Reset Repeat penalty to Auto (`✦`) |
| `Alt+A` | Focus **A**PI URL field |
| `Alt+S` | Open **S**ession switcher dropdown |
| `Alt+K` | Open S**k**ills picker (``) |
| `Alt+G` | Open ComfyUI settings modal (``) |
| `Alt+W` | Open Session **W**orkspace modal & file browser (``) |
| `Alt+D` | Toggle Workspace **D**ocument column side-by-side next to Results (``) |
| `Alt+F` | Open Workspace **F**ile switcher dropdown (opens Document column if hidden) |
| `Alt+[` / `Alt+]` (`Alt+PgUp`/`PgDn`) | Cycle to previous / next file in the active session's Workspace |
| `Alt+Shift+E` | Pull the active Workspace file into Prompt editor (Vim / Spellcheck + live preview) |
| `Alt+Y` / `Alt+N` | **Approve** / **Reject** pending Workspace diff in the Document column |
| `Alt+E` | **E**dit last entry in place (`Ctrl+Enter` updates, `Esc` cancels) |
| `Alt+Up` / `Alt+Down` | Move selected session up / down (when Sessions sidebar is focused) |

### Sessions & Mode Toggles (`Ctrl+Shift`)
| Shortcut | Action |
| --- | --- |
| `Ctrl+Shift+S` | Toggle **S**essions sidebar |
| `Ctrl+Shift+N` | **N**ew session |
| `Ctrl+Shift+D` | **D**uplicate session (`Fork` / `Fresh` modal) |
| `Ctrl+Shift+BackSpace` | Delete selected session (opens confirmation modal) |
| `Ctrl+Shift+A` | Compact / **A**rchive context now (``) |
| `Ctrl+Shift+T` | Toggle **` Thinking`** mode |
| `Ctrl+Shift+G` | Toggle **` Diffusion`** (ComfyUI image generation, private LAN) |
| `Ctrl+Shift+W` | Toggle **` Online`** mode (web search, page reading & Wikimedia photos, saved per session) |
| `Ctrl+Shift+I` | Toggle **` Images`** inline rendering in Response (default ON, saved per session) |
| `Ctrl+Shift+H` | Toggle **` Brief`** view (folds thinking & lookup notes, tightens spacing) |
| `Ctrl+Shift+C` | Copy active selection (or latest prompt card / reply) to clipboard (`/copy`) |

---

## Requirements & Install (Arch Linux)

```sh
sudo pacman -S python tk python-ttkbootstrap python-markdown-it-py python-pillow wl-clipboard
```

Optional (for live Prompt spellcheck & dictionary word autocomplete):

```sh
sudo pacman -S hunspell hunspell-en_us
```

Symlink into `~/.local/bin` and `~/.local/share/applications`:

```sh
./install.sh
```

This creates:
- `~/.local/bin/ollama-gui` → `ollama_gui.py`
- `~/.local/share/applications/ollama-gui.desktop` → `ollama-gui.desktop`
- `~/.local/share/icons/hicolor/scalable/apps/ollama-gui.svg` → `assets/ollama-gui-icon.svg` (plus 256×256 PNG fallback)

---

## Optional: ComfyUI Setup (Off by Default)

Because running a ComfyUI server, installing diffusion models/custom nodes, and preparing workflows is a significant setup on its own, **` Diffusion` is OFF by default**. `ollama-gui` works completely standalone with Ollama alone — enable ComfyUI only if you already have a local or LAN ComfyUI instance you want to drive from chat.

### 1. Export your ComfyUI workflow(s) in API format
1. Open your ComfyUI Web UI and enable **Dev Mode Options** in ComfyUI Settings (if not already enabled).
2. Load a working text-to-image workflow and choose **Workflow → Export (API)** *(standard UI exports contain visual node layout instead of the API execution graph and will be skipped)*.
3. Save one or more exported `.json` files into `~/.config/ollama-gui/comfy-workflows/`:

```sh
mkdir -p ~/.config/ollama-gui/comfy-workflows
```

`ollama-gui` automatically inspects each exported API JSON by tracing from `KSampler` to:
- **Positive & Negative Prompts** (`CLIPTextEncode` inputs)
- **Seed** (`SeedNode` / `RandomNoise` or scalar `KSampler.seed`)
- **Resolution** (`ResolutionSelector` `megapixels` + `aspect_ratio`, or scalar `EmptyLatentImage` / `EmptySD3LatentImage` `width` & `height`)
- **Sampler defaults** (`steps`, `cfg`, `sampler_name`, `scheduler`)
- **`CacheCleaner` nodes** (`clean_cache` — automatically disabled during intermediate runs of a `2`–`4` batch and re-enabled on the final run to avoid cache artifacts)

### 2. Configure the server & defaults in `ollama-gui`
1. Click **`  ComfyUI`** in the top bar (or press **`Alt+G`**).
2. Enter your **Server URL** (e.g. `http://localhost:8188` or `http://192.168.1.50:8188`) and click **Test** to verify GPU/VRAM connectivity and populate live `ResolutionSelector` aspect ratios and `KSampler` options.
3. Pick your session's **Workflow**, **Batch (`1`–`4`, default `1`)**, **Thumb px** (inline preview height, default `320` px; saving immediately resizes existing ComfyUI previews), and any optional overrides (leave **`✦`** to keep the workflow's built-in defaults).
4. Click **Save** (`~/Pictures/ollama-gui/<session>/` is used for full-res PNGs by default).

### 3. Draft & generate images
Flip **` Diffusion`** ON next to `Thinking` (**`Ctrl+Shift+G`**, saved per session and independent of `Online`):
- **Draft & iterate freely:** Chat naturally (or use `/prompt <idea>`) to articulate prompt wording — `generate_image` stays disarmed while drafting so Ollama outputs clean ```` ```prompt ```` cards with 1-click **` Render`** and **` Copy`** pills.
- **Render exact prompt card (zero copy-paste, zero LLM round-trip):** Click **` Render`** on any prompt card, press **`Alt+Shift+Enter`**, or type **`/render`** (with optional inline overrides like `/render 2mp 16:9 x4 moss-quality`). Copy the latest card anytime with **`/copy`** or **`Ctrl+Shift+C`**.
- **Conversational render or direct literal prompt:** Say *"draw a tree in a lake"* / **`/draw <idea>`** to let Ollama craft & render once (automatically disarming on the next turn), or press **`Alt+Enter`** / **`[]`** / **`/comfy <text>`** to send literal prompt text straight to ComfyUI. Type **`/`** in Prompt anytime for live command & `/workflow` autocomplete.

---

User state and preferences are persisted in `~/.ollama_gui.json` (sessions, chat history, per-session prompt history & unsent drafts, per-session API URLs, `(session → API URL → model)` settings for `num_ctx`/`temperature`/`repeat_penalty`/`thinking_enabled`, per-session `Diffusion` / `Online` / `Images` toggles, per-session `Workspace` folder & Approval/Diff vs YOLO mode, ComfyUI workflow/batch overrides, global ComfyUI server URL, thumbnail size & output directory, per-session skills/compression badges, Vim/spellcheck/cursor-blink toggles, theme, Omarchy auto-sync, font size, UI scaling, pane positions, sidebar state, and `auto_compress`). Personal spellcheck words save to `~/.config/ollama-gui/dictionary.txt`, resized inline image thumbnails are cached in `~/.cache/ollama-gui/images/`, ComfyUI API workflows live in `~/.config/ollama-gui/comfy-workflows/`, and full-res ComfyUI outputs save to `~/Pictures/ollama-gui/<session>/`.
