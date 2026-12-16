#!/usr/bin/env python3
"""
Simple native desktop UI for the local Ollama server using Tkinter (built into Python).

User-local patched override (~/.local/bin/ollama-gui) featuring:
- HiDPI scaling, system font matching, configurable font size, and Ctrl++/Ctrl+-/Ctrl+0 zoom
- CommonMark + GFM + LaTeX Markdown AST rendering (`markdown-it-py`) in the Response area
- Hyprland/XWayland-safe dropdowns (mouse + 3-plane keyboard nav: Ctrl+/ for cheat sheet)
- Live tk/s speed and context consumption telemetry (with num_ctx & temperature controls)
- Multi-turn /api/chat sessions with drag/arrow reordering (top session = default)
- Resizable horizontal and vertical panels (persisted)
- Automatic discovery & live sync with Omarchy themes + expanded theme library
"""

import atexit
import base64
import bisect
from collections import OrderedDict
import copy
import difflib
import fcntl
import hashlib
from io import BytesIO
import ipaddress
import json
import math
import os
import queue
import random
import re
import shutil
import socket
import subprocess
import threading
import time
import tkinter as tk
import tomllib
import webbrowser
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from tkinter import colorchooser, filedialog, font as tkfont, messagebox, simpledialog
from urllib import error, parse, request

import ttkbootstrap as ttk
from ttkbootstrap.window import Window

try:
    from markdown_it import MarkdownIt
except ImportError:
    MarkdownIt = None

try:
    from PIL import Image as _PILImage, ImageOps as _PILImageOps  # type: ignore[import-not-found]
except ImportError:
    _PILImage = None
    _PILImageOps = None


DEFAULT_API_BASE = "http://localhost:11434"
APP_DIR = Path(__file__).resolve().parent
APP_ICON_SVG = APP_DIR / "assets" / "ollama-gui-icon.svg"
APP_ICON_PNG = APP_DIR / "assets" / "ollama-gui-icon.png"
CONFIG_PATH = Path.home() / ".ollama_gui.json"
CONFIG_LOCK_PATH = Path.home() / ".ollama_gui.json.lock"
INSTANCE_RUNTIME_DIR = Path(os.environ.get("XDG_RUNTIME_DIR") or "/tmp") / f"ollama-gui-{os.getuid()}" / "instances"
_MY_PID = os.getpid()
_MY_PRESENCE_FILE = INSTANCE_RUNTIME_DIR / f"{_MY_PID}.json"
OMARCHY_CURRENT_DIR = Path.home() / ".local/state/omarchy/current"
OMARCHY_THEME_DIRS = (
    Path("/usr/share/omarchy/themes"),
    Path.home() / ".config/omarchy/themes",
)
DEFAULT_SKILLS_DIR = Path.home() / ".config/ollama-gui/skills"
BUNDLED_SKILLS_DIR = APP_DIR / "skills"
BUNDLED_WEB_SEARCH_SKILL = BUNDLED_SKILLS_DIR / "web-search" / "SKILL.md"
BUNDLED_IMAGE_SEARCH_SKILL = BUNDLED_SKILLS_DIR / "image-search" / "SKILL.md"
BUNDLED_COMFYUI_SKILL = BUNDLED_SKILLS_DIR / "comfyui" / "SKILL.md"
BUNDLED_WORKSPACE_SKILL = BUNDLED_SKILLS_DIR / "workspace" / "SKILL.md"
WORKSPACE_ALLOWED_EXTS: frozenset[str] = frozenset(
    {
        ".md",
        ".markdown",
        ".txt",
        ".rst",
        ".org",
        ".log",
        ".json",
        ".yaml",
        ".yml",
        ".toml",
        ".csv",
        ".tsv",
        ".ini",
        ".conf",
        ".xml",
    }
)
WORKSPACE_BACKUP_DIRNAME = ".ollama-gui-backups"
WORKSPACE_MAX_READ_CHARS = 48_000
WORKSPACE_MAX_WRITE_BYTES = 256 * 1024
WORKSPACE_MAX_LIST_FILES = 200
COMFY_WORKFLOWS_DIR = Path.home() / ".config/ollama-gui/comfy-workflows"
COMFY_OUTPUT_DIR = Path.home() / "Pictures/ollama-gui"
PERSONAL_DICT_PATH = Path.home() / ".config/ollama-gui/dictionary.txt"
DEFAULT_COMFY_URL = "http://localhost:8188"
DEFAULT_COMFY_MAX_MP = 3.0
DEFAULT_COMFY_THUMB_PX = 320
MIN_COMFY_THUMB_PX = 120
MAX_COMFY_THUMB_PX = 1200
COMFY_THUMB_PRESETS: tuple[str, ...] = ("224", "320", "400", "512", "640", "768")
COMFY_DEFAULT_ASPECT_RATIOS: tuple[str, ...] = (
    "1:1 (Square)",
    "2:3 (Portrait Photo)",
    "3:2 (Photo)",
    "3:4 (Portrait Standard)",
    "4:3 (Standard)",
    "9:16 (Portrait Widescreen)",
    "16:9 (Widescreen)",
    "21:9 (Ultrawide)",
)
COMFY_DEFAULT_SAMPLERS: tuple[str, ...] = (
    "euler",
    "euler_ancestral",
    "dpmpp_2m",
    "dpmpp_2m_sde",
    "dpmpp_sde",
    "heun",
    "uni_pc",
    "lcm",
    "res_multistep",
)
COMFY_DEFAULT_SCHEDULERS: tuple[str, ...] = (
    "simple",
    "normal",
    "karras",
    "exponential",
    "sgm_uniform",
    "beta",
    "ddim_uniform",
)
SKILL_SEARCH_DIRS = (
    DEFAULT_SKILLS_DIR,
    Path.home() / ".agents/skills",
    Path.home() / ".gemini/config/skills",
)

DEFAULT_UI_SCALING = 2.13  # ~1.6x HiDPI (96 DPI * 1.6 / 72)
DEFAULT_FONT_SIZE = 11
MIN_FONT_SIZE = 7
MAX_FONT_SIZE = 32
AUTO_COMPRESS_THRESHOLD = 0.85
COMPRESS_KEEP_TAIL = 2
DEFAULT_REPEAT_PENALTY = 1.15
OLLAMA_DEFAULT_TEMP = 0.8
OLLAMA_DEFAULT_REPEAT_PENALTY = 1.1
AUTO_SYMBOL = "\u2726"  # ✦ compact 4-point sparkle suffix for Auto values
REPEAT_LAST_N = 128

DEFAULT_THEME = {
    "bg":     "#1e1e1e",
    "panel":  "#282828",
    "text":   "#d4be98",
    "accent": "#7daea3",
    "muted":  "#7c6f64",
}

BUILTIN_THEMES: dict[str, dict[str, str]] = {
    "Dracula":          {"bg": "#1e1f29", "panel": "#282a36", "text": "#f8f8f2", "accent": "#bd93f9", "muted": "#6272a4"},
    "One Dark Pro":     {"bg": "#21252b", "panel": "#282c34", "text": "#abb2bf", "accent": "#61afef", "muted": "#5c6370"},
    "Gruvbox Warm":     {"bg": "#1d2021", "panel": "#282828", "text": "#ebdbb2", "accent": "#d79921", "muted": "#928374"},
    "Monokai Pro":      {"bg": "#221f22", "panel": "#2d2a2e", "text": "#fcfcfa", "accent": "#ffd866", "muted": "#727072"},
    "Solarized Dark":   {"bg": "#002b36", "panel": "#073642", "text": "#eee8d5", "accent": "#2aa198", "muted": "#657b83"},
    "Solarized Light":  {"bg": "#eee8d5", "panel": "#fdf6e3", "text": "#073642", "accent": "#268bd2", "muted": "#657b83"},
    "Midnight Amber":   {"bg": "#0d0e11", "panel": "#16181d", "text": "#e6dfd3", "accent": "#f5a623", "muted": "#7c776e"},
    "Cyberpunk Neon":   {"bg": "#0b0818", "panel": "#14102a", "text": "#eef1ff", "accent": "#ff2a85", "muted": "#7b6ea8"},
    "Ayu Mirage":       {"bg": "#1a1f29", "panel": "#232834", "text": "#cccac2", "accent": "#ffcc66", "muted": "#707a8c"},
    "Rose/Dark (orig)": {"bg": "#1a0d15", "panel": "#24101c", "text": "#f9eef6", "accent": "#d24b86", "muted": "#d3b7c5"},
    "Green Terminal":   {"bg": "#020c02", "panel": "#061806", "text": "#aaffaa", "accent": "#39ff14", "muted": "#4b7a4b"},
}


# ---------------------------
# Cross-instance presence & safe file-locked config helpers
# ---------------------------

def _pid_is_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def _write_instance_presence(session_name: str | None) -> None:
    try:
        INSTANCE_RUNTIME_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
        payload = {"pid": _MY_PID, "session": session_name or "", "ts": time.time()}
        tmp = INSTANCE_RUNTIME_DIR / f"{_MY_PID}.json.tmp"
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(tmp, _MY_PRESENCE_FILE)
    except Exception:
        pass


def _remove_instance_presence() -> None:
    try:
        _MY_PRESENCE_FILE.unlink(missing_ok=True)
    except Exception:
        pass


atexit.register(_remove_instance_presence)


def _scan_remote_session_locks() -> dict[str, list[int]]:
    """Return {session_name: [pid, ...]} for all other live ollama-gui instances."""
    locks: dict[str, list[int]] = {}
    if not INSTANCE_RUNTIME_DIR.is_dir():
        return locks
    for path in INSTANCE_RUNTIME_DIR.glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            pid = int(data.get("pid", 0))
            sess = str(data.get("session", "")).strip()
        except Exception:
            continue
        if pid == _MY_PID:
            continue
        if not _pid_is_alive(pid):
            try:
                path.unlink(missing_ok=True)
            except Exception:
                pass
            continue
        if sess:
            locks.setdefault(sess, []).append(pid)
    return locks


def _read_config_disk_locked() -> tuple[dict[str, object], int]:
    """Read ~/.ollama_gui.json under a shared flock and return (data, mtime_ns)."""
    try:
        with open(CONFIG_LOCK_PATH, "a+", encoding="utf-8") as lock_f:
            fcntl.flock(lock_f.fileno(), fcntl.LOCK_SH)
            try:
                if not CONFIG_PATH.exists():
                    return {}, 0
                mtime_ns = CONFIG_PATH.stat().st_mtime_ns
                raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
                return (raw if isinstance(raw, dict) else {}), mtime_ns
            finally:
                fcntl.flock(lock_f.fileno(), fcntl.LOCK_UN)
    except Exception:
        return {}, 0


def _fresh_model_settings() -> dict[str, object]:
    """Default per-model generation settings when a (session, api_url, model) has none saved."""
    return {
        "ctx_override": None,
        "temp_override": None,
        "repeat_penalty_override": DEFAULT_REPEAT_PENALTY,
        "thinking_enabled": True,
    }


def _sanitize_model_settings_entry(raw: object) -> dict[str, object]:
    out = _fresh_model_settings()
    if not isinstance(raw, dict):
        return out
    ctx = raw.get("ctx_override")
    if isinstance(ctx, int) and not isinstance(ctx, bool) and ctx >= 256:
        out["ctx_override"] = ctx
    temp = raw.get("temp_override")
    if isinstance(temp, (int, float)) and not isinstance(temp, bool):
        out["temp_override"] = max(0.0, min(2.0, float(temp)))
    if "repeat_penalty_override" in raw:
        rep = raw.get("repeat_penalty_override")
        if isinstance(rep, (int, float)) and not isinstance(rep, bool):
            out["repeat_penalty_override"] = max(0.5, min(2.0, float(rep)))
        else:
            out["repeat_penalty_override"] = None
    if "thinking_enabled" in raw:
        out["thinking_enabled"] = bool(raw.get("thinking_enabled", True))
    return out


def _sanitize_session_model_settings_map(raw: object) -> dict[str, dict[str, object]]:
    """Sanitize one session's {api_url: {'_selected_model': str, 'models': {model: settings}}} map."""
    cleaned: dict[str, dict[str, object]] = {}
    if not isinstance(raw, dict):
        return cleaned
    for api_key, api_val in raw.items():
        if not isinstance(api_key, str) or not api_key.strip() or not isinstance(api_val, dict):
            continue
        norm_api = api_key.strip().rstrip("/")
        entry: dict[str, object] = {}
        sel = api_val.get("_selected_model")
        if isinstance(sel, str) and sel.strip():
            entry["_selected_model"] = sel.strip()
        models_raw = api_val.get("models")
        models_clean: dict[str, dict[str, object]] = {}
        if isinstance(models_raw, dict):
            for m_name, m_cfg in models_raw.items():
                if isinstance(m_name, str) and m_name.strip() and isinstance(m_cfg, dict):
                    models_clean[m_name.strip()] = _sanitize_model_settings_entry(m_cfg)
        entry["models"] = models_clean
        cleaned[norm_api] = entry
    return cleaned


# ---------------------------
# Color & Omarchy theme helpers
# ---------------------------

def _hex_to_rgb(color: str) -> tuple[int, int, int]:
    c = color.strip().lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if len(c) != 6:
        return (128, 128, 128)
    try:
        return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))
    except ValueError:
        return (128, 128, 128)


def _rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    r, g, b = (max(0, min(255, int(round(v)))) for v in rgb)
    return f"#{r:02x}{g:02x}{b:02x}"


def _blend_hex(c1: str, c2: str, ratio: float) -> str:
    r1, g1, b1 = _hex_to_rgb(c1)
    r2, g2, b2 = _hex_to_rgb(c2)
    t = max(0.0, min(1.0, ratio))
    return _rgb_to_hex((r1 + (r2 - r1) * t, g1 + (g2 - g1) * t, b1 + (b2 - b1) * t))


def _relative_luminance(color: str) -> float:
    def _lin(ch: int) -> float:
        s = ch / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = _hex_to_rgb(color)
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def _contrast_fg(bg_hex: str, dark: str = "#121212", light: str = "#f8f8f8") -> str:
    return dark if _relative_luminance(bg_hex) > 0.42 else light


def _pretty_theme_name(slug: str) -> str:
    return " ".join(part.capitalize() for part in slug.replace("_", "-").split("-") if part)


def _parse_omarchy_colors_toml(path: Path) -> dict[str, str] | None:
    if not path.is_file():
        return None
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None

    mode = str(data.get("mode", "dark")).lower()
    raw_bg = data.get("background")
    dark_bg = data.get("dark_background")
    light_bg = data.get("lighter_background")
    fg = data.get("foreground")
    bright_fg = data.get("bright_foreground")
    dark_fg = data.get("dark_foreground")
    accent = data.get("accent") or data.get("blue") or fg
    muted = dark_fg or data.get("muted")

    if not raw_bg or not fg:
        return None

    if mode == "light":
        bg = dark_bg or light_bg or raw_bg
        panel = raw_bg
        if panel.lower() == bg.lower():
            panel = _blend_hex(bg, "#ffffff", 0.35)
        text = fg
        if not muted:
            muted = _blend_hex(text, bg, 0.45)
    else:
        bg = dark_bg or raw_bg
        panel = raw_bg
        if panel.lower() == bg.lower():
            panel = light_bg if (light_bg and light_bg.lower() != bg.lower()) else _blend_hex(bg, fg, 0.08)
        text = bright_fg or fg
        if not muted:
            muted = _blend_hex(text, bg, 0.48)

    return {
        "bg": str(bg),
        "panel": str(panel),
        "text": str(text),
        "accent": str(accent),
        "muted": str(muted),
    }


def _load_omarchy_current_theme() -> tuple[str, dict[str, str]] | None:
    colors = _parse_omarchy_colors_toml(OMARCHY_CURRENT_DIR / "theme/colors.toml")
    if not colors:
        return None
    name_file = OMARCHY_CURRENT_DIR / "theme.name"
    name = "Omarchy Current"
    if name_file.is_file():
        try:
            raw = name_file.read_text(encoding="utf-8").strip()
            if raw:
                name = _pretty_theme_name(raw)
        except Exception:
            pass
    return name, colors


def _read_omarchy_generation() -> str:
    gen_file = OMARCHY_CURRENT_DIR / "theme.generation"
    if gen_file.is_file():
        try:
            return gen_file.read_text(encoding="utf-8").strip()
        except Exception:
            pass
    return ""


def _discover_omarchy_themes() -> dict[str, dict[str, str]]:
    found: dict[str, dict[str, str]] = {}
    for base_dir in OMARCHY_THEME_DIRS:
        if not base_dir.is_dir():
            continue
        for toml_path in sorted(base_dir.glob("*/colors.toml")):
            palette = _parse_omarchy_colors_toml(toml_path)
            if palette:
                found[_pretty_theme_name(toml_path.parent.name)] = palette
    return dict(sorted(found.items(), key=lambda kv: kv[0].lower()))


def _parse_skill_file(path: Path) -> tuple[str, str, str, int]:
    """Read a SKILL.md / SKILLS.md / *.md file and return (name, description, body, est_tokens)."""
    raw = path.read_text(encoding="utf-8", errors="replace")
    name = ""
    desc = ""
    body = raw
    fm = re.match(r"^\s*---\s*\n(.*?)\n---\s*\n?(.*)$", raw, flags=re.DOTALL)
    if fm:
        header, body = fm.group(1), fm.group(2)
        nm = re.search(r"^\s*name\s*:\s*(.+)$", header, flags=re.MULTILINE)
        dm = re.search(r"^\s*description\s*:\s*(.*)$", header, flags=re.MULTILINE)
        if nm:
            name = nm.group(1).strip().strip("\"'")
        if dm:
            val = dm.group(1).strip().strip("\"'")
            if val in (">", "|", ">-", "|-"):
                after = header[dm.end():].splitlines()
                desc_parts: list[str] = []
                for ln in after:
                    if not ln.strip():
                        if desc_parts:
                            break
                        continue
                    if ln[0].isspace():
                        desc_parts.append(ln.strip())
                    else:
                        break
                desc = " ".join(desc_parts)
            else:
                desc = val
    body = body.strip()
    if not name:
        if path.name.lower() in ("skill.md", "skills.md") and path.parent.name:
            name = path.parent.name
        else:
            name = path.stem
    est_tokens = max(1, len(body) // 4) if body else 0
    return name, desc, body, est_tokens


def _discover_skill_files() -> list[Path]:
    """Find SKILL.md, SKILLS.md, and *.md files in standard skill folders."""
    seen: set[Path] = set()
    found: list[Path] = []
    for base in SKILL_SEARCH_DIRS:
        if not base.is_dir():
            continue
        candidates: list[Path] = []
        candidates.extend(sorted(base.glob("*.md")))
        for sub in sorted(base.iterdir()):
            if sub.is_dir():
                for fname in ("SKILL.md", "SKILLS.md", "skill.md", "skills.md"):
                    p = sub / fname
                    if p.is_file():
                        candidates.append(p)
        for p in candidates:
            try:
                resolved = p.resolve()
            except Exception:
                resolved = p
            if resolved not in seen and resolved.is_file():
                seen.add(resolved)
                found.append(p)
    return found


def _auto_feature_skills(
    online_enabled: bool,
    images_enabled: bool = False,
    comfy_enabled: bool = False,
    workspace_enabled: bool = False,
) -> list[tuple[str, Path]]:
    """Return [(feature_label, skill_path), ...] for bundled repo skills auto-enabled by toggles."""
    auto: list[tuple[str, Path]] = []
    if workspace_enabled and BUNDLED_WORKSPACE_SKILL.is_file():
        auto.append(("Workspace", BUNDLED_WORKSPACE_SKILL))
    if comfy_enabled and BUNDLED_COMFYUI_SKILL.is_file():
        auto.append(("Diffusion", BUNDLED_COMFYUI_SKILL))
    if online_enabled and BUNDLED_WEB_SEARCH_SKILL.is_file():
        auto.append(("Online", BUNDLED_WEB_SEARCH_SKILL))
    if online_enabled and BUNDLED_IMAGE_SEARCH_SKILL.is_file():
        auto.append(("Online", BUNDLED_IMAGE_SEARCH_SKILL))
    return auto


def _merge_effective_skill_paths(
    manual_paths: list[str],
    online_enabled: bool,
    images_enabled: bool,
    comfy_enabled: bool = False,
    workspace_enabled: bool = False,
) -> list[str]:
    """Combine manual session skills with toggle-managed bundled skills without duplicating by name."""
    effective: list[str] = list(manual_paths)
    manual_names: set[str] = set()
    for raw_p in manual_paths:
        p = Path(raw_p).expanduser()
        if not p.is_file():
            continue
        try:
            name, _desc, _body, _est = _parse_skill_file(p)
            if name:
                manual_names.add(name.strip().lower())
        except Exception:
            pass
    for _label, bundled_path in _auto_feature_skills(
        online_enabled, images_enabled, comfy_enabled, workspace_enabled
    ):
        try:
            b_name, _desc, _body, _est = _parse_skill_file(bundled_path)
            if b_name and b_name.strip().lower() in manual_names:
                continue
        except Exception:
            pass
        effective.append(str(bundled_path))
    return effective


def _build_skill_system_message(skill_paths: list[str]) -> tuple[dict[str, str] | None, int]:
    """Load active skills fresh from disk and build a pinned system message + estimated tokens."""
    sections: list[str] = []
    total_tokens = 0
    for raw_path in skill_paths:
        p = Path(raw_path).expanduser()
        if not p.is_file():
            continue
        try:
            name, _desc, body, est_tok = _parse_skill_file(p)
        except Exception:
            continue
        if not body:
            continue
        sections.append(f"## Skill: {name}\n\n{body}")
        total_tokens += est_tok
    if not sections:
        return None, 0
    content = (
        "Follow the active skill instructions below for this session:\n\n"
        + "\n\n---\n\n".join(sections)
    )
    return {"role": "system", "content": content}, total_tokens


class _WebSearchBlockedError(Exception):
    """Raised when the search endpoint returns a rate-limit or anti-bot challenge."""


MAX_TOOL_ROUNDS = 4
WEB_FETCH_MAX_BYTES = 512_000
WEB_FETCH_MAX_CHARS = 5_000
IMAGE_CACHE_DIR = Path(os.environ.get("XDG_CACHE_HOME") or (Path.home() / ".cache")) / "ollama-gui" / "images"
IMAGE_MAX_DOWNLOAD_BYTES = 8 * 1024 * 1024
IMAGE_MEMORY_CACHE_MAX = 36
IMAGE_DISK_CACHE_MAX_FILES = 120
IMAGE_ALLOWED_MIMES = frozenset({"image/jpeg", "image/jpg", "image/png", "image/webp", "image/gif"})
_WIKIMEDIA_USER_AGENT = "ollama-gui/1.0 (https://github.com/Kephren/ollama-gui; local desktop client)"

OLLAMA_WEB_TOOLS: list[dict[str, object]] = [
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": (
                "Search the live web via DuckDuckGo Lite and return titles, URLs, and snippets. "
                "Use ONLY when the user asks for recent, live, or uncertain real-world facts — "
                "do not call for coding, writing, math, or questions you already know."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Short, focused keyword search query (3 to 10 words).",
                    }
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_fetch",
            "description": (
                "Fetch and extract readable plain text from a public http/https webpage URL "
                "when a search snippet needs more detail."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {
                        "type": "string",
                        "description": "The exact http:// or https:// URL to read.",
                    }
                },
                "required": ["url"],
            },
        },
    },
]

OLLAMA_IMAGE_TOOL: dict[str, object] = {
    "type": "function",
    "function": {
        "name": "image_search",
        "description": (
            "Search Wikipedia and Wikimedia Commons for free-license photos of people, places, "
            "animals, landmarks, objects, or historical subjects. Use when the user asks to see "
            "a picture or photo of something, or when a visual reference clearly helps."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Subject to find photos of (e.g. 'Henry Cavill', 'Eiffel Tower', 'Snow leopard').",
                },
                "count": {
                    "type": "integer",
                    "description": "How many photos to return (1 to 3, default 3).",
                },
            },
            "required": ["query"],
        },
    },
}


class _ReadableHTMLParser(HTMLParser):
    """Pure-stdlib HTML-to-readable-text extractor that also captures og:image / twitter:image metadata."""

    _SKIP_TAGS = frozenset({"script", "style", "noscript", "svg", "head", "nav", "footer", "aside", "iframe", "form", "button"})
    _BLOCK_TAGS = frozenset({"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "article", "section", "pre", "blockquote"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._parts: list[str] = []
        self._og_image: str | None = None
        self._twitter_image: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t == "meta":
            attr_map = {k.lower(): (v or "").strip() for k, v in attrs if k}
            prop = (attr_map.get("property") or attr_map.get("name") or "").lower()
            content = attr_map.get("content", "")
            if content:
                if prop in ("og:image:secure_url", "og:image") and not self._og_image:
                    self._og_image = content
                elif prop in ("twitter:image", "twitter:image:src") and not self._twitter_image:
                    self._twitter_image = content
        if t in self._SKIP_TAGS:
            self._skip_depth += 1
        elif self._skip_depth == 0 and t in self._BLOCK_TAGS:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in self._SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1
        elif self._skip_depth == 0 and t in self._BLOCK_TAGS:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0 and data:
            self._parts.append(data)

    @property
    def preview_image(self) -> str | None:
        return self._og_image or self._twitter_image

    def get_text(self, max_chars: int = WEB_FETCH_MAX_CHARS) -> str:
        raw = "".join(self._parts)
        lines = [" ".join(ln.split()) for ln in raw.splitlines()]
        cleaned = "\n".join(ln for ln in lines if ln)
        if len(cleaned) > max_chars:
            cleaned = cleaned[:max_chars].rsplit(" ", 1)[0].rstrip() + "…"
        return cleaned


def _validate_public_http_url(url: str) -> str:
    """Validate that url is a public http/https endpoint (blocks localhost/private/LAN SSRF)."""
    parsed = parse.urlparse(url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("Only public http:// and https:// URLs are allowed")
    host = parsed.hostname.lower().strip(".")
    if host in ("localhost",) or host.endswith((".local", ".localhost", ".internal")):
        raise ValueError(f"Blocked local host: {host}")
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError(f"Could not resolve host '{host}': {exc}") from exc
    for _fam, _type, _proto, _canon, sockaddr in infos:
        ip_str = sockaddr[0]
        try:
            ip_obj = ipaddress.ip_address(ip_str)
            if (
                ip_obj.is_private
                or ip_obj.is_loopback
                or ip_obj.is_link_local
                or ip_obj.is_reserved
                or ip_obj.is_multicast
                or ip_obj.is_unspecified
            ):
                raise ValueError(f"Blocked non-public IP address for '{host}'")
        except ValueError:
            raise
    return parsed.geturl()


def _normalize_preview_image_url(raw_img: str | None, base_url: str) -> str | None:
    if not raw_img:
        return None
    resolved = parse.urljoin(base_url, raw_img.strip())
    parsed = parse.urlparse(resolved)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None
    low_path = parsed.path.lower()
    if low_path.endswith((".svg", ".ico", ".pdf", ".mp4", ".webm")):
        return None
    return resolved


def _fetch_web_page_with_meta(url: str, max_chars: int = WEB_FETCH_MAX_CHARS) -> tuple[str, str | None]:
    safe_url = _validate_public_http_url(url)
    req = request.Request(
        safe_url,
        headers={
            "User-Agent": _WIKIMEDIA_USER_AGENT,
            "Accept": "text/html,text/plain,application/json;q=0.9,*/*;q=0.5",
        },
    )
    final_url = safe_url
    try:
        with request.urlopen(req, timeout=12) as resp:
            status = getattr(resp, "status", 200)
            if status in (403, 429):
                raise _WebSearchBlockedError(f"Page blocked/rate-limited (HTTP {status})")
            final_url = getattr(resp, "url", safe_url) or safe_url
            ctype = (resp.headers.get("Content-Type") or "").lower()
            raw_bytes = resp.read(WEB_FETCH_MAX_BYTES)
    except error.HTTPError as exc:
        if exc.code in (403, 429):
            raise _WebSearchBlockedError(f"Page blocked/rate-limited (HTTP {exc.code})") from exc
        raise
    text = raw_bytes.decode("utf-8", errors="replace")
    og_image: str | None = None
    if "html" in ctype or "<html" in text[:512].lower():
        parser = _ReadableHTMLParser()
        parser.feed(text)
        extracted = parser.get_text(max_chars=max_chars)
        og_image = _normalize_preview_image_url(parser.preview_image, final_url)
    else:
        extracted = text.strip()[:max_chars]
    if not extracted:
        extracted = "(Page returned no readable text — may require JavaScript.)"
    return extracted, og_image


def _fetch_web_page_text(url: str, max_chars: int = WEB_FETCH_MAX_CHARS) -> str:
    text, _og = _fetch_web_page_with_meta(url, max_chars=max_chars)
    return text


def _strip_tracking_params(url: str) -> str:
    """Remove utm_* query params so returned Wikimedia image URLs stay short and clean."""
    try:
        parsed = parse.urlparse(url)
        if not parsed.query:
            return url
        kept = [(k, v) for k, v in parse.parse_qsl(parsed.query, keep_blank_values=True) if not k.lower().startswith("utm_")]
        return parse.urlunparse(parsed._replace(query=parse.urlencode(kept)))
    except Exception:
        return url


def _wikimedia_basename_key(title_or_url: str) -> str:
    """Normalize a Wikimedia filename/URL for deduplication between Wikipedia and Commons."""
    s = parse.unquote(title_or_url).strip()
    if "/" in s:
        s = s.rsplit("/", 1)[-1]
    s = s.split("?", 1)[0]
    if s.lower().startswith("file:"):
        s = s[5:]
    # Strip leading thumbnail size prefix like "500px-"
    s = re.sub(r"^\d+px-", "", s)
    return re.sub(r"[\s_]+", "_", s).lower()


def _clean_wikimedia_title(raw_title: str) -> str:
    t = raw_title.strip()
    if t.lower().startswith("file:"):
        t = t[5:]
    t = re.sub(r"\.(?:jpe?g|png|webp|gif)$", "", t, flags=re.IGNORECASE)
    return " ".join(t.replace("_", " ").split())


def _fetch_wikimedia_images(query: str, max_images: int = 3) -> list[dict[str, str]]:
    """Query Wikipedia pageimages (canonical lead portrait) + Wikimedia Commons JSON API."""
    clean_q = _build_search_query(query, max_len=120)
    if not clean_q:
        return []
    limit = max(1, min(4, int(max_images)))
    headers = {"User-Agent": _WIKIMEDIA_USER_AGENT, "Accept": "application/json"}
    results: list[dict[str, str]] = []
    seen_keys: set[str] = set()

    # 1. Wikipedia lead infobox image (highest precision for people/places/animals/things)
    try:
        wp_qs = parse.urlencode(
            {
                "action": "query",
                "generator": "search",
                "gsrsearch": clean_q,
                "gsrlimit": 3,
                "prop": "pageimages|info",
                "piprop": "thumbnail|original",
                "pithumbsize": 500,
                "inprop": "url",
                "format": "json",
            }
        )
        wp_req = request.Request(f"https://en.wikipedia.org/w/api.php?{wp_qs}", headers=headers)
        with request.urlopen(wp_req, timeout=10) as resp:
            wp_data = json.loads(resp.read(262_144).decode("utf-8", errors="replace"))
        pages = wp_data.get("query", {}).get("pages", {})
        if isinstance(pages, dict):
            sorted_pages = sorted(pages.values(), key=lambda p: int(p.get("index", 999)))
            for page in sorted_pages:
                thumb = page.get("thumbnail") or {}
                orig = page.get("original") or {}
                thumb_url = _strip_tracking_params(str(thumb.get("source") or "").strip())
                orig_url = _strip_tracking_params(str(orig.get("source") or thumb_url).strip())
                if not thumb_url or not thumb_url.startswith(("http://", "https://")):
                    continue
                # Prefer genuine raster photos over vector logos/icons
                if ".svg" in orig_url.lower() or ".pdf" in orig_url.lower():
                    continue
                dedup = _wikimedia_basename_key(orig_url or thumb_url)
                if dedup in seen_keys:
                    continue
                seen_keys.add(dedup)
                title = str(page.get("title") or clean_q).strip()
                page_url = str(page.get("fullurl") or orig_url).strip()
                results.append(
                    {
                        "title": title,
                        "thumb_url": thumb_url,
                        "full_url": orig_url,
                        "page_url": page_url,
                        "source": "Wikipedia",
                    }
                )
                # Take the top canonical Wikipedia lead image, then diversify via Commons
                break
    except Exception:
        pass

    # 2. Wikimedia Commons search for additional free-license photos
    if len(results) < limit:
        try:
            cm_qs = parse.urlencode(
                {
                    "action": "query",
                    "generator": "search",
                    "gsrsearch": clean_q,
                    "gsrnamespace": 6,
                    "gsrlimit": 10,
                    "prop": "imageinfo",
                    "iiprop": "url|mime|size",
                    "iiurlwidth": 500,
                    "format": "json",
                }
            )
            cm_req = request.Request(f"https://commons.wikimedia.org/w/api.php?{cm_qs}", headers=headers)
            with request.urlopen(cm_req, timeout=10) as resp:
                cm_data = json.loads(resp.read(262_144).decode("utf-8", errors="replace"))
            pages = cm_data.get("query", {}).get("pages", {})
            if isinstance(pages, dict):
                sorted_pages = sorted(pages.values(), key=lambda p: int(p.get("index", 999)))
                for page in sorted_pages:
                    if len(results) >= limit:
                        break
                    infos = page.get("imageinfo")
                    if not isinstance(infos, list) or not infos:
                        continue
                    info = infos[0] if isinstance(infos[0], dict) else {}
                    mime = str(info.get("mime") or "").lower()
                    if mime not in ("image/jpeg", "image/png", "image/webp"):
                        continue
                    w = int(info.get("width") or 0)
                    h = int(info.get("height") or 0)
                    if w < 150 or h < 150:
                        continue
                    thumb_url = _strip_tracking_params(str(info.get("thumburl") or info.get("url") or "").strip())
                    full_url = _strip_tracking_params(str(info.get("url") or thumb_url).strip())
                    page_url = str(info.get("descriptionurl") or full_url).strip()
                    if not thumb_url.startswith(("http://", "https://")):
                        continue
                    raw_title = str(page.get("title") or "")
                    dedup = _wikimedia_basename_key(raw_title or full_url)
                    if dedup in seen_keys:
                        continue
                    seen_keys.add(dedup)
                    results.append(
                        {
                            "title": _clean_wikimedia_title(raw_title) or clean_q,
                            "thumb_url": thumb_url,
                            "full_url": full_url,
                            "page_url": page_url,
                            "source": "Wikimedia Commons",
                        }
                    )
        except Exception:
            pass

    return results[:limit]


_VISUAL_PROMPT_RE = re.compile(
    r"\b(?:picture|pictures|photo|photos|photograph|photographs|image|images|pic|pics|portrait|look like|looks like|show me)\b",
    re.IGNORECASE,
)

_LOOKUP_PHOTO_RE = re.compile(
    r"\b(?:look\s+up|lookup|find\s+(?:a\s+|me\s+)?(?:photo|photos|picture|pictures|image|images)|"
    r"show\s+(?:me\s+)?(?:a\s+|some\s+)?(?:photo|photos|picture|pictures|pic|pics|image|images)\s+of|"
    r"real\s+(?:photo|photos|picture|pictures|image|images)|"
    r"what\s+(?:does|do|did)\b.{1,60}\blook\s+like|"
    r"who\s+is\b|search\s+(?:the\s+web|online|for)|wikipedia|wikimedia|"
    r"from\s+the\s+(?:web|internet)|on\s+the\s+(?:web|internet)|latest\s+news)\b",
    re.IGNORECASE,
)

_PROMPT_DRAFTING_RE = re.compile(
    r"\b(?:write|draft|craft|refine|tweak|adjust|improve|discuss|brainstorm|articulate|rewrite|edit)\b.{0,40}\bprompt\b",
    re.IGNORECASE,
)

_META_RENDER_QUESTION_RE = re.compile(
    r"^\s*(?:why|how|what|when|where|can\s+you\s+explain|explain|tell\s+me\s+about)\b",
    re.IGNORECASE,
)

_EXPLICIT_RENDER_ACTION_RE = re.compile(
    r"\b(?:and\s+(?:render|draw|generate)|then\s+(?:render|draw|generate)|send\s+(?:it|this|that)?\s*to\s+comfy(?:ui)?)\b",
    re.IGNORECASE,
)

_RENDER_TRIGGER_RE = re.compile(
    r"\b(?:draw|render|re-?render|reroll|re-?roll|upscale|sketch|paint|"
    r"generate\s+(?:an?\s+|me\s+(?:an?\s+)?)?(?:image|images|picture|pictures|photo|photos|art|variation|variations|it|this|that)|"
    r"create\s+(?:an?\s+|me\s+(?:an?\s+)?)?(?:image|images|picture|pictures|art|illustration)|"
    r"make\s+(?:an?\s+|me\s+(?:an?\s+)?)?(?:image|images|picture|pictures|it\s+bigger|that\s+bigger)|"
    r"test\s+(?:it|this|that)(?:\s+in\s+comfy(?:ui)?)?|"
    r"send\s+(?:it|this|that)?\s*to\s+comfy(?:ui)?|"
    r"try\s+(?:it|this|that)\s+in\s+comfy(?:ui)?|"
    r"same\s+seed|\d+(?:\.\d+)?\s*mp)\b",
    re.IGNORECASE,
)

SLASH_COMMANDS: tuple[tuple[str, str, bool], ...] = (
    ("/render", "Render latest prompt in ComfyUI (optional: 2mp, 16:9, x4, workflow)", False),
    ("/comfy", "Send exact literal text directly to ComfyUI (skips LLM)", True),
    ("/draw", "Ask Ollama to craft & render an image once in ComfyUI", True),
    ("/prompt", "Draft/refine a ```prompt card only (ComfyUI locked off)", True),
    ("/pic", "Look up real photos on Wikipedia/Wikimedia (never draws)", True),
    ("/web", "Search the live web & read pages (never draws)", True),
    ("/ws", "Open session Workspace settings & file browser (Alt+W)", False),
    ("/write", "Ask Ollama to edit/update the active Workspace doc once (/write <change>)", True),
    ("/new", "Create a new empty Workspace file (/new <file.md>)", True),
    ("/read", "Discuss a Workspace document with Ollama (/read <file>)", True),
    ("/edit", "Load a Workspace document into Prompt editor (/edit <file>)", True),
    ("/save", "Save latest reply straight to Workspace (/save <file.md>)", True),
    ("/open", "Open a Workspace document in default OS editor (/open <file>)", True),
    ("/copy", "Copy latest prompt card (or last reply) to clipboard", False),
    ("/workflow", "Switch active session's ComfyUI workflow preset", True),
    ("/compact", "Compact older context messages now", False),
    ("/vim", "Toggle Vim mode in Prompt (Esc=Normal, i=Insert, ?=Help)", False),
    ("/spell", "Toggle live Hunspell spellcheck in Prompt", False),
)

_WORKSPACE_EXPLICIT_FILE_WRITE_RE = re.compile(
    r"(?:^|\b)("
    r"save\s+(?:this|it|that|the\s+\w+|to|as|into|in)|"
    r"write\s+(?:this|it|that|a\s+|an\s+|the\s+|to|into|out)|"
    r"create\s+(?:a\s+|an\s+|the\s+)?(?:new\s+|empty\s+|blank\s+)*(?:file|doc|document|note|notes|plan|roadmap|spec|outline|summary|markdown|md|json|yaml|csv|txt)|"
    r"make\s+(?:a\s+|an\s+)?(?:new\s+|empty\s+|blank\s+)+(?:file|doc|document|note|notes|plan|roadmap|spec|outline|markdown|md|json|yaml|csv|txt)|"
    r"touch\s+[\w./-]+|"
    r"create\s+(?:a\s+|an\s+|the\s+)?(?:new\s+|empty\s+|blank\s+)*[\w./-]+\.(?:md|markdown|txt|rst|org|json|ya?ml|toml|csv|tsv|ini|conf|xml)|"
    r"(?:update|edit|change|rename|replace|rewrite|reword|revise|modify|fix|remove|delete|insert)\s+(?:the\s+|this\s+|that\s+)?(?:file|doc|document|[\w./-]+\.(?:md|markdown|txt|rst|org|json|ya?ml|toml|csv|tsv|ini|conf|xml))|"
    r"append\s+(?:this|it|that|a\s+|the\s+|to|onto)\s+.*(?:file|doc|document|\.(?:md|markdown|txt|rst|org|json|ya?ml|toml|csv|tsv|ini|conf|xml))|"
    r"add\s+(?:this|it|that|a|an|the|those\s+\w+)\s+(?:[\w-]+\s+){0,3}(?:to|into)\s+(?:the\s+)?(?:file|doc|document|[\w./-]+\.(?:md|markdown|txt|rst|org|json|ya?ml|toml|csv|tsv|ini|conf|xml))|"
    r"overwrite\s+|put\s+(?:this|it|that)\s+in(?:to)?\s+[\w./-]+\.(?:md|markdown|txt|json|ya?ml|toml|csv)|"
    r"export\s+(?:this|it|that)?\s*(?:to|as)\s+"
    r")",
    re.IGNORECASE,
)

# Implicit section/content-level edit phrases: ONLY arm when the Document Column (Column 2) is open
# AND not overridden by image-prompt drafting (keeps ComfyUI prompt crafting conflict-free!).
_WORKSPACE_IMPLICIT_EDIT_RE = re.compile(
    r"(?:^|\b)("
    r"(?:update|edit|change|rename|replace|rewrite|reword|revise|modify|fix|remove|delete|insert)\s+(?:the\s+|this\s+|that\s+|all\s+)?(?:note|notes|plan|roadmap|spec|outline|title|heading|header|section|summary|intro|introduction|paragraph|line|lines|bullet|bullets|table|item|text|wording|typo|typos|\d+\.)|"
    r"append\s+(?:this|it|that|a\s+|the\s+|to|onto)|"
    r"add\s+(?:this|it|that|a|an|the|those\s+\w+)\s+(?:[\w-]+\s+){0,3}(?:section|heading|title|bullet|bullets|item|line|lines|paragraph|note|table|row|entry|to|into|in|under|at)\b|"
    r"replace\s+[\"'\`].+?[\"'\`]\s+with\s+"
    r")",
    re.IGNORECASE,
)

_WORKSPACE_DISCUSSION_QUESTION_RE = re.compile(
    r"^\s*(?:should\s+(?:we|i)|what\s+(?:if|do\s+you\s+think|would)|how\s+(?:should|would|could|do)|"
    r"why\s+|can\s+you\s+explain|explain\s+|summarize\s+|critique\s+|review\s+|compare\s+)\b",
    re.IGNORECASE,
)


def _sanitize_workspace_config(raw: object) -> dict[str, object]:
    d = raw if isinstance(raw, dict) else {}
    raw_dir = str(d.get("dir") or "").strip()
    mode = str(d.get("mode") or "confirm").strip().lower()
    if mode not in ("confirm", "yolo"):
        mode = "confirm"
    enabled = bool(d.get("enabled", bool(raw_dir))) if raw_dir else False
    pane_open = bool(d.get("pane_open", False)) if enabled else False
    active_doc = str(d.get("active_doc") or "").strip() if enabled else ""
    return {
        "dir": raw_dir,
        "mode": mode,
        "enabled": enabled,
        "pane_open": pane_open,
        "active_doc": active_doc,
    }


def _workspace_file_uri(canonical_path: Path) -> str:
    return canonical_path.resolve().as_uri()


def _resolve_workspace_path(
    root: Path,
    rel_path: str,
    *,
    must_exist: bool = False,
    allow_new_default_md: bool = False,
) -> tuple[Path | None, str, str]:
    """Strictly validate and resolve `rel_path` inside `root` for allowed Markdown/text/data files.

    Returns `(canonical_path, rel_posix, error_msg)`.
    """
    try:
        root_res = root.expanduser().resolve(strict=True)
    except Exception:
        return None, "", "Workspace folder does not exist."
    if not root_res.is_dir():
        return None, "", "Workspace path is not a directory."

    cleaned = (rel_path or "").strip().strip('"').strip("'")
    if cleaned.startswith("file://"):
        cleaned = parse.unquote(parse.urlparse(cleaned).path)
    if not cleaned:
        return None, "", "File path cannot be empty."

    p_in = Path(cleaned)
    if p_in.is_absolute():
        candidate = p_in
    else:
        if any(part in ("..", "") for part in p_in.parts):
            return None, "", "Path traversal ('..') is not allowed outside the workspace."
        candidate = root_res / p_in

    # Default extension to .md when creating a bare filename without an extension
    if allow_new_default_md and not candidate.suffix:
        candidate = candidate.with_suffix(".md")

    try:
        resolved = candidate.resolve(strict=must_exist)
    except FileNotFoundError:
        return None, "", f"File not found in workspace: {cleaned}"
    except Exception as exc:
        return None, "", f"Invalid path: {exc}"

    try:
        rel = resolved.relative_to(root_res)
    except ValueError:
        return None, "", "Access denied: path resolves outside the session workspace folder."

    if not rel.parts:
        return None, "", "Target must be a file, not the workspace root folder."

    # Block hidden files/directories (e.g. .git, .env, .ollama-gui-backups)
    for part in rel.parts:
        if part.startswith("."):
            return None, "", f"Hidden paths ('{part}') are blocked in Workspace mode."

    ext = resolved.suffix.lower()
    if ext not in WORKSPACE_ALLOWED_EXTS:
        allowed_preview = ", ".join(sorted(WORKSPACE_ALLOWED_EXTS))
        return None, "", (
            f"Unsupported file type '{ext or '(none)'}'. "
            f"Workspace allows Markdown, text, and data files ({allowed_preview})."
        )

    if resolved.exists() and resolved.is_dir():
        return None, "", f"'{rel.as_posix()}' is a directory, not a file."

    return resolved, rel.as_posix(), ""


def _list_workspace_files(root: Path, subdir: str = "", max_files: int = WORKSPACE_MAX_LIST_FILES) -> list[dict[str, object]]:
    """List allowed Markdown/text/data files inside `root` (skipping hidden dirs & symlinks outside root)."""
    try:
        root_res = root.expanduser().resolve(strict=True)
    except Exception:
        return []
    if not root_res.is_dir():
        return []
    start_dir = root_res
    sub_clean = (subdir or "").strip().strip("/")
    if sub_clean:
        cand = (root_res / sub_clean).resolve()
        try:
            cand.relative_to(root_res)
        except ValueError:
            return []
        if not cand.is_dir():
            return []
        start_dir = cand

    results: list[dict[str, object]] = []
    for cur_dir, dirnames, filenames in os.walk(start_dir, followlinks=False):
        cur_p = Path(cur_dir)
        try:
            rel_dir = cur_p.relative_to(root_res)
        except ValueError:
            dirnames[:] = []
            continue
        if len(rel_dir.parts) >= 4:
            dirnames[:] = []
        else:
            dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for fname in sorted(filenames):
            if fname.startswith("."):
                continue
            fp = cur_p / fname
            if fp.suffix.lower() not in WORKSPACE_ALLOWED_EXTS:
                continue
            try:
                resolved = fp.resolve(strict=True)
                rel = resolved.relative_to(root_res)
                if any(part.startswith(".") for part in rel.parts) or not resolved.is_file():
                    continue
                st = resolved.stat()
            except Exception:
                continue
            est_tok = max(1, int(st.st_size) // 4)
            results.append(
                {
                    "rel": rel.as_posix(),
                    "path": resolved,
                    "uri": resolved.as_uri(),
                    "size": int(st.st_size),
                    "mtime": float(st.st_mtime),
                    "est_tokens": est_tok,
                }
            )
            if len(results) >= max_files:
                return results
    results.sort(key=lambda item: str(item["rel"]).lower())
    return results


def _backup_workspace_file(root: Path, target_path: Path, max_keep: int = 20) -> Path | None:
    """Save a rolling timestamped backup copy in `<root>/.ollama-gui-backups/` before overwriting."""
    try:
        if not target_path.is_file():
            return None
        root_res = root.expanduser().resolve(strict=True)
        rel = target_path.resolve(strict=True).relative_to(root_res)
        bdir = root_res / WORKSPACE_BACKUP_DIRNAME
        bdir.mkdir(parents=True, exist_ok=True)
        safe_stem = rel.as_posix().replace("/", "__")
        ts = time.strftime("%Y%m%d-%H%M%S")
        bpath = bdir / f"{safe_stem}.{ts}.bak"
        shutil.copy2(target_path, bpath)
        # Prune oldest backups for this file
        existing = sorted(bdir.glob(f"{safe_stem}.*.bak"), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in existing[max_keep:]:
            try:
                old.unlink()
            except Exception:
                pass
        return bpath
    except Exception:
        return None


def _build_workspace_diff(old_text: str, new_text: str, rel_path: str) -> tuple[str, int, int]:
    """Return `(unified_diff_text, added_lines, removed_lines)`."""
    old_lines = old_text.splitlines(keepends=True)
    new_lines = new_text.splitlines(keepends=True)
    diff_iter = list(
        difflib.unified_diff(
            old_lines,
            new_lines,
            fromfile=f"a/{rel_path}",
            tofile=f"b/{rel_path}",
            n=3,
        )
    )
    added = sum(1 for ln in diff_iter if ln.startswith("+") and not ln.startswith("+++"))
    removed = sum(1 for ln in diff_iter if ln.startswith("-") and not ln.startswith("---"))
    return "".join(diff_iter), added, removed


OLLAMA_WORKSPACE_READ_TOOLS: list[dict[str, object]] = [
    {
        "type": "function",
        "function": {
            "name": "list_workspace_files",
            "description": (
                "List Markdown, plain-text, and data files (.md, .txt, .json, .yaml, .toml, .csv, etc.) "
                "inside the active session's local Workspace folder."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "subdir": {
                        "type": "string",
                        "description": "Optional relative subfolder inside the workspace (omit for root).",
                    }
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_workspace_file",
            "description": (
                "Read a Markdown, plain-text, or data file from the active session's Workspace folder "
                "so you can discuss, review, or plan from its exact contents."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Relative path inside the workspace (e.g. 'plan.md' or 'notes/roadmap.md').",
                    },
                    "start_line": {
                        "type": "integer",
                        "description": "Optional 1-based start line (default 1).",
                    },
                    "end_line": {
                        "type": "integer",
                        "description": "Optional 1-based inclusive end line (omit or 0 for full file).",
                    },
                },
                "required": ["path"],
            },
        },
    },
]

OLLAMA_WORKSPACE_WRITE_TOOLS: list[dict[str, object]] = [
    {
        "type": "function",
        "function": {
            "name": "write_workspace_file",
            "description": (
                "Create a new Markdown/text/data file (including an empty file by passing empty content '') "
                "or replace an existing file's full content inside the session Workspace folder. "
                "Only call when the user explicitly asks to save, write, or create a file. "
                "Preserve all untouched sections in full when overwriting."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Relative file path inside the workspace (e.g. 'roadmap.md').",
                    },
                    "content": {
                        "type": "string",
                        "description": "Complete UTF-8 content to write (omit or pass '' to create an empty file).",
                    },
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "edit_workspace_file",
            "description": (
                "Apply a targeted find-and-replace edit inside an existing Workspace file without rewriting "
                "untouched sections. Prefer this over write_workspace_file for surgical updates."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Relative file path inside the workspace.",
                    },
                    "old_text": {
                        "type": "string",
                        "description": "Exact existing text snippet to replace (include surrounding context so it matches uniquely).",
                    },
                    "new_text": {
                        "type": "string",
                        "description": "Replacement text.",
                    },
                },
                "required": ["path", "old_text", "new_text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "append_workspace_file",
            "description": (
                "Append Markdown/text content to the end of an existing Workspace file (or create it if missing)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Relative file path inside the workspace.",
                    },
                    "content": {
                        "type": "string",
                        "description": "Content to append to the end of the file.",
                    },
                },
                "required": ["path", "content"],
            },
        },
    },
]

_PROMPT_CARD_FENCE_RE = re.compile(
    r"```(?:prompt|comfy|comfyui)[ \t]*\n(.*?)```",
    re.IGNORECASE | re.DOTALL,
)

_PROMPT_LABEL_LINE_RE = re.compile(
    r"^\s*(?:#{1,4}\s*)?(?:\*{1,2}|_{1,2})?"
    r"(?:the\s+|updated\s+|refined\s+|revised\s+|final\s+|new\s+|improved\s+|image\s+|positive\s+|comfy(?:ui)?\s+|draft(?:ed)?\s+|full\s+|cleaned\s+)?"
    r"prompt(?:\s*(?:card|text|draft|version|\d+))?\s*:?\s*(?:\*{1,2}|_{1,2})?\s*:?\s*$",
    re.IGNORECASE,
)

_USER_TURN_HEADER_RE = re.compile(
    r"(?:^|\n)\[model:[^\n]*\]\n(?:>[^\n]*(?:\n|$))+",
)


def _extract_prompt_cards(transcript: str) -> list[str]:
    """Extract ready-to-render prompts from assistant turns in chronological order.

    Recognizes both explicit ```prompt / ```comfy / ```comfyui fenced blocks AND
    labeled prompt blocks (e.g. '**The Prompt:**' / '### Prompt' followed by a
    `> ...` blockquote or a plain fenced block, as produced by clean-markdown/moss).
    """
    cleaned = re.sub(r"\[thinking\][\s\S]*?(?:\[/thinking\]|$)", "", transcript)
    cleaned = _USER_TURN_HEADER_RE.sub("\n\n", cleaned)
    lines = cleaned.splitlines()
    n = len(lines)
    cards: list[str] = []
    i = 0
    while i < n:
        ln = lines[i]
        stripped = ln.strip()

        # 1. Explicit ```prompt / ```comfy / ```comfyui fence
        fm = re.match(r"^```(prompt|comfy|comfyui)[ \t]*$", stripped, re.IGNORECASE)
        if fm:
            body_lines: list[str] = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                body_lines.append(lines[i])
                i += 1
            if i < n:
                i += 1
            body = "\n".join(body_lines).strip()
            if body:
                cards.append(body)
            continue

        # 2. Labeled prompt heading/line (e.g. "**The Prompt:**", "### Updated Prompt")
        if _PROMPT_LABEL_LINE_RE.match(stripped):
            j = i + 1
            while j < n and not lines[j].strip():
                j += 1
            if j < n:
                nxt = lines[j].strip()
                # 2a. Blockquote prompt: > ...
                if nxt.startswith(">"):
                    bq_lines: list[str] = []
                    while j < n:
                        s_ln = lines[j].strip()
                        if s_ln.startswith(">"):
                            bq_lines.append(re.sub(r"^>\s?", "", s_ln))
                            j += 1
                        elif not s_ln and j + 1 < n and lines[j + 1].strip().startswith(">"):
                            bq_lines.append("")
                            j += 1
                        else:
                            break
                    body = "\n".join(bq_lines).strip()
                    if body and not _ALERT_RE.match(body):
                        cards.append(body)
                    i = j
                    continue
                # 2b. Plain or text/prompt fenced block right under the label
                if re.match(r"^```(?:prompt|comfy|comfyui|text|txt|markdown|md)?[ \t]*$", nxt, re.IGNORECASE):
                    body_lines = []
                    j += 1
                    while j < n and not lines[j].strip().startswith("```"):
                        body_lines.append(lines[j])
                        j += 1
                    if j < n:
                        j += 1
                    body = "\n".join(body_lines).strip()
                    if body:
                        cards.append(body)
                    i = j
                    continue
        i += 1
    return cards


def _parse_slash_command(raw_prompt: str) -> tuple[str | None, str]:
    """If raw_prompt begins with a known /command, return (cmd_lower, rest_arg)."""
    s = raw_prompt.strip()
    if not s.startswith("/"):
        return None, raw_prompt
    parts = s.split(None, 1)
    cmd = parts[0].lower()
    arg = parts[1].strip() if len(parts) > 1 else ""
    known = {c for c, _d, _a in SLASH_COMMANDS}
    if cmd in known:
        return cmd, arg
    return None, raw_prompt


def _parse_render_overrides(arg_text: str) -> tuple[dict[str, object], str]:
    """Parse optional inline overrides from `/render 2mp 16:9 x3 moss-quality seed=123`.

    Returns `(overrides, leftover_text)` so callers can distinguish pure parameter
    overrides from natural-language tweak instructions.
    """
    out: dict[str, object] = {}
    leftover: list[str] = []
    if not arg_text or not arg_text.strip():
        return out, ""
    tokens = arg_text.strip().split()
    ar_words = {"square", "widescreen", "landscape", "wide", "vertical", "tall", "portrait", "standard", "classic", "photo", "ultrawide", "cinema"}
    for tok in tokens:
        low = tok.lower().strip(",")
        m_mp = re.fullmatch(r"(\d+(?:\.\d+)?)mp", low)
        if m_mp:
            out["megapixels"] = float(m_mp.group(1))
            continue
        m_batch = re.fullmatch(r"(?:x([1-4])|([1-4])x|batch[=:]?([1-4]))", low)
        if m_batch:
            val = m_batch.group(1) or m_batch.group(2) or m_batch.group(3)
            out["batch_count"] = int(val)
            continue
        m_seed = re.fullmatch(r"seed[=:](\d+)", low)
        if m_seed:
            out["seed"] = int(m_seed.group(1))
            continue
        if re.fullmatch(r"\d+[:/]\d+", low) or low in ar_words:
            out["aspect_ratio"] = low
            continue
        wf = _resolve_comfy_workflow_path(low)
        if wf is not None:
            out["workflow"] = wf.stem
            continue
        leftover.append(tok)
    return out, " ".join(leftover).strip()


def _route_turn_tools(
    prompt: str,
    *,
    slash_cmd: str | None,
    online_enabled: bool,
    images_enabled: bool,
    comfy_enabled: bool,
    workspace_enabled: bool = False,
    workspace_pane_open: bool = False,
) -> dict[str, object]:
    """Stateless per-message tool router so Ollama never confuses chat/drafting, web lookup, ComfyUI, and Workspace."""
    is_discussion_q = bool(_WORKSPACE_DISCUSSION_QUESTION_RE.search(prompt))
    is_drafting_img = bool(comfy_enabled and _PROMPT_DRAFTING_RE.search(prompt) and not _EXPLICIT_RENDER_ACTION_RE.search(prompt))
    explicit_ws_write = bool(workspace_enabled and _WORKSPACE_EXPLICIT_FILE_WRITE_RE.search(prompt) and not is_discussion_q)
    implicit_ws_write = bool(
        workspace_enabled
        and workspace_pane_open
        and not is_drafting_img
        and _WORKSPACE_IMPLICIT_EDIT_RE.search(prompt)
        and not is_discussion_q
    )
    ws_write = explicit_ws_write or implicit_ws_write
    if slash_cmd == "/write":
        return {
            "allow_web": False,
            "allow_web_images": False,
            "allow_comfy": False,
            "require_comfy": False,
            "allow_ws_read": workspace_enabled,
            "allow_ws_write": workspace_enabled,
            "mode_hint": (
                "The user explicitly invoked /write to edit a Workspace document. "
                "Apply the requested change immediately using `edit_workspace_file` (with a short, unique 1-3 line `old_text` snippet) "
                "or `append_workspace_file` / `write_workspace_file` if creating a new file. "
                "If the active document's content is already provided in context, do NOT call `read_workspace_file` again."
            ),
        }
    if slash_cmd == "/read":
        return {
            "allow_web": False,
            "allow_web_images": False,
            "allow_comfy": False,
            "require_comfy": False,
            "allow_ws_read": workspace_enabled,
            "allow_ws_write": False,
            "mode_hint": (
                "The user asked to read and discuss a Workspace document. Call `read_workspace_file` "
                "for the requested file and respond naturally with insights or answers (do not modify files)."
            ),
        }
    if slash_cmd == "/draw":
        return {
            "allow_web": False,
            "allow_web_images": False,
            "allow_comfy": comfy_enabled,
            "require_comfy": comfy_enabled,
            "allow_ws_read": False,
            "allow_ws_write": False,
            "mode_hint": (
                "The user explicitly invoked /draw: craft the image prompt (applying any active prompt skill) "
                "and invoke `generate_image` once in THIS turn. Never claim a render finished without calling `generate_image`."
            ),
        }
    if slash_cmd == "/prompt":
        return {
            "allow_web": False,
            "allow_web_images": False,
            "allow_comfy": False,
            "require_comfy": False,
            "allow_ws_read": workspace_enabled,
            "allow_ws_write": False,
            "mode_hint": (
                "The user invoked /prompt (draft-only mode). Do NOT generate or render an image. "
                "Articulate/refine the image prompt and place the exact ready-to-render prompt inside a fenced ```prompt block."
            ),
        }
    if slash_cmd == "/pic":
        return {
            "allow_web": online_enabled,
            "allow_web_images": online_enabled and images_enabled,
            "allow_comfy": False,
            "require_comfy": False,
            "allow_ws_read": False,
            "allow_ws_write": False,
            "mode_hint": "The user invoked /pic: call `image_search` to show real Wikipedia/Wikimedia photos. Do NOT draw an image.",
        }
    if slash_cmd == "/web":
        return {
            "allow_web": online_enabled,
            "allow_web_images": online_enabled and images_enabled,
            "allow_comfy": False,
            "require_comfy": False,
            "allow_ws_read": workspace_enabled,
            "allow_ws_write": False,
            "mode_hint": "The user invoked /web: call `web_search` (and `web_fetch` if needed) to answer with clickable citations.",
        }

    # Natural message gating (resets cleanly on every turn!)
    is_lookup = bool(_LOOKUP_PHOTO_RE.search(prompt))
    is_drafting = bool(_PROMPT_DRAFTING_RE.search(prompt)) and not bool(_EXPLICIT_RENDER_ACTION_RE.search(prompt))
    is_meta_q = bool(_META_RENDER_QUESTION_RE.search(prompt))
    is_render = bool(_RENDER_TRIGGER_RE.search(prompt)) and not is_drafting and not is_meta_q and not ws_write

    if is_lookup and not is_render:
        return {
            "allow_web": online_enabled,
            "allow_web_images": online_enabled and images_enabled,
            "allow_comfy": False,
            "require_comfy": False,
            "allow_ws_read": workspace_enabled,
            "allow_ws_write": False,
            "mode_hint": "",
        }
    if is_render and comfy_enabled:
        return {
            "allow_web": False,
            "allow_web_images": False,
            "allow_comfy": True,
            "require_comfy": True,
            "allow_ws_read": False,
            "allow_ws_write": False,
            "mode_hint": (
                "The user is explicitly asking you to render an image right now. "
                "You MUST actually invoke the `generate_image` tool call in THIS turn — NEVER reply 'done', "
                "'the render is complete', or claim an image was generated without first executing a real `generate_image` tool call. "
                "If the user said 'render it' / 'try it' / 'test it' / 'reroll', pass the exact latest image prompt from the conversation to `generate_image`."
            ),
        }
    # Default conversational / planning turn: withhold generate_image; arm workspace read always & write on explicit directive!
    return {
        "allow_web": online_enabled,
        "allow_web_images": online_enabled and images_enabled,
        "allow_comfy": False,
        "require_comfy": False,
        "allow_ws_read": workspace_enabled,
        "allow_ws_write": ws_write,
        "mode_hint": "",
    }


_SPELL_TECH_ALLOWLIST: frozenset[str] = frozenset(
    {
        "ollama",
        "comfy",
        "comfyui",
        "qwen",
        "gemma",
        "llama",
        "mistral",
        "deepseek",
        "lora",
        "loras",
        "cfg",
        "vram",
        "gpu",
        "gpus",
        "cpu",
        "cpus",
        "api",
        "apis",
        "json",
        "toml",
        "yaml",
        "sql",
        "html",
        "css",
        "svg",
        "png",
        "jpg",
        "jpeg",
        "webp",
        "cli",
        "gui",
        "tui",
        "llm",
        "llms",
        "mcp",
        "webui",
        "hyprland",
        "omarchy",
        "wayland",
        "xwayland",
        "cachyos",
        "arch",
        "nvim",
        "neovim",
        "vim",
        "tmux",
        "kitty",
        "alacritty",
        "ghostty",
        "bash",
        "zsh",
        "fish",
        "workflow",
        "workflows",
        "megapixel",
        "megapixels",
        "upscale",
        "upscaled",
        "upscaling",
        "reroll",
        "rerolled",
        "rerender",
        "photorealistic",
        "cyberpunk",
        "bokeh",
        "cinematography",
        "wikimedia",
        "wikipedia",
        "duckduckgo",
        "hunspell",
        "spellcheck",
        "autoscroll",
        "markdown",
        "blockquote",
        "blockquotes",
        "tooltip",
        "tooltips",
        "dropdown",
        "dropdowns",
        "scrollbar",
        "sidebar",
        "keybind",
        "keybinds",
        "keybinding",
        "keybindings",
        "hotkey",
        "hotkeys",
        "localhost",
        "repo",
        "repos",
        "github",
        "git",
        "regex",
        "async",
        "sync",
        "stdin",
        "stdout",
        "stderr",
        "subprocess",
        "tkinter",
    }
)

_SPELL_URL_RE = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
_SPELL_TOKEN_RE = re.compile(r"[A-Za-z0-9_'/:-]+")


def _find_line_matches(
    line: str,
    query: str,
    *,
    use_regex: bool = False,
    case_sensitive: bool = False,
    compiled_rx: re.Pattern[str] | None = None,
) -> tuple[int, list[tuple[int, int]]]:
    """Return `(score, [(start, end), ...])` for a single line using Regex or lightweight Fuzzy search.

    Higher `score` means stronger match (0 = no match).
    Lightweight Fuzzy supports:
      1. Exact phrase substring (score 100)
      2. All whitespace-separated tokens exact-matched anywhere on the line (score 80)
      3. Typo-tolerant 1-edit word match (Damerau-Levenshtein <= 1 for tokens >= 4 chars)
         or tight ordered character-subsequence match (score 45..60).
    """
    if not query or not line:
        return 0, []

    if use_regex:
        rx = compiled_rx
        if rx is None:
            flags = 0 if case_sensitive else re.IGNORECASE
            rx = re.compile(query, flags)
        spans: list[tuple[int, int]] = []
        for m in rx.finditer(line):
            s, e = m.start(), m.end()
            if e > s:
                spans.append((s, e))
        return (100, spans) if spans else (0, [])

    hay = line if case_sensitive else line.lower()
    q_cmp = query.strip() if case_sensitive else query.strip().lower()
    if not q_cmp:
        return 0, []

    # 1. Exact phrase match (strongest)
    if q_cmp in hay:
        spans = []
        pos = 0
        qlen = len(q_cmp)
        while True:
            idx = hay.find(q_cmp, pos)
            if idx < 0:
                break
            spans.append((idx, idx + qlen))
            pos = idx + qlen
        return 100, spans

    tokens = [t for t in q_cmp.split() if t]
    if not tokens:
        return 0, []

    # 2. Multi-token exact + fuzzy/typo per token (every token must match the line)
    word_spans: list[tuple[int, int, str]] | None = None
    all_spans: list[tuple[int, int]] = []
    exact_tokens = 0

    for tok in tokens:
        # 2a. Exact substring for this token
        idx = hay.find(tok)
        if idx >= 0:
            exact_tokens += 1
            pos = idx
            tlen = len(tok)
            while True:
                found_at = hay.find(tok, pos)
                if found_at < 0:
                    break
                all_spans.append((found_at, found_at + tlen))
                pos = found_at + tlen
            continue

        # 2b. Typo-tolerant 1-edit word match (for tokens >= 4 chars)
        matched_tok = False
        if len(tok) >= 4:
            if word_spans is None:
                word_spans = [(m.start(), m.end(), m.group(0)) for m in re.finditer(r"[A-Za-z0-9_'-]{3,}", hay)]
            tlen = len(tok)
            best_w: tuple[int, int] | None = None
            for ws, we, wtxt in word_spans:
                if abs(len(wtxt) - tlen) > 1:
                    continue
                if case_sensitive and tok.lower() == wtxt.lower() and tok != wtxt:
                    continue
                if tok[0] != wtxt[0] and tok[-1] != wtxt[-1]:
                    continue
                if _damerau_levenshtein(tok, wtxt) <= 1:
                    best_w = (ws, we)
                    break
            if best_w is not None:
                all_spans.append(best_w)
                matched_tok = True

        # 2c. Tight ordered character-subsequence match (for tokens >= 3 chars)
        if not matched_tok and len(tok) >= 3:
            max_span = int(len(tok) * 2.4) + 3
            best_sub: tuple[int, int] | None = None
            search_from = 0
            first_ch = tok[0]
            while True:
                st = hay.find(first_ch, search_from)
                if st < 0:
                    break
                cur = st + 1
                ok = True
                limit_end = min(len(hay), st + max_span)
                for ch in tok[1:]:
                    nxt = hay.find(ch, cur, limit_end)
                    if nxt < 0:
                        ok = False
                        break
                    cur = nxt + 1
                if ok:
                    cand = (st, cur)
                    if best_sub is None or (cand[1] - cand[0]) < (best_sub[1] - best_sub[0]):
                        best_sub = cand
                search_from = st + 1
            if best_sub is not None:
                all_spans.append(best_sub)
                matched_tok = True

        if not matched_tok:
            return 0, []

    all_spans.sort()
    merged: list[tuple[int, int]] = []
    for s, e in all_spans:
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))

    score = 80 if exact_tokens == len(tokens) else (55 if exact_tokens > 0 else 45)
    return score, merged


def _make_match_snippet(line: str, spans: list[tuple[int, int]], max_len: int = 110) -> str:
    """Create a concise single-line preview centered around the first match span."""
    clean = " ".join(line.split())
    if len(clean) <= max_len:
        return clean
    if not spans:
        return clean[: max_len - 1].rstrip() + "…"
    s0 = spans[0][0]
    lead_spaces = len(line[:s0]) - len(" ".join(line[:s0].split()))
    adj = max(0, s0 - lead_spaces)
    half = max_len // 3
    start = max(0, adj - half)
    end = min(len(clean), start + max_len)
    if end - start < max_len:
        start = max(0, end - max_len)
    out = clean[start:end].strip()
    if start > 0:
        out = "…" + out
    if end < len(clean):
        out = out + "…"
    return out


def _damerau_levenshtein(a: str, b: str) -> int:
    la, lb = len(a), len(b)
    if abs(la - lb) > 6:
        return abs(la - lb) + 6
    d = [[0] * (lb + 1) for _ in range(la + 1)]
    for i in range(la + 1):
        d[i][0] = i
    for j in range(lb + 1):
        d[0][j] = j
    for i in range(1, la + 1):
        ai = a[i - 1]
        for j in range(1, lb + 1):
            cost = 0 if ai == b[j - 1] else 1
            val = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + cost)
            if i > 1 and j > 1 and ai == b[j - 2] and a[i - 2] == b[j - 1]:
                val = min(val, d[i - 2][j - 2] + cost)
            d[i][j] = val
    return d[la][lb]


def _rank_spell_suggestions(word: str, sug_lists: list[tuple[str, ...]], limit: int = 6) -> tuple[str, ...]:
    """Re-rank Hunspell suggestions so real single-word fixes (e.g. Helo -> Hello) beat split-word noise."""
    is_title = len(word) >= 2 and word[0].isupper() and word[1:].islower()
    seen: dict[str, tuple[str, int]] = {}
    for sugs in sug_lists:
        for rank, s in enumerate(sugs):
            cand = s.capitalize() if (is_title and s.islower()) else s
            key = cand.lower()
            if key not in seen or rank < seen[key][1]:
                seen[key] = (cand, rank)
    wl = word.lower()

    def _dedup(s: str) -> str:
        return "".join(ch for i, ch in enumerate(s) if i == 0 or s[i - 1] != ch)

    wl_dedup = _dedup(wl)
    scored: list[tuple[int, int, int, int, int, str]] = []
    for key, (cand, h_rank) in seen.items():
        has_split = 1 if (" " in cand or "-" in cand) else 0
        dbl_bonus = 0 if (not has_split and _dedup(key) == wl_dedup) else 1
        dist = _damerau_levenshtein(wl, key)
        same_prefix = 0 if (key and wl and key[0] == wl[0]) else 1
        scored.append((has_split, dbl_bonus, dist, same_prefix, h_rank, cand))
    scored.sort()
    return tuple(item[-1] for item in scored[:limit])


class _HunspellChecker:
    """Lightweight persistent `hunspell -a` pipe spellchecker with caching & personal dictionary."""

    def __init__(self, personal_path: Path = PERSONAL_DICT_PATH) -> None:
        self._bin = shutil.which("hunspell")
        self._personal_path = personal_path
        self._dict_name = self._pick_dictionary()
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._cache: dict[str, tuple[str, ...] | None] = {}
        self._personal_words: set[str] = set()
        self._ignored_words: set[str] = set()
        self._vocab_sorted: list[str] = []
        self._vocab_ready: bool = False
        self._load_personal_words()
        threading.Thread(target=self._load_completion_vocab, daemon=True).start()
        atexit.register(self.close)

    @property
    def available(self) -> bool:
        return bool(self._bin)

    @property
    def dictionary_label(self) -> str:
        return self._dict_name or "default"

    @staticmethod
    def _pick_dictionary() -> str | None:
        for base in (Path("/usr/share/hunspell"), Path("/usr/local/share/hunspell")):
            for cand in ("en_US-large", "en_US", "en_GB"):
                if (base / f"{cand}.dic").is_file() and (base / f"{cand}.aff").is_file():
                    return cand
        return None

    def _load_personal_words(self) -> None:
        try:
            if self._personal_path.is_file():
                for ln in self._personal_path.read_text(encoding="utf-8", errors="ignore").splitlines():
                    w = ln.strip()
                    if w and not w.startswith("#"):
                        self._personal_words.add(w.lower())
        except OSError:
            pass

    def _load_completion_vocab(self) -> None:
        """Load sorted lowercase English words from Hunspell .dic once in a background thread (~35ms)."""
        words: set[str] = set(_SPELL_TECH_ALLOWLIST) | set(self._personal_words)
        dic_paths: list[Path] = []
        if self._dict_name:
            for base in (Path("/usr/share/hunspell"), Path("/usr/local/share/hunspell")):
                cand = base / f"{self._dict_name}.dic"
                if cand.is_file():
                    dic_paths.append(cand)
                    break
        if not dic_paths:
            for fallback in (Path("/usr/share/dict/words"), Path("/usr/share/dict/cracklib-small")):
                if fallback.is_file():
                    dic_paths.append(fallback)
                    break
        for dp in dic_paths:
            try:
                with dp.open("r", encoding="utf-8", errors="ignore") as f:
                    for idx, line in enumerate(f):
                        if idx == 0 and line.strip().isdigit():
                            continue
                        raw = line.split("/", 1)[0].strip()
                        if len(raw) >= 3 and raw.isalpha() and raw[0].islower():
                            words.add(raw)
            except OSError:
                pass
        sorted_v = sorted(words)
        with self._lock:
            self._vocab_sorted = sorted_v
            self._vocab_ready = True

    def complete_prefix(
        self,
        prefix: str,
        *,
        session_words: set[str] | None = None,
        limit: int = 6,
    ) -> list[tuple[str, str]]:
        """Return up to `limit` (word, kind) completions for `prefix`.

        `kind` is `"session"`, `"dict"`, or `"fix"` (Hunspell typo fallback).
        Preserves caller capitalization (`Cin` -> `Cinematic`, `CIN` -> `CINEMATIC`).
        """
        if not prefix or len(prefix) < 1:
            return []
        low = prefix.lower()
        is_all_upper = len(prefix) >= 2 and prefix.isupper()
        is_title = (not is_all_upper) and prefix[0].isupper()

        def _match_case(w: str) -> str:
            if is_all_upper:
                return w.upper()
            if is_title and w and w[0].islower():
                return w[0].upper() + w[1:]
            return w

        seen: set[str] = set()
        results: list[tuple[str, str]] = []

        # 1. Active-session vocabulary first (prompts + recent drafted prompt words!)
        if session_words:
            sess_hits = [w for w in session_words if w.lower().startswith(low) and w.lower() != low]
            sess_hits.sort(key=lambda w: (len(w), w.lower()))
            for w in sess_hits:
                wl = w.lower()
                if wl in seen:
                    continue
                seen.add(wl)
                # Preserve exact token casing for snake_case / custom tokens, otherwise match prefix case
                disp = w if ("_" in w or "-" in w or any(c.isupper() for c in w[1:])) else _match_case(w)
                results.append((disp, "session"))
                if len(results) >= limit:
                    return results

        # 2. Personal dictionary + tech allowlist next
        with self._lock:
            priority_pool = set(self._personal_words) | set(_SPELL_TECH_ALLOWLIST)
            vocab = self._vocab_sorted
        prio_hits = [w for w in priority_pool if w.startswith(low) and w != low and w not in seen]
        prio_hits.sort(key=lambda w: (len(w), w))
        for w in prio_hits:
            seen.add(w)
            results.append((_match_case(w), "dict"))
            if len(results) >= limit:
                return results

        # 3. O(log N) prefix scan over Hunspell dictionary
        if vocab:
            pos = bisect.bisect_left(vocab, low)
            dict_hits: list[str] = []
            scan_cap = min(len(vocab), pos + 400)
            for idx in range(pos, scan_cap):
                w = vocab[idx]
                if not w.startswith(low):
                    break
                if w == low or w in seen:
                    continue
                dict_hits.append(w)
            dict_hits.sort(key=lambda w: (len(w), w))
            for w in dict_hits:
                seen.add(w)
                results.append((_match_case(w), "dict"))
                if len(results) >= limit:
                    return results

        # 4. Typo fallback: if 4+ letters have zero prefix matches and are misspelled, offer Hunspell fixes!
        if not results and len(prefix) >= 4 and self.available and prefix.isalpha():
            chk = self.check_words([prefix])
            sugs = chk.get(prefix)
            if sugs:
                for s in sugs[:limit]:
                    if s.lower() != low and s.lower() not in seen:
                        seen.add(s.lower())
                        results.append((s, "fix"))
        return results

    def _ensure_proc(self) -> subprocess.Popen[str] | None:
        if not self._bin:
            return None
        if self._proc is not None and self._proc.poll() is None:
            return self._proc
        cmd = [self._bin, "-a"]
        if self._dict_name:
            cmd.extend(["-d", self._dict_name])
        try:
            self._personal_path.parent.mkdir(parents=True, exist_ok=True)
            if not self._personal_path.exists():
                self._personal_path.write_text("", encoding="utf-8")
            cmd.extend(["-p", str(self._personal_path)])
        except OSError:
            pass
        try:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
            # Consume banner line: "@(#) International Ispell Version ..."
            if proc.stdout is not None:
                proc.stdout.readline()
            self._proc = proc
            return proc
        except Exception:
            self._proc = None
            return None

    def close(self) -> None:
        with self._lock:
            proc = self._proc
            self._proc = None
        if proc is not None:
            try:
                if proc.stdin:
                    proc.stdin.close()
                proc.terminate()
                proc.wait(timeout=0.5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def add_personal_word(self, word: str) -> None:
        clean = word.strip()
        if not clean:
            return
        low = clean.lower()
        with self._lock:
            self._personal_words.add(low)
            self._cache[low] = None
            self._cache[clean] = None
            try:
                self._personal_path.parent.mkdir(parents=True, exist_ok=True)
                existing = set()
                if self._personal_path.is_file():
                    existing = {
                        ln.strip().lower()
                        for ln in self._personal_path.read_text(encoding="utf-8", errors="ignore").splitlines()
                        if ln.strip()
                    }
                if low not in existing:
                    with self._personal_path.open("a", encoding="utf-8") as f:
                        f.write(clean + "\n")
            except OSError:
                pass
            if low not in self._vocab_sorted:
                bisect.insort(self._vocab_sorted, low)

    def ignore_word(self, word: str) -> None:
        clean = word.strip()
        if not clean:
            return
        low = clean.lower()
        with self._lock:
            self._ignored_words.add(low)
            self._cache[low] = None
            self._cache[clean] = None

    @staticmethod
    def extract_word_spans(text: str) -> list[tuple[int, int, str]]:
        """Return (start_offset, end_offset, word) for prose words worth spellchecking."""
        if not text:
            return []
        url_ranges = [(m.start(), m.end()) for m in _SPELL_URL_RE.finditer(text)]
        spans: list[tuple[int, int, str]] = []
        # Skip leading /slashcommand on line 1
        cmd_end = 0
        if text.startswith("/"):
            m_cmd = re.match(r"^/[A-Za-z0-9_-]+", text)
            if m_cmd:
                cmd_end = m_cmd.end()
        for m in _SPELL_TOKEN_RE.finditer(text):
            s, e = m.start(), m.end()
            if s < cmd_end:
                continue
            if any(us <= s < ue for us, ue in url_ranges):
                continue
            raw = m.group(0)
            # Skip paths, snake_case, ratios, flags, tokens with digits, slashes, colons
            if any(ch in raw for ch in ("_", "/", ":", "-")) or any(ch.isdigit() for ch in raw):
                continue
            # Strip leading/trailing apostrophes
            lead = len(raw) - len(raw.lstrip("'"))
            trail = len(raw) - len(raw.rstrip("'"))
            w = raw[lead : len(raw) - trail if trail else len(raw)]
            if len(w) < 2:
                continue
            # Skip ALL_CAPS acronyms (e.g. VRAM, GPU, DSLR) or camelCase identifiers
            if w.isupper():
                continue
            if any(ch.isupper() for ch in w[1:]) and any(ch.islower() for ch in w):
                continue
            spans.append((s + lead, e - trail, w))
        return spans

    def check_words(self, words: list[str]) -> dict[str, tuple[str, ...] | None]:
        """Map each word to None (valid) or tuple of suggestions (misspelled)."""
        result: dict[str, tuple[str, ...] | None] = {}
        to_query: list[str] = []
        with self._lock:
            for w in words:
                if not w:
                    continue
                low = w.lower()
                if low in _SPELL_TECH_ALLOWLIST or low in self._personal_words or low in self._ignored_words:
                    result[w] = None
                    continue
                if w in self._cache:
                    result[w] = self._cache[w]
                    continue
                if low in self._cache and self._cache[low] is None:
                    result[w] = None
                    continue
                if w not in to_query:
                    to_query.append(w)

            if not to_query or not self._bin:
                return result

            proc = self._ensure_proc()
            if proc is None or proc.stdin is None or proc.stdout is None:
                return result

            # Query in safe batches with '^' prefix so hunspell never interprets control chars
            # For capitalized words (e.g. "Helo"), also query lowercase so Hunspell's lowercase suggestions (e.g. "hello") merge in!
            query_terms: list[str] = []
            for w in to_query:
                if w not in query_terms:
                    query_terms.append(w)
                if len(w) >= 2 and w[0].isupper() and w[1:].islower():
                    wl = w.lower()
                    if wl not in query_terms:
                        query_terms.append(wl)

            found_bad: dict[str, tuple[str, ...]] = {}
            batch_size = 64
            for idx in range(0, len(query_terms), batch_size):
                batch = query_terms[idx : idx + batch_size]
                line = " ".join(batch)
                try:
                    proc.stdin.write("^" + line + "\n")
                    proc.stdin.flush()
                    while True:
                        out = proc.stdout.readline()
                        if not out:
                            # Process died; reset so next check respawns cleanly
                            self._proc = None
                            break
                        out_s = out.strip()
                        if not out_s:
                            break
                        if out_s.startswith("& "):
                            # "& word count offset: sug1, sug2, ..."
                            parts = out_s.split(":", 1)
                            head = parts[0].split()
                            orig = head[1] if len(head) >= 2 else ""
                            sugs = tuple(s.strip() for s in parts[1].split(",") if s.strip()) if len(parts) > 1 else ()
                            if orig:
                                found_bad[orig] = sugs
                        elif out_s.startswith("# "):
                            head = out_s.split()
                            orig = head[1] if len(head) >= 2 else ""
                            if orig:
                                found_bad[orig] = ()
                except Exception:
                    self._proc = None
                    break

            for w in to_query:
                if w not in found_bad:
                    val: tuple[str, ...] | None = None
                else:
                    lists = [found_bad[w]]
                    wl = w.lower()
                    if wl != w and wl in found_bad:
                        lists.append(found_bad[wl])
                    val = _rank_spell_suggestions(w, lists, limit=6)
                self._cache[w] = val
                if val is None:
                    self._cache[w.lower()] = None
                result[w] = val
        return result


def _prune_image_disk_cache() -> None:
    """Keep ~/.cache/ollama-gui/images/ bounded without slowing down normal renders."""
    try:
        if not IMAGE_CACHE_DIR.is_dir():
            return
        files = [p for p in IMAGE_CACHE_DIR.glob("*.png") if p.is_file()]
        if len(files) <= IMAGE_DISK_CACHE_MAX_FILES:
            return
        files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        for stale in files[IMAGE_DISK_CACHE_MAX_FILES:]:
            try:
                stale.unlink(missing_ok=True)
            except Exception:
                pass
    except Exception:
        pass


def _download_and_resize_thumbnail(url: str, max_w: int, max_h: int) -> bytes:
    """Download a public http(s) image safely, resize with Pillow, and return PNG bytes."""
    if _PILImage is None:
        raise RuntimeError("Pillow is required for inline image thumbnails")
    safe_url = _validate_public_http_url(url)
    req = request.Request(
        safe_url,
        headers={
            "User-Agent": _WIKIMEDIA_USER_AGENT,
            "Accept": "image/jpeg,image/png,image/webp,image/gif,*/*;q=0.5",
        },
    )
    with request.urlopen(req, timeout=12) as resp:
        status = getattr(resp, "status", 200)
        if status >= 400:
            raise ValueError(f"HTTP {status}")
        ctype = (resp.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        if ctype and not ctype.startswith("image/") and ctype != "application/octet-stream":
            raise ValueError(f"Not an image ({ctype})")
        if ctype == "image/svg+xml":
            raise ValueError("SVG images are not supported inline")
        clen = resp.headers.get("Content-Length")
        if clen and clen.isdigit() and int(clen) > IMAGE_MAX_DOWNLOAD_BYTES:
            raise ValueError("Image exceeds size limit")
        raw = resp.read(IMAGE_MAX_DOWNLOAD_BYTES + 1)
        if len(raw) > IMAGE_MAX_DOWNLOAD_BYTES:
            raise ValueError("Image exceeds size limit")

    with _PILImage.open(BytesIO(raw)) as im:
        if _PILImageOps is not None:
            try:
                im = _PILImageOps.exif_transpose(im)
            except Exception:
                pass
        if im.mode not in ("RGB", "RGBA"):
            im = im.convert("RGBA" if "transparency" in im.info else "RGB")
        im.thumbnail((max_w, max_h), _PILImage.Resampling.LANCZOS)
        buf = BytesIO()
        im.save(buf, format="PNG", optimize=True)
        return buf.getvalue()


def _open_url_in_default_browser(url: str) -> None:
    """Open an http(s) URL or existing local file:// image in the OS default app without blocking Tk."""
    u = url.strip()
    target = ""
    if u.startswith(("http://", "https://")):
        target = u
    elif u.startswith("file://"):
        local_p = Path(parse.unquote(parse.urlparse(u).path))
        if local_p.is_file() or local_p.is_dir():
            target = str(local_p)
    if not target:
        return
    xdg = shutil.which("xdg-open")
    if xdg:
        try:
            subprocess.Popen(
                [xdg, target],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return
        except Exception:
            pass
    try:
        webbrowser.open(u)
    except Exception:
        pass


# ---------------------------
# ComfyUI workflow inspection, parameter injection & HTTP client (pure stdlib + Pillow)
# ---------------------------

class _ComfyCancelledError(Exception):
    """Raised when the user cancels an active ComfyUI render."""


def _fresh_comfy_settings() -> dict[str, object]:
    return {
        "url": "",
        "workflow": "",
        "megapixels": None,
        "aspect_ratio": None,
        "max_mp": DEFAULT_COMFY_MAX_MP,
        "batch_count": 1,
        "steps": None,
        "cfg": None,
        "sampler_name": None,
        "scheduler": None,
    }


def _sanitize_comfy_settings(raw: object) -> dict[str, object]:
    out = _fresh_comfy_settings()
    if not isinstance(raw, dict):
        return out
    url = raw.get("url")
    if isinstance(url, str) and url.strip():
        out["url"] = url.strip().rstrip("/")
    wf = raw.get("workflow")
    if isinstance(wf, str) and wf.strip():
        out["workflow"] = wf.strip()
    mp = raw.get("megapixels")
    if isinstance(mp, (int, float)) and not isinstance(mp, bool) and mp > 0:
        out["megapixels"] = round(max(0.25, min(16.0, float(mp))), 2)
    ar = raw.get("aspect_ratio")
    if isinstance(ar, str) and ar.strip():
        out["aspect_ratio"] = ar.strip()
    max_mp = raw.get("max_mp")
    if isinstance(max_mp, (int, float)) and not isinstance(max_mp, bool) and max_mp >= 0.5:
        out["max_mp"] = round(max(0.5, min(16.0, float(max_mp))), 2)
    batch = raw.get("batch_count")
    if isinstance(batch, int) and not isinstance(batch, bool):
        out["batch_count"] = max(1, min(4, batch))
    steps = raw.get("steps")
    if isinstance(steps, int) and not isinstance(steps, bool) and 1 <= steps <= 200:
        out["steps"] = steps
    cfg = raw.get("cfg")
    if isinstance(cfg, (int, float)) and not isinstance(cfg, bool) and 0.0 <= cfg <= 30.0:
        out["cfg"] = round(float(cfg), 2)
    samp = raw.get("sampler_name")
    if isinstance(samp, str) and samp.strip():
        out["sampler_name"] = samp.strip()
    sched = raw.get("scheduler")
    if isinstance(sched, str) and sched.strip():
        out["scheduler"] = sched.strip()
    return out


def _discover_comfy_workflows() -> list[Path]:
    """Return sorted API-format ComfyUI workflow JSONs in ~/.config/ollama-gui/comfy-workflows."""
    if not COMFY_WORKFLOWS_DIR.is_dir():
        return []
    found: list[Path] = []
    for p in sorted(COMFY_WORKFLOWS_DIR.glob("*.json"), key=lambda x: x.name.lower()):
        if not p.is_file():
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data and not (isinstance(data.get("nodes"), list) and "links" in data):
                if any(isinstance(v, dict) and "class_type" in v for v in data.values()):
                    found.append(p)
        except Exception:
            continue
    return found


def _resolve_comfy_workflow_path(name_or_file: str) -> Path | None:
    workflows = _discover_comfy_workflows()
    if not workflows:
        return None
    req = (name_or_file or "").strip()
    if not req:
        # Prefer a fast turbo workflow by default if present, else first alphabetically
        for p in workflows:
            if "turbo" in p.stem.lower():
                return p
        return workflows[0]
    req_low = req.lower()
    req_stem = req_low[:-5] if req_low.endswith(".json") else req_low
    for p in workflows:
        if p.name.lower() == req_low or p.stem.lower() == req_stem:
            return p
    # Partial match (e.g. "moss quality" -> "moss-quality.json")
    norm_req = re.sub(r"[^a-z0-9]+", "", req_stem)
    for p in workflows:
        if re.sub(r"[^a-z0-9]+", "", p.stem.lower()) == norm_req:
            return p
    for p in workflows:
        if norm_req and norm_req in re.sub(r"[^a-z0-9]+", "", p.stem.lower()):
            return p
    return None


def _extract_comfy_combo_options(spec: object) -> list[str]:
    """Extract dropdown choices from either ComfyUI V1 [[...], {...}] or V3 ['COMBO', {'options': [...]}]."""
    if not isinstance(spec, list) or not spec:
        return []
    first = spec[0]
    if isinstance(first, list) and first:
        return [str(x) for x in first]
    if first == "COMBO" and len(spec) >= 2 and isinstance(spec[1], dict):
        opts = spec[1].get("options")
        if isinstance(opts, list) and opts:
            return [str(x) for x in opts]
    return []


def _build_comfy_tool_schema(
    available_workflows: list[str],
    default_workflow: str,
    valid_aspect_ratios: list[str] | tuple[str, ...] = COMFY_DEFAULT_ASPECT_RATIOS,
) -> dict[str, object]:
    wf_list = ", ".join(available_workflows) if available_workflows else "configured default"
    wf_desc = (
        f"ONLY set if the user explicitly asked to switch workflows (default: '{default_workflow or (available_workflows[0] if available_workflows else '')}'). "
        f"Otherwise OMIT. Available: {wf_list}."
    )
    ar_list = ", ".join(valid_aspect_ratios) if valid_aspect_ratios else "1:1 (Square)"
    return {
        "type": "function",
        "function": {
            "name": "generate_image",
            "description": (
                "Generate an image on the user's private ComfyUI server using their configured workflow. "
                "Call AT MOST ONCE per turn, and ONLY when the user explicitly asks to generate, create, draw, render, or resize an image. "
                "Do NOT call for general chat, questions, or follow-ups unless image generation is explicitly requested."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "prompt": {
                        "type": "string",
                        "description": "Detailed positive image prompt (follow active prompt-crafting skills if attached).",
                    },
                    "negative_prompt": {
                        "type": "string",
                        "description": "Optional negative prompt override. Omit to keep workflow default.",
                    },
                    "megapixels": {
                        "type": "number",
                        "description": "ONLY set if the user explicitly asked for a specific size/megapixels (e.g. 1.5, 2.0). Otherwise OMIT.",
                    },
                    "aspect_ratio": {
                        "type": "string",
                        "description": (
                            "ONLY set if the user explicitly requested a specific aspect ratio. Otherwise OMIT to keep their configured setting. "
                            f"Valid options: {ar_list}."
                        ),
                    },
                    "workflow": {
                        "type": "string",
                        "description": wf_desc,
                    },
                    "seed": {
                        "type": "integer",
                        "description": "Optional exact seed to reuse previous composition when resizing or tweaking. Omit for random seed.",
                    },
                    "batch_count": {
                        "type": "integer",
                        "description": "ONLY set if the user explicitly asked for a specific number of variations (1 to 4). Otherwise OMIT.",
                    },
                },
                "required": ["prompt"],
            },
        },
    }


def _link_target_id(val: object) -> str | None:
    if isinstance(val, list) and len(val) >= 1 and isinstance(val[0], (str, int)):
        return str(val[0])
    return None


def _inspect_comfy_workflow(workflow: dict[str, object]) -> dict[str, object]:
    """Auto-detect positive/negative prompt, seed, resolution/latent, and sampler nodes."""
    info: dict[str, object] = {
        "sampler_id": None,
        "positive_id": None,
        "positive_field": "text",
        "negative_id": None,
        "negative_field": "text",
        "seed_id": None,
        "seed_field": "seed",
        "resolution_id": None,
        "latent_id": None,
        "cache_cleaner_ids": [],
        "defaults": {},
    }
    defaults: dict[str, object] = {}

    # 1. Locate KSampler (or SamplerCustom)
    sampler_id: str | None = None
    for nid, node in workflow.items():
        if not isinstance(node, dict):
            continue
        ct = str(node.get("class_type") or "")
        if ct in ("KSampler", "KSamplerAdvanced", "SamplerCustom", "SamplerCustomAdvanced"):
            sampler_id = str(nid)
            break
    info["sampler_id"] = sampler_id

    if sampler_id and isinstance(workflow.get(sampler_id), dict):
        s_inputs = workflow[sampler_id].get("inputs") or {}
        if isinstance(s_inputs, dict):
            for fld in ("steps", "cfg", "sampler_name", "scheduler"):
                val = s_inputs.get(fld)
                if val is not None and not isinstance(val, list):
                    defaults[fld] = val

            # Positive & negative prompt nodes via KSampler links
            for role in ("positive", "negative"):
                tid = _link_target_id(s_inputs.get(role))
                if tid and isinstance(workflow.get(tid), dict):
                    tinp = workflow[tid].get("inputs") or {}
                    if isinstance(tinp, dict):
                        for cand in ("text", "prompt", "string", "text_g"):
                            if cand in tinp and not isinstance(tinp[cand], list):
                                info[f"{role}_id"] = tid
                                info[f"{role}_field"] = cand
                                break

            # Seed: follow link or use scalar directly on KSampler
            for sfld in ("seed", "noise_seed"):
                if sfld in s_inputs:
                    tid = _link_target_id(s_inputs.get(sfld))
                    if tid and isinstance(workflow.get(tid), dict):
                        tinp = workflow[tid].get("inputs") or {}
                        if isinstance(tinp, dict):
                            for cf in ("seed", "noise_seed", "value"):
                                if cf in tinp and not isinstance(tinp[cf], list):
                                    info["seed_id"] = tid
                                    info["seed_field"] = cf
                                    break
                    elif not isinstance(s_inputs.get(sfld), list):
                        info["seed_id"] = sampler_id
                        info["seed_field"] = sfld
                    if info["seed_id"]:
                        break

            # Latent & ResolutionSelector via KSampler.latent_image
            lat_id = _link_target_id(s_inputs.get("latent_image"))
            if lat_id and isinstance(workflow.get(lat_id), dict):
                info["latent_id"] = lat_id
                linp = workflow[lat_id].get("inputs") or {}
                if isinstance(linp, dict):
                    w_link = _link_target_id(linp.get("width"))
                    if w_link and isinstance(workflow.get(w_link), dict):
                        rinp = workflow[w_link].get("inputs") or {}
                        if isinstance(rinp, dict) and ("megapixels" in rinp or "aspect_ratio" in rinp):
                            info["resolution_id"] = w_link
                            for rf in ("megapixels", "aspect_ratio", "multiple"):
                                if rf in rinp and not isinstance(rinp[rf], list):
                                    defaults[rf] = rinp[rf]
                    elif isinstance(linp.get("width"), (int, float)) and isinstance(linp.get("height"), (int, float)):
                        defaults["width"] = int(linp["width"])
                        defaults["height"] = int(linp["height"])
                        defaults["megapixels"] = round((int(linp["width"]) * int(linp["height"])) / 1_000_000.0, 2)

    # Fallback scans if any core node wasn't linked through KSampler
    if not info["resolution_id"]:
        for nid, node in workflow.items():
            if not isinstance(node, dict):
                continue
            inp = node.get("inputs") or {}
            if isinstance(inp, dict) and "megapixels" in inp and "aspect_ratio" in inp:
                info["resolution_id"] = str(nid)
                for rf in ("megapixels", "aspect_ratio", "multiple"):
                    if rf in inp and not isinstance(inp[rf], list):
                        defaults.setdefault(rf, inp[rf])
                break
    if not info["seed_id"]:
        for nid, node in workflow.items():
            if not isinstance(node, dict):
                continue
            ct = str(node.get("class_type") or "").lower()
            inp = node.get("inputs") or {}
            if ("seed" in ct or "noise" in ct) and isinstance(inp, dict):
                for cf in ("seed", "noise_seed"):
                    if cf in inp and not isinstance(inp[cf], list):
                        info["seed_id"] = str(nid)
                        info["seed_field"] = cf
                        break
            if info["seed_id"]:
                break
    if not info["positive_id"]:
        for nid, node in workflow.items():
            if not isinstance(node, dict):
                continue
            ct = str(node.get("class_type") or "")
            title = str((node.get("_meta") or {}).get("title") or "").lower()
            inp = node.get("inputs") or {}
            if ct == "CLIPTextEncode" and "negative" not in title and isinstance(inp, dict) and "text" in inp:
                info["positive_id"] = str(nid)
                info["positive_field"] = "text"
                break

    cache_cleaners: list[str] = []
    for nid, node in workflow.items():
        if not isinstance(node, dict):
            continue
        ct = str(node.get("class_type") or "")
        inp = node.get("inputs") or {}
        if isinstance(inp, dict) and (ct == "CacheCleaner" or isinstance(inp.get("clean_cache"), bool)):
            cache_cleaners.append(str(nid))
    info["cache_cleaner_ids"] = cache_cleaners

    info["defaults"] = defaults
    return info


def _resolve_aspect_ratio_choice(
    requested: str,
    valid_choices: list[str] | tuple[str, ...],
    fallback: str | None = None,
) -> str:
    choices = list(valid_choices) if valid_choices else list(COMFY_DEFAULT_ASPECT_RATIOS)
    default_choice = fallback if (fallback and fallback in choices) else choices[0]
    req = requested.strip()
    if not req:
        return default_choice
    low = req.lower()
    aliases = {
        "square": "1:1",
        "widescreen": "16:9",
        "landscape": "16:9",
        "wide": "16:9",
        "vertical": "9:16",
        "tall": "9:16",
        "portrait": "3:4",
        "standard": "4:3",
        "classic": "3:2",
        "photo": "3:2",
        "ultrawide": "21:9",
        "cinema": "21:9",
    }
    norm = aliases.get(low, low)
    for choice in choices:
        if choice.lower() == low:
            return choice
    # Exact W:H ratio token match (e.g. "3:2" -> "3:2 (Photo)")
    m_ratio = re.search(r"(\d+(?:\.\d+)?)\s*[:x/]\s*(\d+(?:\.\d+)?)", norm)
    if m_ratio:
        rw = float(m_ratio.group(1))
        rh = float(m_ratio.group(2))
        ratio_tok = f"{m_ratio.group(1)}:{m_ratio.group(2)}"
        for choice in choices:
            if choice.lower().startswith(ratio_tok) or f" {ratio_tok}" in choice.lower():
                return choice
        # Snap arbitrary ratios (like 4:5 or 16:10) to the closest valid option so ComfyUI never rejects it!
        if rw > 0 and rh > 0:
            target_r = rw / rh
            best_choice: str | None = None
            best_dist = float("inf")
            for choice in choices:
                cm = re.search(r"(\d+(?:\.\d+)?)\s*[:x/]\s*(\d+(?:\.\d+)?)", choice)
                if cm:
                    cw, ch = float(cm.group(1)), float(cm.group(2))
                    if cw > 0 and ch > 0:
                        dist = abs(math.log(target_r / (cw / ch)))
                        if dist < best_dist:
                            best_dist = dist
                            best_choice = choice
            if best_choice is not None:
                return best_choice
    for choice in choices:
        if norm in choice.lower():
            return choice
    return default_choice


def _compute_dims_from_mp_and_ar(mp: float, aspect_ratio: str, multiple: int = 32) -> tuple[int, int]:
    m = re.search(r"(\d+)\s*[:x/]\s*(\d+)", aspect_ratio or "1:1")
    rw, rh = (int(m.group(1)), int(m.group(2))) if m else (1, 1)
    if rw <= 0 or rh <= 0:
        rw, rh = 1, 1
    total_px = max(256 * 256, mp * 1_000_000.0)
    raw_w = math.sqrt(total_px * (rw / rh))
    raw_h = raw_w * (rh / rw)
    step = max(8, int(multiple))
    w = max(256, int(round(raw_w / step)) * step)
    h = max(256, int(round(raw_h / step)) * step)
    return w, h


def _prepare_comfy_workflow(
    workflow: dict[str, object],
    *,
    prompt: str,
    negative_prompt: str | None = None,
    seed: int | None = None,
    megapixels: float | None = None,
    aspect_ratio: str | None = None,
    max_mp: float = DEFAULT_COMFY_MAX_MP,
    steps: int | None = None,
    cfg: float | None = None,
    sampler_name: str | None = None,
    scheduler: str | None = None,
    clean_cache: bool | None = None,
    valid_aspect_ratios: list[str] | tuple[str, ...] = COMFY_DEFAULT_ASPECT_RATIOS,
) -> tuple[dict[str, object], dict[str, object]]:
    """Deep-copy an API workflow and inject prompt, seed, resolution, and optional sampler settings."""
    patched = copy.deepcopy(workflow)
    info = _inspect_comfy_workflow(patched)
    defaults = dict(info.get("defaults") or {}) if isinstance(info.get("defaults"), dict) else {}

    pos_id = info.get("positive_id")
    pos_fld = str(info.get("positive_field") or "text")
    if not pos_id or pos_id not in patched:
        raise ValueError("Could not locate a Positive Prompt node in this ComfyUI workflow.")
    patched[pos_id]["inputs"][pos_fld] = prompt  # type: ignore[index]

    if negative_prompt is not None and info.get("negative_id") in patched:
        neg_id = str(info["negative_id"])
        neg_fld = str(info.get("negative_field") or "text")
        patched[neg_id]["inputs"][neg_fld] = negative_prompt  # type: ignore[index]

    used_seed = int(seed) if seed is not None else random.randint(1, (1 << 50) - 1)
    seed_id = info.get("seed_id")
    seed_fld = str(info.get("seed_field") or "seed")
    if seed_id and seed_id in patched:
        patched[seed_id]["inputs"][seed_fld] = used_seed  # type: ignore[index]

    cap = max(0.5, float(max_mp or DEFAULT_COMFY_MAX_MP))
    used_mp = defaults.get("megapixels")
    used_ar = defaults.get("aspect_ratio")
    if megapixels is not None:
        used_mp = round(max(0.25, min(cap, float(megapixels))), 2)
    if aspect_ratio is not None and str(aspect_ratio).strip():
        used_ar = _resolve_aspect_ratio_choice(
            str(aspect_ratio),
            valid_aspect_ratios,
            fallback=str(defaults.get("aspect_ratio") or "") or None,
        )

    res_id = info.get("resolution_id")
    lat_id = info.get("latent_id")
    if res_id and res_id in patched:
        rinp = patched[res_id]["inputs"]  # type: ignore[index]
        if used_mp is not None and "megapixels" in rinp:
            # Keep integer if exact integer (e.g. 1, 2) for strict ComfyUI validators
            mp_f = float(used_mp)
            rinp["megapixels"] = int(mp_f) if mp_f.is_integer() else mp_f
        if used_ar is not None and "aspect_ratio" in rinp:
            rinp["aspect_ratio"] = str(used_ar)
    elif lat_id and lat_id in patched and (megapixels is not None or aspect_ratio is not None):
        linp = patched[lat_id]["inputs"]  # type: ignore[index]
        if not isinstance(linp.get("width"), list) and not isinstance(linp.get("height"), list):
            mp_val = float(used_mp) if used_mp is not None else 1.0
            ar_val = str(used_ar) if used_ar else "1:1"
            w, h = _compute_dims_from_mp_and_ar(mp_val, ar_val, multiple=32)
            linp["width"] = w
            linp["height"] = h

    sampler_id = info.get("sampler_id")
    used_steps = defaults.get("steps")
    used_cfg = defaults.get("cfg")
    used_sampler = defaults.get("sampler_name")
    used_sched = defaults.get("scheduler")
    if sampler_id and sampler_id in patched:
        sinp = patched[sampler_id]["inputs"]  # type: ignore[index]
        if steps is not None and "steps" in sinp:
            sinp["steps"] = int(steps)
            used_steps = int(steps)
        if cfg is not None and "cfg" in sinp:
            sinp["cfg"] = float(cfg)
            used_cfg = float(cfg)
        if sampler_name and "sampler_name" in sinp:
            sinp["sampler_name"] = str(sampler_name)
            used_sampler = str(sampler_name)
        if scheduler and "scheduler" in sinp:
            sinp["scheduler"] = str(scheduler)
            used_sched = str(scheduler)

    if clean_cache is not None:
        for cc_id in info.get("cache_cleaner_ids") or []:
            if cc_id in patched and isinstance(patched[cc_id], dict):
                cc_inp = patched[cc_id].get("inputs")
                if isinstance(cc_inp, dict) and "clean_cache" in cc_inp:
                    cc_inp["clean_cache"] = bool(clean_cache)

    meta = {
        "seed": used_seed,
        "megapixels": used_mp,
        "aspect_ratio": used_ar,
        "steps": used_steps,
        "cfg": used_cfg,
        "sampler_name": used_sampler,
        "scheduler": used_sched,
        "clean_cache": clean_cache,
    }
    return patched, meta


def _comfy_fetch_server_info(base_url: str) -> dict[str, object]:
    """Ping ComfyUI /system_stats and optionally fetch ResolutionSelector & KSampler option lists."""
    base = base_url.strip().rstrip("/")
    if not base.startswith(("http://", "https://")):
        raise ValueError("ComfyUI URL must start with http:// or https://")
    req = request.Request(f"{base}/system_stats", headers={"Accept": "application/json"})
    with request.urlopen(req, timeout=6) as resp:
        stats = json.loads(resp.read(131_072).decode("utf-8", errors="replace"))
    devices = stats.get("devices") if isinstance(stats, dict) else []
    gpu_summary = "Connected"
    if isinstance(devices, list) and devices and isinstance(devices[0], dict):
        d0 = devices[0]
        dname = str(d0.get("name") or d0.get("type") or "GPU").split(":")[0].strip()
        vtot = int(d0.get("vram_total") or 0)
        vfree = int(d0.get("vram_free") or 0)
        if vtot > 0:
            gpu_summary = f"{dname} ({vfree / (1024 ** 3):.1f}/{vtot / (1024 ** 3):.1f} GiB free)"
        else:
            gpu_summary = dname

    out: dict[str, object] = {
        "gpu_summary": gpu_summary,
        "aspect_ratios": list(COMFY_DEFAULT_ASPECT_RATIOS),
        "samplers": list(COMFY_DEFAULT_SAMPLERS),
        "schedulers": list(COMFY_DEFAULT_SCHEDULERS),
    }

    # Optional: live ResolutionSelector aspect_ratio dropdown list (supports V1 & V3 COMBO schemas)
    try:
        r_req = request.Request(f"{base}/object_info/ResolutionSelector", headers={"Accept": "application/json"})
        with request.urlopen(r_req, timeout=5) as resp:
            oinfo = json.loads(resp.read(131_072).decode("utf-8", errors="replace"))
        req_in = ((oinfo.get("ResolutionSelector") or {}).get("input") or {}).get("required") or {}
        ar_opts = _extract_comfy_combo_options(req_in.get("aspect_ratio"))
        if ar_opts:
            out["aspect_ratios"] = ar_opts
    except Exception:
        pass

    # Optional: live KSampler samplers & schedulers (supports V1 & V3 COMBO schemas)
    try:
        k_req = request.Request(f"{base}/object_info/KSampler", headers={"Accept": "application/json"})
        with request.urlopen(k_req, timeout=5) as resp:
            kinfo = json.loads(resp.read(131_072).decode("utf-8", errors="replace"))
        k_in = ((kinfo.get("KSampler") or {}).get("input") or {}).get("required") or {}
        s_opts = _extract_comfy_combo_options(k_in.get("sampler_name"))
        if s_opts:
            out["samplers"] = s_opts
        sc_opts = _extract_comfy_combo_options(k_in.get("scheduler"))
        if sc_opts:
            out["schedulers"] = sc_opts
    except Exception:
        pass

    return out


def _format_comfy_error_payload(raw_body: str) -> str:
    """Turn ComfyUI's JSON validation error into a concise human-readable reason."""
    try:
        obj = json.loads(raw_body)
    except Exception:
        return raw_body.strip()[:180]
    if not isinstance(obj, dict):
        return raw_body.strip()[:180]
    parts: list[str] = []
    node_errs = obj.get("node_errors")
    if isinstance(node_errs, dict):
        for nid, nobj in node_errs.items():
            if not isinstance(nobj, dict):
                continue
            ct = nobj.get("class_type") or f"node {nid}"
            for e in (nobj.get("errors") or []):
                if isinstance(e, dict):
                    msg = str(e.get("message") or "").strip()
                    det = str(e.get("details") or "").strip()
                    parts.append(f"{ct}: {msg}" + (f" ({det})" if det else ""))
    if parts:
        return "; ".join(parts)[:240]
    err = obj.get("error")
    if isinstance(err, dict):
        msg = str(err.get("message") or "").strip()
        det = str(err.get("details") or "").strip()
        return (msg + (f": {det}" if det else ""))[:240]
    return str(err or raw_body)[:200]


def _comfy_interrupt(base_url: str) -> None:
    try:
        base = base_url.strip().rstrip("/")
        req = request.Request(f"{base}/interrupt", data=b"{}", headers={"Content-Type": "application/json"}, method="POST")
        with request.urlopen(req, timeout=3):
            pass
    except Exception:
        pass


def _comfy_run_workflow(
    base_url: str,
    patched_workflow: dict[str, object],
    workflow_label: str,
    cancel_event: threading.Event,
    status_cb: object,
) -> tuple[bytes, str, int, int, float]:
    """Submit a workflow to ComfyUI, poll until completion (honoring cancel), and return PNG bytes + dims."""
    base = base_url.strip().rstrip("/")
    if not base.startswith(("http://", "https://")):
        raise ValueError("ComfyUI server URL must start with http:// or https://")

    client_id = f"ollama-gui-{_MY_PID}"
    body = json.dumps({"prompt": patched_workflow, "client_id": client_id}).encode("utf-8")
    req = request.Request(f"{base}/prompt", data=body, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with request.urlopen(req, timeout=15) as resp:
            res = json.loads(resp.read(131_072).decode("utf-8", errors="replace"))
    except error.HTTPError as exc:
        err_body = ""
        try:
            err_body = exc.read(16384).decode("utf-8", errors="replace")
        except Exception:
            pass
        reason = _format_comfy_error_payload(err_body)
        raise RuntimeError(f"ComfyUI rejected workflow (HTTP {exc.code}): {reason}") from exc

    if isinstance(res, dict) and (res.get("error") or res.get("node_errors")):
        reason = _format_comfy_error_payload(json.dumps(res))
        raise RuntimeError(f"ComfyUI workflow error: {reason}")

    prompt_id = str((res or {}).get("prompt_id") or "").strip()
    if not prompt_id:
        raise RuntimeError("ComfyUI did not return a prompt_id")

    t0 = time.monotonic()
    last_status_emit = 0.0
    deadline = t0 + 600.0
    history_entry: dict[str, object] | None = None

    while time.monotonic() < deadline:
        if cancel_event.is_set():
            _comfy_interrupt(base)
            raise _ComfyCancelledError("ComfyUI generation cancelled")

        # Check history first
        try:
            h_req = request.Request(f"{base}/history/{parse.quote(prompt_id)}", headers={"Accept": "application/json"})
            with request.urlopen(h_req, timeout=8) as resp:
                h_data = json.loads(resp.read(524_288).decode("utf-8", errors="replace"))
            if isinstance(h_data, dict) and prompt_id in h_data and isinstance(h_data[prompt_id], dict):
                entry = h_data[prompt_id]
                st_obj = entry.get("status") if isinstance(entry.get("status"), dict) else {}
                if st_obj.get("status_str") == "error":
                    msgs = st_obj.get("messages") or []
                    raise RuntimeError(f"ComfyUI execution failed: {str(msgs)[:180]}")
                if entry.get("outputs") or st_obj.get("completed"):
                    history_entry = entry
                    break
        except _ComfyCancelledError:
            raise
        except RuntimeError:
            raise
        except Exception:
            pass

        now = time.monotonic()
        if now - last_status_emit >= 1.0:
            last_status_emit = now
            state_txt = "rendering"
            try:
                q_req = request.Request(f"{base}/queue", headers={"Accept": "application/json"})
                with request.urlopen(q_req, timeout=4) as resp:
                    q_data = json.loads(resp.read(131_072).decode("utf-8", errors="replace"))
                pending = q_data.get("queue_pending") if isinstance(q_data, dict) else []
                if isinstance(pending, list) and any(isinstance(item, list) and len(item) >= 2 and item[1] == prompt_id for item in pending):
                    state_txt = "queued"
            except Exception:
                pass
            if callable(status_cb):
                status_cb(f"\uf1fc  ComfyUI ({workflow_label}): {state_txt}… ({int(now - t0)}s)")

        time.sleep(0.6)

    if history_entry is None:
        raise TimeoutError("Timed out waiting for ComfyUI to finish rendering")

    outputs = history_entry.get("outputs")
    chosen_img: dict[str, str] | None = None
    if isinstance(outputs, dict):
        # Prefer type == 'output' (SaveImage) over 'temp' (PreviewImage)
        fallback_img: dict[str, str] | None = None
        for _nid, nout in outputs.items():
            if not isinstance(nout, dict):
                continue
            imgs = nout.get("images")
            if not isinstance(imgs, list):
                continue
            for im in imgs:
                if not isinstance(im, dict) or not im.get("filename"):
                    continue
                rec = {
                    "filename": str(im.get("filename")),
                    "subfolder": str(im.get("subfolder") or ""),
                    "type": str(im.get("type") or "output"),
                }
                if rec["type"] == "output":
                    chosen_img = rec
                    break
                if fallback_img is None:
                    fallback_img = rec
            if chosen_img:
                break
        if chosen_img is None:
            chosen_img = fallback_img

    if not chosen_img:
        raise RuntimeError("ComfyUI finished but produced no output images")

    qs = parse.urlencode(chosen_img)
    v_req = request.Request(f"{base}/view?{qs}")
    with request.urlopen(v_req, timeout=30) as resp:
        raw_bytes = resp.read(32 * 1024 * 1024)

    width, height = 0, 0
    if _PILImage is not None:
        try:
            with _PILImage.open(BytesIO(raw_bytes)) as pil_im:
                width, height = pil_im.size
        except Exception:
            pass
    elapsed = time.monotonic() - t0
    return raw_bytes, chosen_img["filename"], width, height, elapsed


def _resize_local_image_bytes(raw_bytes: bytes, max_w: int, max_h: int) -> bytes:
    """Resize raw image bytes into a PNG thumbnail via Pillow."""
    if _PILImage is None:
        raise RuntimeError("Pillow is required for inline image thumbnails")
    with _PILImage.open(BytesIO(raw_bytes)) as im:
        if _PILImageOps is not None:
            try:
                im = _PILImageOps.exif_transpose(im)
            except Exception:
                pass
        if im.mode not in ("RGB", "RGBA"):
            im = im.convert("RGBA" if "transparency" in im.info else "RGB")
        im.thumbnail((max_w, max_h), _PILImage.Resampling.LANCZOS)
        buf = BytesIO()
        im.save(buf, format="PNG", optimize=True)
        return buf.getvalue()


def _build_search_query(prompt: str, max_len: int = 200) -> str:
    """Turn a multi-line or code-heavy prompt into a concise search query."""
    stripped = re.sub(r"```[\s\S]*?```", " ", prompt).strip()
    base = stripped if stripped else prompt
    one_line = " ".join(base.split())
    if len(one_line) <= max_len:
        return one_line
    cut = one_line[:max_len].rsplit(" ", 1)[0].strip()
    return cut or one_line[:max_len]


def _read_initial_scaling() -> float:
    """Read ui_scaling from config before creating the Tk root window."""
    if CONFIG_PATH.exists():
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            val = float(data.get("ui_scaling", DEFAULT_UI_SCALING))
            if 0.5 <= val <= 5.0:
                return val
        except Exception:
            pass
    return DEFAULT_UI_SCALING


# ---------------------------
# Hyprland/XWayland-safe Dropdown
# ---------------------------

class ThemedDropdown(tk.Frame):
    """Custom dropdown using an in-window placed Listbox overlay.

    Avoids Tk's X11 override_redirect + globalGrab Combobox popdown bug on
    Hyprland/XWayland while providing reliable mouse selection AND full
    keyboard navigation (Down/Up/Alt+Down/F4/Space/Enter/Escape).
    """

    _active_instance: "ThemedDropdown | None" = None

    def __init__(
        self,
        master: tk.Misc,
        textvariable: tk.StringVar,
        values: tuple[str, ...] | list[str] = (),
        readonly: bool = False,
        width: int = 14,
        font: tuple[str, int] = ("sans-serif", 11),
        theme: dict[str, str] | None = None,
        computed: dict[str, str] | None = None,
        on_select: object = None,
        on_commit: object = None,
        max_visible: int = 10,
        min_popup_width: int = 0,
    ) -> None:
        self._theme = dict(theme or DEFAULT_THEME)
        self._computed = dict(computed or {"accent_fg": "#121212", "dark_fg": "#111111", "border_subtle": "#555555"})
        self._font = font
        self._readonly = readonly
        self._var = textvariable
        self._values: list[str] = list(values)
        self._on_select = on_select
        self._on_commit = on_commit
        self._max_visible = max_visible
        self._min_popup_width = min_popup_width
        self._popup: tk.Frame | None = None
        self._listbox: tk.Listbox | None = None
        self._outside_bind_id: str | None = None

        panel = self._theme["panel"]
        border = self._computed["border_subtle"]
        accent = self._theme["accent"]

        super().__init__(
            master,
            bg=panel,
            highlightthickness=1,
            highlightbackground=border,
            highlightcolor=accent,
            bd=0,
        )

        select_fg = self._computed.get("dark_fg", self._computed.get("accent_fg", "#111111"))
        entry_state = "readonly" if readonly else "normal"
        self.entry = tk.Entry(
            self,
            textvariable=self._var,
            width=width,
            font=self._font,
            state=entry_state,
            relief="flat",
            bd=0,
            highlightthickness=0,
            bg=panel,
            fg=self._theme["text"],
            readonlybackground=panel,
            insertbackground=accent,
            selectbackground=accent,
            selectforeground=select_fg,
            cursor="hand2" if readonly else "xterm",
        )
        self.entry.pack(side="left", fill="both", expand=True, padx=(6, 2), pady=4)

        self.arrow = tk.Label(
            self,
            text="▾",
            font=self._font,
            bg=panel,
            fg=self._theme["muted"],
            padx=6,
            cursor="hand2",
        )
        self.arrow.pack(side="right", fill="y")

        # Mouse triggers
        self.arrow.bind("<ButtonPress-1>", self._toggle_from_mouse)
        if readonly:
            self.entry.bind("<ButtonPress-1>", self._toggle_from_mouse)

        # Keyboard triggers on entry
        for seq in ("<Down>", "<Alt-Down>", "<F4>"):
            self.entry.bind(seq, self._open_from_key)
        self.entry.bind("<Up>", self._open_from_key)
        self.entry.bind("<Escape>", self._escape_from_entry)
        if readonly:
            self.entry.bind("<space>", self._open_from_key)
            self.entry.bind("<Return>", self._open_from_key)
            self.entry.bind("<KP_Enter>", self._open_from_key)
        else:
            self.entry.bind("<Return>", self._commit_from_key)
            self.entry.bind("<KP_Enter>", self._commit_from_key)
            self.entry.bind("<FocusOut>", self._commit_on_blur)

        self.bind("<Destroy>", lambda _e: self.close_popup())

    @classmethod
    def close_any(cls) -> bool:
        if cls._active_instance is not None:
            cls._active_instance.close_popup()
            return True
        return False

    def set_values(self, values: list[str] | tuple[str, ...]) -> None:
        self._values = list(values)
        if self._listbox is not None:
            self._populate_listbox()

    def apply_theme(self, theme: dict[str, str], computed: dict[str, str], font: tuple[str, int]) -> None:
        self._theme = dict(theme)
        self._computed = dict(computed)
        self._font = font
        panel = self._theme["panel"]
        text = self._theme["text"]
        accent = self._theme["accent"]
        muted = self._theme["muted"]
        border = self._computed["border_subtle"]
        select_fg = self._computed.get("dark_fg", self._computed.get("accent_fg", "#111111"))

        self.configure(bg=panel, highlightbackground=border, highlightcolor=accent)
        self.entry.configure(
            font=font,
            bg=panel,
            fg=text,
            readonlybackground=panel,
            insertbackground=accent,
            selectbackground=accent,
            selectforeground=select_fg,
        )
        self.arrow.configure(font=font, bg=panel, fg=muted)
        if self._popup is not None and self._listbox is not None:
            self._popup.configure(bg=accent)
            self._listbox.configure(
                font=font,
                bg=panel,
                fg=text,
                selectbackground=accent,
                selectforeground=select_fg,
            )
            self._apply_listbox_item_colors()

    def focus_input(self, open_list: bool = False) -> None:
        self.entry.focus_set()
        if not self._readonly:
            self.entry.selection_range(0, "end")
            self.entry.icursor("end")
        if open_list:
            self.open_popup()

    def _toggle_from_mouse(self, _event: tk.Event) -> str:
        if self._popup is not None:
            self.close_popup()
        else:
            self.open_popup()
        return "break"

    def _open_from_key(self, _event: tk.Event) -> str:
        self.open_popup()
        return "break"

    def _escape_from_entry(self, _event: tk.Event) -> str:
        if self._popup is not None:
            self.close_popup()
            return "break"
        return ""

    def _commit_from_key(self, _event: tk.Event) -> str:
        self.close_popup()
        if callable(self._on_commit):
            self._on_commit(from_enter=True)
        return "break"

    def _commit_on_blur(self, _event: tk.Event) -> None:
        if self._popup is not None:
            return
        if callable(self._on_commit):
            self._on_commit(from_enter=False)

    def _apply_listbox_item_colors(self) -> None:
        lb = self._listbox
        if lb is None:
            return
        select_fg = self._computed.get("dark_fg", self._computed.get("accent_fg", "#111111"))
        warn = self._computed.get("warn", "#e5c07b")
        text = self._theme["text"]
        for i, item in enumerate(self._values):
            if item.startswith("\uf023  "):
                lb.itemconfig(i, fg=warn, selectforeground=select_fg)
            else:
                lb.itemconfig(i, fg=text, selectforeground=select_fg)

    def _populate_listbox(self) -> None:
        lb = self._listbox
        if lb is None:
            return
        lb.delete(0, "end")
        for item in self._values:
            lb.insert("end", item)
        self._apply_listbox_item_colors()
        cur = self._var.get()
        idx = 0
        if cur in self._values:
            idx = self._values.index(cur)
        elif self._values:
            idx = 0
        if self._values:
            lb.selection_clear(0, "end")
            lb.selection_set(idx)
            lb.activate(idx)
            lb.see(idx)

    def open_popup(self) -> None:
        if not self._values:
            return
        if ThemedDropdown._active_instance is not None and ThemedDropdown._active_instance is not self:
            ThemedDropdown._active_instance.close_popup()
        if self._popup is not None:
            return

        top = self.winfo_toplevel()
        top.update_idletasks()

        panel = self._theme["panel"]
        text = self._theme["text"]
        accent = self._theme["accent"]
        select_fg = self._computed.get("dark_fg", self._computed.get("accent_fg", "#111111"))

        popup = tk.Frame(top, bg=accent, bd=1)
        inner = tk.Frame(popup, bg=panel, bd=0)
        inner.pack(fill="both", expand=True)

        visible_rows = max(1, min(len(self._values), self._max_visible))
        lb = tk.Listbox(
            inner,
            height=visible_rows,
            bg=panel,
            fg=text,
            selectbackground=accent,
            selectforeground=select_fg,
            relief="flat",
            bd=0,
            highlightthickness=0,
            activestyle="none",
            exportselection=False,
            font=self._font,
        )
        lb.pack(side="left", fill="both", expand=True, padx=2, pady=2)

        if len(self._values) > self._max_visible:
            sb = ttk.Scrollbar(inner, orient="vertical", command=lb.yview)
            sb.pack(side="right", fill="y")
            lb.configure(yscrollcommand=sb.set)

        self._popup = popup
        self._listbox = lb
        ThemedDropdown._active_instance = self
        self._populate_listbox()

        # Calculate geometry relative to the owning toplevel window
        rel_x = self.winfo_rootx() - top.winfo_rootx()
        rel_y = self.winfo_rooty() - top.winfo_rooty()
        self_w = self.winfo_width()
        self_h = self.winfo_height()
        top_w = max(top.winfo_width(), 200)
        top_h = max(top.winfo_height(), 200)

        # Estimate comfortable width & height using actual font metrics
        try:
            fobj = tkfont.Font(root=self, family=self._font[0], size=self._font[1])
            line_h = max(20, fobj.metrics("linespace") + 4)
            longest_px = max((fobj.measure(v) for v in self._values), default=80) + 34
        except Exception:
            line_h = 28
            longest_px = self_w

        pop_w = max(self_w, self._min_popup_width, min(longest_px, top_w - 24))
        pop_h = visible_rows * line_h + 10

        # Clamp X inside toplevel
        if rel_x + pop_w > top_w - 8:
            rel_x = max(8, top_w - pop_w - 8)

        space_below = top_h - (rel_y + self_h) - 8
        space_above = rel_y - 8
        if space_below >= pop_h or space_below >= space_above:
            pop_h = min(pop_h, max(line_h + 10, space_below))
            pop_y = rel_y + self_h + 2
        else:
            pop_h = min(pop_h, max(line_h + 10, space_above))
            pop_y = max(4, rel_y - pop_h - 2)

        popup.place(x=rel_x, y=pop_y, width=pop_w, height=pop_h)
        popup.lift()

        # Bind mouse & keyboard on the Listbox
        lb.bind("<Motion>", self._on_lb_motion)
        lb.bind("<ButtonPress-1>", self._on_lb_click)
        lb.bind("<Return>", self._on_lb_confirm)
        lb.bind("<KP_Enter>", self._on_lb_confirm)
        lb.bind("<space>", self._on_lb_confirm)
        lb.bind("<Escape>", lambda _e: self._cancel_popup())
        lb.bind("<Tab>", lambda _e: self._cancel_popup())
        lb.bind("<Up>", lambda _e: self._move_lb(-1))
        lb.bind("<Down>", lambda _e: self._move_lb(1))
        lb.bind("<Home>", lambda _e: self._jump_lb(0))
        lb.bind("<End>", lambda _e: self._jump_lb(len(self._values) - 1))
        lb.focus_set()

        # Dismiss when clicking outside the popup inside the same window
        self._outside_bind_id = top.bind("<ButtonPress-1>", self._on_top_click, add="+")

    def _on_lb_motion(self, event: tk.Event) -> None:
        lb = self._listbox
        if lb is None or lb.size() == 0:
            return
        idx = lb.nearest(event.y)
        lb.selection_clear(0, "end")
        lb.selection_set(idx)
        lb.activate(idx)

    def _on_lb_click(self, event: tk.Event) -> str:
        lb = self._listbox
        if lb is None or lb.size() == 0:
            return "break"
        idx = lb.nearest(event.y)
        self._choose_index(idx)
        return "break"

    def _on_lb_confirm(self, _event: tk.Event) -> str:
        lb = self._listbox
        if lb is None or lb.size() == 0:
            return "break"
        sel = lb.curselection()
        idx = sel[0] if sel else 0
        self._choose_index(idx)
        return "break"

    def _move_lb(self, delta: int) -> str:
        lb = self._listbox
        if lb is None or lb.size() == 0:
            return "break"
        sel = lb.curselection()
        cur = sel[0] if sel else 0
        nxt = max(0, min(lb.size() - 1, cur + delta))
        lb.selection_clear(0, "end")
        lb.selection_set(nxt)
        lb.activate(nxt)
        lb.see(nxt)
        return "break"

    def _jump_lb(self, idx: int) -> str:
        lb = self._listbox
        if lb is None or lb.size() == 0:
            return "break"
        idx = max(0, min(lb.size() - 1, idx))
        lb.selection_clear(0, "end")
        lb.selection_set(idx)
        lb.activate(idx)
        lb.see(idx)
        return "break"

    def _choose_index(self, idx: int) -> None:
        if 0 <= idx < len(self._values):
            val = self._values[idx]
            self._var.set(val)
            self.close_popup()
            if callable(self._on_select):
                self._on_select(val)
        else:
            self.close_popup()

    def _cancel_popup(self) -> str:
        self.close_popup()
        self.entry.focus_set()
        return "break"

    def _on_top_click(self, event: tk.Event) -> None:
        if self._popup is None:
            return
        w = event.widget
        # Ignore clicks inside this dropdown trigger or inside its popup
        cur = w
        while cur is not None:
            if cur is self._popup or cur is self:
                return
            try:
                cur = cur.master  # type: ignore[assignment]
            except Exception:
                break
        self.close_popup()

    def close_popup(self) -> None:
        if self._outside_bind_id is not None:
            try:
                self.winfo_toplevel().unbind("<ButtonPress-1>", self._outside_bind_id)
            except Exception:
                pass
            self._outside_bind_id = None
        if self._popup is not None:
            try:
                self._popup.destroy()
            except Exception:
                pass
            self._popup = None
            self._listbox = None
        if ThemedDropdown._active_instance is self:
            ThemedDropdown._active_instance = None


# ---------------------------
# Markdown renderer for tk.Text
# ---------------------------

_LATEX_SYMBOLS: dict[str, str] = {
    # Arrows
    "rightarrow": "→", "to": "→", "longrightarrow": "⟶",
    "leftarrow": "←", "gets": "←", "longleftarrow": "⟵",
    "leftrightarrow": "↔", "longleftrightarrow": "⟷",
    "Rightarrow": "⇒", "implies": "⇒", "Longrightarrow": "⟹",
    "Leftarrow": "⇐", "Longleftarrow": "⟸",
    "Leftrightarrow": "⇔", "iff": "⇔", "Longleftrightarrow": "⟺",
    "uparrow": "↑", "downarrow": "↓", "updownarrow": "↕",
    "Uparrow": "⇑", "Downarrow": "⇓",
    "mapsto": "↦", "nearrow": "↗", "searrow": "↘", "swarrow": "↙", "nwarrow": "↖",
    # Relations & operators
    "times": "×", "cdot": "·", "cdots": "⋯", "ldots": "…", "dots": "…",
    "div": "÷", "pm": "±", "mp": "∓", "ast": "∗", "star": "⋆", "circ": "∘", "bullet": "•",
    "approx": "≈", "neq": "≠", "ne": "≠", "le": "≤", "leq": "≤", "ge": "≥", "geq": "≥",
    "equiv": "≡", "sim": "∼", "simeq": "≃", "cong": "≅", "propto": "∝",
    "ll": "≪", "gg": "≫", "doteq": "≐", "perp": "⊥", "parallel": "∥",
    "infty": "∞", "partial": "∂", "nabla": "∇", "sum": "∑", "prod": "∏",
    "int": "∫", "iint": "∬", "iiint": "∭", "oint": "∮",
    "in": "∈", "notin": "∉", "ni": "∋", "subset": "⊂", "supset": "⊃",
    "subseteq": "⊆", "supseteq": "⊇", "cup": "∪", "cap": "∩",
    "emptyset": "∅", "varnothing": "∅", "setminus": "∖",
    "forall": "∀", "exists": "∃", "nexists": "∄",
    "neg": "¬", "lnot": "¬", "land": "∧", "wedge": "∧", "lor": "∨", "vee": "∨",
    "oplus": "⊕", "otimes": "⊗", "therefore": "∴", "because": "∵",
    "angle": "∠", "triangle": "△", "degree": "°", "checkmark": "✓",
    "langle": "⟨", "rangle": "⟩", "lfloor": "⌊", "rfloor": "⌋", "lceil": "⌈", "rceil": "⌉",
    "mid": "∣", "prime": "′",
    # Greek lowercase
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "varepsilon": "ε",
    "zeta": "ζ", "eta": "η", "theta": "θ", "vartheta": "ϑ", "iota": "ι", "kappa": "κ",
    "lambda": "λ", "mu": "μ", "nu": "ν", "xi": "ξ", "pi": "π", "varpi": "ϖ",
    "rho": "ρ", "varrho": "ϱ", "sigma": "σ", "varsigma": "ς", "tau": "τ", "upsilon": "υ",
    "phi": "φ", "varphi": "φ", "chi": "χ", "psi": "ψ", "omega": "ω",
    # Greek uppercase
    "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Xi": "Ξ",
    "Pi": "Π", "Sigma": "Σ", "Upsilon": "Υ", "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω",
    # Common named math functions
    "sin": "sin", "cos": "cos", "tan": "tan", "cot": "cot", "sec": "sec", "csc": "csc",
    "arcsin": "arcsin", "arccos": "arccos", "arctan": "arctan",
    "sinh": "sinh", "cosh": "cosh", "tanh": "tanh",
    "log": "log", "ln": "ln", "exp": "exp", "lim": "lim", "max": "max", "min": "min",
    "argmax": "argmax", "argmin": "argmin", "det": "det", "mod": "mod", "bmod": "mod",
}

_SUPERSCRIPT_MAP = str.maketrans(
    "0123456789+-=()niabcdefghjklmopqrstuvwxyzABDEGHIJKLMNOPRTUW",
    "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱᵃᵇᶜᵈᵉᶠᵍʰʲᵏˡᵐᵒᵖqʳˢᵗᵘᵛʷˣʸᶻᴬᴮᴰᴱᴳᴴᴵᴶᴷᴸᴹᴺᴼᴾᴿᵀᵁᵂ",
)
_SUBSCRIPT_MAP = str.maketrans(
    "0123456789+-=()aehijklmnoprstuvx",
    "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ",
)


def _to_script(text: str, mapping: dict[int, str], fallback_prefix: str) -> str:
    if text and all(ord(c) in mapping for c in text):
        return text.translate(mapping)
    return f"{fallback_prefix}({text})" if len(text) > 1 else f"{fallback_prefix}{text}"


def _latex_to_unicode(expr: str) -> str:
    """Convert common inline/display LaTeX math into crisp readable Unicode."""
    s = expr.strip()
    if not s:
        return ""

    # Unwrap \text{...}, \mathrm{...}, \mathbf{...}, \textit{...}, \operatorname{...}, etc.
    for _ in range(4):
        new_s = re.sub(
            r"\\(?:text|textrm|textbf|textit|mathrm|mathbf|mathit|mathsf|mathtt|mathcal|mathbb|operatorname|boldsymbol)\{([^{}]*)\}",
            r"\1",
            s,
        )
        if new_s == s:
            break
        s = new_s

    # Fractions: \frac{a}{b} / \dfrac{a}{b} / \tfrac{a}{b}
    def _frac_repl(m: re.Match[str]) -> str:
        num = m.group(1).strip()
        den = m.group(2).strip()
        n_out = num if re.fullmatch(r"[A-Za-z0-9α-ωΑ-Ω\\]+", num) else f"({num})"
        d_out = den if re.fullmatch(r"[A-Za-z0-9α-ωΑ-Ω\\]+", den) else f"({den})"
        return f"{n_out}/{d_out}"

    for _ in range(4):
        new_s = re.sub(r"\\[dt]?frac\{([^{}]*)\}\{([^{}]*)\}", _frac_repl, s)
        if new_s == s:
            break
        s = new_s

    # Square roots: \sqrt[n]{x} and \sqrt{x}
    s = re.sub(r"\\sqrt\[([^{}\]]+)\]\{([^{}]*)\}", lambda m: f"{_to_script(m.group(1), _SUPERSCRIPT_MAP, '^')}√({m.group(2)})", s)
    s = re.sub(
        r"\\sqrt\{([^{}]*)\}",
        lambda m: f"√{m.group(1)}" if len(m.group(1).strip()) == 1 else f"√({m.group(1)})",
        s,
    )

    # Remove sizing/delimiter prefixes and normalize LaTeX spacing commands
    s = re.sub(r"\\(?:left|right|big|Big|bigg|Bigg)\b", "", s)
    s = re.sub(r"\\(?:qquad|quad|enspace|thinspace)\b", " ", s)
    s = re.sub(r"\\[,;:! ]", " ", s)
    s = re.sub(r"\\([{}%_$&#])", r"\1", s)
    s = s.replace("^{\\circ}", "°").replace("^\\circ", "°")

    # Replace known LaTeX symbol commands
    s = re.sub(
        r"\\([A-Za-z]+)\b",
        lambda m: _LATEX_SYMBOLS.get(m.group(1), m.group(0)),
        s,
    )

    # Superscripts & subscripts
    s = re.sub(r"\^\{([^{}]*)\}", lambda m: _to_script(m.group(1).strip(), _SUPERSCRIPT_MAP, "^"), s)
    s = re.sub(r"_\{([^{}]*)\}", lambda m: _to_script(m.group(1).strip(), _SUBSCRIPT_MAP, "_"), s)
    s = re.sub(r"\^([A-Za-z0-9+\-])", lambda m: _to_script(m.group(1), _SUPERSCRIPT_MAP, "^"), s)
    s = re.sub(r"_([A-Za-z0-9+\-])", lambda m: _to_script(m.group(1), _SUBSCRIPT_MAP, "_"), s)

    # Strip remaining grouping braces and collapse extra spaces
    s = s.replace("{", "").replace("}", "")
    s = re.sub(r"\s{2,}", " ", s).strip()
    return s


# ---------------------------
# CommonMark + GFM + LaTeX math AST parser (markdown-it-py)
# ---------------------------

_BR_TAG_RE = re.compile(r"^<br\s*/?>$", flags=re.IGNORECASE)
_ALERT_RE = re.compile(r"^\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\](?:\s+(.*))?$", flags=re.IGNORECASE)
_LATEX_CMD_START_RE = re.compile(r"^\s*\\[A-Za-z]")


def _is_backslash_escaped(src: str, idx: int) -> bool:
    bs = 0
    k = idx - 1
    while k >= 0 and src[k] == "\\":
        bs += 1
        k -= 1
    return (bs % 2) == 1


def _md_math_block_rule(state: object, start_line: int, end_line: int, silent: bool) -> bool:
    """markdown-it-py block rule for $$...$$ and \\[...\\] display math."""
    if state.sCount[start_line] - state.blkIndent >= 4:
        return False
    pos = state.bMarks[start_line] + state.tShift[start_line]
    maximum = state.eMarks[start_line]
    first_line = state.src[pos:maximum].strip()

    if first_line.startswith("$$"):
        open_d, close_d = "$$", "$$"
    elif first_line.startswith("\\["):
        open_d, close_d = "\\[", "\\]"
    else:
        return False

    # Single-line display math: $$ ... $$ or \[ ... \]
    if len(first_line) > 4 and first_line.endswith(close_d):
        if not silent:
            tok = state.push("math_block", "math", 0)
            tok.block = True
            tok.content = first_line[2:-2].strip()
            tok.map = [start_line, start_line + 1]
        state.line = start_line + 1
        return True

    # Multi-line display math
    lines_buf: list[str] = []
    first_rest = first_line[2:].strip()
    if first_rest:
        lines_buf.append(first_rest)

    next_line = start_line + 1
    found_close = False
    while next_line < end_line:
        p = state.bMarks[next_line] + state.tShift[next_line]
        m = state.eMarks[next_line]
        raw_cur = state.src[p:m]
        cur = raw_cur.strip()
        if cur == close_d:
            found_close = True
            next_line += 1
            break
        if cur.endswith(close_d) and not cur.endswith("\\" + close_d):
            before = cur[:-2].strip()
            if before:
                lines_buf.append(before)
            found_close = True
            next_line += 1
            break
        lines_buf.append(raw_cur)
        next_line += 1

    if not found_close and first_line != open_d:
        return False

    if not silent:
        tok = state.push("math_block", "math", 0)
        tok.block = True
        tok.content = "\n".join(lines_buf)
        tok.map = [start_line, next_line]
    state.line = next_line
    return True


def _md_math_inline_rule(state: object, silent: bool) -> bool:
    """markdown-it-py inline rule for \\(...\\), $$...$$, and $...$ math."""
    pos = state.pos
    pos_max = state.posMax
    src = state.src

    # \( ... \) inline LaTeX
    if src.startswith("\\(", pos):
        idx = pos + 2
        while idx < pos_max:
            found = src.find("\\)", idx, pos_max)
            if found == -1:
                return False
            if not _is_backslash_escaped(src, found):
                inner = src[pos + 2 : found]
                if inner.strip():
                    if not silent:
                        tok = state.push("math_inline", "math", 0)
                        tok.content = inner
                    state.pos = found + 2
                    return True
                return False
            idx = found + 2
        return False

    if src[pos] != "$":
        return False

    # $$ ... $$ inline LaTeX
    if pos + 1 < pos_max and src[pos + 1] == "$":
        idx = pos + 2
        while idx < pos_max:
            found = src.find("$$", idx, pos_max)
            if found == -1:
                return False
            if "\n" in src[pos + 2 : found]:
                return False
            if not _is_backslash_escaped(src, found):
                inner = src[pos + 2 : found]
                if inner.strip():
                    if not silent:
                        tok = state.push("math_inline", "math", 0)
                        tok.content = inner
                    state.pos = found + 2
                    return True
                return False
            idx = found + 2
        return False

    # Single $ ... $ inline LaTeX (currency-safe: ignores "$5 and $10", "$5-$10")
    idx = pos + 1
    while idx < pos_max:
        ch = src[idx]
        if ch == "\n":
            return False
        if ch == "$" and not _is_backslash_escaped(src, idx):
            if idx + 1 < pos_max and src[idx + 1] == "$":
                return False
            inner = src[pos + 1 : idx]
            if not inner.strip():
                return False
            if not _LATEX_CMD_START_RE.match(inner):
                if inner[0].isspace() or inner[-1].isspace():
                    return False
                if idx + 1 < pos_max and src[idx + 1].isdigit():
                    return False
            if not silent:
                tok = state.push("math_inline", "math", 0)
                tok.content = inner
            state.pos = idx + 1
            return True
        idx += 1
    return False


def _create_md_parser() -> object | None:
    if MarkdownIt is None:
        return None
    md = MarkdownIt("commonmark").enable(["table", "strikethrough"])
    orig_validate = md.validateLink
    md.validateLink = lambda url: bool(orig_validate(url)) or str(url).strip().lower().startswith("file://")
    md.block.ruler.after(
        "blockquote",
        "math_block",
        _md_math_block_rule,
        {"alt": ["paragraph", "reference", "blockquote", "list"]},
    )
    md.inline.ruler.before("escape", "math_inline", _md_math_inline_rule)
    return md


_MD_PARSER = _create_md_parser()


def _flatten_inline_tokens(children: list[object] | None) -> list[tuple[str, dict[str, object]]]:
    """Flatten a markdown-it-py inline token list into styled (text, style) spans."""
    if not children:
        return []
    spans: list[tuple[str, dict[str, object]]] = []
    bold = 0
    italic = 0
    strike = 0
    link_href: str | None = None

    def _style(**extra: object) -> dict[str, object]:
        st: dict[str, object] = {
            "bold": bold > 0,
            "italic": italic > 0,
            "strike": strike > 0,
            "code": False,
            "math": False,
            "link": link_href,
        }
        st.update(extra)
        return st

    for tok in children:
        ttype = tok.type
        if ttype == "strong_open":
            bold += 1
        elif ttype == "strong_close":
            bold = max(0, bold - 1)
        elif ttype == "em_open":
            italic += 1
        elif ttype == "em_close":
            italic = max(0, italic - 1)
        elif ttype == "s_open":
            strike += 1
        elif ttype == "s_close":
            strike = max(0, strike - 1)
        elif ttype == "link_open":
            href = tok.attrs.get("href", "") if isinstance(tok.attrs, dict) else ""
            link_href = str(href) if href else None
        elif ttype == "link_close":
            link_href = None
        elif ttype == "text":
            if tok.content:
                spans.append((tok.content, _style()))
        elif ttype == "code_inline":
            if tok.content:
                spans.append((tok.content, _style(code=True)))
        elif ttype == "math_inline":
            rendered = _latex_to_unicode(tok.content)
            if rendered:
                spans.append((rendered, _style(math=True)))
        elif ttype in ("softbreak", "hardbreak"):
            spans.append(("\n", _style(is_break=True)))
        elif ttype == "html_inline":
            if _BR_TAG_RE.match(tok.content.strip()):
                spans.append(("\n", _style(is_break=True)))
            elif tok.content:
                spans.append((tok.content, _style()))
        elif ttype == "image":
            alt = tok.content or (tok.attrs.get("alt", "") if isinstance(tok.attrs, dict) else "")
            if not alt and getattr(tok, "children", None):
                alt = "".join(getattr(c, "content", "") or "" for c in tok.children)
            alt = str(alt or "image").strip()
            src_url = str(tok.attrs.get("src", "") if isinstance(tok.attrs, dict) else "").strip()
            if src_url.startswith(("http://", "https://", "file://")):
                spans.append((alt, _style(image_src=src_url, image_alt=alt, link=link_href or src_url)))
            else:
                spans.append((alt, _style(link=src_url if src_url else link_href)))
        elif tok.content:
            spans.append((tok.content, _style()))

    return spans


def _parse_transcript_turns(raw_text: str) -> list[dict[str, object]]:
    """Parse a session transcript into chronological turn records matching _split_transcript_segments.

    Each turn starts at a top-level `[model: ...]` line (outside fences and `[thinking]`)
    and spans until the next `[model: ...]` line (or end of transcript).
    """
    content = raw_text.lstrip("\n")
    if not content:
        return []
    lines = content.splitlines()
    n = len(lines)
    in_thinking = False
    fence_char = ""
    fence_len = 0
    turn_starts: list[tuple[int, str]] = []

    def _update_fence(raw_line: str) -> None:
        nonlocal fence_char, fence_len
        s = re.sub(r"^\s*(?:>\s?)*", "", raw_line)
        fm = re.match(r"^\s{0,3}(`{3,}|~{3,})", s)
        if not fm:
            return
        run = fm.group(1)
        ch = run[0]
        if not fence_char:
            rest = s[fm.end() :]
            if ch == "`" and "`" in rest:
                return
            fence_char = ch
            fence_len = len(run)
        elif ch == fence_char and len(run) >= fence_len and not s[fm.end() :].strip():
            fence_char = ""
            fence_len = 0

    for i, line in enumerate(lines):
        stripped = line.strip()
        if not fence_char:
            if stripped == "[thinking]":
                in_thinking = True
                continue
            if stripped == "[/thinking]":
                in_thinking = False
                continue
            if not in_thinking and stripped.startswith("[model:") and stripped.endswith("]"):
                turn_starts.append((i, stripped))
                continue
        _update_fence(line)

    if not turn_starts:
        return []

    file_uri_re = re.compile(r"file://[^\s)\]>\"']+")
    turns: list[dict[str, object]] = []
    for idx, (start_ln, hdr) in enumerate(turn_starts):
        end_ln = turn_starts[idx + 1][0] if (idx + 1) < len(turn_starts) else n
        # Trim trailing blank lines inside turn body for clean snippet/matching while keeping end_ln exact
        j = start_ln + 1
        prompt_lines: list[str] = []
        while j < end_ln and not lines[j].strip():
            j += 1
        while j < end_ln and lines[j].lstrip().startswith(">"):
            prompt_lines.append(re.sub(r"^\s*>\s?", "", lines[j]))
            j += 1
        prompt_txt = "\n".join(prompt_lines).strip()
        body_txt = "\n".join(lines[start_ln:end_ln])
        seen_uris: list[str] = []
        for m in file_uri_re.finditer(body_txt):
            u = m.group(0).rstrip(".,;:")
            if u not in seen_uris:
                seen_uris.append(u)
        turns.append(
            {
                "index": idx,
                "start_line": start_ln,
                "end_line": end_ln,
                "model_hdr": hdr,
                "is_comfy_direct": hdr.lower().startswith("[model: comfyui"),
                "prompt": prompt_txt,
                "body": body_txt,
                "file_uris": seen_uris,
            }
        )
    return turns


def _split_transcript_around_turn(raw_text: str, turn_idx: int) -> tuple[str, str, str] | None:
    """Split a transcript into (prefix_before_turn, turn_text, suffix_after_turn) for in-place editing."""
    content = raw_text.lstrip("\n")
    turns = _parse_transcript_turns(content)
    if not (0 <= turn_idx < len(turns)):
        return None
    t = turns[turn_idx]
    lines = content.splitlines()
    s_ln = int(t["start_line"])
    e_ln = int(t["end_line"])
    before = lines[:s_ln]
    mid = lines[s_ln:e_ln]
    after = lines[e_ln:]
    while before and not before[-1].strip():
        before.pop()
    while after and not after[0].strip():
        after.pop(0)
    return "\n".join(before), "\n".join(mid).strip("\n"), "\n".join(after)


def _join_transcript_splice(prefix: str, mid: str, suffix: str) -> str:
    """Reassemble (prefix, mid, suffix) cleanly with uniform blank-line spacing."""
    parts: list[str] = []
    p = prefix.strip("\n")
    m = mid.strip("\n")
    s = suffix.strip("\n")
    if p:
        parts.append(p)
    if m:
        parts.append(m)
    if s:
        parts.append(s)
    return "\n\n".join(parts)


def _remove_transcript_turn(raw_text: str, turn_idx: int) -> str | None:
    """Remove turn `turn_idx` from a session transcript cleanly without leaving excess blank lines."""
    content = raw_text.lstrip("\n")
    turns = _parse_transcript_turns(content)
    if not (0 <= turn_idx < len(turns)):
        return None
    t = turns[turn_idx]
    lines = content.splitlines()
    s_ln = int(t["start_line"])
    e_ln = int(t["end_line"])
    before = lines[:s_ln]
    after = lines[e_ln:]
    while before and not before[-1].strip():
        before.pop()
    while after and not after[0].strip():
        after.pop(0)
    if before and after:
        merged = before + ["", ""] + after
    else:
        merged = before or after
    return "\n".join(merged).strip("\n")


def _user_msg_matches_turn_prompt(msg_content: str, turn_prompt: str) -> bool:
    mc = msg_content.strip()
    tp = turn_prompt.strip()
    if not mc or not tp:
        return False
    if mc == tp:
        return True
    # Direct Web Search wraps snippets + "User request:\n<prompt>"
    marker = "User request:\n"
    if marker in mc and mc.rsplit(marker, 1)[-1].strip() == tp:
        return True
    return False


def _find_session_message_span_for_turn(
    msgs: list[dict[str, str]],
    turns: list[dict[str, object]],
    turn_idx: int,
) -> tuple[int, int] | None:
    """Locate the (start_idx, end_idx_exclusive) slice in `session_messages` for `turns[turn_idx]`.

    Handles duplicate prompts and already-compressed older turns by counting matching
    non-ComfyUI turns after `turn_idx` and indexing from the newest end of `msgs`.
    """
    if not msgs or not (0 <= turn_idx < len(turns)):
        return None
    target = turns[turn_idx]
    if target.get("is_comfy_direct"):
        return None
    prompt_txt = str(target.get("prompt") or "").strip()
    if not prompt_txt:
        return None

    # Count how many later non-ComfyUI turns share the exact same prompt text
    later_same = 0
    for later in turns[turn_idx + 1 :]:
        if later.get("is_comfy_direct"):
            continue
        if str(later.get("prompt") or "").strip() == prompt_txt:
            later_same += 1

    # Collect all matching user (+ following assistant) spans in msgs
    spans: list[tuple[int, int]] = []
    i = 0
    n = len(msgs)
    while i < n:
        m = msgs[i]
        if m.get("role") == "user" and _user_msg_matches_turn_prompt(str(m.get("content") or ""), prompt_txt):
            end_i = i + 1
            if end_i < n and msgs[end_i].get("role") == "assistant":
                end_i += 1
            spans.append((i, end_i))
            i = end_i
        else:
            i += 1

    if later_same >= len(spans):
        # This turn was already rolled into an older compressed summary (or never saved to context)
        return None
    return spans[len(spans) - 1 - later_same]


def _split_transcript_segments(content: str) -> list[tuple[str, str]]:
    """Split a session transcript into UI control markers and CommonMark/thinking chunks.

    Respects fenced code blocks so literal markers inside model code examples are never
    misinterpreted as UI markers.
    """
    lines = content.splitlines()
    n = len(lines)
    i = 0
    segments: list[tuple[str, str]] = []
    buf: list[str] = []
    in_thinking = False
    expect_user_prompt = False
    fence_char = ""
    fence_len = 0

    def _flush() -> None:
        if buf:
            text = "\n".join(buf)
            if text.strip():
                segments.append(("thinking_md" if in_thinking else "md", text))
            buf.clear()

    def _update_fence(raw_line: str) -> None:
        nonlocal fence_char, fence_len
        # Strip optional blockquote prefixes so fenced code inside quotes is tracked too
        s = re.sub(r"^\s*(?:>\s?)*", "", raw_line)
        fm = re.match(r"^\s{0,3}(`{3,}|~{3,})", s)
        if not fm:
            return
        run = fm.group(1)
        ch = run[0]
        if not fence_char:
            # CommonMark: backtick fence info string cannot contain backticks
            rest = s[fm.end():]
            if ch == "`" and "`" in rest:
                return
            fence_char = ch
            fence_len = len(run)
        elif ch == fence_char and len(run) >= fence_len and not s[fm.end():].strip():
            fence_char = ""
            fence_len = 0

    while i < n:
        line = lines[i]
        stripped = line.strip()

        if not fence_char:
            if stripped == "[thinking]":
                _flush()
                in_thinking = True
                expect_user_prompt = False
                segments.append(("thinking_start", ""))
                i += 1
                continue
            if stripped == "[/thinking]":
                _flush()
                in_thinking = False
                expect_user_prompt = False
                segments.append(("thinking_end", ""))
                i += 1
                continue

            if not in_thinking:
                if stripped.startswith("[error]"):
                    _flush()
                    expect_user_prompt = False
                    segments.append(("error", line))
                    i += 1
                    continue
                if stripped.startswith("[compressed]"):
                    _flush()
                    expect_user_prompt = False
                    segments.append(("compressed", stripped))
                    i += 1
                    continue
                if stripped.startswith("[stopped]"):
                    _flush()
                    expect_user_prompt = False
                    segments.append(("stopped", stripped))
                    i += 1
                    continue
                if stripped.startswith("[model:") and stripped.endswith("]"):
                    _flush()
                    segments.append(("model_hdr", stripped))
                    expect_user_prompt = True
                    i += 1
                    continue
                if expect_user_prompt and line.startswith("> "):
                    _flush()
                    prompt_lines = [line[2:]]
                    i += 1
                    while i < n and lines[i].strip() != "":
                        prompt_lines.append(lines[i])
                        i += 1
                    segments.append(("user_prompt", "\n".join(prompt_lines)))
                    expect_user_prompt = False
                    continue
                if stripped != "":
                    expect_user_prompt = False

        _update_fence(line)
        buf.append(line)
        i += 1

    _flush()
    return segments


def _render_app_icon_png_bytes(size: int) -> bytes | None:
    """Rasterize assets/ollama-gui-icon.svg (or resize PNG fallback) to PNG bytes of exact pixel size."""
    size = max(16, min(512, int(size)))
    if APP_ICON_SVG.is_file():
        rsvg = shutil.which("rsvg-convert")
        if rsvg:
            try:
                proc = subprocess.run(
                    [rsvg, "-w", str(size), "-h", str(size), str(APP_ICON_SVG)],
                    capture_output=True,
                    timeout=5,
                    check=True,
                )
                if proc.stdout:
                    return proc.stdout
            except Exception:
                pass
    if APP_ICON_PNG.is_file():
        try:
            from io import BytesIO
            from PIL import Image  # type: ignore[import-not-found]

            with Image.open(APP_ICON_PNG) as im:
                if im.size != (size, size):
                    im = im.resize((size, size), Image.Resampling.LANCZOS)
                buf = BytesIO()
                im.save(buf, format="PNG")
                return buf.getvalue()
        except Exception:
            try:
                return APP_ICON_PNG.read_bytes()
            except Exception:
                return None
    return None


class OllamaGUI(Window):
    def __init__(self) -> None:
        self._ui_scaling = _read_initial_scaling()
        super().__init__(
            themename="darkly",
            scaling=self._ui_scaling,
            iconphoto=None,
            className="ollama-gui",
        )
        self.title("Ollama Desktop UI")
        self.geometry("1150x860")
        self.minsize(640, 460)
        self._app_icon_images: dict[int, tk.PhotoImage] = {}
        self._apply_window_icon()

        # Configuration and state
        self._default_api_base = DEFAULT_API_BASE
        self.api_base = DEFAULT_API_BASE
        self.api_var = tk.StringVar(value=self.api_base)
        self.model_var = tk.StringVar(value="")
        self.ctx_var = tk.StringVar(value=AUTO_SYMBOL)
        self.temp_var = tk.StringVar(value=AUTO_SYMBOL)
        self.rep_var = tk.StringVar(value=f"{DEFAULT_REPEAT_PENALTY:g}")
        self.tps_var = tk.StringVar(value="-- tk/s")
        self.gpu_var = tk.StringVar(value="GPU --")
        self.ctx_label_var = tk.StringVar(value="Ctx: 0 / --")
        self.session_var = tk.StringVar(value="")
        self.session_combo_var = tk.StringVar(value="")
        self._session_display_to_name: dict[str, str] = {}
        self.status_var = tk.StringVar(value="Ready")
        self.sessions: dict[str, str] = {}
        self.session_messages: dict[str, list[dict[str, str]]] = {}
        self.session_ctx_used: dict[str, int] = {}
        self.session_skills: dict[str, list[str]] = {}
        self.session_online: dict[str, bool] = {}
        self.session_images: dict[str, bool] = {}
        self.session_comfy_enabled: dict[str, bool] = {}
        self.session_comfy_settings: dict[str, dict[str, object]] = {}
        self.session_workspaces: dict[str, dict[str, object]] = {}
        self._editing_workspace_file: dict[str, object] | None = None
        self._workspace_win: tk.Toplevel | None = None
        self._pending_ws_approval: dict[str, object] | None = None
        self._md_target: tk.Text | None = None
        self._doc_pane_ratio: float = 0.48
        self._ws_doc_show_diff: bool = False
        self._ws_doc_last_diffs: dict[str, dict[str, object]] = {}
        self._ws_doc_preview_after_id: str | None = None
        self._comfy_default_url: str = DEFAULT_COMFY_URL
        self._comfy_output_dir: str = str(COMFY_OUTPUT_DIR)
        self._comfy_thumb_px: int = DEFAULT_COMFY_THUMB_PX
        self._comfy_live_aspect_ratios: list[str] = list(COMFY_DEFAULT_ASPECT_RATIOS)
        self._comfy_live_samplers: list[str] = list(COMFY_DEFAULT_SAMPLERS)
        self._comfy_live_schedulers: list[str] = list(COMFY_DEFAULT_SCHEDULERS)
        self._comfy_probed_urls: set[str] = set()
        self.session_models: dict[str, str] = {}
        self.session_apis: dict[str, str] = {}
        self.session_model_settings: dict[str, dict[str, dict[str, object]]] = {}
        self.session_compress_info: dict[str, str] = {}
        self._available_models: list[str] = []
        self._models_req_id: int = 0
        self._legacy_model_settings: dict[str, object] | None = None
        self.auto_search_var = tk.BooleanVar(value=False)
        self.images_var = tk.BooleanVar(value=True)
        self.comfy_var = tk.BooleanVar(value=False)
        self.auto_compress_var = tk.BooleanVar(value=True)
        self.formatted_mode_var = tk.BooleanVar(value=True)
        self.collapse_thinking_var = tk.BooleanVar(value=False)
        self.thinking_var = tk.BooleanVar(value=True)
        self._spell_checker = _HunspellChecker()
        self.spellcheck_var = tk.BooleanVar(value=self._spell_checker.available)
        self.vim_mode_var = tk.BooleanVar(value=False)
        self.cursor_blink_var = tk.BooleanVar(value=False)
        self._spell_after_id: str | None = None
        self._vim_mode: str = "insert"  # "insert" | "normal" | "visual" | "visual_line"
        self._vim_pending: str = ""
        self._vim_count: str = ""
        self._vim_op_count: str = ""
        self._vim_last_find: tuple[str, str] | None = None
        self._vim_last_edit: dict[str, object] | None = None
        self._vim_help_win: tk.Toplevel | None = None
        self._vim_visual_anchor: str = "1.0"
        self._vim_linewise: bool = False
        self._session_drafts: dict[str, str] = {}
        self._session_prompt_history: dict[str, list[str]] = {}
        self._hist_idx: int | None = None
        self._hist_draft_backup: str = ""
        self._hist_popup: tk.Frame | None = None
        self._hist_entry: tk.Entry | None = None
        self._hist_listbox: tk.Listbox | None = None
        self._hist_matches: list[str] = []
        self._prompt_context_menu: tk.Frame | None = None
        self._prompt_ctx_outside_b1: str | None = None
        self._prompt_ctx_outside_b3: str | None = None
        self._prompt_ctx_focusout_id: str | None = None
        self._ac_popup: tk.Frame | None = None
        self._ac_listbox: tk.Listbox | None = None
        self._ac_items: list[tuple[str, str]] = []
        self._ac_span: tuple[str, str] | None = None
        self._ac_after_id: str | None = None
        self._ac_just_triggered_ts: float = 0.0
        self._ghost_suffix: str = ""
        self._ghost_word_start: str = ""
        self._ghost_full_word: str = ""
        self._session_vocab_cache: tuple[str, int, int, set[str]] | None = None
        self._vim_msg: str = ""
        self._vim_cmd_active: bool = False
        self._last_vim_bar_mode: str = ""
        self._last_vim_bar_msg: str = ""
        self._last_vim_bar_pos: str = ""
        self._thinking_block_overrides: dict[str, set[int]] = {}
        self._brief_callout_overrides: dict[str, set[int]] = {}
        self._pending_edit_turn: dict[str, object] | None = None
        self._edit_splice_ctx: dict[str, object] | None = None
        self._find_bar_open: bool = False
        self.find_query_var = tk.StringVar(value="")
        self.find_regex_var = tk.BooleanVar(value=False)
        self.find_case_var = tk.BooleanVar(value=False)
        self._find_matches: list[tuple[str, str]] = []
        self._find_cur_idx: int = -1
        self._find_after_id: str | None = None
        self._global_search_win: tk.Toplevel | None = None
        self._callout_block_counter: int = 0
        self._image_photo_cache: OrderedDict[str, tk.PhotoImage] = OrderedDict()
        self._rendered_images: list[tk.PhotoImage] = []
        self._image_loading: set[str] = set()
        self._image_failed: set[str] = set()
        self._image_dl_sem = threading.Semaphore(4)
        # Queue used to marshal messages from worker threads back to the UI thread.
        self.ui_queue: queue.Queue[tuple[str, object]] = queue.Queue()

        self._theme = dict(DEFAULT_THEME)
        self._follow_omarchy_theme = False
        self._omarchy_generation = _read_omarchy_generation()
        self._font_size = DEFAULT_FONT_SIZE
        self._pane_positions: dict[str, int] = {}
        self._sidebar_collapsed = False
        self._sidebar_width = 220
        self._prompt_height: int | None = None
        self._applied_sidebar_w = 220
        self._applied_prompt_h = 0
        self._last_body_w = 0
        self._last_body_h = 0
        self._place_cache: dict[object, tuple[int, int, int, int, str]] = {}
        self._sidebar_placed = False
        self._dragging_sash: str | None = None
        self._h_drag_start_x = 0
        self._h_drag_start_w = 220
        self._v_drag_start_y = 0
        self._v_drag_start_h = 180
        self._save_config_after_id: str | None = None
        self._pending_save_status: str | None = None
        self._pending_api_saved: bool = False
        self._model_serving_ctx: int = 0
        self._model_max_ctx: int = 0
        self._model_supports_thinking: bool = False
        self._model_supports_tools: bool = False
        self._model_default_temp: float | None = None
        self._model_default_rep: float | None = None
        self._ctx_override: int | None = None
        self._temp_override: float | None = None
        self._repeat_penalty_override: float | None = DEFAULT_REPEAT_PENALTY
        self._model_info_cache: dict[str, tuple[int, int, bool, bool, float, float]] = {}
        self._last_turn_had_metrics = False
        self._busy = False
        self._just_compressed = False
        self._cancel_event = threading.Event()
        self._active_resp: object | None = None
        self._ps_polling = False
        self._gpu_pct: int | None = None
        self._gpu_tooltip_text = "No model loaded in Ollama"
        self._render_after_id: str | None = None
        self._copy_after_id: str | None = None
        self._tooltip_after_id: str | None = None
        self._active_tooltip: tk.Label | None = None
        self._selecting_output = False
        self._render_deferred = False
        self._output_autoscroll = True
        self._scroll_btn_visible = False
        self._link_counter = 0
        self._reordering = False
        self._drag_start_idx: int | None = None
        self._drag_changed = False
        self._iid_to_session: dict[str, str] = {}
        self._claimed_session: str | None = None
        self._remote_locks: dict[str, list[int]] = {}
        self._startup_locked_session: str | None = None
        self._dirty_sessions: set[str] = set()
        self._deleted_sessions: set[str] = set()
        self._renamed_sessions: list[tuple[str, str]] = []
        self._order_dirty: bool = False
        self._last_config_mtime_ns: int = 0
        self._lock_dialog_open: bool = False
        self._shortcuts_win: tk.Toplevel | None = None
        self._slash_popup: tk.Frame | None = None
        self._slash_listbox: tk.Listbox | None = None
        self._slash_items: list[tuple[str, str, bool]] = []

        self._load_config()
        if self._follow_omarchy_theme:
            current = _load_omarchy_current_theme()
            if current:
                self._theme.update(current[1])

        self._remote_locks = _scan_remote_session_locks()
        default_session = self.session_var.get()
        if default_session and default_session in self._remote_locks:
            # Default session is already open in another live instance: let the user choose!
            self._startup_locked_session = default_session
            self._claimed_session = None
            self.session_var.set("")
            _write_instance_presence(None)
        elif default_session:
            self._claimed_session = default_session
            _write_instance_presence(default_session)

        self.configure(bg=self._theme["bg"])
        self._setup_style()
        self._build_layout()
        self._update_online_controls()
        self._bind_shortcuts()
        self._start_queue_processor()
        self._start_omarchy_theme_watcher()
        self._start_ps_watcher()
        self._start_presence_watcher()
        self._refresh_models()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        if self._startup_locked_session:
            locked_name = self._startup_locked_session
            self.after(80, lambda: self._open_locked_session_dialog(locked_name, on_startup=True))

    def _get_app_icon_photo(self, size: int) -> tk.PhotoImage | None:
        size = max(16, min(512, int(size)))
        if size in self._app_icon_images:
            return self._app_icon_images[size]
        raw = _render_app_icon_png_bytes(size)
        if not raw:
            return None
        try:
            photo = tk.PhotoImage(master=self, data=base64.b64encode(raw).decode("ascii"))
            self._app_icon_images[size] = photo
            return photo
        except Exception:
            return None

    def _apply_window_icon(self) -> None:
        icons = [p for p in (self._get_app_icon_photo(256), self._get_app_icon_photo(48)) if p is not None]
        if icons:
            try:
                self.iconphoto(True, *icons)
            except Exception:
                pass

    def _setup_style(self) -> None:
        style = self.style
        accent = self._theme["accent"]
        muted  = self._theme["muted"]
        bg     = self._theme["bg"]
        panel  = self._theme["panel"]
        text   = self._theme["text"]

        hover_panel = _blend_hex(panel, text, 0.10)
        pressed_accent = _blend_hex(accent, bg, 0.20)
        hover_accent = _blend_hex(accent, text, 0.14)
        accent_fg = _contrast_fg(accent)
        border_subtle = _blend_hex(panel, muted, 0.35)
        danger = "#e06c75" if _relative_luminance(bg) < 0.4 else "#c93b47"
        danger_hover = _blend_hex(panel, danger, 0.22)
        success = "#98c379" if _relative_luminance(bg) < 0.4 else "#2e8b57"
        success_hover = _blend_hex(panel, success, 0.20)

        ui_size = self._font_size
        mono_size = self._font_size
        base_font = ("sans-serif", ui_size)
        mono_font = ("monospace", mono_size)

        # Update Tk's built-in named fonts so all ttk widgets scale consistently.
        for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkIconFont"):
            try:
                tkfont.nametofont(name).configure(family="sans-serif", size=ui_size)
            except tk.TclError:
                pass
        for name in ("TkHeadingFont", "TkCaptionFont"):
            try:
                tkfont.nametofont(name).configure(family="sans-serif", size=ui_size, weight="bold")
            except tk.TclError:
                pass
        for name in ("TkTooltipFont", "TkSmallCaptionFont"):
            try:
                tkfont.nametofont(name).configure(family="sans-serif", size=max(MIN_FONT_SIZE, ui_size - 1))
            except tk.TclError:
                pass
        try:
            tkfont.nametofont("TkFixedFont").configure(family="monospace", size=mono_size)
        except tk.TclError:
            pass

        self.option_add("*Font", base_font)

        style.configure(".", background=bg, foreground=text, fieldbackground=panel, bordercolor=border_subtle, font=base_font)
        style.configure("TFrame", background=bg)
        style.configure("TLabelframe", background=bg, foreground=text, bordercolor=border_subtle, relief="flat", padding=8)
        style.configure("TLabelframe.Label", background=bg, foreground=muted, font=base_font)
        style.configure("TLabel", background=bg, foreground=text, font=base_font)
        style.configure("TEntry", fieldbackground=panel, foreground=text, insertcolor=accent, bordercolor=border_subtle, relief="flat")
        style.configure(
            "TCheckbutton",
            background=bg,
            foreground=text,
            font=base_font,
        )
        style.map(
            "TCheckbutton",
            background=[("active", bg)],
            foreground=[("disabled", muted), ("active", accent)],
        )
        style.configure(
            "TButton",
            background=panel,
            foreground=text,
            bordercolor=border_subtle,
            focusthickness=1,
            relief="flat",
            padding=(10, 6),
            font=base_font,
        )
        style.map(
            "TButton",
            background=[("active", hover_panel), ("pressed", accent)],
            foreground=[("pressed", accent_fg)],
            bordercolor=[("active", accent), ("pressed", accent)],
        )
        bold_font = ("sans-serif", ui_size, "bold")
        dark_fg = _blend_hex(bg, "#000000", 0.55) if _relative_luminance(bg) < 0.4 else "#111111"
        style.configure(
            "Accent.TButton",
            background=accent,
            foreground=dark_fg,
            bordercolor=accent,
            focusthickness=1,
            relief="flat",
            padding=(12, 6),
            font=bold_font,
        )
        style.map(
            "Accent.TButton",
            background=[("active", hover_accent), ("pressed", pressed_accent)],
            foreground=[("active", dark_fg), ("pressed", dark_fg)],
            bordercolor=[("active", hover_accent), ("pressed", pressed_accent)],
        )
        style.configure(
            "AccentOutline.TButton",
            background=panel,
            foreground=accent,
            bordercolor=accent,
            focusthickness=1,
            relief="flat",
            padding=(10, 6),
            font=base_font,
        )
        style.map(
            "AccentOutline.TButton",
            background=[("active", hover_panel), ("pressed", accent)],
            bordercolor=[("active", accent), ("pressed", accent)],
            foreground=[("active", accent), ("pressed", accent_fg)],
        )
        neutral_btn_bg = _blend_hex(panel, muted, 0.28)
        neutral_btn_hover = _blend_hex(panel, text, 0.22)
        neutral_btn_pressed = _blend_hex(panel, bg, 0.25)
        style.configure(
            "Secondary.TButton",
            background=neutral_btn_bg,
            foreground=text,
            bordercolor=border_subtle,
            focusthickness=1,
            relief="flat",
            padding=(12, 6),
            font=bold_font,
        )
        style.map(
            "Secondary.TButton",
            background=[("active", neutral_btn_hover), ("pressed", neutral_btn_pressed)],
            foreground=[("active", text), ("pressed", text)],
            bordercolor=[("active", muted), ("pressed", muted)],
        )
        style.configure(
            "Success.TButton",
            background=success,
            foreground=dark_fg,
            bordercolor=success,
            focusthickness=1,
            relief="flat",
            padding=(12, 6),
            font=bold_font,
        )
        style.map(
            "Success.TButton",
            background=[("active", _blend_hex(success, text, 0.14)), ("pressed", _blend_hex(success, bg, 0.20))],
            foreground=[("active", dark_fg), ("pressed", dark_fg)],
            bordercolor=[("active", success), ("pressed", success)],
        )
        icon_font = ("sans-serif", ui_size + 2, "bold")
        style.configure(
            "SuccessOutline.TButton",
            background=panel,
            foreground=success,
            bordercolor=success,
            focusthickness=1,
            relief="flat",
            padding=(6, 3),
            font=icon_font,
        )
        style.map(
            "SuccessOutline.TButton",
            background=[("active", success_hover), ("pressed", success)],
            foreground=[("pressed", _contrast_fg(success))],
        )
        style.configure(
            "Danger.TButton",
            background=danger,
            foreground=dark_fg,
            bordercolor=danger,
            focusthickness=1,
            relief="flat",
            padding=(12, 6),
            font=bold_font,
        )
        style.map(
            "Danger.TButton",
            background=[("active", _blend_hex(danger, text, 0.14)), ("pressed", _blend_hex(danger, bg, 0.20))],
            foreground=[("active", dark_fg), ("pressed", dark_fg)],
            bordercolor=[("active", danger), ("pressed", danger)],
        )
        style.configure(
            "DangerOutline.TButton",
            background=panel,
            foreground=danger,
            bordercolor=danger,
            focusthickness=1,
            relief="flat",
            padding=(6, 3),
            font=icon_font,
        )
        style.map(
            "DangerOutline.TButton",
            background=[("active", danger_hover), ("pressed", danger)],
            foreground=[("pressed", _contrast_fg(danger))],
        )
        style.configure(
            "Arrow.TButton",
            background=panel,
            foreground=text,
            bordercolor=border_subtle,
            focusthickness=1,
            relief="flat",
            padding=(6, 3),
            font=icon_font,
        )
        style.map(
            "Arrow.TButton",
            background=[("active", hover_panel), ("pressed", accent)],
            foreground=[("active", accent), ("pressed", accent_fg)],
            bordercolor=[("active", accent), ("pressed", accent)],
        )
        symbol_font = ("monospace", ui_size + 1)
        style.configure("SectionTitle.TLabel", foreground=muted, background=bg, font=base_font)
        style.configure("Status.TLabel", foreground=success, background=bg, font=base_font)
        style.configure("SessionBadge.TLabel", foreground=accent, background=bg, font=bold_font)
        style.configure("Speed.TLabel", foreground=accent, background=bg, font=("monospace", ui_size, "bold"))
        style.configure("Metric.TLabel", foreground=muted, background=bg, font=("monospace", max(MIN_FONT_SIZE, ui_size - 1)))
        style.configure("Symbol.TLabel", foreground=muted, background=bg, font=symbol_font)

        # Theme-synced ttkbootstrap built-in round-toggle ("switch_round" pill asset)
        self._toggle_style = "App.Round.Toggle"
        try:
            from ttkbootstrap.style.assets import Assets
            from ttkbootstrap.style.layout import El, image_element, layout as ttk_layout

            self._toggle_gen = getattr(self, "_toggle_gen", 0) + 1
            assets = Assets(style)
            off_track = _blend_hex(panel, muted, 0.55)
            dis_track = _blend_hex(panel, muted, 0.28)
            on_img = assets.recolor("switch_round", white=accent, black=bg)
            off_img = assets.recolor("switch_round", white=off_track, black=bg, transform="flip-x")
            dis_on_img = assets.recolor("switch_round", white=dis_track, black=bg)
            dis_off_img = assets.recolor("switch_round", white=dis_track, black=bg, transform="flip-x")
            spacer_img = tk.PhotoImage(width=8, height=1)
            self._toggle_images = (on_img, off_img, dis_on_img, dis_off_img, spacer_img)
            ind_name = f"App.Round.Toggle.ind_{self._toggle_gen}"
            spc_name = f"App.Round.Toggle.spc_{self._toggle_gen}"
            image_element(
                style,
                ind_name,
                default=on_img.image,
                states={
                    "disabled selected": dis_on_img.image,
                    "disabled": dis_off_img.image,
                    "!selected": off_img.image,
                },
                border=on_img.meta.border,
                padding=on_img.meta.padding,
                sticky="w",
            )
            image_element(style, spc_name, default=spacer_img, sticky="ew")
            ttk_layout(
                style,
                self._toggle_style,
                El("Toolbutton.border", sticky="nsew", children=[
                    El("Toolbutton.padding", sticky="nsew", children=[
                        El(ind_name, side="left"),
                        El(spc_name, side="left"),
                        El("Toolbutton.focus", side="left", sticky="", children=[
                            El("Toolbutton.label", side="left"),
                        ]),
                    ]),
                ]),
            )
            style.configure(
                self._toggle_style,
                relief="flat",
                borderwidth=0,
                padding=0,
                foreground=text,
                background=bg,
                focuscolor=accent,
                focusthickness=1,
                font=base_font,
            )
            style.map(
                self._toggle_style,
                foreground=[("disabled", muted), ("active", accent)],
                background=[("selected", bg), ("active", bg)],
            )
        except Exception:
            self._toggle_style = "Round.Toggle"
            style.configure("Round.Toggle", background=bg, foreground=text, font=base_font)
        style.configure(
            "SymbolOutline.TButton",
            background=panel,
            foreground=accent,
            bordercolor=accent,
            focusthickness=1,
            relief="flat",
            padding=(6, 4),
            font=symbol_font,
        )
        style.map(
            "SymbolOutline.TButton",
            background=[("active", hover_panel), ("pressed", accent)],
            bordercolor=[("active", accent), ("pressed", accent)],
            foreground=[("active", accent), ("pressed", accent_fg)],
        )
        style.configure(
            "Vertical.TScrollbar",
            background=_blend_hex(panel, muted, 0.45),
            troughcolor=panel,
            bordercolor=panel,
            arrowcolor=muted,
            darkcolor=panel,
            lightcolor=panel,
            relief="flat",
            width=12,
        )
        style.map(
            "Vertical.TScrollbar",
            background=[("active", accent), ("pressed", accent)],
            arrowcolor=[("active", text)],
        )
        try:
            row_h = max(24, tkfont.Font(root=self, family="sans-serif", size=ui_size).metrics("linespace") + 8)
        except Exception:
            row_h = 30
        style.layout("Sessions.Treeview", [("Sessions.Treeview.treearea", {"sticky": "nswe"})])
        style.configure(
            "Sessions.Treeview",
            background=panel,
            fieldbackground=panel,
            foreground=text,
            borderwidth=0,
            relief="flat",
            font=base_font,
            rowheight=row_h,
        )
        style.map(
            "Sessions.Treeview",
            background=[("selected", accent)],
            foreground=[("selected", dark_fg)],
        )
        self._fonts = {"ui": base_font, "ui_bold": bold_font, "mono": mono_font}
        self._computed_colors = {
            "accent_fg": accent_fg,
            "dark_fg": dark_fg,
            "sash": _blend_hex(bg, muted, 0.28),
            "border_subtle": border_subtle,
            "success": success,
            "danger": danger,
            "warn": "#e5c07b" if _relative_luminance(bg) < 0.4 else "#c4841d",
            "code_bg": _blend_hex(panel, bg, 0.55),
            "inline_code_bg": _blend_hex(panel, accent, 0.14),
            "quote_bg": _blend_hex(panel, muted, 0.10),
            "think_bg": _blend_hex(panel, bg, 0.35),
            "think_fg": _blend_hex(text, muted, 0.30),
            "think_accent": _blend_hex(accent, _blend_hex(text, muted, 0.30), 0.35),
            "user_bg": _blend_hex(panel, accent, 0.12),
        }

    def _configure_markdown_tags(self, target_text: tk.Text | None = None) -> None:
        if target_text is None:
            self._configure_markdown_tags(self.output_text)
            if hasattr(self, "ws_doc_text"):
                self._configure_markdown_tags(self.ws_doc_text)
            return
        t = target_text
        ui_sz = self._font_size
        mono_sz = max(MIN_FONT_SIZE, self._font_size - 1)
        think_sz = max(MIN_FONT_SIZE, self._font_size - 1)
        panel = self._theme["panel"]
        accent = self._theme["accent"]
        text = self._theme["text"]
        muted = self._theme["muted"]
        code_bg = self._computed_colors["code_bg"]
        inline_bg = self._computed_colors["inline_code_bg"]
        quote_bg = self._computed_colors["quote_bg"]
        think_bg = self._computed_colors["think_bg"]
        think_fg = self._computed_colors["think_fg"]
        think_accent = self._computed_colors["think_accent"]
        user_bg = self._computed_colors["user_bg"]

        # Block-level tags first (lower priority than inline tags below)
        brief = bool(self.collapse_thinking_var.get()) if hasattr(self, "collapse_thinking_var") else False
        t.tag_configure("md_body", font=("sans-serif", ui_sz), foreground=text, spacing1=0 if brief else 1, spacing2=1 if brief else 2, spacing3=0 if brief else 1)
        t.tag_configure("md_raw", font=("monospace", mono_sz), foreground=text, spacing1=1, spacing2=1, spacing3=1)
        t.tag_configure("md_h1", font=("sans-serif", ui_sz + 5, "bold"), foreground=accent, spacing1=4 if brief else 8, spacing3=2 if brief else 4)
        t.tag_configure("md_h2", font=("sans-serif", ui_sz + 3, "bold"), foreground=accent, spacing1=3 if brief else 7, spacing3=1 if brief else 3)
        t.tag_configure("md_h3", font=("sans-serif", ui_sz + 1, "bold"), foreground=text, spacing1=2 if brief else 5, spacing3=1 if brief else 2)
        t.tag_configure("md_h4", font=("sans-serif", ui_sz, "bold"), foreground=muted, spacing1=2 if brief else 4, spacing3=1 if brief else 2)

        t.tag_configure(
            "md_code_lang",
            font=("monospace", max(MIN_FONT_SIZE, ui_sz - 2), "bold"),
            foreground=muted,
            background=code_bg,
            lmargin1=14,
            lmargin2=14,
            rmargin=12,
            spacing1=6,
            spacing3=1,
        )
        t.tag_configure(
            "md_card_action",
            font=("sans-serif", max(MIN_FONT_SIZE, ui_sz - 2), "bold"),
            foreground=self._computed_colors["dark_fg"],
            background=accent,
        )
        t.tag_configure(
            "md_card_action_copy",
            font=("sans-serif", max(MIN_FONT_SIZE, ui_sz - 2), "bold"),
            foreground=text,
            background=inline_bg,
        )
        t.tag_configure(
            "md_code_block",
            font=("monospace", mono_sz),
            foreground=text,
            background=code_bg,
            lmargin1=14,
            lmargin2=14,
            rmargin=12,
            spacing1=1,
            spacing2=1,
            spacing3=1,
        )
        t.tag_configure(
            "md_quote",
            font=("sans-serif", ui_sz, "italic"),
            foreground=think_fg,
            background=quote_bg,
            lmargin1=16,
            lmargin2=16,
            rmargin=10,
            spacing1=2,
            spacing3=2,
        )
        t.tag_configure(
            "md_quote_hdr",
            font=("sans-serif", ui_sz + 1, "bold"),
            foreground=accent,
            background=quote_bg,
            lmargin1=16,
            lmargin2=16,
            rmargin=10,
            spacing1=4,
            spacing3=2,
        )
        t.tag_configure("md_list_0", font=("sans-serif", ui_sz), foreground=text, lmargin1=14, lmargin2=28, spacing1=1, spacing3=1)
        t.tag_configure("md_list_1", font=("sans-serif", ui_sz), foreground=text, lmargin1=30, lmargin2=44, spacing1=1, spacing3=1)
        t.tag_configure("md_list_2", font=("sans-serif", ui_sz), foreground=text, lmargin1=46, lmargin2=60, spacing1=1, spacing3=1)

        t.tag_configure(
            "md_table_hdr",
            font=("monospace", mono_sz, "bold"),
            foreground=accent,
            background=code_bg,
            lmargin1=10,
            lmargin2=10,
            spacing1=3,
            spacing3=2,
        )
        t.tag_configure(
            "md_table_row",
            font=("monospace", mono_sz),
            foreground=text,
            background=code_bg,
            lmargin1=10,
            lmargin2=10,
            spacing1=1,
            spacing3=1,
        )
        t.tag_configure("md_hr", font=("monospace", max(MIN_FONT_SIZE, ui_sz - 2)), foreground=muted, spacing1=1 if brief else 4, spacing3=1 if brief else 4)

        # Turn markers & thinking block-level tags
        t.tag_configure(
            "md_model_hdr",
            font=("monospace", max(MIN_FONT_SIZE, ui_sz - 1), "bold"),
            foreground=muted,
            spacing1=4 if brief else 8,
            spacing3=1 if brief else 2,
        )
        t.tag_configure(
            "md_turn_action",
            font=("monospace", max(MIN_FONT_SIZE, ui_sz - 1)),
            foreground=muted,
            spacing1=4 if brief else 8,
            spacing3=1 if brief else 2,
        )
        t.tag_configure(
            "md_user_prompt",
            font=("sans-serif", ui_sz, "bold"),
            foreground=text,
            background=user_bg,
            lmargin1=10,
            lmargin2=10,
            rmargin=10,
            spacing1=2 if brief else 3,
            spacing3=2 if brief else 6,
        )
        t.tag_configure(
            "md_think_hdr",
            font=("monospace", max(MIN_FONT_SIZE, ui_sz - 2), "bold"),
            foreground=think_accent,
            background=think_bg,
            lmargin1=14,
            lmargin2=14,
            rmargin=12,
            spacing1=2 if brief else 6,
            spacing3=1 if brief else 2,
        )
        t.tag_configure(
            "md_brief_callout",
            font=("monospace", max(MIN_FONT_SIZE, ui_sz - 2), "bold"),
            foreground=muted,
            background=quote_bg,
            lmargin1=14,
            lmargin2=14,
            rmargin=12,
            spacing1=2,
            spacing3=1,
        )
        t.tag_configure(
            "md_think_body",
            font=("sans-serif", think_sz, "italic"),
            foreground=think_fg,
            background=think_bg,
            lmargin1=14,
            lmargin2=14,
            rmargin=12,
            spacing1=1,
            spacing2=2,
            spacing3=1,
        )
        t.tag_configure(
            "md_think_h",
            font=("sans-serif", ui_sz, "bold italic"),
            foreground=think_accent,
            background=think_bg,
            lmargin1=14,
            lmargin2=14,
            rmargin=12,
            spacing1=4,
            spacing3=2,
        )
        t.tag_configure(
            "md_think_list_0",
            font=("sans-serif", think_sz, "italic"),
            foreground=think_fg,
            background=think_bg,
            lmargin1=22,
            lmargin2=36,
            rmargin=12,
            spacing1=1,
            spacing3=1,
        )
        t.tag_configure(
            "md_think_list_1",
            font=("sans-serif", think_sz, "italic"),
            foreground=think_fg,
            background=think_bg,
            lmargin1=36,
            lmargin2=50,
            rmargin=12,
            spacing1=1,
            spacing3=1,
        )
        t.tag_configure(
            "md_think_list_2",
            font=("sans-serif", think_sz, "italic"),
            foreground=think_fg,
            background=think_bg,
            lmargin1=50,
            lmargin2=64,
            rmargin=12,
            spacing1=1,
            spacing3=1,
        )

        # Inline tags configured last so they take priority over block tags
        t.tag_configure("md_bullet", font=("sans-serif", ui_sz, "bold"), foreground=accent)
        t.tag_configure("md_bold", font=("sans-serif", ui_sz, "bold"), foreground=text)
        t.tag_configure("md_italic", font=("sans-serif", ui_sz, "italic"), foreground=text)
        t.tag_configure("md_bold_italic", font=("sans-serif", ui_sz, "bold italic"), foreground=text)
        t.tag_configure("md_strike", font=("sans-serif", ui_sz, "overstrike"), foreground=muted)
        t.tag_configure("md_inline_code", font=("monospace", mono_sz), foreground=accent, background=inline_bg)
        t.tag_configure("md_inline_code_bold", font=("monospace", mono_sz, "bold"), foreground=accent, background=inline_bg)
        t.tag_configure("md_math", font=("sans-serif", ui_sz), foreground=text)
        t.tag_configure(
            "md_math_block",
            font=("sans-serif", ui_sz + 1),
            foreground=text,
            background=code_bg,
            lmargin1=18,
            lmargin2=18,
            rmargin=12,
            spacing1=4,
            spacing3=4,
        )
        t.tag_configure("md_link", font=("sans-serif", ui_sz, "underline"), foreground=accent)

        t.tag_configure("md_think_bullet", font=("sans-serif", think_sz, "bold"), foreground=think_accent)
        t.tag_configure("md_think_bold", font=("sans-serif", think_sz, "bold italic"), foreground=think_fg)
        t.tag_configure("md_think_italic", font=("sans-serif", think_sz, "italic"), foreground=think_fg)
        t.tag_configure("md_think_strike", font=("sans-serif", think_sz, "overstrike italic"), foreground=muted)
        t.tag_configure("md_think_code", font=("monospace", max(MIN_FONT_SIZE, think_sz - 1)), foreground=think_accent, background=code_bg)

        # Monospace inline tags for Markdown inside table cells (preserves column alignment)
        t.tag_configure("md_table_bold", font=("monospace", mono_sz, "bold"), foreground=text, background=code_bg)
        t.tag_configure("md_table_hdr_bold", font=("monospace", mono_sz, "bold"), foreground=accent, background=code_bg)
        t.tag_configure("md_table_italic", font=("monospace", mono_sz, "italic"), foreground=text, background=code_bg)
        t.tag_configure("md_table_bold_italic", font=("monospace", mono_sz, "bold italic"), foreground=text, background=code_bg)
        t.tag_configure("md_table_strike", font=("monospace", mono_sz, "overstrike"), foreground=muted, background=code_bg)
        t.tag_configure("md_table_code", font=("monospace", mono_sz), foreground=accent, background=inline_bg)
        t.tag_configure("md_table_link", font=("monospace", mono_sz, "underline"), foreground=accent, background=code_bg)

        t.tag_configure(
            "md_compressed",
            font=("monospace", max(MIN_FONT_SIZE, ui_sz - 1), "italic"),
            foreground=self._computed_colors["success"],
            background=quote_bg,
            lmargin1=10,
            lmargin2=10,
            rmargin=10,
            spacing1=6,
            spacing3=6,
        )
        t.tag_configure(
            "md_stopped",
            font=("monospace", max(MIN_FONT_SIZE, ui_sz - 1), "bold italic"),
            foreground=self._computed_colors["warn"],
            background=quote_bg,
            lmargin1=10,
            lmargin2=10,
            rmargin=10,
            spacing1=6,
            spacing3=6,
        )
        t.tag_configure("md_error", font=("monospace", mono_sz, "bold"), foreground=self._computed_colors["danger"])
        # Search highlight tags (kept right below selection so dragging to copy still reads cleanly)
        warn_col = self._computed_colors["warn"]
        t.tag_configure(
            "search_hit",
            background=_blend_hex(warn_col, panel, 0.58),
            foreground=text,
        )
        t.tag_configure(
            "search_hit_cur",
            background=warn_col,
            foreground=self._computed_colors["dark_fg"],
        )
        # Diff tags for inline Workspace Approval / Diff preview
        succ_col = self._computed_colors["success"]
        dang_col = self._computed_colors["danger"]
        t.tag_configure("diff_add", font=("monospace", mono_sz), foreground=succ_col, background=_blend_hex(panel, succ_col, 0.14))
        t.tag_configure("diff_del", font=("monospace", mono_sz), foreground=dang_col, background=_blend_hex(panel, dang_col, 0.14))
        t.tag_configure("diff_hunk", font=("monospace", mono_sz, "bold"), foreground=accent, spacing1=4)
        t.tag_configure("diff_hdr", font=("monospace", mono_sz, "bold"), foreground=muted)
        t.tag_configure("diff_ctx", font=("monospace", mono_sz), foreground=text)
        # Keep the selection highlight ABOVE every Markdown tag with crisp dark text on accent highlight.
        t.tag_configure("sel", background=accent, foreground=self._computed_colors["dark_fg"])
        t.tag_raise("search_hit")
        t.tag_raise("search_hit_cur")
        t.tag_raise("sel")

    def _build_layout(self) -> None:
        padding = {"padx": 10, "pady": 6}
        bg = self._theme["bg"]
        panel = self._theme["panel"]
        text = self._theme["text"]
        accent = self._theme["accent"]
        accent_fg = self._computed_colors["accent_fg"]
        sash_color = self._computed_colors["sash"]

        top_frame = ttk.Frame(self)
        top_frame.pack(fill="x", **padding)

        self.sidebar_toggle_btn = ttk.Button(
            top_frame,
            text="»" if self._sidebar_collapsed else "«",
            command=self._toggle_sidebar,
            style="Arrow.TButton",
            width=2,
        )
        self.sidebar_toggle_btn.pack(side="left", padx=(0, 8))
        self._attach_tooltip(
            self.sidebar_toggle_btn,
            lambda: "Show Sessions sidebar (Ctrl+Shift+S)" if self._sidebar_collapsed else "Hide Sessions sidebar (Ctrl+Shift+S)",
        )

        ttk.Label(top_frame, text="API:").pack(side="left", padx=(0, 6))
        self.api_entry = ttk.Entry(top_frame, textvariable=self.api_var, width=19, font=self._fonts["ui"])
        self.api_entry.pack(side="left")
        self.api_entry.bind("<Return>", lambda _e: (self._update_api_base(), "break")[1])
        self._attach_tooltip(self.api_entry, "Ollama API URL (Alt+A — press Enter to save)")
        save_api_btn = ttk.Button(top_frame, text="\uf0c7  Save API", command=self._update_api_base, style="TButton")
        save_api_btn.pack(side="left", padx=(6, 0))
        self._attach_tooltip(save_api_btn, "Save API URL for active session (Enter in API box)")
        theme_btn = ttk.Button(top_frame, text="\ue22b  Theme", command=self._open_theme_dialog, style="TButton")
        theme_btn.pack(side="left", padx=(6, 0))
        self._attach_tooltip(theme_btn, "Theme & Font editor (Ctrl+,)")
        self.skills_btn = ttk.Button(top_frame, text="\uf19d  Skills", command=self._open_skills_dialog, style="TButton")
        self.skills_btn.pack(side="left", padx=(6, 0))
        self._attach_tooltip(self.skills_btn, self._skills_tooltip_text)
        self.comfy_btn = ttk.Button(top_frame, text="\uf1fc  ComfyUI", command=self._open_comfy_dialog, style="TButton")
        self.comfy_btn.pack(side="left", padx=(6, 0))
        self._attach_tooltip(self.comfy_btn, self._comfy_tooltip_text)
        self.workspace_btn = ttk.Button(top_frame, text="\uf07b  Workspace", command=self._open_workspace_dialog, style="TButton")
        self.workspace_btn.pack(side="left", padx=(6, 0))
        self._attach_tooltip(self.workspace_btn, self._workspace_tooltip_text)

        self.brand_icon_label: tk.Label | None = None
        brand_px = max(24, int(round(19 * self._ui_scaling)))
        brand_img = self._get_app_icon_photo(brand_px)
        if brand_img is not None:
            self.brand_icon_label = tk.Label(
                top_frame,
                image=brand_img,
                bg=bg,
                bd=0,
                highlightthickness=0,
                cursor="hand2",
            )
            self.brand_icon_label.pack(side="right", padx=(8, 0))
            self.brand_icon_label.bind("<Button-1>", lambda _e: self._open_shortcuts_dialog())
            self._attach_tooltip(
                self.brand_icon_label,
                "ollama-gui — click or press Ctrl+/ for Keyboard Shortcuts",
            )

        # Resolve saved split sizes up front so initial paint has zero delayed jump.
        saved_sidebar = self._pane_positions.get("sidebar")
        self._sidebar_width = max(110, int(saved_sidebar)) if isinstance(saved_sidebar, int) else 220
        saved_prompt = self._pane_positions.get("composer_height")
        self._prompt_height = max(72, int(saved_prompt)) if isinstance(saved_prompt, int) else None
        saved_doc_ratio = self._pane_positions.get("doc_pane_ratio")
        if isinstance(saved_doc_ratio, (int, float)) and 0.25 <= float(saved_doc_ratio) <= 0.72:
            self._doc_pane_ratio = float(saved_doc_ratio)
        self._applied_sidebar_w = 0 if self._sidebar_collapsed else self._sidebar_width
        self._applied_prompt_h = self._prompt_height or 0

        # Flat 1-level place() host: every pane & text widget is a direct child of body_host so
        # sidebar collapse/expand and sash drags commit in a single atomic X11 batch with zero
        # ConfigureNotify cascades and stationary right-anchored controls/scrollbars.
        self.body_host = ttk.Frame(self)
        self.body_host.pack(fill="both", expand=True, padx=10, pady=(2, 10))
        self.body_host.pack_propagate(False)
        self.body_host.bind("<Configure>", self._on_body_configure)

        # Session list on the left (collapsible in place without moving right-anchored chat widgets)
        self.session_frame = ttk.Labelframe(self.body_host, text="Sessions")
        self.session_frame.pack_propagate(False)
        session_frame = self.session_frame

        self.h_sash = tk.Frame(
            self.body_host,
            width=7,
            bg=bg,
            cursor="sb_h_double_arrow",
            bd=0,
            highlightthickness=0,
        )
        self.h_sash_line = tk.Frame(
            self.h_sash,
            width=2,
            bg=sash_color,
            cursor="sb_h_double_arrow",
            bd=0,
            highlightthickness=0,
        )
        self.h_sash_line.place(relx=0.5, rely=0.02, relheight=0.96, width=2, anchor="n")
        self._bind_sash_events(self.h_sash, self.h_sash_line, "h")

        session_buttons = ttk.Frame(session_frame)
        session_buttons.pack(side="bottom", fill="x", padx=6, pady=(0, 6))
        new_btn = ttk.Button(session_buttons, text="+", command=self._new_session, style="SuccessOutline.TButton", width=2)
        new_btn.pack(side="left", expand=True, fill="x")
        self._attach_tooltip(new_btn, "New session (Ctrl+Shift+N)")
        dup_btn = ttk.Button(
            session_buttons, text="\uf24d", command=self._duplicate_session, style="SymbolOutline.TButton", width=2
        )
        dup_btn.pack(side="left", expand=True, fill="x", padx=(5, 0))
        self._attach_tooltip(dup_btn, "Duplicate selected session — Fork or Fresh (Ctrl+Shift+D)")
        del_btn = ttk.Button(
            session_buttons, text="−", command=self._delete_session, style="DangerOutline.TButton", width=2
        )
        del_btn.pack(side="left", expand=True, fill="x", padx=(5, 0))
        self._attach_tooltip(del_btn, "Delete selected session (Ctrl+Shift+BackSpace)")

        session_order_buttons = ttk.Frame(session_frame)
        session_order_buttons.pack(side="bottom", fill="x", padx=6, pady=(0, 5))
        up_btn = ttk.Button(
            session_order_buttons, text="↑", command=lambda: self._move_selected_session(-1), style="Arrow.TButton", width=2
        )
        up_btn.pack(side="left", expand=True, fill="x")
        self._attach_tooltip(up_btn, "Move session up (Alt+Up)")
        down_btn = ttk.Button(
            session_order_buttons, text="↓", command=lambda: self._move_selected_session(1), style="Arrow.TButton", width=2
        )
        down_btn.pack(side="left", expand=True, fill="x", padx=(5, 0))
        self._attach_tooltip(down_btn, "Move session down (Alt+Down)")
        rename_btn = ttk.Button(
            session_order_buttons, text="\uf040", command=self._rename_session, style="SymbolOutline.TButton", width=2
        )
        rename_btn.pack(side="left", expand=True, fill="x", padx=(5, 0))
        self._attach_tooltip(rename_btn, "Rename selected session (F2 / double-click)")

        self.session_list = ttk.Treeview(
            session_frame,
            show="tree",
            selectmode="browse",
            style="Sessions.Treeview",
            height=1,
        )
        self.session_list.column("#0", width=100, minwidth=60, stretch=True)
        self.session_list.tag_configure(
            "active_session",
            font=self._fonts["ui_bold"],
            background=accent,
            foreground=self._computed_colors["dark_fg"],
        )
        self.session_list.tag_configure(
            "remote_locked",
            font=self._fonts["ui_bold"],
            foreground=self._computed_colors["warn"],
        )
        self.session_list.pack(side="top", fill="both", expand=True, padx=6, pady=6)
        self.session_list.bind("<<TreeviewSelect>>", self._on_session_selected)
        self.session_list.bind("<ButtonPress-1>", self._on_session_drag_start)
        self.session_list.bind("<B1-Motion>", self._on_session_drag_motion)
        self.session_list.bind("<ButtonRelease-1>", self._on_session_drag_end)
        self.session_list.bind("<Double-Button-1>", self._on_session_double_click)
        self.session_list.bind("<Alt-Up>", lambda _e: self._move_selected_session(-1))
        self.session_list.bind("<Alt-Down>", lambda _e: self._move_selected_session(1))

        # Response header strip: Markdown + Brief + Images display toggles (left) + search & live telemetry (right)
        self.response_toggles = ttk.Frame(self.body_host)
        self.formatted_cb = ttk.Checkbutton(
            self.response_toggles,
            text="\uf15c  Markdown",
            variable=self.formatted_mode_var,
            command=self._on_formatted_mode_changed,
            style=self._toggle_style,
            cursor="hand2",
        )
        self.formatted_cb.pack(side="left")
        self._attach_tooltip(self.formatted_cb, "Render Markdown (turn off for raw text — Ctrl+M)")
        self.collapse_thinking_cb = ttk.Checkbutton(
            self.response_toggles,
            text="\uf066  Brief",
            variable=self.collapse_thinking_var,
            command=self._on_collapse_thinking_changed,
            style=self._toggle_style,
            cursor="hand2",
        )
        self.collapse_thinking_cb.pack(side="left", padx=(14, 0))
        self._attach_tooltip(
            self.collapse_thinking_cb,
            "Brief view (Ctrl+Shift+H) — folds thinking traces & lookup notes into 1-line clickable headers and tightens spacing",
        )
        self.images_cb = ttk.Checkbutton(
            self.response_toggles,
            text="\uf03e  Images",
            variable=self.images_var,
            command=self._on_images_toggled,
            style=self._toggle_style,
            cursor="hand2",
        )
        self.images_cb.pack(side="left", padx=(14, 0))
        self._attach_tooltip(
            self.images_cb,
            "Render inline images in Response (saved per session, Ctrl+Shift+I — off = clickable links only)",
        )

        self.telemetry_frame = ttk.Frame(self.body_host)
        self.ws_doc_toggle_btn = ttk.Button(
            self.telemetry_frame,
            text="\uf15c",
            command=self._toggle_ws_doc_pane,
            style="SymbolOutline.TButton",
            width=2,
        )
        self._attach_tooltip(
            self.ws_doc_toggle_btn,
            "Toggle Workspace Document column next to Results (Alt+D)",
        )
        self.find_results_btn = ttk.Button(
            self.telemetry_frame,
            text="\uf002",
            command=self._open_results_find_bar,
            style="SymbolOutline.TButton",
            width=2,
        )
        self.find_results_btn.pack(side="left", padx=(0, 6))
        self._attach_tooltip(
            self.find_results_btn,
            "Find in Results (Ctrl+F • Global Search: Ctrl+Shift+F)",
        )
        self.compact_btn = ttk.Button(
            self.telemetry_frame,
            text="\uf187",
            command=self._on_compact_now,
            style="SymbolOutline.TButton",
            width=2,
        )
        self.compact_btn.pack(side="left", padx=(0, 8))
        self._attach_tooltip(
            self.compact_btn,
            f"Compact context now (Ctrl+Shift+A — auto-compress runs at {int(AUTO_COMPRESS_THRESHOLD * 100)}%)",
        )
        self.ctx_label = ttk.Label(self.telemetry_frame, textvariable=self.ctx_label_var, style="Metric.TLabel")
        self.ctx_label.pack(side="left")
        self.ctx_bar = tk.Canvas(
            self.telemetry_frame,
            width=84,
            height=12,
            highlightthickness=0,
            bd=0,
            bg=bg,
        )
        self.ctx_bar.pack(side="left", padx=(6, 10))
        self.gpu_label = tk.Label(
            self.telemetry_frame,
            textvariable=self.gpu_var,
            bg=bg,
            fg=self._theme["muted"],
            font=("monospace", max(MIN_FONT_SIZE, self._font_size - 2), "bold"),
        )
        self.gpu_label.pack(side="left", padx=(0, 10))
        self._attach_tooltip(self.gpu_label, lambda: self._gpu_tooltip_text)
        self.tps_label = ttk.Label(self.telemetry_frame, textvariable=self.tps_var, style="Speed.TLabel")
        self.tps_label.pack(side="left")

        # Response text area + optional Find-in-Results bar (direct children of body_host)
        find_font = ("monospace", max(MIN_FONT_SIZE, self._font_size - 1))
        self.find_bar = tk.Frame(
            self.body_host,
            bg=self._computed_colors["code_bg"],
            bd=0,
            highlightthickness=1,
            highlightbackground=self._computed_colors["border_subtle"],
        )
        self.find_icon_lbl = tk.Label(
            self.find_bar,
            text="\uf002",
            bg=self._computed_colors["code_bg"],
            fg=accent,
            font=find_font,
            padx=6,
        )
        self.find_icon_lbl.pack(side="left")
        self.find_entry = tk.Entry(
            self.find_bar,
            textvariable=self.find_query_var,
            bg=panel,
            fg=text,
            insertbackground=accent,
            insertofftime=300 if self.cursor_blink_var.get() else 0,
            selectbackground=accent,
            selectforeground=self._computed_colors["dark_fg"],
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=self._computed_colors["border_subtle"],
            highlightcolor=accent,
            font=find_font,
            width=26,
        )
        self.find_entry.pack(side="left", fill="x", expand=True, padx=(0, 6), pady=3)
        self.find_entry.bind("<KeyRelease>", self._on_find_entry_key)
        self.find_entry.bind("<Return>", lambda _e: (self._step_results_find(1), "break")[1])
        self.find_entry.bind("<KP_Enter>", lambda _e: (self._step_results_find(1), "break")[1])
        self.find_entry.bind("<Shift-Return>", lambda _e: (self._step_results_find(-1), "break")[1])
        self.find_entry.bind("<Shift-KP_Enter>", lambda _e: (self._step_results_find(-1), "break")[1])
        self.find_entry.bind("<F3>", lambda _e: (self._step_results_find(1), "break")[1])
        self.find_entry.bind("<Shift-F3>", lambda _e: (self._step_results_find(-1), "break")[1])
        self.find_entry.bind("<Escape>", lambda _e: (self._close_results_find_bar(), "break")[1])

        self.find_count_lbl = tk.Label(
            self.find_bar,
            text="",
            bg=self._computed_colors["code_bg"],
            fg=self._theme["muted"],
            font=find_font,
            padx=4,
        )
        self.find_count_lbl.pack(side="left")

        self.find_regex_cb = ttk.Checkbutton(
            self.find_bar,
            text=".*",
            variable=self.find_regex_var,
            command=lambda: self._apply_results_find(scroll=True),
            cursor="hand2",
        )
        self.find_regex_cb.pack(side="left", padx=(4, 4))
        self._attach_tooltip(self.find_regex_cb, "Use regular expression (Regex)")

        self.find_case_cb = ttk.Checkbutton(
            self.find_bar,
            text="Aa",
            variable=self.find_case_var,
            command=lambda: self._apply_results_find(scroll=True),
            cursor="hand2",
        )
        self.find_case_cb.pack(side="left", padx=(0, 6))
        self._attach_tooltip(self.find_case_cb, "Match case")

        self.find_prev_btn = ttk.Button(
            self.find_bar, text="↑", command=lambda: self._step_results_find(-1), style="Arrow.TButton", width=2
        )
        self.find_prev_btn.pack(side="left", padx=(0, 3), pady=2)
        self._attach_tooltip(self.find_prev_btn, "Previous match (Shift+Enter)")
        self.find_next_btn = ttk.Button(
            self.find_bar, text="↓", command=lambda: self._step_results_find(1), style="Arrow.TButton", width=2
        )
        self.find_next_btn.pack(side="left", padx=(0, 6), pady=2)
        self._attach_tooltip(self.find_next_btn, "Next match (Enter)")

        self.find_global_btn = ttk.Button(
            self.find_bar,
            text="All…",
            command=self._open_global_search_dialog,
            style="TButton",
            width=5,
        )
        self.find_global_btn.pack(side="left", padx=(0, 4), pady=2)
        self._attach_tooltip(self.find_global_btn, "Search across all sessions (Ctrl+Shift+F)")

        self.find_close_btn = ttk.Button(
            self.find_bar, text="×", command=self._close_results_find_bar, style="Arrow.TButton", width=2
        )
        self.find_close_btn.pack(side="left", padx=(0, 4), pady=2)
        self._attach_tooltip(self.find_close_btn, "Close Find bar (Esc)")

        self.output_scroll = ttk.Scrollbar(self.body_host, orient="vertical", style="Vertical.TScrollbar")
        self.output_text = tk.Text(
            self.body_host,
            width=1,
            height=1,
            wrap="word",
            state="disabled",
            bg=panel,
            fg=text,
            insertbackground=accent,
            selectbackground=accent,
            selectforeground=self._computed_colors["dark_fg"],
            relief="flat",
            highlightthickness=1,
            highlightbackground=self._computed_colors["border_subtle"],
            highlightcolor=accent,
            padx=6,
            pady=4,
            yscrollcommand=self._on_output_yscroll,
            font=self._fonts["ui"],
        )
        self.output_scroll.configure(command=self._on_output_scrollbar_cmd)
        self.output_text.bind("<ButtonPress-1>", lambda _e: self._on_text_press(is_output=True), add="+")
        self.output_text.bind(
            "<ButtonRelease-1>", lambda _e: self._on_text_release(self.output_text, is_output=True), add="+"
        )
        self.output_text.bind("<Button-4>", lambda _e: self._on_output_user_scroll(-1), add="+")
        self.output_text.bind("<Button-5>", lambda _e: self._on_output_user_scroll(1), add="+")
        self.output_text.bind(
            "<MouseWheel>",
            lambda e: self._on_output_user_scroll(-1 if getattr(e, "delta", 0) > 0 else 1),
            add="+",
        )
        for seq in ("<Prior>", "<Up>", "<Home>"):
            self.output_text.bind(seq, lambda _e: self._on_output_user_scroll(-1), add="+")
        for seq in ("<Next>", "<Down>", "<End>"):
            self.output_text.bind(seq, lambda _e: self._on_output_user_scroll(1), add="+")
        self.scroll_bottom_btn = ttk.Button(
            self.output_text,
            text="\uf063",
            command=self._scroll_output_to_bottom,
            style="SymbolOutline.TButton",
            width=2,
            cursor="hand2",
        )
        self._attach_tooltip(self.scroll_bottom_btn, "Jump to newest message & resume auto-scroll")

        # Second column next to Results: draggable doc_sash + Workspace Document Pane (live Markdown/Raw + inline Diff Approval)
        self.doc_sash = tk.Frame(
            self.body_host,
            width=7,
            bg=bg,
            cursor="sb_h_double_arrow",
            bd=0,
            highlightthickness=0,
        )
        self.doc_sash_line = tk.Frame(
            self.doc_sash,
            width=2,
            bg=sash_color,
            cursor="sb_h_double_arrow",
            bd=0,
            highlightthickness=0,
        )
        self.doc_sash_line.place(relx=0.5, rely=0.01, width=2, relheight=0.98, anchor="n")
        self._bind_sash_events(self.doc_sash, self.doc_sash_line, "doc")

        self.ws_doc_var = tk.StringVar(value="")
        self.ws_doc_header = tk.Frame(
            self.body_host,
            bg=self._computed_colors["code_bg"],
            bd=0,
            highlightthickness=1,
            highlightbackground=self._computed_colors["border_subtle"],
        )
        self.ws_doc_combo = ThemedDropdown(
            self.ws_doc_header,
            textvariable=self.ws_doc_var,
            readonly=True,
            width=18,
            font=self._fonts["ui"],
            theme=self._theme,
            computed=self._computed_colors,
            on_select=self._on_ws_doc_selected,
            max_visible=14,
            min_popup_width=240,
        )
        self.ws_doc_combo.pack(side="left", fill="x", expand=True, padx=(4, 6), pady=2)
        self._attach_tooltip(self.ws_doc_combo, "Switch Workspace document (Alt+F • cycle: Alt+[/] or Alt+PgUp/PgDn)")

        self.ws_doc_close_btn = ttk.Button(
            self.ws_doc_header,
            text="×",
            command=lambda: self._set_ws_doc_pane_open(False),
            style="Arrow.TButton",
            width=2,
        )
        self.ws_doc_close_btn.pack(side="right", padx=(2, 4), pady=2)
        self._attach_tooltip(self.ws_doc_close_btn, "Hide Document column (Alt+D to reopen)")

        self.ws_doc_open_btn = ttk.Button(
            self.ws_doc_header,
            text="\uf08e",
            command=self._open_active_ws_doc_external,
            style="SymbolOutline.TButton",
            width=2,
        )
        self.ws_doc_open_btn.pack(side="right", padx=(2, 2), pady=2)
        self._attach_tooltip(self.ws_doc_open_btn, "Open canonical file in your default OS editor")

        self.ws_doc_edit_btn = ttk.Button(
            self.ws_doc_header,
            text="\uf040",
            command=self._edit_active_ws_doc_in_prompt,
            style="SymbolOutline.TButton",
            width=2,
        )
        self.ws_doc_edit_btn.pack(side="right", padx=(2, 2), pady=2)
        self._attach_tooltip(self.ws_doc_edit_btn, "Pull this document into Prompt editor (Alt+Shift+E — Vim / Spellcheck + live preview)")

        self.ws_doc_diff_btn = ttk.Button(
            self.ws_doc_header,
            text="Diff",
            command=self._toggle_ws_doc_last_diff,
            style="TButton",
            width=5,
        )
        self._attach_tooltip(self.ws_doc_diff_btn, "Toggle view between latest diff and formatted document")

        # Inline Approval / Diff action bar (shown inside column 2 whenever an AI write needs approval)
        self.ws_doc_approval_bar = tk.Frame(
            self.body_host,
            bg=self._computed_colors["code_bg"],
            bd=0,
            highlightthickness=1,
            highlightbackground=accent,
        )
        ap_font = ("monospace", max(MIN_FONT_SIZE, self._font_size - 1), "bold")
        self.ws_doc_approval_lbl = tk.Label(
            self.ws_doc_approval_bar,
            text="",
            bg=self._computed_colors["code_bg"],
            fg=accent,
            font=ap_font,
            anchor="w",
            padx=8,
        )
        self.ws_doc_approval_lbl.pack(side="left", fill="x", expand=True, pady=3)
        self.ws_doc_reject_btn = ttk.Button(
            self.ws_doc_approval_bar,
            text="\uf00d Reject",
            command=lambda: self._resolve_inline_ws_approval(False),
            style="DangerOutline.TButton",
        )
        self.ws_doc_reject_btn.pack(side="right", padx=(4, 4), pady=2)
        self._attach_tooltip(self.ws_doc_reject_btn, "Reject pending Workspace change (Alt+N)")
        self.ws_doc_approve_btn = ttk.Button(
            self.ws_doc_approval_bar,
            text="\uf00c Approve",
            command=lambda: self._resolve_inline_ws_approval(True),
            style="Accent.TButton",
        )
        self.ws_doc_approve_btn.pack(side="right", padx=(4, 0), pady=2)
        self._attach_tooltip(self.ws_doc_approve_btn, "Approve & save pending Workspace change (Alt+Y)")

        self.ws_doc_scroll = ttk.Scrollbar(self.body_host, orient="vertical", style="Vertical.TScrollbar")
        self.ws_doc_text = tk.Text(
            self.body_host,
            width=1,
            height=1,
            wrap="word",
            state="disabled",
            bg=panel,
            fg=text,
            insertbackground=accent,
            selectbackground=accent,
            selectforeground=self._computed_colors["dark_fg"],
            relief="flat",
            highlightthickness=1,
            highlightbackground=self._computed_colors["border_subtle"],
            highlightcolor=accent,
            padx=8,
            pady=6,
            yscrollcommand=self.ws_doc_scroll.set,
            font=self._fonts["ui"],
        )
        self.ws_doc_scroll.configure(command=self.ws_doc_text.yview)
        self.ws_doc_text.bind("<ButtonPress-1>", lambda _e: self._on_text_press(is_output=False), add="+")
        self.ws_doc_text.bind(
            "<ButtonRelease-1>", lambda _e: self._on_text_release(self.ws_doc_text, is_output=False), add="+"
        )

        # Bottom Document Info Bar (flush with bottom of app under Column 2)
        doc_info_font = ("monospace", max(MIN_FONT_SIZE, self._font_size - 2))
        self.ws_doc_info_bar = tk.Frame(
            self.body_host,
            bg=self._computed_colors["code_bg"],
            bd=0,
            highlightthickness=1,
            highlightbackground=self._computed_colors["border_subtle"],
        )
        self.ws_doc_info_left = tk.Label(
            self.ws_doc_info_bar,
            text="",
            bg=self._computed_colors["code_bg"],
            fg=self._theme["muted"],
            font=doc_info_font,
            anchor="w",
            padx=8,
        )
        self.ws_doc_info_left.pack(side="left", fill="x", expand=True, pady=2)
        self.ws_doc_info_right = tk.Label(
            self.ws_doc_info_bar,
            text="",
            bg=self._computed_colors["code_bg"],
            fg=accent,
            font=doc_info_font,
            anchor="e",
            padx=8,
        )
        self.ws_doc_info_right.pack(side="right", pady=2)

        self._configure_markdown_tags()

        # Vertical sash between Response (top) and Prompt (bottom)
        self.v_sash = tk.Frame(
            self.body_host,
            height=7,
            bg=bg,
            cursor="sb_v_double_arrow",
            bd=0,
            highlightthickness=0,
        )
        self.v_sash_line = tk.Frame(
            self.v_sash,
            height=2,
            bg=sash_color,
            cursor="sb_v_double_arrow",
            bd=0,
            highlightthickness=0,
        )
        self.v_sash_line.place(relx=0.01, rely=0.5, relwidth=0.98, height=2, anchor="w")
        self._bind_sash_events(self.v_sash, self.v_sash_line, "v")

        # Prompt header strip: Thinking + Search round-toggles (left) + Active Session badge (right)
        self.prompt_toggles = ttk.Frame(self.body_host)
        self.thinking_cb = ttk.Checkbutton(
            self.prompt_toggles,
            text="\uf0eb  Thinking",
            variable=self.thinking_var,
            command=self._on_thinking_toggled,
            style=self._toggle_style,
            cursor="hand2",
        )
        self.thinking_cb.pack(side="left")
        self._attach_tooltip(
            self.thinking_cb,
            lambda: (
                "Enable/disable model thinking traces (Ctrl+Shift+T — disabling speeds up responses)"
                if self._model_supports_thinking
                else "Current model does not support thinking mode"
            ),
        )
        self.comfy_cb = ttk.Checkbutton(
            self.prompt_toggles,
            text="\uf1fc  Diffusion",
            variable=self.comfy_var,
            command=self._on_comfy_toggled,
            style=self._toggle_style,
            cursor="hand2",
        )
        self.comfy_cb.pack(side="left", padx=(14, 0))
        self._attach_tooltip(self.comfy_cb, self._comfy_tooltip_text)
        self.search_cb = ttk.Checkbutton(
            self.prompt_toggles,
            text="\uf0ac  Online",
            variable=self.auto_search_var,
            command=self._on_search_toggled,
            style=self._toggle_style,
            cursor="hand2",
        )
        self.search_cb.pack(side="left", padx=(14, 0))
        self._attach_tooltip(
            self.search_cb,
            "Online mode (saved per session, Ctrl+Shift+W) — off = 100% local/private; on = web search, page reading, Wikimedia photo lookup & direct search button",
        )

        self.session_combo = ThemedDropdown(
            self.body_host,
            textvariable=self.session_combo_var,
            readonly=True,
            width=18,
            font=self._fonts["ui"],
            theme=self._theme,
            computed=self._computed_colors,
            on_select=self._on_session_combo_selected,
            max_visible=12,
            min_popup_width=220,
        )
        self._attach_tooltip(
            self.session_combo,
            "Switch active session (Alt+S, Ctrl+PgUp/PgDn; \uf023 = open in another window)",
        )

        self.prompt_scroll = ttk.Scrollbar(self.body_host, orient="vertical", style="Vertical.TScrollbar")
        self.prompt_text = tk.Text(
            self.body_host,
            width=1,
            height=1,
            wrap="word",
            undo=True,
            autoseparators=True,
            maxundo=-1,
            insertofftime=300 if self.cursor_blink_var.get() else 0,
            bg=panel,
            fg=text,
            insertbackground=accent,
            selectbackground=accent,
            selectforeground=self._computed_colors["dark_fg"],
            relief="flat",
            highlightthickness=1,
            highlightbackground=self._computed_colors["border_subtle"],
            highlightcolor=accent,
            padx=6,
            pady=4,
            yscrollcommand=self.prompt_scroll.set,
            font=self._fonts["mono"],
        )
        self.prompt_scroll.configure(command=self.prompt_text.yview)
        self._configure_prompt_tags()

        # Compact vertical icon rail tucked cleanly left of the Prompt scrollbar (Vim, Spellcheck, History)
        self.prompt_rail = tk.Frame(
            self.body_host,
            bg=panel,
            bd=0,
            highlightthickness=1,
            highlightbackground=self._computed_colors["border_subtle"],
        )
        rail_font = ("monospace", max(MIN_FONT_SIZE, self._font_size))
        self.rail_vim_btn = tk.Label(
            self.prompt_rail,
            text="\ue62b",
            bg=panel,
            fg=self._theme["muted"],
            font=rail_font,
            cursor="hand2",
            pady=2,
        )
        self.rail_vim_btn.pack(side="top", fill="x", padx=1, pady=(2, 1))
        self.rail_vim_btn.bind("<ButtonRelease-1>", lambda _e: self._toggle_vim_mode())
        self._attach_tooltip(self.rail_vim_btn, self._vim_rail_tooltip)

        self.rail_spell_btn = tk.Label(
            self.prompt_rail,
            text="\ueb7e",
            bg=panel,
            fg=self._theme["muted"],
            font=rail_font,
            cursor="hand2",
            pady=2,
        )
        self.rail_spell_btn.pack(side="top", fill="x", padx=1, pady=1)
        self.rail_spell_btn.bind("<ButtonRelease-1>", lambda _e: self._toggle_spellcheck())
        self._attach_tooltip(self.rail_spell_btn, self._spell_rail_tooltip)

        self.rail_hist_btn = tk.Label(
            self.prompt_rail,
            text="\uf1da",
            bg=panel,
            fg=self._theme["muted"],
            font=rail_font,
            cursor="hand2",
            pady=2,
        )
        self.rail_hist_btn.pack(side="top", fill="x", padx=1, pady=1)
        self.rail_hist_btn.bind("<ButtonRelease-1>", lambda _e: self._open_history_popup())
        self._attach_tooltip(self.rail_hist_btn, "Reverse prompt history search — active session (Ctrl+R)")

        self.rail_blink_btn = tk.Label(
            self.prompt_rail,
            text="\uf246",
            bg=panel,
            fg=self._theme["muted"],
            font=rail_font,
            cursor="hand2",
            pady=2,
        )
        self.rail_blink_btn.pack(side="top", fill="x", padx=1, pady=1)
        self.rail_blink_btn.bind("<ButtonRelease-1>", lambda _e: self._toggle_cursor_blink())
        self._attach_tooltip(self.rail_blink_btn, self._blink_rail_tooltip)

        for rbtn in (self.rail_vim_btn, self.rail_spell_btn, self.rail_hist_btn, self.rail_blink_btn):
            rbtn.bind("<Enter>", lambda _e, b=rbtn: self._on_rail_btn_hover(b, True))
            rbtn.bind("<Leave>", lambda _e, b=rbtn: self._on_rail_btn_hover(b, False))

        # Dedicated slim Vim status & `:` Ex command bar tucked at bottom of Prompt (visible only when Vim is ON)
        vim_font = ("monospace", max(MIN_FONT_SIZE, self._font_size - 1))
        self.ws_edit_bar = tk.Frame(
            self.body_host,
            bg=self._computed_colors["code_bg"],
            bd=0,
            highlightthickness=1,
            highlightbackground=accent,
        )
        ws_font = ("monospace", max(MIN_FONT_SIZE, self._font_size - 1))
        ws_bold = ("monospace", max(MIN_FONT_SIZE, self._font_size - 1), "bold")
        self.ws_edit_label = tk.Label(
            self.ws_edit_bar,
            text="",
            bg=self._computed_colors["code_bg"],
            fg=accent,
            font=ws_bold,
            anchor="w",
            padx=8,
            cursor="hand2",
        )
        self.ws_edit_label.pack(side="left", fill="x", expand=True, pady=2)
        self.ws_edit_label.bind("<ButtonRelease-1>", lambda _e: self._open_editing_workspace_file_external())
        self._attach_tooltip(self.ws_edit_label, self._ws_edit_label_tooltip)
        self.ws_edit_discuss_btn = ttk.Button(
            self.ws_edit_bar,
            text="\uf075 Commit & Discuss",
            command=self._save_and_discuss_workspace_file,
            style="TButton",
        )
        self.ws_edit_discuss_btn.pack(side="right", padx=(4, 4), pady=2)
        self._attach_tooltip(self.ws_edit_discuss_btn, "Commit changes to disk and return to chat referencing this file")
        self.ws_edit_save_btn = ttk.Button(
            self.ws_edit_bar,
            text="\uf0c7",
            command=lambda: self._save_workspace_file_from_prompt(close_after=False),
            style="SymbolOutline.TButton",
            width=2,
        )
        self.ws_edit_save_btn.pack(side="right", padx=(4, 0), pady=2)
        self._attach_tooltip(self.ws_edit_save_btn, "Save checkpoint without exiting editor (Vim :w)")
        self.ws_edit_dirty_lbl = tk.Label(
            self.ws_edit_bar,
            text="",
            bg=self._computed_colors["code_bg"],
            fg=self._computed_colors["warn"],
            font=ws_font,
            padx=4,
        )
        self.ws_edit_dirty_lbl.pack(side="right", pady=2)

        vim_bold = ("monospace", max(MIN_FONT_SIZE, self._font_size - 1), "bold")
        self.vim_bar = tk.Frame(
            self.body_host,
            bg=self._computed_colors["code_bg"],
            bd=0,
            highlightthickness=1,
            highlightbackground=self._computed_colors["border_subtle"],
        )
        self.vim_mode_pill = tk.Label(
            self.vim_bar,
            text=" INSERT ",
            bg=panel,
            fg=accent,
            font=vim_bold,
            padx=4,
            pady=1,
        )
        self.vim_mode_pill.pack(side="left", padx=(2, 6), pady=1)
        self.vim_msg_label = tk.Label(
            self.vim_bar,
            text="",
            bg=self._computed_colors["code_bg"],
            fg=self._theme["muted"],
            font=vim_font,
            anchor="w",
        )
        self.vim_msg_label.pack(side="left", fill="x", expand=True, pady=1)
        self.vim_cmd_var = tk.StringVar(value="")
        self.vim_cmd_prefix = tk.Label(
            self.vim_bar,
            text=":",
            bg=self._computed_colors["code_bg"],
            fg=accent,
            font=vim_bold,
        )
        self.vim_cmd_entry = tk.Entry(
            self.vim_bar,
            textvariable=self.vim_cmd_var,
            bg=self._computed_colors["code_bg"],
            fg=text,
            insertbackground=accent,
            insertofftime=300 if self.cursor_blink_var.get() else 0,
            selectbackground=accent,
            selectforeground=self._computed_colors["dark_fg"],
            relief="flat",
            bd=0,
            highlightthickness=0,
            font=vim_font,
        )
        self.vim_cmd_entry.bind("<Return>", self._on_vim_cmd_submit)
        self.vim_cmd_entry.bind("<KP_Enter>", self._on_vim_cmd_submit)
        self.vim_cmd_entry.bind("<Escape>", self._on_vim_cmd_cancel)
        self.vim_cmd_entry.bind("<FocusOut>", lambda _e: self._vim_close_cmdline(refocus=False))
        self.vim_help_btn = tk.Label(
            self.vim_bar,
            text="\uf059",
            bg=self._computed_colors["code_bg"],
            fg=self._theme["muted"],
            font=vim_font,
            padx=6,
            pady=1,
            cursor="hand2",
        )
        self.vim_help_btn.pack(side="right", pady=1)
        self.vim_help_btn.bind("<ButtonRelease-1>", lambda _e: self._open_vim_help_dialog())
        self.vim_help_btn.bind("<Enter>", lambda _e: self.vim_help_btn.configure(fg=self._theme["accent"]))
        self.vim_help_btn.bind("<Leave>", lambda _e: self.vim_help_btn.configure(fg=self._theme["muted"]))
        self._attach_tooltip(self.vim_help_btn, "Prompt Vim Help (? in Normal mode or :help)")
        self.vim_pos_label = tk.Label(
            self.vim_bar,
            text="Ln 1, Col 1",
            bg=self._computed_colors["code_bg"],
            fg=self._theme["muted"],
            font=vim_font,
            padx=6,
            pady=1,
        )
        self.vim_pos_label.pack(side="right", pady=1)
        self._update_prompt_rail_styles()

        # Insert AppGlobal bindtag before Tk's built-in "Text" class so global UI shortcuts
        # (Ctrl+Shift+..., Ctrl+/, Ctrl+PgUp/PgDn, Ctrl+R, Ctrl+L) beat Text's Emacs/SelectAll defaults.
        for txt_w in (self.prompt_text, self.output_text):
            tags = list(txt_w.bindtags())
            if "AppGlobal" not in tags:
                try:
                    t_idx = tags.index("Text")
                    tags.insert(t_idx, "AppGlobal")
                except ValueError:
                    tags.insert(1, "AppGlobal")
                txt_w.bindtags(tuple(tags))

        self.prompt_text.bind("<Control-Return>", self._on_submit_shortcut)
        self.prompt_text.bind("<Control-KP_Enter>", self._on_submit_shortcut)
        self.prompt_text.bind("<Control-Shift-Return>", self._on_direct_search_shortcut)
        self.prompt_text.bind("<Control-Shift-KP_Enter>", self._on_direct_search_shortcut)
        self.prompt_text.bind("<Alt-Return>", self._on_direct_comfy_shortcut)
        self.prompt_text.bind("<Alt-KP_Enter>", self._on_direct_comfy_shortcut)
        self.prompt_text.bind("<Alt-Shift-Return>", self._on_render_latest_prompt_shortcut)
        self.prompt_text.bind("<Alt-Shift-KP_Enter>", self._on_render_latest_prompt_shortcut)
        self.prompt_text.bind("<Control-Up>", lambda e: None if (e.state & 0x1) else self._history_step(-1, force=True))
        self.prompt_text.bind("<Control-Down>", lambda e: None if (e.state & 0x1) else self._history_step(1, force=True))
        self.prompt_text.bind("<Control-BackSpace>", self._on_prompt_ctrl_backspace)
        self.prompt_text.bind("<Control-Delete>", self._on_prompt_ctrl_delete)
        self.prompt_text.bind("<Control-z>", self._on_prompt_undo)
        self.prompt_text.bind("<Control-Z>", self._on_prompt_redo)
        self.prompt_text.bind("<Control-Shift-Z>", self._on_prompt_redo)
        self.prompt_text.bind("<Control-Shift-z>", self._on_prompt_redo)
        self.prompt_text.bind("<Control-v>", self._on_prompt_paste)
        self.prompt_text.bind("<Control-V>", self._on_prompt_paste)
        self.prompt_text.bind("<Control-Shift-V>", self._on_prompt_paste)
        self.prompt_text.bind("<Control-Shift-v>", self._on_prompt_paste)
        self.prompt_text.bind("<Control-c>", self._on_prompt_copy)
        self.prompt_text.bind("<Control-x>", self._on_prompt_cut)
        self.prompt_text.bind("<Control-a>", self._on_prompt_select_all)
        self.prompt_text.bind("<Button-3>", self._on_prompt_context_menu)
        self.prompt_text.bind("<ButtonPress-1>", lambda _e: (self._close_ac_popup(), self._clear_ghost_text()), add="+")
        self.prompt_text.bind("<ButtonRelease-1>", lambda _e: (self._update_vim_bar(), self._sync_ws_doc_scroll_to_prompt()), add="+")
        self.prompt_text.bind("<Control-space>", lambda e: None if (e.state & 0x1) else self._on_prompt_ac_trigger(e))
        self.prompt_text.bind("<Control-n>", lambda e: self._move_ac_selection(1) if (not (e.state & 0x1) and self._ac_popup is not None) else None)
        self.prompt_text.bind("<Control-p>", lambda e: self._move_ac_selection(-1) if (not (e.state & 0x1) and self._ac_popup is not None) else None)
        self.prompt_text.bind("<Right>", self._on_prompt_right_key)
        self.prompt_text.bind("<KeyPress>", self._on_prompt_key_press)
        self.prompt_text.bind("<KeyRelease>", self._on_prompt_key_release, add="+")
        self.prompt_text.bind("<Up>", self._on_prompt_up_key)
        self.prompt_text.bind("<Down>", self._on_prompt_down_key)
        self.prompt_text.bind("<Tab>", self._on_prompt_slash_tab)
        self.prompt_text.bind("<Return>", self._on_prompt_slash_return)
        self.prompt_text.bind("<KP_Enter>", self._on_prompt_slash_return)
        self.prompt_text.bind("<FocusOut>", lambda _e: self.after(120, self._maybe_close_slash_popup), add="+")
        self._apply_cursor_blink()
        self.prompt_text.focus_set()

        # Bottom row below Prompt: Universal status bar (left) + optional [] ComfyUI + [] Search + Send/Stop (right)
        self.direct_comfy_btn = ttk.Button(
            self.body_host,
            text="\uf1fc",
            command=self._on_direct_comfy,
            style="SymbolOutline.TButton",
            width=2,
            cursor="hand2",
        )
        self._attach_tooltip(
            self.direct_comfy_btn,
            "Send exact prompt directly to ComfyUI — skips LLM (Alt+Enter)",
        )
        self.direct_search_btn = ttk.Button(
            self.body_host,
            text="\uf002",
            command=self._on_direct_search,
            style="SymbolOutline.TButton",
            width=2,
            cursor="hand2",
        )
        self._attach_tooltip(
            self.direct_search_btn,
            "Direct web search + AI summary (Ctrl+Shift+Enter)",
        )
        self.ws_cancel_btn = ttk.Button(
            self.body_host,
            text="\uf00d  Cancel",
            command=self._close_workspace_file_editor,
            style="Secondary.TButton",
            width=8,
        )
        self._attach_tooltip(
            self.ws_cancel_btn,
            "Cancel editing & return to LLM chat (Esc / :q; Ctrl+L / :q! forces discard)",
        )
        self.submit_btn = ttk.Button(
            self.body_host, text="\uf1d8  Send", command=self._on_generate, style="Accent.TButton", width=9
        )
        self._attach_tooltip(
            self.submit_btn,
            lambda: (
                "Stop generation (Ctrl+.)"
                if self._busy
                else (
                    "Commit changes to disk & return to LLM chat (Ctrl+Enter / Vim :wq)"
                    if self._editing_workspace_file is not None
                    else (
                        "Send in Online mode — AI decides if web search is needed (Ctrl+Enter)"
                        if self.auto_search_var.get()
                        else "Send prompt (local/private — Ctrl+Enter)"
                    )
                )
            ),
        )

        # Universal status & event message bar (shares bottom row with Send)
        self.status_label = ttk.Label(
            self.body_host, textvariable=self.status_var, style="Status.TLabel", anchor="w", justify="left"
        )

        # Top model bar: preload + expanding model dropdown on left, compact knobs on right
        self.preload_btn = ttk.Button(
            self.body_host, text="\uf2db", command=self._on_preload_model, style="SymbolOutline.TButton", width=2
        )
        self._attach_tooltip(self.preload_btn, "Preload selected model into VRAM (Alt+P — uses current Ctx)")
        self.model_combo = ThemedDropdown(
            self.body_host,
            textvariable=self.model_var,
            readonly=True,
            width=8,
            font=self._fonts["ui"],
            theme=self._theme,
            computed=self._computed_colors,
            on_select=self._on_model_selected,
            max_visible=10,
            min_popup_width=280,
        )
        self._attach_tooltip(self.model_combo, "Select Ollama model (Alt+M)")

        self.model_right = ttk.Frame(self.body_host)
        self.ctx_auto_btn = ttk.Button(
            self.model_right,
            text="\uf1c0",
            command=self._reset_ctx_to_auto,
            style="SymbolOutline.TButton",
            width=2,
        )
        self.ctx_auto_btn.pack(side="left", padx=(0, 4))
        self._attach_tooltip(
            self.ctx_auto_btn,
            lambda: f"Context size / num_ctx (Alt+C) — click or Alt+Shift+C to reset to Auto ({self._auto_ctx_label()})",
        )
        self.ctx_combo = ThemedDropdown(
            self.model_right,
            textvariable=self.ctx_var,
            readonly=False,
            width=8,
            font=self._fonts["ui"],
            theme=self._theme,
            computed=self._computed_colors,
            on_select=lambda _v: self._on_ctx_changed(return_focus=True),
            on_commit=lambda from_enter=False: self._on_ctx_changed(return_focus=from_enter),
            max_visible=12,
            min_popup_width=130,
        )
        self.ctx_combo.pack(side="left", fill="y", padx=(0, 8))

        self.temp_auto_btn = ttk.Button(
            self.model_right,
            text="\uf2c9",
            command=self._reset_temp_to_auto,
            style="SymbolOutline.TButton",
            width=2,
        )
        self.temp_auto_btn.pack(side="left", padx=(0, 4))
        self._attach_tooltip(
            self.temp_auto_btn,
            lambda: f"Temperature (Alt+T) — click or Alt+Shift+T to reset to Auto ({self._auto_temp_label()})",
        )
        self.temp_combo = ThemedDropdown(
            self.model_right,
            textvariable=self.temp_var,
            values=(AUTO_SYMBOL, "0.0", "0.2", "0.5", "0.7", "0.8", "1.0", "1.2", "1.5"),
            readonly=False,
            width=5,
            font=self._fonts["ui"],
            theme=self._theme,
            computed=self._computed_colors,
            on_select=lambda _v: self._on_temp_changed(return_focus=True),
            on_commit=lambda from_enter=False: self._on_temp_changed(return_focus=from_enter),
            max_visible=10,
            min_popup_width=90,
        )
        self.temp_combo.pack(side="left", fill="y", padx=(0, 8))

        self.rep_auto_btn = ttk.Button(
            self.model_right,
            text="\uf079",
            command=self._reset_rep_to_auto,
            style="SymbolOutline.TButton",
            width=2,
        )
        self.rep_auto_btn.pack(side="left", padx=(0, 4))
        self._attach_tooltip(
            self.rep_auto_btn,
            lambda: f"Repeat penalty (Alt+R) — click or Alt+Shift+R to reset to Auto ({self._auto_rep_label()})",
        )
        self.rep_combo = ThemedDropdown(
            self.model_right,
            textvariable=self.rep_var,
            values=(AUTO_SYMBOL, "1.0", "1.05", "1.1", "1.12", "1.15", "1.18", "1.2", "1.25"),
            readonly=False,
            width=5,
            font=self._fonts["ui"],
            theme=self._theme,
            computed=self._computed_colors,
            on_select=lambda _v: self._on_rep_changed(return_focus=True),
            on_commit=lambda from_enter=False: self._on_rep_changed(return_focus=from_enter),
            max_visible=10,
            min_popup_width=90,
        )
        self.rep_combo.pack(side="left", fill="y", padx=(0, 8))

        refresh_btn = ttk.Button(
            self.model_right, text="\uf021", command=self._refresh_models, style="SymbolOutline.TButton", width=2
        )
        refresh_btn.pack(side="left")
        self._attach_tooltip(refresh_btn, "Refresh models (F5)")

        # Keep right-anchored controls stacked above left strips if the window gets very narrow
        self.telemetry_frame.lift()
        self.session_combo.lift()
        self.direct_comfy_btn.lift()
        self.direct_search_btn.lift()
        self.submit_btn.lift()
        self.model_right.lift()

        self._populate_sessions()

    def _on_text_press(self, is_output: bool) -> None:
        if self._copy_after_id is not None:
            try:
                self.after_cancel(self._copy_after_id)
            except Exception:
                pass
            self._copy_after_id = None
        if is_output:
            self._selecting_output = True

    def _on_text_release(self, widget: tk.Text, is_output: bool) -> None:
        if self._copy_after_id is not None:
            try:
                self.after_cancel(self._copy_after_id)
            except Exception:
                pass
        self._copy_after_id = self.after(20, lambda: self._finish_text_release(widget, is_output))

    def _finish_text_release(self, widget: tk.Text, is_output: bool) -> None:
        self._copy_after_id = None
        self._copy_selection(widget)
        if is_output:
            self._selecting_output = False
            if self._render_deferred:
                self._render_deferred = False
                self._schedule_render(immediate=True)

    def _copy_selection(self, widget: tk.Text) -> None:
        try:
            if not widget.tag_ranges("sel"):
                return
            sel = widget.get("sel.first", "sel.last")
        except tk.TclError:
            return
        if not sel:
            return
        self._write_clipboard(sel)
        widget.tag_remove("sel", "1.0", "end")
        n_chars = len(sel)
        n_lines = sel.count("\n") + 1
        if n_lines > 1:
            self.status_var.set(f"Copied {n_lines} lines ({n_chars:,} chars) to clipboard")
        else:
            unit = "char" if n_chars == 1 else "chars"
            self.status_var.set(f"Copied {n_chars:,} {unit} to clipboard")

    def _write_clipboard(self, text: str) -> None:
        try:
            self.clipboard_clear()
            self.clipboard_append(text)
            self.update_idletasks()
        except tk.TclError:
            pass
        wl_copy = shutil.which("wl-copy")
        if wl_copy:
            def _send() -> None:
                try:
                    proc = subprocess.Popen(
                        [wl_copy],
                        stdin=subprocess.PIPE,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    if proc.stdin is not None:
                        proc.stdin.write(text.encode("utf-8"))
                        proc.stdin.close()
                except Exception:
                    pass

            threading.Thread(target=_send, daemon=True).start()

    def _hide_tooltip(self) -> None:
        if self._tooltip_after_id is not None:
            try:
                self.after_cancel(self._tooltip_after_id)
            except Exception:
                pass
            self._tooltip_after_id = None
        if self._active_tooltip is not None:
            try:
                self._active_tooltip.destroy()
            except tk.TclError:
                pass
            self._active_tooltip = None

    def _attach_tooltip(self, widget: tk.Widget, text: str | object) -> None:
        def schedule_show(_event: tk.Event) -> None:
            self._hide_tooltip()
            self._tooltip_after_id = self.after(450, show_now)

        def show_now() -> None:
            self._tooltip_after_id = None
            try:
                if not widget.winfo_exists() or not widget.winfo_ismapped():
                    return
                tip_str = text() if callable(text) else str(text)
                if not tip_str:
                    return
                top = widget.winfo_toplevel()
                lbl = tk.Label(
                    top,
                    text=tip_str,
                    bg=self._theme["panel"],
                    fg=self._theme["text"],
                    relief="solid",
                    borderwidth=1,
                    highlightthickness=1,
                    highlightbackground=self._theme["accent"],
                    padx=8,
                    pady=4,
                    justify="left",
                    font=("sans-serif", max(MIN_FONT_SIZE, self._font_size - 1)),
                )
                lbl.update_idletasks()
                tip_w = lbl.winfo_reqwidth()
                tip_h = lbl.winfo_reqheight()
                top_w = max(top.winfo_width(), 200)
                top_h = max(top.winfo_height(), 200)

                rel_x = widget.winfo_rootx() - top.winfo_rootx()
                rel_y = widget.winfo_rooty() - top.winfo_rooty()
                w_h = widget.winfo_height()

                # Place below widgets in the upper half (top bar), above widgets in the lower half
                if rel_y < top_h // 2:
                    y = rel_y + w_h + 6
                    if y + tip_h > top_h - 6:
                        y = max(6, rel_y - tip_h - 6)
                else:
                    y = rel_y - tip_h - 6
                    if y < 6:
                        y = min(top_h - tip_h - 6, rel_y + w_h + 6)

                x = max(6, min(rel_x, top_w - tip_w - 8))
                lbl.place(x=x, y=y)
                lbl.lift()
                lbl.bind("<Enter>", lambda _e: self._hide_tooltip())
                lbl.bind("<ButtonPress>", lambda _e: self._hide_tooltip())
                self._active_tooltip = lbl
            except tk.TclError:
                pass

        def cancel_or_hide(_event: tk.Event) -> None:
            self._hide_tooltip()

        widget.bind("<Enter>", schedule_show, add="+")
        widget.bind("<Leave>", cancel_or_hide, add="+")
        widget.bind("<ButtonPress>", cancel_or_hide, add="+")

    def _bind_main(
        self,
        sequences: tuple[str, ...] | list[str] | str,
        action: object,
        *,
        no_shift: bool = False,
    ) -> None:
        """Bind global shortcut(s) on AppGlobal (pre-Text) + all (main window only, never behind modals)."""
        seqs = (sequences,) if isinstance(sequences, str) else sequences

        def _handler(event: tk.Event) -> str | None:
            if no_shift and (int(getattr(event, "state", 0) or 0) & 0x1):
                return None
            try:
                if event.widget.winfo_toplevel() is not self:
                    return None
            except Exception:
                pass
            action()  # type: ignore[operator]
            return "break"

        for seq in seqs:
            self.bind_class("AppGlobal", seq, _handler)
            self.bind_all(seq, _handler)

    def _bind_shortcuts(self) -> None:
        # Plane 1: Universal & Core Chat (zero Super/Meta, zero Ctrl+Alt, zero Ctrl+<letter> editing clashes)
        self._bind_main(("<Control-plus>", "<Control-equal>", "<Control-KP_Add>"), lambda: self._change_font_size(1))
        self._bind_main(("<Control-minus>", "<Control-KP_Subtract>"), lambda: self._change_font_size(-1))
        self._bind_main(("<Control-0>", "<Control-KP_0>"), lambda: self._set_font_size(DEFAULT_FONT_SIZE))
        self._bind_main("<Control-period>", self._on_stop_generation, no_shift=True)
        self._bind_main(("<Control-slash>", "<Control-KP_Divide>"), self._open_shortcuts_dialog, no_shift=True)
        self._bind_main("<Control-comma>", self._open_theme_dialog, no_shift=True)
        self._bind_main("<F2>", self._rename_session)
        self._bind_main("<F5>", self._refresh_models)
        self._bind_main("<Control-Prior>", lambda: self._cycle_session(-1), no_shift=True)
        self._bind_main("<Control-Next>", lambda: self._cycle_session(1), no_shift=True)
        self._bind_main("<Control-r>", self._open_history_popup, no_shift=True)
        self._bind_main("<Control-l>", self._on_clear_prompt_shortcut, no_shift=True)
        self._bind_main("<Control-m>", self._toggle_raw_mode, no_shift=True)
        self._bind_main("<Control-f>", self._open_results_find_bar, no_shift=True)
        self._bind_main("<Escape>", self._on_global_escape)

        # Plane 2: Alt + <First Letter> = Model Bar, Server & Pickers (Alt+Shift resets to Auto ✦)
        self._bind_main("<Alt-m>", lambda: self._focus_dropdown(self.model_combo, open_list=True))
        self._bind_main("<Alt-p>", self._on_preload_model)
        self._bind_main("<Alt-c>", lambda: self._focus_dropdown(self.ctx_combo, open_list=False))
        self._bind_main(("<Alt-Shift-C>", "<Alt-Shift-c>"), self._reset_ctx_to_auto)
        self._bind_main("<Alt-t>", lambda: self._focus_dropdown(self.temp_combo, open_list=False))
        self._bind_main(("<Alt-Shift-T>", "<Alt-Shift-t>"), self._reset_temp_to_auto)
        self._bind_main("<Alt-r>", lambda: self._focus_dropdown(self.rep_combo, open_list=False))
        self._bind_main(("<Alt-Shift-R>", "<Alt-Shift-r>"), self._reset_rep_to_auto)
        self._bind_main("<Alt-a>", self._focus_api_entry)
        self._bind_main("<Alt-s>", lambda: self._focus_dropdown(self.session_combo, open_list=True))
        self._bind_main("<Alt-k>", self._open_skills_dialog)
        self._bind_main("<Alt-g>", self._open_comfy_dialog)
        self._bind_main("<Alt-w>", self._open_workspace_dialog)
        self._bind_main("<Alt-d>", self._toggle_ws_doc_pane)
        self._bind_main("<Alt-f>", self._open_ws_doc_picker, no_shift=True)
        self._bind_main(("<Alt-bracketleft>", "<Alt-Prior>"), lambda: self._cycle_ws_doc(-1), no_shift=True)
        self._bind_main(("<Alt-bracketright>", "<Alt-Next>"), lambda: self._cycle_ws_doc(1), no_shift=True)
        self._bind_main(("<Alt-Shift-E>", "<Alt-Shift-e>"), self._edit_active_ws_doc_in_prompt)
        self._bind_main(("<Alt-y>", "<Alt-Y>"), lambda: self._on_ws_approval_shortcut(True), no_shift=True)
        self._bind_main(("<Alt-n>", "<Alt-N>"), lambda: self._on_ws_approval_shortcut(False), no_shift=True)
        self._bind_main(("<Alt-e>", "<Alt-E>"), self._on_edit_last_turn_shortcut, no_shift=True)

        # Plane 3: Ctrl + Shift + <First Letter> = Session Lifecycle & Mode Toggles
        self._bind_main(("<Control-Shift-S>", "<Control-Shift-s>"), self._toggle_sidebar)
        self._bind_main(("<Control-Shift-N>", "<Control-Shift-n>"), self._new_session)
        self._bind_main(("<Control-Shift-D>", "<Control-Shift-d>"), self._duplicate_session)
        self._bind_main("<Control-Shift-BackSpace>", self._delete_session)
        self._bind_main(("<Control-Shift-A>", "<Control-Shift-a>"), self._on_compact_now)
        self._bind_main(("<Control-Shift-T>", "<Control-Shift-t>"), self._toggle_thinking_shortcut)
        self._bind_main(("<Control-Shift-G>", "<Control-Shift-g>"), self._toggle_comfy_shortcut)
        self._bind_main(("<Control-Shift-W>", "<Control-Shift-w>"), self._toggle_search_shortcut)
        self._bind_main(("<Control-Shift-I>", "<Control-Shift-i>"), self._toggle_images_shortcut)
        self._bind_main(("<Control-Shift-F>", "<Control-Shift-f>"), self._open_global_search_dialog)
        self._bind_main(("<Control-Shift-H>", "<Control-Shift-h>"), self._toggle_collapse_thinking_shortcut)
        self._bind_main(("<Control-Shift-C>", "<Control-Shift-c>"), self._on_copy_latest_prompt_shortcut)
        self._bind_main(("<Alt-Shift-Return>", "<Alt-Shift-KP_Enter>"), self._on_render_latest_prompt_shortcut)

    def _focus_dropdown(self, dd: ThemedDropdown, open_list: bool = False) -> str:
        dd.focus_input(open_list=open_list)
        return "break"

    def _focus_api_entry(self) -> str:
        ThemedDropdown.close_any()
        self.api_entry.focus_set()
        self.api_entry.selection_range(0, "end")
        self.api_entry.icursor("end")
        return "break"

    def _focus_prompt(self) -> str:
        ThemedDropdown.close_any()
        self.prompt_text.focus_set()
        return "break"

    def _on_global_escape(self, _event: object = None) -> str:
        if self._close_prompt_context_menu():
            return "break"
        if self._vim_cmd_active:
            self._vim_close_cmdline(refocus=True)
            return "break"
        if self._close_history_popup():
            self.prompt_text.focus_set()
            return "break"
        if self._close_slash_popup():
            return "break"
        if self._close_ac_popup():
            return "break"
        if self._find_bar_open:
            self._close_results_find_bar()
            return "break"
        self._clear_ghost_text()
        if ThemedDropdown.close_any():
            return "break"
        if self.vim_mode_var.get() and self.focus_get() is self.prompt_text:
            if self._vim_mode != "normal":
                prev_mode = self._vim_mode
                self._set_vim_mode("normal")
                if prev_mode == "insert":
                    try:
                        line_s, col_s = self.prompt_text.index("insert").split(".")
                        if int(col_s) > 0:
                            self.prompt_text.mark_set("insert", f"{line_s}.{int(col_s) - 1}")
                    except Exception:
                        pass
                self._update_vim_bar()
                return "break"
            if self._vim_pending or self._vim_count or self._vim_op_count or self._vim_msg:
                self._vim_pending = ""
                self._vim_count = ""
                self._vim_op_count = ""
                self._vim_msg = ""
                self._update_vim_bar()
                return "break"
        if self._editing_workspace_file is not None:
            self._close_workspace_file_editor(force=False)
            return "break"
        if self._pending_edit_turn is not None:
            self._cancel_edit_turn(restore_draft=True)
            return "break"
        self.prompt_text.focus_set()
        return "break"

    # ---------------------------
    # Live `/` Slash-Command Popup & Prompt Card helpers
    # ---------------------------

    def _get_latest_prompt_card(self, session_name: str | None = None) -> str | None:
        sess = session_name if session_name is not None else self.session_var.get()
        if not sess:
            return None
        cards = _extract_prompt_cards(self.sessions.get(sess, ""))
        return cards[-1] if cards else None

    def _copy_text_with_status(self, raw_text: str, status_msg: str = "Copied to clipboard") -> None:
        clean = raw_text.strip()
        if not clean:
            self.status_var.set("Nothing to copy")
            return
        self._write_clipboard(clean)
        self.status_var.set(f"\uf0c5  {status_msg}")

    def _on_copy_latest_prompt_shortcut(self) -> str:
        # Smart Ctrl+Shift+C: if Prompt or Response has selected text, copy selection first!
        for w in (self.prompt_text, self.output_text):
            try:
                if w.tag_ranges("sel"):
                    selected = w.get("sel.first", "sel.last")
                    if selected:
                        self._write_clipboard(selected)
                        self.status_var.set(f"\uf0c5  Copied selection ({len(selected)} chars)")
                        return "break"
            except Exception:
                pass
        sess = self.session_var.get()
        card = self._get_latest_prompt_card(sess)
        if card:
            self._copy_text_with_status(card, f"Copied latest prompt card ({len(card)} chars)")
            return "break"
        msgs = self.session_messages.get(sess, [])
        for m in reversed(msgs):
            if m.get("role") == "assistant" and str(m.get("content", "")).strip():
                body = str(m["content"]).strip()
                self._copy_text_with_status(body, f"Copied latest reply ({len(body)} chars)")
                return "break"
        self.status_var.set("No prompt card or reply to copy yet")
        return "break"

    def _close_slash_popup(self) -> bool:
        was_open = self._slash_popup is not None
        if self._slash_popup is not None:
            try:
                self._slash_popup.destroy()
            except Exception:
                pass
        self._slash_popup = None
        self._slash_listbox = None
        self._slash_items = []
        return was_open

    def _maybe_close_slash_popup(self) -> None:
        try:
            focused = self.focus_get()
            if focused not in (self.prompt_text, self._slash_listbox, self._slash_popup):
                self._close_slash_popup()
            if focused not in (self.prompt_text, self._ac_listbox, self._ac_popup):
                self._close_ac_popup()
                self._clear_ghost_text()
        except Exception:
            self._close_slash_popup()
            self._close_ac_popup()
            self._clear_ghost_text()

    def _slash_matches_for_input(self, raw: str) -> list[tuple[str, str, bool]]:
        """Return matching (insert_text, description, needs_arg) rows for the live `/` popup."""
        if not raw.startswith("/") or "\n" in raw:
            return []
        low = raw.lower()
        if low.startswith("/workflow "):
            wf_prefix = raw[len("/workflow "):].strip().lower()
            items: list[tuple[str, str, bool]] = []
            for p in _discover_comfy_workflows():
                if not wf_prefix or wf_prefix in p.stem.lower():
                    items.append((f"/workflow {p.stem}", f"Switch ComfyUI workflow to {p.name}", False))
            return items

        for ws_cmd, ws_verb in (
            ("/read", "Discuss in chat"),
            ("/edit", "Edit in Prompt"),
            ("/open", "Open in default editor"),
            ("/save", "Save latest reply to"),
        ):
            if low.startswith(ws_cmd + " "):
                f_prefix = raw[len(ws_cmd) + 1 :].strip().lower()
                root = self._active_workspace_root()
                if root is None:
                    return []
                items = []
                for f in _list_workspace_files(root):
                    rel = str(f["rel"])
                    if not f_prefix or f_prefix in rel.lower():
                        items.append((f"{ws_cmd} {rel}", f"{ws_verb}: {rel} (~{int(f['est_tokens']):,} tok)", False))
                    if len(items) >= 24:
                        break
                return items

        if " " in raw:
            return []

        prefix = low.strip()
        latest_card = self._get_latest_prompt_card()
        matches: list[tuple[str, str, bool]] = []
        for cmd, desc, needs_arg in SLASH_COMMANDS:
            if cmd.startswith(prefix) or prefix[1:] in cmd[1:]:
                eff_desc = desc
                if cmd == "/render":
                    if latest_card:
                        preview = " ".join(latest_card.split())
                        if len(preview) > 54:
                            preview = preview[:51].rstrip() + "…"
                        eff_desc = f'Render latest prompt: "{preview}"'
                    else:
                        eff_desc = "Render latest prompt in ComfyUI (optional: 2mp, 16:9, x4, workflow)"
                matches.append((cmd, eff_desc, needs_arg))
        return matches

    def _on_prompt_key_release(self, event: tk.Event) -> None:
        ks = getattr(event, "keysym", "")
        if ks in ("Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R", "Super_L", "Super_R"):
            return
        # Ignore modifier chords (e.g. releasing Space from Ctrl+Space or n/p from Ctrl+N/P)
        state = int(getattr(event, "state", 0) or 0)
        if state & (0x4 | 0x8 | 0x40 | 0x80):
            return
        # Also ignore Space keyup immediately after Ctrl+Space if Ctrl was lifted first
        if ks == "space" and (time.monotonic() - self._ac_just_triggered_ts) < 0.45:
            return
        # Fast path for pure cursor navigation keys: zero text reads, zero spellcheck, zero regex scans!
        if ks in ("Up", "Down", "Left", "Right", "Home", "End", "Prior", "Next", "Escape"):
            if ks not in ("Up", "Down") and self._ac_popup is not None:
                self._close_ac_popup()
            if self._ghost_suffix and ks != "Right":
                self._clear_ghost_text()
            if self.vim_mode_var.get():
                self._update_vim_bar()
            if self._editing_workspace_file is not None:
                self._sync_ws_doc_scroll_to_prompt()
            return
        # Any editing key exits history-browse cursor tracking
        self._hist_idx = None
        if self._editing_workspace_file is not None:
            self._refresh_ws_edit_dirty_indicator()
            self._schedule_ws_doc_live_preview()
        if self.vim_mode_var.get():
            self._update_vim_bar()
            if self._vim_mode != "insert":
                if self._ac_popup is not None:
                    self._close_ac_popup()
                if self._ghost_suffix:
                    self._clear_ghost_text()
                return
        if self.spellcheck_var.get():
            self._schedule_spellcheck()
        if ks in ("Return", "KP_Enter", "Tab"):
            return
        try:
            raw = self._get_prompt_text_clean()
        except Exception:
            return
        if raw.startswith("/") and self._editing_workspace_file is None:
            matches = self._slash_matches_for_input(raw)
            if matches:
                if self._ac_popup is not None:
                    self._close_ac_popup()
                if self._ghost_suffix:
                    self._clear_ghost_text()
                self._show_slash_popup(matches)
                return
        if self._slash_popup is not None:
            self._close_slash_popup()
        if ks in ("space", "comma", "period", "semicolon", "colon"):
            if self._ac_popup is not None:
                self._close_ac_popup()
            if self._ghost_suffix:
                self._clear_ghost_text()
            return
        # If the Ctrl+Space autocomplete menu is currently open, live-filter it as you type
        if self._ac_popup is not None:
            self._update_autocomplete(min_len=1, manual=True)
            return
        if self.spellcheck_var.get():
            self._schedule_ghost_autocomplete()

    def _show_slash_popup(self, items: list[tuple[str, str, bool]]) -> None:
        self._slash_items = list(items)
        panel = self._theme["panel"]
        text = self._theme["text"]
        accent = self._theme["accent"]
        dark_fg = self._computed_colors["dark_fg"]
        border = self._computed_colors["border_subtle"]
        small_sz = max(MIN_FONT_SIZE, self._font_size - 1)

        if self._slash_popup is None or self._slash_listbox is None:
            popup = tk.Frame(
                self.body_host,
                bg=border,
                bd=1,
                relief="flat",
                highlightthickness=1,
                highlightbackground=accent,
            )
            lb = tk.Listbox(
                popup,
                bg=panel,
                fg=text,
                selectbackground=accent,
                selectforeground=dark_fg,
                activestyle="none",
                relief="flat",
                bd=0,
                highlightthickness=0,
                exportselection=False,
                font=("monospace", small_sz),
            )
            lb.pack(fill="both", expand=True, padx=1, pady=1)
            lb.bind("<ButtonRelease-1>", lambda _e: self._accept_slash_selection(execute_if_complete=True))
            self._slash_popup = popup
            self._slash_listbox = lb

        lb = self._slash_listbox
        lb.configure(font=("monospace", small_sz))
        lb.delete(0, "end")
        max_cmd_w = max((len(c) for c, _d, _a in items), default=8)
        formatted_lines: list[str] = []
        for cmd, desc, _needs_arg in items:
            line_txt = f" {cmd:<{max_cmd_w}}  —  {desc} "
            formatted_lines.append(line_txt)
            lb.insert("end", line_txt)
        lb.configure(height=min(9, len(items)))
        lb.selection_clear(0, "end")
        lb.selection_set(0)
        lb.activate(0)

        try:
            px = self.prompt_text.winfo_x()
            py = self.prompt_text.winfo_y()
            try:
                mono_fnt = tkfont.Font(root=self, family="monospace", size=small_sz)
                max_line_px = max((mono_fnt.measure(s) for s in formatted_lines), default=360) + 24
                line_h = max(20, int(mono_fnt.metrics("linespace")) + 4)
            except Exception:
                max_chars = max((len(s) for s in formatted_lines), default=48)
                max_line_px = int(max_chars * max(8, small_sz * 1.15)) + 24
                line_h = max(20, int(small_sz * 2.4))
            host_w = self.body_host.winfo_width()
            avail_w = max(260, host_w - px - 4) if host_w > 1 else max(420, self.prompt_text.winfo_width())
            pw = min(avail_w, max(420, max_line_px))
            ph = min(9, len(items)) * line_h + 10
            pop_y = max(4, py - 4)
            self._slash_popup.place(x=px, y=pop_y, width=pw, height=ph, anchor="sw")
            self._slash_popup.lift()
        except Exception:
            pass

    def _move_slash_selection(self, delta: int) -> str:
        if self._slash_listbox is None or not self._slash_items:
            return ""
        sel = self._slash_listbox.curselection()
        idx = int(sel[0]) if sel else 0
        nxt = (idx + delta) % len(self._slash_items)
        self._slash_listbox.selection_clear(0, "end")
        self._slash_listbox.selection_set(nxt)
        self._slash_listbox.activate(nxt)
        self._slash_listbox.see(nxt)
        return "break"

    def _on_prompt_slash_nav_up(self, _e: tk.Event) -> str | None:
        return self._move_slash_selection(-1) if self._slash_popup is not None else None

    def _on_prompt_slash_nav_down(self, _e: tk.Event) -> str | None:
        return self._move_slash_selection(1) if self._slash_popup is not None else None

    def _on_prompt_slash_tab(self, _e: tk.Event) -> str | None:
        if self._slash_popup is not None:
            self._accept_slash_selection(execute_if_complete=False)
            return "break"
        if self._ac_popup is not None:
            self._accept_ac_selection()
            return "break"
        if self._ghost_suffix and (not self.vim_mode_var.get() or self._vim_mode == "insert"):
            self._accept_ghost_text()
            return "break"
        return None

    def _on_prompt_right_key(self, _e: tk.Event) -> str | None:
        if self._ac_popup is not None:
            self._accept_ac_selection()
            return "break"
        if self.vim_mode_var.get() and self._vim_mode != "insert":
            return self._vim_move_cursor("l")
        if self._ghost_suffix:
            self._accept_ghost_text()
            return "break"
        return None

    def _on_prompt_slash_return(self, _e: tk.Event) -> str | None:
        if self._slash_popup is not None:
            self._accept_slash_selection(execute_if_complete=True)
            return "break"
        if self._ac_popup is not None:
            self._accept_ac_selection()
            return "break"
        self._clear_ghost_text()
        return None

    def _accept_slash_selection(self, execute_if_complete: bool = False) -> None:
        if self._slash_listbox is None or not self._slash_items:
            self._close_slash_popup()
            return
        sel = self._slash_listbox.curselection()
        idx = int(sel[0]) if sel else 0
        idx = max(0, min(len(self._slash_items) - 1, idx))
        cmd, _desc, needs_arg = self._slash_items[idx]
        self._close_slash_popup()
        self.prompt_text.delete("1.0", "end")
        suffix = " " if needs_arg else ""
        self.prompt_text.insert("1.0", cmd + suffix)
        self.prompt_text.mark_set("insert", "end")
        self.prompt_text.focus_set()
        if cmd == "/workflow":
            wf_matches = self._slash_matches_for_input("/workflow ")
            if wf_matches:
                self._show_slash_popup(wf_matches)
            return
        if execute_if_complete and not needs_arg:
            self._on_generate(direct_web_search=False)

    # ---------------------------
    # Prompt Vertical Rail, Spellcheck (Hunspell), History (Ctrl+R / Up-Down), Drafts, Context Menu & Vim Mode
    # ---------------------------

    def _configure_prompt_tags(self) -> None:
        if not hasattr(self, "prompt_text"):
            return
        try:
            self.prompt_text.tag_configure(
                "spell_error",
                underline=True,
                underlinefg=self._computed_colors["danger"],
            )
        except tk.TclError:
            self.prompt_text.tag_configure("spell_error", underline=True)
        mono_sz = self._font_size
        ghost_fg = _blend_hex(_blend_hex(self._theme["text"], self._theme["accent"], 0.25), self._theme["panel"], 0.34)
        self.prompt_text.tag_configure(
            "ac_ghost",
            foreground=ghost_fg,
            font=("monospace", mono_sz),
        )
        # Ensure high-contrast dark text on accent highlight inside Prompt (matches Sessions & dropdowns)
        self.prompt_text.tag_configure(
            "sel",
            background=self._theme["accent"],
            foreground=self._computed_colors["dark_fg"],
        )
        self.prompt_text.tag_raise("sel")

    def _vim_rail_tooltip(self) -> str:
        if not self.vim_mode_var.get():
            return "Vim mode: OFF — click or type /vim to enable (Esc=Normal, i=Insert, ?=Help)"
        mode_lbl = self._vim_mode.upper().replace("_", " ")
        return f"Vim mode: {mode_lbl} (Esc=Normal, i=Insert, ?/:help=Vim Help, U=Redo) — click or /vim to disable"

    def _spell_rail_tooltip(self) -> str:
        if not self._spell_checker.available:
            return "Spellcheck & Autocomplete unavailable (install hunspell + hunspell-en_us)"
        state = f"ON ({self._spell_checker.dictionary_label})" if self.spellcheck_var.get() else "OFF"
        return f"Spellcheck & Inline Autocomplete: {state} — Tab/→ accepts ghost text, Ctrl+Space for menu (click or /spell)"

    def _blink_rail_tooltip(self) -> str:
        state = "ON (flashing)" if self.cursor_blink_var.get() else "OFF (steady)"
        return f"Cursor blink: {state} — click to toggle"

    def _apply_cursor_blink(self) -> None:
        off_ms = 300 if self.cursor_blink_var.get() else 0
        for w in (
            getattr(self, "prompt_text", None),
            getattr(self, "vim_cmd_entry", None),
            getattr(self, "find_entry", None),
        ):
            if w is not None:
                try:
                    w.configure(insertofftime=off_ms)
                except tk.TclError:
                    pass

    def _toggle_cursor_blink(self) -> None:
        new_val = not self.cursor_blink_var.get()
        self.cursor_blink_var.set(new_val)
        self._apply_cursor_blink()
        self._update_prompt_rail_styles()
        self.status_var.set(f"\uf246  Cursor blink {'ON' if new_val else 'OFF (steady)'} — saved")
        self._schedule_save_config()
        self.prompt_text.focus_set()

    def _rail_btn_base_colors(self, btn: tk.Label) -> tuple[str, str]:
        panel = self._theme["panel"]
        muted = self._theme["muted"]
        accent = self._theme["accent"]
        dark_fg = self._computed_colors["dark_fg"]
        warn = self._computed_colors["warn"]
        if btn is getattr(self, "rail_vim_btn", None):
            if not self.vim_mode_var.get():
                return panel, muted
            if self._vim_mode == "normal":
                return accent, dark_fg
            if self._vim_mode in ("visual", "visual_line"):
                return warn, dark_fg
            return panel, accent
        if btn is getattr(self, "rail_spell_btn", None):
            if self.spellcheck_var.get() and self._spell_checker.available:
                return panel, accent
            return panel, muted
        if btn is getattr(self, "rail_blink_btn", None):
            if self.cursor_blink_var.get():
                return panel, accent
            return panel, muted
        return panel, muted

    def _on_rail_btn_hover(self, btn: tk.Label, entering: bool) -> None:
        bg, fg = self._rail_btn_base_colors(btn)
        if entering:
            accent = self._theme["accent"]
            if bg == self._theme["panel"]:
                btn.configure(bg=self._computed_colors["code_bg"], fg=accent)
            else:
                btn.configure(bg=bg, fg=fg)
        else:
            btn.configure(bg=bg, fg=fg)

    def _update_prompt_rail_styles(self) -> None:
        if not hasattr(self, "prompt_rail"):
            return
        panel = self._theme["panel"]
        border = self._computed_colors["border_subtle"]
        rail_font = ("monospace", max(MIN_FONT_SIZE, self._font_size))
        self.prompt_rail.configure(bg=panel, highlightbackground=border)
        for btn in (self.rail_vim_btn, self.rail_spell_btn, self.rail_hist_btn, self.rail_blink_btn):
            bg, fg = self._rail_btn_base_colors(btn)
            btn.configure(bg=bg, fg=fg, font=rail_font)
        # Sync block cursor cleanly with Vim mode & dedicated Vim bar
        try:
            use_block = bool(self.vim_mode_var.get() and self._vim_mode != "insert")
            self.prompt_text.configure(blockcursor=use_block)
        except tk.TclError:
            pass
        self._update_vim_bar(retheme=True)

    def _update_vim_bar(self, retheme: bool = False) -> None:
        if not hasattr(self, "vim_bar"):
            return
        if not retheme and not self.vim_mode_var.get():
            return
        if retheme:
            code_bg = self._computed_colors["code_bg"]
            border = self._computed_colors["border_subtle"]
            text = self._theme["text"]
            muted = self._theme["muted"]
            accent = self._theme["accent"]
            vim_font = ("monospace", max(MIN_FONT_SIZE, self._font_size - 1))
            vim_bold = ("monospace", max(MIN_FONT_SIZE, self._font_size - 1), "bold")
            self.vim_bar.configure(bg=code_bg, highlightbackground=border)
            self.vim_msg_label.configure(bg=code_bg, fg=muted, font=vim_font)
            self.vim_cmd_prefix.configure(bg=code_bg, fg=accent, font=vim_bold)
            self.vim_cmd_entry.configure(
                bg=code_bg,
                fg=text,
                insertbackground=accent,
                selectbackground=accent,
                selectforeground=self._computed_colors["dark_fg"],
                font=vim_font,
            )
            self.vim_pos_label.configure(bg=code_bg, fg=muted, font=vim_font)
            if hasattr(self, "vim_help_btn"):
                self.vim_help_btn.configure(bg=code_bg, fg=muted, font=vim_font)
            self._last_vim_bar_mode = ""
            self._last_vim_bar_msg = "\x00"
            self._last_vim_bar_pos = "\x00"

        if self._vim_mode != self._last_vim_bar_mode:
            self._last_vim_bar_mode = self._vim_mode
            panel = self._theme["panel"]
            accent = self._theme["accent"]
            dark_fg = self._computed_colors["dark_fg"]
            warn = self._computed_colors["warn"]
            vim_bold = ("monospace", max(MIN_FONT_SIZE, self._font_size - 1), "bold")
            if self._vim_mode == "normal":
                pill_txt, pill_bg, pill_fg = " NORMAL ", accent, dark_fg
            elif self._vim_mode == "visual":
                pill_txt, pill_bg, pill_fg = " VISUAL ", warn, dark_fg
            elif self._vim_mode == "visual_line":
                pill_txt, pill_bg, pill_fg = " V-LINE ", warn, dark_fg
            else:
                pill_txt, pill_bg, pill_fg = " INSERT ", panel, accent
            self.vim_mode_pill.configure(text=pill_txt, bg=pill_bg, fg=pill_fg, font=vim_bold)

        if self._vim_msg != self._last_vim_bar_msg:
            self._last_vim_bar_msg = self._vim_msg
            self.vim_msg_label.configure(text=self._vim_msg)

        try:
            line_s, col_s = self.prompt_text.index("insert").split(".")
            pos_txt = f"Ln {int(line_s)}, Col {int(col_s) + 1}"
        except Exception:
            pos_txt = ""
        pending_cmd = f"{self._vim_count}{self._vim_pending}{self._vim_op_count}"
        if pending_cmd:
            pos_txt = f"{pending_cmd}   {pos_txt}" if pos_txt else pending_cmd
        if pos_txt != self._last_vim_bar_pos:
            self._last_vim_bar_pos = pos_txt
            self.vim_pos_label.configure(text=pos_txt)

    def _toggle_spellcheck(self) -> None:
        if not self._spell_checker.available:
            self.spellcheck_var.set(False)
            self.status_var.set("Spellcheck unavailable — install hunspell")
            self._update_prompt_rail_styles()
            return
        new_val = not self.spellcheck_var.get()
        self.spellcheck_var.set(new_val)
        self._update_prompt_rail_styles()
        if new_val:
            self._run_spellcheck()
            self.status_var.set(f"\ueb7e  Spellcheck & Autocomplete ON ({self._spell_checker.dictionary_label}) — saved")
        else:
            self._close_ac_popup()
            self._clear_ghost_text()
            self.prompt_text.tag_remove("spell_error", "1.0", "end")
            self.status_var.set("\ueb7e  Spellcheck & Autocomplete OFF — saved")
        self._schedule_save_config()

    def _schedule_spellcheck(self, delay_ms: int = 240) -> None:
        if self._spell_after_id is not None:
            try:
                self.after_cancel(self._spell_after_id)
            except Exception:
                pass
            self._spell_after_id = None
        if not (self.spellcheck_var.get() and self._spell_checker.available):
            return
        self._spell_after_id = self.after(delay_ms, self._run_spellcheck)

    def _run_spellcheck(self) -> None:
        self._spell_after_id = None
        if not hasattr(self, "prompt_text"):
            return
        self.prompt_text.tag_remove("spell_error", "1.0", "end")
        if not (self.spellcheck_var.get() and self._spell_checker.available):
            return
        try:
            raw = self._get_prompt_text_clean()
        except Exception:
            return
        if not raw.strip():
            return
        spans = self._spell_checker.extract_word_spans(raw)
        if not spans:
            return
        # Avoid flagging the word actively being typed at the cursor in Insert mode
        cursor_off: int | None = None
        if (not self.vim_mode_var.get() or self._vim_mode == "insert") and self.focus_get() is self.prompt_text:
            try:
                cursor_off = len(self.prompt_text.get("1.0", "insert"))
            except Exception:
                cursor_off = None
        words = [w for _s, _e, w in spans]
        checked = self._spell_checker.check_words(words)
        for s, e, w in spans:
            if cursor_off is not None and s < cursor_off <= e:
                continue
            if checked.get(w) is not None:
                self.prompt_text.tag_add("spell_error", f"1.0+{s}c", f"1.0+{e}c")

    def _spell_word_at_index(self, tk_index: str) -> tuple[str, str, str] | None:
        """If tk_index lies inside a spell_error range, return (word, start_idx, end_idx)."""
        try:
            ranges = self.prompt_text.tag_ranges("spell_error")
            for idx in range(0, len(ranges), 2):
                st, en = str(ranges[idx]), str(ranges[idx + 1])
                if self.prompt_text.compare(st, "<=", tk_index) and self.prompt_text.compare(tk_index, "<", en):
                    word = self.prompt_text.get(st, en)
                    if word:
                        return word, st, en
        except Exception:
            pass
        return None

    def _replace_spell_word(self, start_idx: str, end_idx: str, replacement: str) -> None:
        try:
            self.prompt_text.edit_separator()
            self.prompt_text.delete(start_idx, end_idx)
            self.prompt_text.insert(start_idx, replacement)
            self.prompt_text.edit_separator()
            self.prompt_text.mark_set("insert", f"{start_idx}+{len(replacement)}c")
            self.prompt_text.focus_set()
            self._run_spellcheck()
        except Exception:
            pass

    # --- Per-session draft preservation & active-session prompt history ---

    def _stash_session_draft(self, session_name: str) -> None:
        if not session_name or not hasattr(self, "prompt_text"):
            return
        self._clear_ghost_text()
        try:
            txt = self.prompt_text.get("1.0", "end-1c")
        except Exception:
            return
        if txt:
            self._session_drafts[session_name] = txt
        else:
            self._session_drafts.pop(session_name, None)

    def _restore_session_draft(self, session_name: str) -> None:
        if not hasattr(self, "prompt_text"):
            return
        self._hist_idx = None
        self._hist_draft_backup = ""
        draft = self._session_drafts.get(session_name, "")
        try:
            self.prompt_text.delete("1.0", "end")
            if draft:
                self.prompt_text.insert("1.0", draft)
            self.prompt_text.edit_reset()
            self.prompt_text.mark_set("insert", "end-1c")
            self.prompt_text.see("insert")
            if self.vim_mode_var.get():
                self._set_vim_mode("insert", announce=False)
            self._schedule_spellcheck(delay_ms=60)
        except Exception:
            pass

    def _clear_prompt_after_send(self, session_name: str | None = None) -> None:
        self._clear_ghost_text()
        sess = session_name if session_name is not None else self.session_var.get()
        if sess:
            self._session_drafts.pop(sess, None)
        self._hist_idx = None
        self._hist_draft_backup = ""
        try:
            self.prompt_text.delete("1.0", "end")
            self.prompt_text.edit_reset()
            self.prompt_text.mark_set("insert", "1.0")
            self.prompt_text.see("1.0")
            self.prompt_text.tag_remove("spell_error", "1.0", "end")
        except Exception:
            pass
        if self.vim_mode_var.get():
            self._set_vim_mode("insert", announce=False)

    def _get_session_prompt_history(self, session_name: str | None = None) -> list[str]:
        """Return chronological list of sent prompts for the active session (persisted in ~/.ollama_gui.json)."""
        sess = session_name if session_name is not None else self.session_var.get()
        if not sess:
            return []
        hist = self._session_prompt_history.get(sess)
        if hist is None:
            hist = []
            # Seed from existing multi-turn chat messages + any direct ComfyUI transcript turns
            for m in self.session_messages.get(sess, []):
                if m.get("role") == "user":
                    body = str(m.get("content") or "").strip()
                    if body and (not hist or hist[-1] != body):
                        hist.append(body)
            tr = self.sessions.get(sess, "")
            if tr:
                for mm in re.finditer(r"\[model:\s*ComfyUI[^\n]*\]\n((?:>[^\n]*(?:\n|$))+)", tr):
                    lines = [re.sub(r"^>\s?", "", ln) for ln in mm.group(1).splitlines()]
                    body = "\n".join(lines).strip()
                    if body and (not hist or hist[-1] != body):
                        hist.append(body)
            if len(hist) > 200:
                hist = hist[-200:]
            self._session_prompt_history[sess] = hist
        return hist

    def _record_session_prompt(self, session_name: str, prompt_text: str) -> None:
        clean = prompt_text.strip()
        if not session_name or not clean:
            return
        hist = self._get_session_prompt_history(session_name)
        if not hist or hist[-1] != clean:
            hist.append(clean)
            if len(hist) > 200:
                del hist[:-200]
            self._dirty_sessions.add(session_name)
            self._schedule_save_config()

    def _set_prompt_content(self, text: str) -> None:
        self._clear_ghost_text()
        self.prompt_text.edit_separator()
        self.prompt_text.delete("1.0", "end")
        if text:
            self.prompt_text.insert("1.0", text)
        self.prompt_text.edit_separator()
        self.prompt_text.mark_set("insert", "end-1c")
        self.prompt_text.see("insert")
        self._schedule_spellcheck(delay_ms=60)

    def _history_step(self, delta: int, force: bool = False) -> str | None:
        """Step through active session's sent prompts (delta=-1 older, +1 newer)."""
        # Ultra-fast early exit on plain Up/Down inside multi-line text so arrow movement has zero overhead!
        if not force and self._hist_idx is None:
            if delta > 0:
                return None
            try:
                line_no = int(self.prompt_text.index("insert").split(".")[0])
                if line_no > 1:
                    return None
                end_line = int(self.prompt_text.index("end-1c").split(".")[0])
                if end_line > 1:
                    return None
            except Exception:
                pass
        hist = self._get_session_prompt_history()
        if not hist:
            if force:
                self.status_var.set("No prompt history yet in this session")
                return "break"
            return None
        cur_txt = self._get_prompt_text_clean()
        if delta < 0:
            if self._hist_idx is None:
                self._hist_draft_backup = cur_txt
                self._hist_idx = len(hist) - 1
            elif self._hist_idx > 0:
                self._hist_idx -= 1
            else:
                return "break"
            self._set_prompt_content(hist[self._hist_idx])
            return "break"
        # delta > 0: step forward toward newer prompts / saved draft
        if self._hist_idx is None:
            return "break" if force else None
        if not force:
            try:
                cur_line = int(self.prompt_text.index("insert").split(".")[0])
                end_line = int(self.prompt_text.index("end-1c").split(".")[0])
            except Exception:
                cur_line, end_line = 1, 1
            if cur_line < end_line:
                return None
        if self._hist_idx < len(hist) - 1:
            self._hist_idx += 1
            self._set_prompt_content(hist[self._hist_idx])
        else:
            self._hist_idx = None
            self._set_prompt_content(self._hist_draft_backup)
            self._hist_draft_backup = ""
        return "break"

    def _on_prompt_up_key(self, _e: tk.Event) -> str | None:
        if self._slash_popup is not None:
            return self._move_slash_selection(-1)
        if self._ac_popup is not None:
            return self._move_ac_selection(-1)
        if self.vim_mode_var.get() and self._vim_mode != "insert":
            return self._vim_move_cursor("k")
        return self._history_step(-1, force=False)

    def _on_prompt_down_key(self, _e: tk.Event) -> str | None:
        if self._slash_popup is not None:
            return self._move_slash_selection(1)
        if self._ac_popup is not None:
            return self._move_ac_selection(1)
        if self.vim_mode_var.get() and self._vim_mode != "insert":
            return self._vim_move_cursor("j")
        return self._history_step(1, force=False)

    # --- Word Autocomplete Popup (Tab / click to accept; Ctrl+Space manual; never hijacks Enter) ---

    def _close_ac_popup(self) -> bool:
        if self._ac_after_id is not None:
            try:
                self.after_cancel(self._ac_after_id)
            except Exception:
                pass
            self._ac_after_id = None
        was_open = self._ac_popup is not None
        if self._ac_popup is not None:
            try:
                self._ac_popup.destroy()
            except Exception:
                pass
        self._ac_popup = None
        self._ac_listbox = None
        self._ac_items = []
        self._ac_span = None
        return was_open

    def _active_session_vocab(self) -> set[str]:
        """Collect distinctive words from active session's prompts & drafted prompt cards (cached O(1))."""
        sess = self.session_var.get()
        if not sess:
            return set()
        tr = self.sessions.get(sess, "")
        hist = self._get_session_prompt_history(sess)
        cache = self._session_vocab_cache
        if cache is not None and cache[0] == sess and cache[1] == len(tr) and cache[2] == len(hist):
            return cache[3]
        vocab: set[str] = set()
        tok_re = re.compile(r"[A-Za-z][A-Za-z0-9_-]{3,}")
        for p in hist[-30:]:
            for m in tok_re.finditer(p):
                vocab.add(m.group(0))
        # Only scan the tail of long transcripts so vocab refresh stays <1ms even on 500KB chats
        tail_tr = tr[-40000:] if len(tr) > 40000 else tr
        for c in _extract_prompt_cards(tail_tr)[-10:]:
            for m in tok_re.finditer(c):
                vocab.add(m.group(0))
        self._session_vocab_cache = (sess, len(tr), len(hist), vocab)
        return vocab

    def _ac_prefix_at_cursor(self) -> tuple[str, str, str] | None:
        """If cursor sits right at the end of a partial word, return (prefix, start_idx, end_idx)."""
        t = self.prompt_text
        try:
            ins = t.index("insert")
            line_no = ins.split(".")[0]
            line_before = t.get(f"{line_no}.0", ins)
            char_after = t.get(ins, f"{ins}+1c")
        except Exception:
            return None
        # Don't complete mid-word when cursor is before more letters
        if char_after and (char_after.isalnum() or char_after in ("_", "'")):
            return None
        # Don't trigger inside /slash commands on line 1
        if line_no == "1" and line_before.lstrip().startswith("/") and " " not in line_before.lstrip():
            return None
        # Don't trigger inside URLs
        if _SPELL_URL_RE.search(line_before.split()[-1]) if line_before.split() else False:
            return None
        m = re.search(r"([A-Za-z][A-Za-z_'-]*)$", line_before)
        if not m:
            return None
        prefix = m.group(1)
        start_col = m.start(1)
        return prefix, f"{line_no}.{start_col}", ins

    # --- Fish-Style Inline Ghost Autocomplete (Tab / Right to accept) + On-Demand Ctrl+Space Menu ---

    def _get_prompt_text_clean(self) -> str:
        """Return Prompt text with any temporary inline `ac_ghost` suffix stripped."""
        t = self.prompt_text
        raw = t.get("1.0", "end-1c")
        try:
            ranges = t.tag_ranges("ac_ghost")
        except Exception:
            ranges = ()
        if not ranges:
            return raw
        parts: list[str] = []
        pos = "1.0"
        for i in range(0, len(ranges), 2):
            st, en = str(ranges[i]), str(ranges[i + 1])
            parts.append(t.get(pos, st))
            pos = en
        parts.append(t.get(pos, "end-1c"))
        return "".join(parts)

    def _clear_ghost_text(self) -> bool:
        """Remove inline ghost suggestion without touching the Undo stack or cursor position."""
        if self._ac_after_id is not None:
            try:
                self.after_cancel(self._ac_after_id)
            except Exception:
                pass
            self._ac_after_id = None
        had_ghost = bool(self._ghost_suffix)
        self._ghost_suffix = ""
        self._ghost_word_start = ""
        self._ghost_full_word = ""
        if not hasattr(self, "prompt_text"):
            return had_ghost
        t = self.prompt_text
        try:
            ranges = t.tag_ranges("ac_ghost")
            if not ranges:
                return had_ghost
            had_ghost = True
            prev_undo = bool(int(t.cget("undo")))
            if prev_undo:
                t.configure(undo=False)
            try:
                for i in range(len(ranges) - 2, -1, -2):
                    t.delete(ranges[i], ranges[i + 1])
            finally:
                if prev_undo:
                    t.configure(undo=True)
        except Exception:
            pass
        return had_ghost

    def _accept_ghost_text(self) -> None:
        if not self._ghost_suffix:
            return
        full_word = self._ghost_full_word
        word_start = self._ghost_word_start
        suffix = self._ghost_suffix
        self._clear_ghost_text()
        t = self.prompt_text
        try:
            ins = t.index("insert")
            t.edit_separator()
            if word_start and full_word:
                t.delete(word_start, ins)
                t.insert(word_start, full_word)
                t.mark_set("insert", f"{word_start}+{len(full_word)}c")
            else:
                t.insert(ins, suffix)
                t.mark_set("insert", f"{ins}+{len(suffix)}c")
            t.edit_separator()
            t.see("insert")
            self._schedule_spellcheck(delay_ms=60)
            self._update_vim_bar()
        except Exception:
            pass

    def _schedule_ghost_autocomplete(self, delay_ms: int = 85) -> None:
        if self._ac_after_id is not None:
            try:
                self.after_cancel(self._ac_after_id)
            except Exception:
                pass
            self._ac_after_id = None
        self._ac_after_id = self.after(delay_ms, self._update_ghost_autocomplete)

    def _update_ghost_autocomplete(self) -> None:
        self._ac_after_id = None
        self._clear_ghost_text()
        if not self.spellcheck_var.get():
            return
        if self._slash_popup is not None or self._hist_popup is not None or self._prompt_context_menu is not None or self._ac_popup is not None:
            return
        if self.vim_mode_var.get() and self._vim_mode != "insert":
            return
        if self.focus_get() is not self.prompt_text:
            return
        t = self.prompt_text
        try:
            if t.tag_ranges("sel"):
                return
            ins = t.index("insert")
            char_after = t.get(ins, f"{ins}+1c")
        except Exception:
            return
        # Only render inline ghost text at end-of-line so existing text never shifts rightward!
        if char_after not in ("", "\n"):
            return

        # 1. True Fish-shell history continuation: if current single-line input (3+ chars) prefixes a recent session prompt
        raw_clean = self._get_prompt_text_clean()
        if len(raw_clean) >= 3 and "\n" not in raw_clean and ins == t.index("end-1c"):
            low_raw = raw_clean.lower()
            hist = self._get_session_prompt_history()
            for prev_p in reversed(hist[-60:]):
                if "\n" in prev_p:
                    first_ln = prev_p.splitlines()[0]
                else:
                    first_ln = prev_p
                if len(first_ln) > len(raw_clean) and first_ln.lower().startswith(low_raw):
                    suffix = first_ln[len(raw_clean) :]
                    if suffix:
                        try:
                            prev_undo = bool(int(t.cget("undo")))
                            if prev_undo:
                                t.configure(undo=False)
                            try:
                                t.insert(ins, suffix, ("ac_ghost",))
                                t.mark_set("insert", ins)
                            finally:
                                if prev_undo:
                                    t.configure(undo=True)
                            self._ghost_suffix = suffix
                            self._ghost_word_start = "1.0"
                            self._ghost_full_word = raw_clean + suffix
                            return
                        except Exception:
                            self._clear_ghost_text()
                            return

        # 2. Inline word completion (2+ chars for active-session vocab, 3+ chars for Hunspell dict excluding tiny stop words)
        found = self._ac_prefix_at_cursor()
        if found is None:
            return
        prefix, start_idx, end_idx = found
        if len(prefix) < 2:
            return
        _tiny_stop = {
            "the", "and", "for", "are", "but", "not", "you", "all", "can", "had",
            "her", "was", "one", "our", "out", "has", "his", "how", "its", "may",
            "new", "now", "old", "see", "two", "way", "who", "did", "get", "let",
            "put", "say", "she", "too", "use", "with", "that", "this", "from",
        }
        items = self._spell_checker.complete_prefix(
            prefix,
            session_words=self._active_session_vocab(),
            limit=4,
        )
        if not items:
            return
        chosen: str | None = None
        low_p = prefix.lower()
        for word, kind in items:
            if kind == "fix":
                continue
            if not word.lower().startswith(low_p) or len(word) <= len(prefix):
                continue
            if kind == "session" or (len(prefix) >= 3 and low_p not in _tiny_stop):
                chosen = word
                break
        if not chosen:
            return
        suffix = chosen[len(prefix) :]
        if not suffix:
            return
        try:
            prev_undo = bool(int(t.cget("undo")))
            if prev_undo:
                t.configure(undo=False)
            try:
                t.insert(end_idx, suffix, ("ac_ghost",))
                t.mark_set("insert", end_idx)
            finally:
                if prev_undo:
                    t.configure(undo=True)
            self._ghost_suffix = suffix
            self._ghost_word_start = start_idx
            self._ghost_full_word = chosen
        except Exception:
            self._clear_ghost_text()

    def _on_prompt_ac_trigger(self, _e: tk.Event | None = None) -> str:
        self._ac_just_triggered_ts = time.monotonic()
        self._clear_ghost_text()
        self._update_autocomplete(min_len=1, manual=True)
        return "break"

    def _update_autocomplete(self, *, min_len: int = 3, manual: bool = False) -> None:
        self._ac_after_id = None
        if self._slash_popup is not None or self._hist_popup is not None or self._prompt_context_menu is not None:
            self._close_ac_popup()
            return
        if not manual and not self.spellcheck_var.get():
            self._close_ac_popup()
            return
        if self.vim_mode_var.get() and self._vim_mode != "insert":
            self._close_ac_popup()
            return
        found = self._ac_prefix_at_cursor()
        if found is None:
            self._close_ac_popup()
            return
        prefix, start_idx, end_idx = found
        if len(prefix) < min_len:
            self._close_ac_popup()
            return
        items = self._spell_checker.complete_prefix(
            prefix,
            session_words=self._active_session_vocab(),
            limit=6,
        )
        if not items:
            self._close_ac_popup()
            return
        self._ac_span = (start_idx, end_idx)
        self._show_ac_popup(items, start_idx)

    def _show_ac_popup(self, items: list[tuple[str, str]], anchor_idx: str) -> None:
        self._ac_items = list(items)
        panel = self._theme["panel"]
        text = self._theme["text"]
        accent = self._theme["accent"]
        dark_fg = self._computed_colors["dark_fg"]
        border = self._computed_colors["border_subtle"]
        small_sz = max(MIN_FONT_SIZE, self._font_size - 1)

        if self._ac_popup is None or self._ac_listbox is None:
            popup = tk.Frame(
                self.body_host,
                bg=border,
                bd=1,
                relief="flat",
                highlightthickness=1,
                highlightbackground=accent,
            )
            lb = tk.Listbox(
                popup,
                bg=panel,
                fg=text,
                selectbackground=accent,
                selectforeground=dark_fg,
                activestyle="none",
                relief="flat",
                bd=0,
                highlightthickness=0,
                exportselection=False,
                font=("monospace", small_sz),
            )
            lb.pack(fill="both", expand=True, padx=1, pady=1)
            lb.bind("<ButtonRelease-1>", lambda _e: self._accept_ac_selection())
            self._ac_popup = popup
            self._ac_listbox = lb

        lb = self._ac_listbox
        lb.configure(font=("monospace", small_sz))
        lb.delete(0, "end")
        formatted: list[str] = []
        for word, kind in items:
            if kind == "fix":
                row = f" ✓ {word} "
            elif kind == "session":
                row = f" ✦ {word} "
            else:
                row = f"   {word} "
            formatted.append(row)
            lb.insert("end", row)
        lb.configure(height=len(items))
        lb.selection_clear(0, "end")
        lb.selection_set(0)
        lb.activate(0)

        try:
            bbox = self.prompt_text.bbox(anchor_idx) or self.prompt_text.bbox("insert")
            pt_x = self.prompt_text.winfo_x()
            pt_y = self.prompt_text.winfo_y()
            bx = bbox[0] if bbox else 8
            by = bbox[1] if bbox else 4
            try:
                mono_fnt = tkfont.Font(root=self, family="monospace", size=small_sz)
                max_w = max((mono_fnt.measure(s) for s in formatted), default=140) + 22
                line_h = max(19, int(mono_fnt.metrics("linespace")) + 3)
            except Exception:
                max_w = max((len(s) for s in formatted), default=14) * max(8, small_sz) + 22
                line_h = max(19, int(small_sz * 2.2))
            host_w = self.body_host.winfo_width()
            pw = min(max(150, max_w), max(180, self.prompt_text.winfo_width()))
            ph = len(items) * line_h + 6
            px = pt_x + bx
            if host_w > 1 and px + pw > host_w - 6:
                px = max(4, host_w - pw - 6)
            pop_y = max(ph + 4, pt_y + by - 2)
            self._ac_popup.place(x=px, y=pop_y, width=pw, height=ph, anchor="sw")
            self._ac_popup.lift()
        except Exception:
            pass

    def _move_ac_selection(self, delta: int) -> str:
        if self._ac_listbox is None or not self._ac_items:
            return ""
        sel = self._ac_listbox.curselection()
        idx = int(sel[0]) if sel else 0
        nxt = (idx + delta) % len(self._ac_items)
        self._ac_listbox.selection_clear(0, "end")
        self._ac_listbox.selection_set(nxt)
        self._ac_listbox.activate(nxt)
        self._ac_listbox.see(nxt)
        return "break"

    def _accept_ac_selection(self) -> None:
        if self._ac_listbox is None or not self._ac_items or self._ac_span is None:
            self._close_ac_popup()
            return
        sel = self._ac_listbox.curselection()
        idx = int(sel[0]) if sel else 0
        idx = max(0, min(len(self._ac_items) - 1, idx))
        chosen_word = self._ac_items[idx][0]
        start_idx, end_idx = self._ac_span
        self._close_ac_popup()
        try:
            self.prompt_text.edit_separator()
            self.prompt_text.delete(start_idx, end_idx)
            self.prompt_text.insert(start_idx, chosen_word)
            self.prompt_text.edit_separator()
            self.prompt_text.mark_set("insert", f"{start_idx}+{len(chosen_word)}c")
            self.prompt_text.focus_set()
            self._schedule_spellcheck(delay_ms=60)
            self._update_vim_bar()
        except Exception:
            pass

    # --- Ctrl+R Reverse Prompt History Lookup (active session, Hyprland-safe in-window popup) ---

    def _on_history_search_shortcut(self, _e: tk.Event | None = None) -> str:
        self._open_history_popup()
        return "break"

    def _close_history_popup(self) -> bool:
        was_open = self._hist_popup is not None
        if self._hist_popup is not None:
            try:
                self._hist_popup.destroy()
            except Exception:
                pass
        self._hist_popup = None
        self._hist_entry = None
        self._hist_listbox = None
        self._hist_matches = []
        return was_open

    def _open_history_popup(self) -> str:
        # Pressing Ctrl+R while already open advances to the next older match (bash/fish style)
        if self._hist_popup is not None and self._hist_listbox is not None:
            self._move_history_selection(1)
            return "break"
        self._close_slash_popup()
        self._close_ac_popup()
        ThemedDropdown.close_any()
        hist = self._get_session_prompt_history()
        if not hist:
            self.status_var.set("No prompt history yet in this session")
            return "break"

        panel = self._theme["panel"]
        text = self._theme["text"]
        accent = self._theme["accent"]
        dark_fg = self._computed_colors["dark_fg"]
        border = self._computed_colors["border_subtle"]
        small_sz = max(MIN_FONT_SIZE, self._font_size - 1)
        sess = self.session_var.get()

        popup = tk.Frame(
            self.body_host,
            bg=border,
            bd=1,
            relief="flat",
            highlightthickness=1,
            highlightbackground=accent,
        )
        hdr = tk.Frame(popup, bg=self._computed_colors["code_bg"])
        hdr.pack(fill="x", padx=1, pady=(1, 0))
        tk.Label(
            hdr,
            text=f" \uf1da  History ({sess}):",
            bg=self._computed_colors["code_bg"],
            fg=accent,
            font=("monospace", small_sz, "bold"),
        ).pack(side="left", padx=(2, 4), pady=3)

        query_var = tk.StringVar(value="")
        entry = tk.Entry(
            hdr,
            textvariable=query_var,
            bg=panel,
            fg=text,
            insertbackground=accent,
            selectbackground=accent,
            selectforeground=dark_fg,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=border,
            highlightcolor=accent,
            font=("monospace", small_sz),
        )
        entry.pack(side="left", fill="x", expand=True, padx=(0, 6), pady=3)

        lb = tk.Listbox(
            popup,
            bg=panel,
            fg=text,
            selectbackground=accent,
            selectforeground=dark_fg,
            activestyle="none",
            relief="flat",
            bd=0,
            highlightthickness=0,
            exportselection=False,
            font=("monospace", small_sz),
        )
        lb.pack(fill="both", expand=True, padx=1, pady=(1, 1))

        self._hist_popup = popup
        self._hist_entry = entry
        self._hist_listbox = lb

        entry.bind("<KeyRelease>", lambda _e: self._update_history_popup_matches(query_var.get()))
        entry.bind("<Down>", lambda _e: (self._move_history_selection(1), "break")[1])
        entry.bind("<Up>", lambda _e: (self._move_history_selection(-1), "break")[1])
        entry.bind("<Control-n>", lambda _e: (self._move_history_selection(1), "break")[1])
        entry.bind("<Control-p>", lambda _e: (self._move_history_selection(-1), "break")[1])
        entry.bind("<Control-r>", lambda _e: (self._move_history_selection(1), "break")[1])
        entry.bind("<Control-R>", lambda _e: (self._move_history_selection(1), "break")[1])
        entry.bind("<Return>", lambda _e: (self._accept_history_selection(), "break")[1])
        entry.bind("<KP_Enter>", lambda _e: (self._accept_history_selection(), "break")[1])
        entry.bind("<Escape>", lambda _e: (self._close_history_popup(), self.prompt_text.focus_set(), "break")[2])
        lb.bind("<ButtonRelease-1>", lambda _e: self._accept_history_selection())
        lb.bind("<Escape>", lambda _e: (self._close_history_popup(), self.prompt_text.focus_set(), "break")[2])

        self._update_history_popup_matches("")
        entry.focus_set()
        return "break"

    def _update_history_popup_matches(self, query: str) -> None:
        if self._hist_popup is None or self._hist_listbox is None:
            return
        hist = self._get_session_prompt_history()
        tokens = [tok.lower() for tok in query.strip().split() if tok]
        # Most recent first, deduplicated so newest occurrence wins
        seen: set[str] = set()
        matches: list[str] = []
        for item in reversed(hist):
            if item in seen:
                continue
            low = item.lower()
            if all(tok in low for tok in tokens):
                seen.add(item)
                matches.append(item)
                if len(matches) >= 60:
                    break
        self._hist_matches = matches
        lb = self._hist_listbox
        lb.delete(0, "end")
        if matches:
            for item in matches:
                flat = " ↵ ".join(ln.strip() for ln in item.splitlines() if ln.strip())
                if len(flat) > 120:
                    flat = flat[:117].rstrip() + "…"
                lb.insert("end", f" {flat}")
            lb.selection_clear(0, "end")
            lb.selection_set(0)
            lb.activate(0)
        else:
            lb.insert("end", " (no matching prompts in this session)")

        small_sz = max(MIN_FONT_SIZE, self._font_size - 1)
        try:
            px = self.prompt_text.winfo_x()
            py = self.prompt_text.winfo_y()
            host_w = self.body_host.winfo_width()
            avail_w = max(320, host_w - px - 4) if host_w > 1 else max(460, self.prompt_text.winfo_width())
            pw = min(avail_w, max(460, self.prompt_text.winfo_width()))
            try:
                mono_fnt = tkfont.Font(root=self, family="monospace", size=small_sz)
                line_h = max(20, int(mono_fnt.metrics("linespace")) + 4)
            except Exception:
                line_h = max(20, int(small_sz * 2.4))
            rows = max(1, min(10, len(matches) if matches else 1))
            hdr_h = max(28, line_h + 8)
            ph = hdr_h + rows * line_h + 10
            pop_y = max(4, py - 4)
            self._hist_popup.place(x=px, y=pop_y, width=pw, height=ph, anchor="sw")
            self._hist_popup.lift()
        except Exception:
            pass

    def _move_history_selection(self, delta: int) -> None:
        if self._hist_listbox is None or not self._hist_matches:
            return
        sel = self._hist_listbox.curselection()
        idx = int(sel[0]) if sel else 0
        nxt = (idx + delta) % len(self._hist_matches)
        self._hist_listbox.selection_clear(0, "end")
        self._hist_listbox.selection_set(nxt)
        self._hist_listbox.activate(nxt)
        self._hist_listbox.see(nxt)

    def _accept_history_selection(self) -> None:
        if self._hist_listbox is None or not self._hist_matches:
            self._close_history_popup()
            self.prompt_text.focus_set()
            return
        sel = self._hist_listbox.curselection()
        idx = int(sel[0]) if sel else 0
        idx = max(0, min(len(self._hist_matches) - 1, idx))
        chosen = self._hist_matches[idx]
        self._close_history_popup()
        self._hist_idx = None
        self._set_prompt_content(chosen)
        self.prompt_text.focus_set()
        self.status_var.set("\uf1da  Loaded prompt from history")

    # --- Standard Prompt Editing (Word Delete, Undo/Redo, Safe Copy/Paste, Right-Click Menu) ---

    def _on_prompt_ctrl_backspace(self, _e: tk.Event) -> str | None:
        if int(getattr(_e, "state", 0) or 0) & 0x1:
            return None
        self._clear_ghost_text()
        try:
            if self.prompt_text.tag_ranges("sel"):
                self.prompt_text.edit_separator()
                self.prompt_text.delete("sel.first", "sel.last")
                self.prompt_text.edit_separator()
                return "break"
            pos = self.prompt_text.index("insert")
            before = self.prompt_text.get("1.0", pos)
            if not before:
                return "break"
            m = re.search(r"(?:\s+|[^\w\s]+|\w+)\s*$", before)
            del_len = len(m.group(0)) if m else 1
            self.prompt_text.edit_separator()
            self.prompt_text.delete(f"{pos}-{del_len}c", pos)
            self.prompt_text.edit_separator()
            self._schedule_spellcheck()
        except Exception:
            pass
        return "break"

    def _on_prompt_ctrl_delete(self, _e: tk.Event) -> str | None:
        if int(getattr(_e, "state", 0) or 0) & 0x1:
            return None
        self._clear_ghost_text()
        try:
            if self.prompt_text.tag_ranges("sel"):
                self.prompt_text.edit_separator()
                self.prompt_text.delete("sel.first", "sel.last")
                self.prompt_text.edit_separator()
                return "break"
            pos = self.prompt_text.index("insert")
            after = self.prompt_text.get(pos, "end-1c")
            if not after:
                return "break"
            m = re.match(r"^(?:\s+|\w+|[^\w\s]+)", after)
            del_len = len(m.group(0)) if m else 1
            self.prompt_text.edit_separator()
            self.prompt_text.delete(pos, f"{pos}+{del_len}c")
            self.prompt_text.edit_separator()
            self._schedule_spellcheck()
        except Exception:
            pass
        return "break"

    def _on_prompt_undo(self, _e: tk.Event | None = None) -> str | None:
        if _e is not None and (int(getattr(_e, "state", 0) or 0) & 0x1):
            return None
        self._clear_ghost_text()
        try:
            self.prompt_text.edit_undo()
            self._schedule_spellcheck()
        except tk.TclError:
            pass
        return "break"

    def _on_prompt_redo(self, _e: tk.Event | None = None) -> str:
        self._clear_ghost_text()
        try:
            self.prompt_text.edit_redo()
            self._schedule_spellcheck()
        except tk.TclError:
            pass
        return "break"

    def _on_prompt_copy(self, _e: tk.Event | None = None) -> str | None:
        if _e is not None and (int(getattr(_e, "state", 0) or 0) & 0x1):
            return None
        try:
            if self.prompt_text.tag_ranges("sel"):
                txt = self.prompt_text.get("sel.first", "sel.last")
                if txt:
                    self._write_clipboard(txt)
                    self.status_var.set(f"\uf0c5  Copied ({len(txt)} chars)")
        except Exception:
            pass
        return "break"

    def _on_prompt_cut(self, _e: tk.Event | None = None) -> str | None:
        if _e is not None and (int(getattr(_e, "state", 0) or 0) & 0x1):
            return None
        try:
            if self.prompt_text.tag_ranges("sel"):
                txt = self.prompt_text.get("sel.first", "sel.last")
                if txt:
                    self._write_clipboard(txt)
                self.prompt_text.edit_separator()
                self.prompt_text.delete("sel.first", "sel.last")
                self.prompt_text.edit_separator()
                self._schedule_spellcheck()
        except Exception:
            pass
        return "break"

    def _read_clipboard_text(self) -> str:
        try:
            return str(self.clipboard_get())
        except Exception:
            return ""

    def _on_prompt_paste(self, _e: tk.Event | None = None) -> str:
        self._clear_ghost_text()
        clip = self._read_clipboard_text()
        if not clip:
            return "break"
        try:
            self.prompt_text.edit_separator()
            if self.prompt_text.tag_ranges("sel"):
                self.prompt_text.delete("sel.first", "sel.last")
            self.prompt_text.insert("insert", clip)
            self.prompt_text.edit_separator()
            self.prompt_text.see("insert")
            self._schedule_spellcheck()
        except Exception:
            pass
        return "break"

    def _on_prompt_select_all(self, _e: tk.Event | None = None) -> str | None:
        if _e is not None and (int(getattr(_e, "state", 0) or 0) & 0x1):
            return None
        self._clear_ghost_text()
        try:
            self.prompt_text.tag_add("sel", "1.0", "end-1c")
            self.prompt_text.mark_set("insert", "end-1c")
        except Exception:
            pass
        return "break"

    def _on_clear_prompt_shortcut(self, _e: tk.Event | None = None) -> str:
        """Clear Prompt text (undoable via Ctrl+Z) and focus Prompt."""
        self._close_slash_popup()
        self._close_ac_popup()
        self._close_history_popup()
        self._close_prompt_context_menu()
        self._clear_ghost_text()
        if self._editing_workspace_file is not None:
            self._close_workspace_file_editor(force=True, announce=True)
            return "break"
        self._hist_idx = None
        self._hist_draft_backup = ""
        sess = self.session_var.get()
        if sess:
            self._session_drafts.pop(sess, None)
        prev_txt = self.prompt_text.get("1.0", "end-1c")
        if prev_txt:
            if sess and prev_txt.strip():
                self._record_session_prompt(sess, prev_txt)
            self._set_prompt_content("")
            if self.vim_mode_var.get():
                self._vim_msg = "Cleared prompt (u or ↑ to restore)"
                self._update_vim_bar()
            else:
                self.status_var.set("Cleared prompt (Ctrl+Z or ↑ to restore)")
        self.prompt_text.focus_set()
        return "break"

    def _close_prompt_context_menu(self) -> bool:
        was_open = self._prompt_context_menu is not None
        if self._prompt_ctx_outside_b1 is not None:
            try:
                self.unbind("<ButtonPress-1>", self._prompt_ctx_outside_b1)
            except Exception:
                pass
            self._prompt_ctx_outside_b1 = None
        if self._prompt_ctx_outside_b3 is not None:
            try:
                self.unbind("<ButtonPress-3>", self._prompt_ctx_outside_b3)
            except Exception:
                pass
            self._prompt_ctx_outside_b3 = None
        if self._prompt_ctx_focusout_id is not None:
            try:
                self.unbind("<FocusOut>", self._prompt_ctx_focusout_id)
            except Exception:
                pass
            self._prompt_ctx_focusout_id = None
        if self._prompt_context_menu is not None:
            try:
                self._prompt_context_menu.destroy()
            except Exception:
                pass
            self._prompt_context_menu = None
        return was_open

    def _on_prompt_context_menu(self, event: tk.Event) -> str:
        self._clear_ghost_text()
        self._close_slash_popup()
        self._close_ac_popup()
        self._close_history_popup()
        self._close_prompt_context_menu()
        ThemedDropdown.close_any()

        panel = self._theme["panel"]
        text = self._theme["text"]
        accent = self._theme["accent"]
        dark_fg = self._computed_colors["dark_fg"]
        muted = self._theme["muted"]
        border = self._computed_colors["border_subtle"]
        menu_font = ("sans-serif", max(MIN_FONT_SIZE, self._font_size - 1))
        menu_bold = ("sans-serif", max(MIN_FONT_SIZE, self._font_size - 1), "bold")

        popup = tk.Frame(
            self,
            bg=panel,
            bd=0,
            highlightthickness=1,
            highlightbackground=accent,
        )
        self._prompt_context_menu = popup

        def _add_sep() -> None:
            tk.Frame(popup, bg=border, height=1).pack(fill="x", padx=6, pady=3)

        def _add_item(label: str, cmd: object | None, *, enabled: bool = True, bold: bool = False) -> None:
            fg_col = (accent if bold else text) if enabled else muted
            row = tk.Label(
                popup,
                text=label,
                bg=panel,
                fg=fg_col,
                anchor="w",
                padx=12,
                pady=4,
                font=menu_bold if bold else menu_font,
                cursor="hand2" if enabled else "",
            )
            row.pack(fill="x")
            if enabled and callable(cmd):
                row.bind("<Enter>", lambda _e, r=row: r.configure(bg=accent, fg=dark_fg))
                row.bind("<Leave>", lambda _e, r=row, c=fg_col: r.configure(bg=panel, fg=c))

                def _fire(_e: tk.Event, fn=cmd) -> str:
                    self._close_prompt_context_menu()
                    fn()
                    return "break"

                row.bind("<ButtonRelease-1>", _fire)

        # Spellcheck suggestions if right-clicked on a misspelled word
        try:
            click_idx = self.prompt_text.index(f"@{event.x},{event.y}")
        except Exception:
            click_idx = "insert"
        bad = self._spell_word_at_index(click_idx) if self.spellcheck_var.get() else None
        if bad is not None:
            word, st, en = bad
            sugs = self._spell_checker.check_words([word]).get(word) or ()
            if sugs:
                for sug in sugs[:6]:
                    _add_item(
                        f"✓  {sug}",
                        lambda s=st, e=en, r=sug: self._replace_spell_word(s, e, r),
                        bold=True,
                    )
            else:
                _add_item("(No spelling suggestions)", None, enabled=False)
            _add_item(
                f'Add "{word}" to dictionary',
                lambda w=word: (
                    self._spell_checker.add_personal_word(w),
                    self._run_spellcheck(),
                    self.status_var.set(f'\ueb7e  Added "{w}" to personal dictionary'),
                ),
            )
            _add_item(
                f'Ignore "{word}"',
                lambda w=word: (
                    self._spell_checker.ignore_word(w),
                    self._run_spellcheck(),
                ),
            )
            _add_sep()

        has_sel = bool(self.prompt_text.tag_ranges("sel"))
        has_text = bool(self.prompt_text.get("1.0", "end-1c"))
        _add_item("Undo", self._on_prompt_undo)
        _add_item("Redo", self._on_prompt_redo)
        _add_sep()
        _add_item("Cut", self._on_prompt_cut, enabled=has_sel)
        _add_item("Copy", self._on_prompt_copy, enabled=has_sel)
        _add_item("Paste", self._on_prompt_paste)
        _add_item("Select All", self._on_prompt_select_all, enabled=has_text)
        _add_item(
            "Clear Prompt  (Ctrl+L)",
            self._on_clear_prompt_shortcut,
            enabled=has_text,
        )

        popup.update_idletasks()
        pw = max(165, popup.winfo_reqwidth() + 8)
        ph = popup.winfo_reqheight() + 4
        win_w = max(self.winfo_width(), 200)
        win_h = max(self.winfo_height(), 200)
        rel_x = event.x_root - self.winfo_rootx()
        rel_y = event.y_root - self.winfo_rooty()
        x = max(6, min(rel_x, win_w - pw - 6))
        y = rel_y if (rel_y + ph <= win_h - 6) else max(6, rel_y - ph)
        popup.place(x=x, y=y, width=pw, height=ph)
        popup.lift()

        def _is_inside_menu(w: tk.Misc | None) -> bool:
            cur = w
            while cur is not None:
                if cur is popup:
                    return True
                cur = getattr(cur, "master", None)
            return False

        def _on_outside_click(ev: tk.Event) -> None:
            if not _is_inside_menu(ev.widget):
                self._close_prompt_context_menu()

        def _on_win_focusout(ev: tk.Event) -> None:
            if ev.widget is self:
                self._close_prompt_context_menu()

        self._prompt_ctx_outside_b1 = self.bind("<ButtonPress-1>", _on_outside_click, add="+")
        self._prompt_ctx_outside_b3 = self.bind("<ButtonPress-3>", _on_outside_click, add="+")
        self._prompt_ctx_focusout_id = self.bind("<FocusOut>", _on_win_focusout, add="+")
        return "break"

    # --- Lightweight Vim Mode (INSERT / NORMAL / VISUAL / VISUAL_LINE + `:` Ex commands) ---

    def _toggle_vim_mode(self) -> None:
        new_val = not self.vim_mode_var.get()
        self.vim_mode_var.set(new_val)
        self._vim_pending = ""
        self._vim_msg = ""
        if self._vim_cmd_active:
            self._vim_close_cmdline(refocus=False)
        if new_val:
            has_txt = bool(self.prompt_text.get("1.0", "end-1c").strip())
            self._set_vim_mode("normal" if has_txt else "insert", announce=False)
            self._vim_msg = "Esc=Normal • i=Insert • :=commands • U=Redo"
            self.status_var.set("\ue62b  Vim mode ON — saved")
        else:
            self._set_vim_mode("insert", announce=False)
            self.status_var.set("\ue62b  Vim mode OFF — saved")
        self._update_prompt_rail_styles()
        self._layout_body(force=True)
        self._schedule_save_config()
        self.prompt_text.focus_set()

    def _set_vim_mode(self, mode: str, announce: bool = True) -> None:
        self._vim_mode = mode
        self._vim_pending = ""
        self._vim_count = ""
        self._vim_op_count = ""
        if mode != "insert":
            self._close_ac_popup()
            self._clear_ghost_text()
        if mode in ("insert", "normal"):
            try:
                self.prompt_text.tag_remove("sel", "1.0", "end")
            except Exception:
                pass
        elif mode in ("visual", "visual_line"):
            try:
                self._vim_visual_anchor = self.prompt_text.index("insert")
                self._vim_update_visual_selection()
            except Exception:
                pass
        if announce and self.vim_mode_var.get():
            self._vim_msg = ""
        self._update_prompt_rail_styles()

    def _vim_open_cmdline(self, initial: str = "") -> None:
        if not hasattr(self, "vim_cmd_entry"):
            return
        self._vim_cmd_active = True
        self._vim_pending = ""
        self._vim_count = ""
        self._vim_op_count = ""
        self._vim_msg = ""
        self.vim_mode_pill.pack_forget()
        self.vim_msg_label.pack_forget()
        self.vim_cmd_prefix.pack(side="left", padx=(6, 1), pady=1)
        self.vim_cmd_entry.pack(side="left", fill="x", expand=True, padx=(0, 6), pady=1)
        self.vim_cmd_var.set(initial)
        self.vim_cmd_entry.focus_set()
        self.vim_cmd_entry.icursor("end")

    def _vim_close_cmdline(self, refocus: bool = True) -> None:
        if not self._vim_cmd_active:
            return
        self._vim_cmd_active = False
        try:
            self.vim_cmd_prefix.pack_forget()
            self.vim_cmd_entry.pack_forget()
            self.vim_mode_pill.pack(side="left", padx=(2, 6), pady=1)
            self.vim_msg_label.pack(side="left", fill="x", expand=True, pady=1)
        except Exception:
            pass
        self._update_vim_bar()
        if refocus:
            self.prompt_text.focus_set()

    def _on_vim_cmd_cancel(self, _e: tk.Event | None = None) -> str:
        self._vim_msg = ""
        self._vim_close_cmdline(refocus=True)
        return "break"

    def _on_vim_cmd_submit(self, _e: tk.Event | None = None) -> str:
        raw_cmd = self.vim_cmd_var.get().strip()
        self._vim_close_cmdline(refocus=True)
        if raw_cmd:
            self._vim_execute_ex(raw_cmd)
        return "break"

    def _vim_execute_ex(self, cmd: str) -> None:
        """Execute Vim `:` Ex commands inside the Prompt editor."""
        s = cmd.strip()
        low = s.lower()
        t = self.prompt_text

        # Jump to line number: :3
        if s.isdigit():
            end_line = int(t.index("end-1c").split(".")[0])
            target_line = max(1, min(end_line, int(s)))
            t.mark_set("insert", f"{target_line}.0")
            t.see("insert")
            self._vim_msg = f"Line {target_line}"
            self._update_vim_bar()
            return

        # When editing a Workspace file in Prompt, :w / :wq / :x / :q / :q! operate on the file!
        if self._editing_workspace_file is not None:
            if low == "w":
                self._save_workspace_file_from_prompt(close_after=False)
                return
            if low in ("wq", "x"):
                self._save_workspace_file_from_prompt(close_after=True)
                return
            if low == "q":
                self._close_workspace_file_editor(force=False)
                return
            if low == "q!":
                self._close_workspace_file_editor(force=True)
                return

        # Send prompt: :w, :wq, :x, :send
        if low in ("w", "wq", "x", "send"):
            self._vim_msg = ""
            self._update_vim_bar()
            self._on_generate(direct_web_search=False)
            return

        # Clear prompt: :q, :q!, :clear
        if low in ("q", "q!", "clear"):
            prev_txt = self._get_prompt_text_clean()
            sess = self.session_var.get()
            if sess and prev_txt.strip():
                self._record_session_prompt(sess, prev_txt)
            self._set_prompt_content("")
            self._vim_msg = "Cleared prompt (u or ↑ to restore)"
            self._update_vim_bar()
            return

        # Vim Help reference: :help, :h
        if low in ("help", "h"):
            self._vim_msg = ""
            self._update_vim_bar()
            self._open_vim_help_dialog()
            return

        # Clear selection / transient message
        if low in ("noh", "nohl", "nohlsearch"):
            t.tag_remove("sel", "1.0", "end")
            self._vim_msg = ""
            self._update_vim_bar()
            return

        # :set spell / nospell / novim
        if low in ("set spell", "set spell!"):
            if not self.spellcheck_var.get() or low.endswith("!"):
                self._toggle_spellcheck()
            self._vim_msg = f"spell={'on' if self.spellcheck_var.get() else 'off'}"
            self._update_vim_bar()
            return
        if low == "set nospell":
            if self.spellcheck_var.get():
                self._toggle_spellcheck()
            self._vim_msg = "spell=off"
            self._update_vim_bar()
            return
        if low in ("set novim", "novim"):
            self._toggle_vim_mode()
            return

        # Regex substitute: :s/old/new/[gi] or :%s/old/new/[gi] (also supports # or | delimiter)
        m_sub = re.match(r"^(%?)s([/#|])(.*)\2(.*)\2([gi]*)$", s)
        if m_sub:
            all_lines = bool(m_sub.group(1))
            pat_str, repl_str, flags_str = m_sub.group(3), m_sub.group(4), m_sub.group(5)
            re_flags = re.IGNORECASE if "i" in flags_str else 0
            count = 0 if "g" in flags_str else 1
            try:
                rx = re.compile(pat_str, re_flags)
            except re.error as exc:
                self._vim_msg = f"Invalid regex: {exc}"
                self._update_vim_bar()
                return
            if all_lines:
                orig = t.get("1.0", "end-1c")
                lines = orig.splitlines(keepends=True)
                total = 0
                new_lines: list[str] = []
                for ln in lines:
                    new_ln, n_sub = rx.subn(repl_str, ln, count=count)
                    total += n_sub
                    new_lines.append(new_ln)
                if total > 0:
                    t.edit_separator()
                    t.delete("1.0", "end")
                    t.insert("1.0", "".join(new_lines))
                    t.edit_separator()
                    self._schedule_spellcheck()
                self._vim_msg = f"Substituted {total} {'match' if total == 1 else 'matches'}" if total else f"Pattern not found: {pat_str}"
            else:
                ls, le = t.index("insert linestart"), t.index("insert lineend")
                orig_ln = t.get(ls, le)
                new_ln, total = rx.subn(repl_str, orig_ln, count=count)
                if total > 0:
                    t.edit_separator()
                    t.delete(ls, le)
                    t.insert(ls, new_ln)
                    t.edit_separator()
                    self._schedule_spellcheck()
                self._vim_msg = f"Substituted {total} {'match' if total == 1 else 'matches'}" if total else f"Pattern not found: {pat_str}"
            self._update_vim_bar()
            return

        # Delegate known slash commands seamlessly (e.g. :render, :copy, :compact, :workflow moss-turbo)
        parts = s.split(None, 1)
        slash_equiv = "/" + parts[0].lower()
        known_slash = {c for c, _d, _a in SLASH_COMMANDS}
        if slash_equiv in known_slash:
            rest = parts[1].strip() if len(parts) > 1 else ""
            if slash_equiv == "/copy":
                self._on_copy_latest_prompt_shortcut()
                self._vim_msg = "Copied"
                self._update_vim_bar()
                return
            if slash_equiv == "/compact":
                self._on_compact_now()
                return
            if slash_equiv == "/vim":
                self._toggle_vim_mode()
                return
            if slash_equiv == "/spell":
                self._toggle_spellcheck()
                return
            if slash_equiv == "/render" and not rest:
                self._on_render_latest_prompt_shortcut()
                return
            self._set_prompt_content(f"{slash_equiv} {rest}".strip())
            self._on_generate(direct_web_search=False)
            return

        self._vim_msg = f"Unknown command: :{s}"
        self._update_vim_bar()

    def _vim_update_visual_selection(self) -> None:
        if self._vim_mode not in ("visual", "visual_line"):
            return
        t = self.prompt_text
        try:
            a = self._vim_visual_anchor
            b = t.index("insert")
            if t.compare(a, "<=", b):
                st, en = a, b
            else:
                st, en = b, a
            if self._vim_mode == "visual_line":
                st = t.index(f"{st} linestart")
                en = t.index(f"{en} lineend+1c")
                if t.compare(en, ">", "end-1c"):
                    en = t.index("end-1c")
            else:
                en = t.index(f"{en}+1c")
                if t.compare(en, ">", "end-1c"):
                    en = t.index("end-1c")
            t.tag_remove("sel", "1.0", "end")
            t.tag_add("sel", st, en)
        except Exception:
            pass

    def _vim_clamp_normal_cursor(self) -> None:
        t = self.prompt_text
        try:
            idx = t.index("insert")
            le = t.index(f"{idx} lineend")
            ls = t.index(f"{idx} linestart")
            if t.compare(idx, "==", le) and t.compare(le, ">", ls):
                t.mark_set("insert", f"{le}-1c")
        except Exception:
            pass

    def _vim_consume_count(self) -> tuple[int, bool]:
        has_count = bool(self._vim_count or self._vim_op_count)
        c1 = int(self._vim_count) if self._vim_count else 1
        c2 = int(self._vim_op_count) if self._vim_op_count else 1
        self._vim_count = ""
        self._vim_op_count = ""
        return max(1, min(9999, c1 * c2)), has_count

    def _vim_find_matching_bracket(self, idx: str) -> str | None:
        t = self.prompt_text
        pairs_open = {"(": ")", "[": "]", "{": "}"}
        pairs_close = {")": "(", "]": "[", "}": "{"}
        line_no, col_no = (int(x) for x in idx.split("."))
        line_txt = t.get(f"{line_no}.0", f"{line_no}.end")
        if not line_txt:
            return None
        start_col = None
        for c in range(min(col_no, len(line_txt) - 1), len(line_txt)):
            if line_txt[c] in pairs_open or line_txt[c] in pairs_close:
                start_col = c
                break
        if start_col is None:
            return None
        full = t.get("1.0", "end-1c")
        if not full:
            return None
        # Convert (line_no, start_col) to flat offset
        lines = full.split("\n")
        offset = sum(len(lines[i]) + 1 for i in range(line_no - 1)) + start_col
        ch = full[offset]
        if ch in pairs_open:
            want = pairs_open[ch]
            depth = 0
            for pos in range(offset, len(full)):
                if full[pos] == ch:
                    depth += 1
                elif full[pos] == want:
                    depth -= 1
                    if depth == 0:
                        return t.index(f"1.0+{pos}c")
            return None
        want = pairs_close[ch]
        depth = 0
        for pos in range(offset, -1, -1):
            if full[pos] == ch:
                depth += 1
            elif full[pos] == want:
                depth -= 1
                if depth == 0:
                    return t.index(f"1.0+{pos}c")
        return None

    def _vim_motion_target(
        self,
        motion: str,
        char_arg: str = "",
        *,
        count: int = 1,
        has_count: bool = False,
        for_change: bool = False,
    ) -> str | None:
        t = self.prompt_text
        idx = t.index("insert")
        line_str, col_str = idx.split(".")
        line_no, col_no = int(line_str), int(col_str)
        end_line = int(t.index("end-1c").split(".")[0])
        line_txt = t.get(f"{line_no}.0", f"{line_no}.end")
        cnt = max(1, int(count))

        if motion == "h":
            return f"{line_no}.{max(0, col_no - cnt)}"
        if motion == "l":
            max_c = max(0, len(line_txt) - 1) if self._vim_mode == "normal" else len(line_txt)
            return f"{line_no}.{min(max_c, col_no + cnt)}"
        if motion == "j":
            nxt_line = min(end_line, line_no + cnt)
            nxt_txt = t.get(f"{nxt_line}.0", f"{nxt_line}.end")
            max_c = max(0, len(nxt_txt) - 1) if self._vim_mode == "normal" else len(nxt_txt)
            return f"{nxt_line}.{min(max_c, col_no)}"
        if motion == "k":
            prv_line = max(1, line_no - cnt)
            prv_txt = t.get(f"{prv_line}.0", f"{prv_line}.end")
            max_c = max(0, len(prv_txt) - 1) if self._vim_mode == "normal" else len(prv_txt)
            return f"{prv_line}.{min(max_c, col_no)}"
        if motion == "0":
            return f"{line_no}.0"
        if motion == "^":
            m = re.match(r"^\s*", line_txt)
            first_nb = m.end() if m else 0
            return f"{line_no}.{min(first_nb, max(0, len(line_txt) - 1))}"
        if motion == "_":
            tgt_line = min(end_line, line_no + cnt - 1)
            tgt_txt = t.get(f"{tgt_line}.0", f"{tgt_line}.end")
            m = re.match(r"^\s*", tgt_txt)
            first_nb = m.end() if m else 0
            return f"{tgt_line}.{min(first_nb, max(0, len(tgt_txt) - 1))}"
        if motion == "+":
            tgt_line = min(end_line, line_no + cnt)
            tgt_txt = t.get(f"{tgt_line}.0", f"{tgt_line}.end")
            m = re.match(r"^\s*", tgt_txt)
            first_nb = m.end() if m else 0
            return f"{tgt_line}.{min(first_nb, max(0, len(tgt_txt) - 1))}"
        if motion == "-":
            tgt_line = max(1, line_no - cnt)
            tgt_txt = t.get(f"{tgt_line}.0", f"{tgt_line}.end")
            m = re.match(r"^\s*", tgt_txt)
            first_nb = m.end() if m else 0
            return f"{tgt_line}.{min(first_nb, max(0, len(tgt_txt) - 1))}"
        if motion == "$":
            tgt_line = min(end_line, line_no + cnt - 1)
            tgt_txt = t.get(f"{tgt_line}.0", f"{tgt_line}.end")
            return f"{tgt_line}.{max(0, len(tgt_txt) - 1)}"
        if motion == "gg":
            tgt_line = min(end_line, max(1, cnt)) if has_count else 1
            return f"{tgt_line}.0"
        if motion == "G":
            tgt_line = min(end_line, max(1, cnt)) if has_count else end_line
            return f"{tgt_line}.0"
        if motion == "%":
            return self._vim_find_matching_bracket(idx)
        if motion == "}":
            cur_l = line_no
            for _ in range(cnt):
                while cur_l < end_line and not t.get(f"{cur_l}.0", f"{cur_l}.end").strip():
                    cur_l += 1
                while cur_l < end_line and t.get(f"{cur_l}.0", f"{cur_l}.end").strip():
                    cur_l += 1
                if cur_l >= end_line:
                    break
            return f"{cur_l}.0"
        if motion == "{":
            cur_l = line_no
            for _ in range(cnt):
                if cur_l > 1:
                    cur_l -= 1
                while cur_l > 1 and not t.get(f"{cur_l}.0", f"{cur_l}.end").strip():
                    cur_l -= 1
                while cur_l > 1 and t.get(f"{cur_l - 1}.0", f"{cur_l - 1}.end").strip():
                    cur_l -= 1
                if cur_l <= 1:
                    break
            return f"{cur_l}.0"
        if motion in ("w", "W"):
            cur = idx
            is_big = motion == "W"
            pat = r"^(?:\S+\s*|\s+)" if is_big else r"^(?:\w+\s*|[^\w\s]+\s*|\s+)"
            pat_cw = r"^(?:\S+|\s+)" if is_big else r"^(?:\w+|[^\w\s]+|\s+)"
            for step_i in range(cnt):
                after = t.get(cur, "end-1c")
                if not after:
                    break
                use_pat = pat_cw if (for_change and step_i == cnt - 1) else pat
                m = re.match(use_pat, after)
                step = m.end() if m and m.end() > 0 else 1
                cur = t.index(f"{cur}+{step}c")
            return cur
        if motion in ("e", "E"):
            cur = idx
            pat = r"^.(?:\s*\S+)" if motion == "E" else r"^.(?:\s*(?:\w+|[^\w\s]+))"
            for _ in range(cnt):
                after = t.get(cur, "end-1c")
                if len(after) <= 1:
                    break
                m = re.match(pat, after)
                step = (m.end() - 1) if m and m.end() > 1 else 1
                cur = t.index(f"{cur}+{step}c")
            return cur
        if motion in ("b", "B"):
            cur = idx
            pat = r"\S+\s*$" if motion == "B" else r"(?:\w+|[^\w\s]+)\s*$"
            for _ in range(cnt):
                before = t.get("1.0", cur)
                if not before:
                    return "1.0"
                m = re.search(pat, before)
                step = len(m.group(0)) if m else 1
                cur = t.index(f"{cur}-{step}c")
            return cur
        if motion in ("ge", "gE"):
            cur = idx
            is_big = motion == "gE"
            for _ in range(cnt):
                before_inc = t.get("1.0", f"{cur}+1c")
                if len(before_inc) <= 1:
                    return "1.0"
                p = len(before_inc) - 1
                ch0 = before_inc[p]
                if is_big:
                    if not ch0.isspace():
                        while p >= 0 and not before_inc[p].isspace():
                            p -= 1
                else:
                    if ch0.isalnum() or ch0 == "_":
                        while p >= 0 and (before_inc[p].isalnum() or before_inc[p] == "_"):
                            p -= 1
                    elif not ch0.isspace():
                        while p >= 0 and not before_inc[p].isspace() and not (before_inc[p].isalnum() or before_inc[p] == "_"):
                            p -= 1
                while p >= 0 and before_inc[p].isspace():
                    p -= 1
                cur = t.index(f"1.0+{max(0, p)}c")
            return cur
        if motion in (";", ","):
            if not self._vim_last_find:
                return None
            last_op, last_ch = self._vim_last_find
            if motion == ",":
                flip = {"f": "F", "F": "f", "t": "T", "T": "t"}
                last_op = flip[last_op]
            return self._vim_motion_target(last_op, last_ch, count=cnt, has_count=has_count)
        if motion in ("f", "t") and char_arg:
            self._vim_last_find = (motion, char_arg)
            search_from = col_no + 1
            pos = -1
            for _ in range(cnt):
                pos = line_txt.find(char_arg, search_from)
                if pos < 0:
                    return None
                search_from = pos + 1
            target_c = pos if motion == "f" else max(col_no, pos - 1)
            return f"{line_no}.{target_c}"
        if motion in ("F", "T") and char_arg:
            self._vim_last_find = (motion, char_arg)
            search_end = col_no
            pos = -1
            for _ in range(cnt):
                pos = line_txt.rfind(char_arg, 0, search_end)
                if pos < 0:
                    return None
                search_end = pos
            target_c = pos if motion == "F" else min(col_no, pos + 1)
            return f"{line_no}.{target_c}"
        return None

    def _vim_move_cursor(
        self,
        motion: str,
        char_arg: str = "",
        *,
        count: int = 1,
        has_count: bool = False,
    ) -> str:
        target = self._vim_motion_target(motion, char_arg, count=count, has_count=has_count)
        if target is not None:
            self.prompt_text.mark_set("insert", target)
            if self._vim_mode == "normal":
                self._vim_clamp_normal_cursor()
            elif self._vim_mode in ("visual", "visual_line"):
                self._vim_update_visual_selection()
            self.prompt_text.see("insert")
            self._update_vim_bar()
            if self._editing_workspace_file is not None:
                self._sync_ws_doc_scroll_to_prompt()
        return "break"

    def _vim_indent_lines(self, start: str, end: str, *, dedent: bool = False, shifts: int = 1) -> None:
        t = self.prompt_text
        if t.compare(start, ">", end):
            start, end = end, start
        s_line = int(t.index(start).split(".")[0])
        e_line = int(t.index(end).split(".")[0])
        step = "  " * max(1, shifts)
        t.edit_separator()
        for ln in range(s_line, e_line + 1):
            ltxt = t.get(f"{ln}.0", f"{ln}.end")
            if dedent:
                rem = 0
                want = 2 * max(1, shifts)
                while rem < len(ltxt) and rem < want:
                    if ltxt[rem] == " ":
                        rem += 1
                    elif ltxt[rem] == "\t":
                        rem += 1
                        break
                    else:
                        break
                if rem > 0:
                    t.delete(f"{ln}.0", f"{ln}.{rem}")
            elif ltxt or s_line == e_line:
                t.insert(f"{ln}.0", step)
        t.edit_separator()
        t.mark_set("insert", f"{s_line}.0")
        self._vim_move_cursor("^")
        self._schedule_spellcheck()

    def _vim_apply_operator(self, op: str, start: str, end: str, *, linewise: bool = False) -> None:
        t = self.prompt_text
        if t.compare(start, ">", end):
            start, end = end, start
        if op in (">", "<"):
            self._vim_indent_lines(start, end, dedent=(op == "<"))
            return
        if linewise:
            txt = t.get(f"{start} linestart", f"{end} lineend")
        else:
            txt = t.get(start, end)
        if txt:
            self._write_clipboard(txt + ("\n" if linewise and not txt.endswith("\n") else ""))
            self._vim_linewise = linewise
        if op == "y":
            if linewise:
                n_lines = int(t.index(end).split(".")[0]) - int(t.index(start).split(".")[0]) + 1
                self._vim_msg = f"Yanked {n_lines} {'line' if n_lines == 1 else 'lines'}"
            else:
                self._vim_msg = f"Yanked {len(txt)} chars"
            self._update_vim_bar()
            return
        t.edit_separator()
        if linewise and op == "d":
            ls = t.index(f"{start} linestart")
            le_nl = t.index(f"{end} lineend+1c")
            if t.compare(le_nl, "<=", "end-1c"):
                t.delete(ls, le_nl)
            elif t.compare(ls, ">", "1.0"):
                t.delete(f"{ls}-1c", f"{end} lineend")
            else:
                t.delete(ls, f"{end} lineend")
            t.mark_set("insert", f"{t.index('insert')} linestart")
        elif linewise and op == "c":
            t.delete(f"{start} linestart", f"{end} lineend")
            t.mark_set("insert", f"{start} linestart")
        else:
            t.delete(start, end)
            t.mark_set("insert", start)
        t.edit_separator()
        self._schedule_spellcheck()
        if op == "c":
            self._set_vim_mode("insert")
        else:
            self._vim_clamp_normal_cursor()
            self._update_vim_bar()

    def _vim_word_object_range(self, around: bool, *, big_word: bool = False) -> tuple[str, str]:
        t = self.prompt_text
        idx = t.index("insert")
        line_no, col_no = (int(x) for x in idx.split("."))
        line_txt = t.get(f"{line_no}.0", f"{line_no}.end")
        if not line_txt:
            return idx, idx
        c = min(col_no, len(line_txt) - 1)
        if big_word:
            if not line_txt[c].isspace():
                s, e = c, c + 1
                while s > 0 and not line_txt[s - 1].isspace():
                    s -= 1
                while e < len(line_txt) and not line_txt[e].isspace():
                    e += 1
            else:
                s, e = c, c + 1
                while s > 0 and line_txt[s - 1].isspace():
                    s -= 1
                while e < len(line_txt) and line_txt[e].isspace():
                    e += 1
        else:
            is_word = lambda ch: ch.isalnum() or ch == "_"
            if is_word(line_txt[c]):
                s, e = c, c + 1
                while s > 0 and is_word(line_txt[s - 1]):
                    s -= 1
                while e < len(line_txt) and is_word(line_txt[e]):
                    e += 1
            elif line_txt[c].isspace():
                s, e = c, c + 1
                while s > 0 and line_txt[s - 1].isspace():
                    s -= 1
                while e < len(line_txt) and line_txt[e].isspace():
                    e += 1
            else:
                s, e = c, c + 1
                while s > 0 and not line_txt[s - 1].isspace() and not is_word(line_txt[s - 1]):
                    s -= 1
                while e < len(line_txt) and not line_txt[e].isspace() and not is_word(line_txt[e]):
                    e += 1
        if around:
            if e < len(line_txt) and line_txt[e].isspace():
                while e < len(line_txt) and line_txt[e].isspace():
                    e += 1
            elif s > 0 and line_txt[s - 1].isspace():
                while s > 0 and line_txt[s - 1].isspace():
                    s -= 1
        return f"{line_no}.{s}", f"{line_no}.{e}"

    def _vim_text_object_range(self, obj_char: str, around: bool) -> tuple[str, str, bool] | None:
        t = self.prompt_text
        idx = t.index("insert")
        if obj_char == "w":
            st, en = self._vim_word_object_range(around=around, big_word=False)
            return st, en, False
        if obj_char == "W":
            st, en = self._vim_word_object_range(around=around, big_word=True)
            return st, en, False
        if obj_char == "p":
            line_no = int(idx.split(".")[0])
            end_line = int(t.index("end-1c").split(".")[0])
            is_blank = lambda ln: not t.get(f"{ln}.0", f"{ln}.end").strip()
            s_l, e_l = line_no, line_no
            if is_blank(line_no):
                while s_l > 1 and is_blank(s_l - 1):
                    s_l -= 1
                while e_l < end_line and is_blank(e_l + 1):
                    e_l += 1
            else:
                while s_l > 1 and not is_blank(s_l - 1):
                    s_l -= 1
                while e_l < end_line and not is_blank(e_l + 1):
                    e_l += 1
                if around:
                    if e_l < end_line and is_blank(e_l + 1):
                        while e_l < end_line and is_blank(e_l + 1):
                            e_l += 1
                    elif s_l > 1 and is_blank(s_l - 1):
                        while s_l > 1 and is_blank(s_l - 1):
                            s_l -= 1
            return f"{s_l}.0", f"{e_l}.end", True
        if obj_char in ('"', "'", "`"):
            line_no, col_no = (int(x) for x in idx.split("."))
            line_txt = t.get(f"{line_no}.0", f"{line_no}.end")
            positions = [i for i, ch in enumerate(line_txt) if ch == obj_char]
            if len(positions) < 2:
                return None
            # Find enclosing pair (preferring pair containing col_no, else next pair on line)
            chosen: tuple[int, int] | None = None
            for i in range(0, len(positions) - 1, 2):
                a_p, b_p = positions[i], positions[i + 1]
                if a_p <= col_no <= b_p:
                    chosen = (a_p, b_p)
                    break
            if chosen is None:
                for i in range(len(positions) - 1):
                    a_p, b_p = positions[i], positions[i + 1]
                    if a_p <= col_no <= b_p:
                        chosen = (a_p, b_p)
                        break
            if chosen is None:
                for i in range(0, len(positions) - 1, 2):
                    if positions[i] >= col_no:
                        chosen = (positions[i], positions[i + 1])
                        break
            if chosen is None:
                return None
            a_p, b_p = chosen
            if around:
                return f"{line_no}.{a_p}", f"{line_no}.{b_p + 1}", False
            return f"{line_no}.{a_p + 1}", f"{line_no}.{b_p}", False
        delim_map = {
            "(": ("(", ")"),
            ")": ("(", ")"),
            "b": ("(", ")"),
            "[": ("[", "]"),
            "]": ("[", "]"),
            "{": ("{", "}"),
            "}": ("{", "}"),
            "B": ("{", "}"),
            "<": ("<", ">"),
            ">": ("<", ">"),
        }
        if obj_char in delim_map:
            op_ch, cl_ch = delim_map[obj_char]
            full = t.get("1.0", "end-1c")
            if not full:
                return None
            line_no, col_no = (int(x) for x in idx.split("."))
            lines = full.split("\n")
            cur_off = sum(len(lines[i]) + 1 for i in range(line_no - 1)) + min(col_no, len(lines[line_no - 1]))
            # Walk backward to find unmatched opener
            open_pos = -1
            depth = 0
            scan_start = cur_off if cur_off < len(full) else max(0, len(full) - 1)
            if scan_start < len(full) and full[scan_start] == op_ch:
                open_pos = scan_start
            else:
                p = scan_start - 1 if (scan_start < len(full) and full[scan_start] == cl_ch) else scan_start
                while p >= 0:
                    if full[p] == cl_ch and p != cur_off:
                        depth += 1
                    elif full[p] == op_ch:
                        if depth == 0:
                            open_pos = p
                            break
                        depth -= 1
                    p -= 1
            if open_pos < 0:
                # Fallback: look ahead on current line for opener
                line_end_off = sum(len(lines[i]) + 1 for i in range(line_no - 1)) + len(lines[line_no - 1])
                nxt = full.find(op_ch, cur_off, line_end_off)
                if nxt >= 0:
                    open_pos = nxt
            if open_pos < 0:
                return None
            # Find matching closer
            close_pos = -1
            depth = 0
            for p in range(open_pos, len(full)):
                if full[p] == op_ch:
                    depth += 1
                elif full[p] == cl_ch:
                    depth -= 1
                    if depth == 0:
                        close_pos = p
                        break
            if close_pos < 0:
                return None
            if around:
                return t.index(f"1.0+{open_pos}c"), t.index(f"1.0+{close_pos + 1}c"), False
            return t.index(f"1.0+{open_pos + 1}c"), t.index(f"1.0+{close_pos}c"), False
        return None

    def _vim_paste(self, after: bool, *, count: int = 1) -> None:
        clip = self._read_clipboard_text()
        if not clip:
            return
        t = self.prompt_text
        cnt = max(1, int(count))
        t.edit_separator()
        linewise = self._vim_linewise or (clip.endswith("\n") and "\n" in clip)
        if linewise:
            clean = clip.rstrip("\n")
            block = "\n".join([clean] * cnt)
            if after:
                le = t.index("insert lineend")
                t.insert(le, "\n" + block)
                t.mark_set("insert", f"{le}+1c")
            else:
                ls = t.index("insert linestart")
                t.insert(ls, block + "\n")
                t.mark_set("insert", ls)
        else:
            rep = clip * cnt
            idx = t.index("insert")
            if after and t.compare(idx, "<", f"{idx} lineend"):
                ins = t.index(f"{idx}+1c")
            else:
                ins = idx
            t.insert(ins, rep)
            t.mark_set("insert", f"{ins}+{max(0, len(rep) - 1)}c")
        t.edit_separator()
        t.see("insert")
        self._schedule_spellcheck()
        self._update_vim_bar()

    def _vim_exec_line_op(self, op: str, count: int, *, record: bool = True) -> None:
        t = self.prompt_text
        cur_line = int(t.index("insert").split(".")[0])
        end_line = int(t.index("end-1c").split(".")[0])
        tgt_line = min(end_line, cur_line + max(1, count) - 1)
        if record and op != "y":
            self._vim_last_edit = {"kind": "line_op", "op": op, "count": count}
        self._vim_apply_operator(op, f"{cur_line}.0", f"{tgt_line}.end", linewise=True)

    def _vim_exec_op_motion(
        self,
        op: str,
        motion: str,
        char_arg: str = "",
        *,
        count: int = 1,
        has_count: bool = False,
        record: bool = True,
    ) -> None:
        t = self.prompt_text
        idx = t.index("insert")
        tgt = self._vim_motion_target(
            motion,
            char_arg,
            count=count,
            has_count=has_count,
            for_change=(op == "c" and motion in ("w", "W")),
        )
        if tgt is None:
            return
        if record and op != "y":
            self._vim_last_edit = {
                "kind": "op_motion",
                "op": op,
                "motion": motion,
                "char_arg": char_arg,
                "count": count,
                "has_count": has_count,
            }
        eff_motion = motion
        if motion in (";", ",") and self._vim_last_find:
            eff_motion = self._vim_last_find[0]
            if motion == ",":
                eff_motion = {"f": "F", "F": "f", "t": "T", "T": "t"}[eff_motion]
        lw = op in (">", "<") or eff_motion in ("j", "k", "G", "gg", "{", "}", "_", "+", "-")
        st, en = idx, tgt
        if not lw:
            if t.compare(tgt, ">=", idx) and eff_motion in ("e", "E", "$", "f", "t", "%"):
                en = t.index(f"{tgt}+1c")
                if t.compare(en, ">", "end-1c"):
                    en = t.index("end-1c")
            elif t.compare(tgt, "<", idx) and eff_motion in ("ge", "gE", "%"):
                st = tgt
                en = t.index(f"{idx}+1c")
                if t.compare(en, ">", "end-1c"):
                    en = t.index("end-1c")
        self._vim_apply_operator(op, st, en, linewise=lw)

    def _vim_toggle_case(self, count: int, *, record: bool = True) -> None:
        t = self.prompt_text
        idx = t.index("insert")
        line_no, col_no = (int(x) for x in idx.split("."))
        line_txt = t.get(f"{line_no}.0", f"{line_no}.end")
        if not line_txt or col_no >= len(line_txt):
            return
        end_c = min(len(line_txt), col_no + max(1, count))
        seg = line_txt[col_no:end_c]
        swapped = seg.swapcase()
        if record:
            self._vim_last_edit = {"kind": "tilde", "count": count}
        t.edit_separator()
        t.delete(f"{line_no}.{col_no}", f"{line_no}.{end_c}")
        t.insert(f"{line_no}.{col_no}", swapped)
        t.edit_separator()
        nxt_c = min(max(0, len(line_txt) - 1), end_c)
        t.mark_set("insert", f"{line_no}.{nxt_c}")
        self._schedule_spellcheck()
        self._update_vim_bar()

    def _vim_join_lines(self, count: int, *, record: bool = True) -> None:
        t = self.prompt_text
        joins = max(1, count - 1) if count >= 2 else 1
        if record:
            self._vim_last_edit = {"kind": "join", "count": count}
        t.edit_separator()
        joined = False
        for _ in range(joins):
            le = t.index("insert lineend")
            if t.compare(f"{le}+1c", "<", "end"):
                nxt_line = int(le.split(".")[0]) + 1
                nxt_txt = t.get(f"{nxt_line}.0", f"{nxt_line}.end")
                lead_ws = len(nxt_txt) - len(nxt_txt.lstrip(" \t"))
                cur_txt = t.get(f"{int(le.split('.')[0])}.0", le)
                sep = "" if (not cur_txt or cur_txt.endswith((" ", "\t")) or not nxt_txt.strip()) else " "
                t.delete(le, f"{nxt_line}.{lead_ws}")
                if sep:
                    t.insert(le, sep)
                t.mark_set("insert", le)
                joined = True
            else:
                break
        t.edit_separator()
        if joined:
            self._schedule_spellcheck()
            self._update_vim_bar()

    def _vim_replay_last_edit(self, override_count: int | None = None) -> None:
        ed = self._vim_last_edit
        if not ed:
            return
        t = self.prompt_text
        kind = str(ed.get("kind") or "")
        cnt = override_count if override_count is not None else int(ed.get("count") or 1)
        if kind == "line_op":
            self._vim_exec_line_op(str(ed["op"]), cnt, record=False)
        elif kind == "op_motion":
            self._vim_exec_op_motion(
                str(ed["op"]),
                str(ed["motion"]),
                str(ed.get("char_arg") or ""),
                count=cnt,
                has_count=bool(override_count is not None or ed.get("has_count")),
                record=False,
            )
        elif kind == "text_obj":
            res = self._vim_text_object_range(str(ed["obj"]), bool(ed.get("around")))
            if res is not None:
                st, en, lw = res
                self._vim_apply_operator(str(ed["op"]), st, en, linewise=lw)
        elif kind == "x":
            idx = t.index("insert")
            line_no, col_no = (int(x) for x in idx.split("."))
            line_len = len(t.get(f"{line_no}.0", f"{line_no}.end"))
            if col_no < line_len:
                self._vim_apply_operator("d", idx, f"{line_no}.{min(line_len, col_no + cnt)}")
        elif kind == "X":
            idx = t.index("insert")
            line_no, col_no = (int(x) for x in idx.split("."))
            if col_no > 0:
                self._vim_apply_operator("d", f"{line_no}.{max(0, col_no - cnt)}", idx)
        elif kind == "D":
            idx = t.index("insert")
            cur_l = int(idx.split(".")[0])
            end_l = int(t.index("end-1c").split(".")[0])
            tgt_l = min(end_l, cur_l + cnt - 1)
            self._vim_apply_operator("d", idx, f"{tgt_l}.end")
        elif kind == "replace":
            ch_rep = str(ed.get("char") or "")
            idx = t.index("insert")
            line_no, col_no = (int(x) for x in idx.split("."))
            line_len = len(t.get(f"{line_no}.0", f"{line_no}.end"))
            if ch_rep and col_no + cnt <= line_len:
                t.edit_separator()
                t.delete(idx, f"{line_no}.{col_no + cnt}")
                t.insert(idx, ch_rep * cnt)
                t.mark_set("insert", f"{line_no}.{col_no + cnt - 1}")
                t.edit_separator()
                self._schedule_spellcheck()
                self._update_vim_bar()
        elif kind == "tilde":
            self._vim_toggle_case(cnt, record=False)
        elif kind == "join":
            self._vim_join_lines(cnt, record=False)
        elif kind == "paste":
            self._vim_paste(after=bool(ed.get("after")), count=cnt)

    def _on_prompt_key_press(self, event: tk.Event) -> str | None:
        ks = getattr(event, "keysym", "")
        if self._ghost_suffix and ks not in (
            "Shift_L",
            "Shift_R",
            "Control_L",
            "Control_R",
            "Alt_L",
            "Alt_R",
            "Super_L",
            "Super_R",
            "Caps_Lock",
            "Tab",
            "Right",
        ):
            self._clear_ghost_text()
        if not self.vim_mode_var.get() or self._vim_mode == "insert":
            return None
        # Never intercept Ctrl / Alt / Super chords (Ctrl+C/V/X/A/Z/R/Enter, Alt+Enter, etc.)
        state = int(getattr(event, "state", 0) or 0)
        if state & (0x4 | 0x8 | 0x40 | 0x80):
            return None
        ks = getattr(event, "keysym", "")
        ch = getattr(event, "char", "") or ""
        if ks in ("Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R", "Super_L", "Super_R", "Caps_Lock", "Escape"):
            return None
        if ks in ("Return", "KP_Enter"):
            cnt, has_c = self._vim_consume_count()
            return self._vim_move_cursor("+", count=cnt, has_count=has_c)
        if ks == "Tab":
            return "break"
        if ks in ("Left", "Right", "Up", "Down", "Home", "End"):
            m_map = {"Left": "h", "Right": "l", "Up": "k", "Down": "j", "Home": "0", "End": "$"}
            cnt, has_c = self._vim_consume_count()
            return self._vim_move_cursor(m_map[ks], count=cnt, has_count=has_c)

        t = self.prompt_text
        basic_motions = ("h", "j", "k", "l", "w", "W", "b", "B", "e", "E", "0", "^", "$", "_", "+", "-", "G", "{", "}", "%", ";", ",")
        text_obj_chars = ("w", "W", "p", '"', "'", "`", "(", ")", "b", "[", "]", "{", "}", "B", "<", ">")

        # --- VISUAL / VISUAL_LINE mode ---
        if self._vim_mode in ("visual", "visual_line"):
            if self._vim_pending in ("f", "t", "F", "T"):
                op = self._vim_pending
                self._vim_pending = ""
                cnt, has_c = self._vim_consume_count()
                if ch:
                    return self._vim_move_cursor(op, ch, count=cnt, has_count=has_c)
                self._update_vim_bar()
                return "break"
            if self._vim_pending == "g":
                self._vim_pending = ""
                cnt, has_c = self._vim_consume_count()
                if ch in ("g", "e", "E"):
                    m_name = "gg" if ch == "g" else ("ge" if ch == "e" else "gE")
                    return self._vim_move_cursor(m_name, count=cnt, has_count=has_c)
                self._update_vim_bar()
                return "break"
            if self._vim_pending in ("i", "a"):
                around = self._vim_pending == "a"
                self._vim_pending = ""
                self._vim_consume_count()
                if ch in text_obj_chars:
                    res = self._vim_text_object_range(ch, around=around)
                    if res is not None:
                        st, en, lw = res
                        if lw:
                            self._vim_mode = "visual_line"
                        else:
                            self._vim_mode = "visual"
                        self._vim_visual_anchor = st
                        end_cursor = t.index(f"{en}-1c") if t.compare(en, ">", st) else st
                        t.mark_set("insert", end_cursor)
                        self._vim_update_visual_selection()
                        t.see("insert")
                self._update_vim_bar()
                return "break"
            if ch.isdigit() and (ch != "0" or self._vim_count):
                if len(self._vim_count) < 4:
                    self._vim_count += ch
                self._update_vim_bar()
                return "break"
            if ch in basic_motions:
                cnt, has_c = self._vim_consume_count()
                return self._vim_move_cursor(ch, count=cnt, has_count=has_c)
            if ch in ("g", "f", "t", "F", "T", "i", "a"):
                self._vim_pending = ch
                self._update_vim_bar()
                return "break"
            if ch == "o":
                self._vim_consume_count()
                cur = t.index("insert")
                anc = self._vim_visual_anchor
                self._vim_visual_anchor = cur
                t.mark_set("insert", anc)
                self._vim_update_visual_selection()
                t.see("insert")
                self._update_vim_bar()
                return "break"
            if ch == "v":
                self._set_vim_mode("normal" if self._vim_mode == "visual" else "visual")
                return "break"
            if ch == "V":
                self._set_vim_mode("normal" if self._vim_mode == "visual_line" else "visual_line")
                return "break"
            if ch == ":":
                self._vim_open_cmdline()
                return "break"
            if ch in ("y", "d", "x", "c", "p", ">", "<", "~", "u", "U"):
                cnt, _ = self._vim_consume_count()
                if t.tag_ranges("sel"):
                    st, en = t.index("sel.first"), t.index("sel.last")
                    lw = self._vim_mode == "visual_line"
                    if ch == "p":
                        clip = self._read_clipboard_text()
                        t.edit_separator()
                        t.delete(st, en)
                        if clip:
                            t.insert(st, clip)
                        t.edit_separator()
                        self._schedule_spellcheck()
                        self._set_vim_mode("normal")
                    elif ch in (">", "<"):
                        self._vim_indent_lines(st, en, dedent=(ch == "<"), shifts=cnt)
                        self._set_vim_mode("normal")
                    elif ch in ("~", "u", "U"):
                        seg = t.get(st, en)
                        rep = seg.swapcase() if ch == "~" else (seg.lower() if ch == "u" else seg.upper())
                        t.edit_separator()
                        t.delete(st, en)
                        t.insert(st, rep)
                        t.mark_set("insert", st)
                        t.edit_separator()
                        self._schedule_spellcheck()
                        self._set_vim_mode("normal")
                    else:
                        op = "d" if ch == "x" else ch
                        self._vim_apply_operator(op, st, en, linewise=lw)
                        if op != "c":
                            self._set_vim_mode("normal")
                else:
                    self._set_vim_mode("normal")
                return "break"
            return "break"

        # --- NORMAL mode ---
        # Handle pending multi-key sequences first
        if self._vim_pending:
            pend = self._vim_pending
            # Allow numeric count between operator and motion (e.g., d2w, d2W, 2d3w, >2j)
            if pend in ("d", "c", "y", ">", "<") and ch.isdigit() and (ch != "0" or self._vim_op_count):
                if len(self._vim_op_count) < 4:
                    self._vim_op_count += ch
                self._update_vim_bar()
                return "break"
            self._vim_pending = ""
            if pend == "r":
                cnt, _ = self._vim_consume_count()
                if ch and len(ch) == 1 and ch.isprintable():
                    idx = t.index("insert")
                    line_no, col_no = (int(x) for x in idx.split("."))
                    line_len = len(t.get(f"{line_no}.0", f"{line_no}.end"))
                    if col_no + cnt <= line_len:
                        self._vim_last_edit = {"kind": "replace", "char": ch, "count": cnt}
                        t.edit_separator()
                        t.delete(idx, f"{line_no}.{col_no + cnt}")
                        t.insert(idx, ch * cnt)
                        t.mark_set("insert", f"{line_no}.{col_no + cnt - 1}")
                        t.edit_separator()
                        self._schedule_spellcheck()
                self._update_vim_bar()
                return "break"
            if pend in ("f", "t", "F", "T"):
                cnt, has_c = self._vim_consume_count()
                if ch:
                    return self._vim_move_cursor(pend, ch, count=cnt, has_count=has_c)
                self._update_vim_bar()
                return "break"
            if pend == "g":
                cnt, has_c = self._vim_consume_count()
                if ch in ("g", "e", "E"):
                    m_name = "gg" if ch == "g" else ("ge" if ch == "e" else "gE")
                    return self._vim_move_cursor(m_name, count=cnt, has_count=has_c)
                self._update_vim_bar()
                return "break"
            if len(pend) == 2 and pend[0] in ("d", "c", "y", ">", "<") and pend[1] in ("f", "t", "F", "T"):
                cnt, has_c = self._vim_consume_count()
                if ch:
                    self._vim_exec_op_motion(pend[0], pend[1], ch, count=cnt, has_count=has_c)
                self._update_vim_bar()
                return "break"
            if len(pend) == 2 and pend[0] in ("d", "c", "y", ">", "<") and pend[1] == "g":
                cnt, has_c = self._vim_consume_count()
                if ch in ("g", "e", "E"):
                    m_name = "gg" if ch == "g" else ("ge" if ch == "e" else "gE")
                    self._vim_exec_op_motion(pend[0], m_name, count=cnt, has_count=has_c)
                self._update_vim_bar()
                return "break"
            if len(pend) == 2 and pend[0] in ("d", "c", "y") and pend[1] in ("i", "a"):
                self._vim_consume_count()
                if ch in text_obj_chars:
                    around = pend[1] == "a"
                    res = self._vim_text_object_range(ch, around=around)
                    if res is not None:
                        st, en, lw = res
                        if pend[0] != "y":
                            self._vim_last_edit = {"kind": "text_obj", "op": pend[0], "obj": ch, "around": around, "count": 1}
                        self._vim_apply_operator(pend[0], st, en, linewise=lw)
                self._update_vim_bar()
                return "break"
            if pend in ("d", "c", "y", ">", "<"):
                if ch == pend:
                    cnt, _ = self._vim_consume_count()
                    self._vim_exec_line_op(pend, cnt)
                    return "break"
                if ch in ("i", "a") and pend in ("d", "c", "y"):
                    self._vim_pending = pend + ch
                    self._update_vim_bar()
                    return "break"
                if ch in ("f", "t", "F", "T", "g"):
                    self._vim_pending = pend + ch
                    self._update_vim_bar()
                    return "break"
                if ch in basic_motions:
                    cnt, has_c = self._vim_consume_count()
                    self._vim_exec_op_motion(pend, ch, count=cnt, has_count=has_c)
                    return "break"
                self._vim_consume_count()
                self._update_vim_bar()
                return "break"

        # Leading numeric count prefix (1-9, or 0 when count already started)
        if ch.isdigit() and (ch != "0" or self._vim_count):
            if len(self._vim_count) < 4:
                self._vim_count += ch
            self._update_vim_bar()
            return "break"

        # Motions & prefixes
        if ch == ":":
            self._vim_open_cmdline()
            return "break"
        if ch == "?":
            self._vim_consume_count()
            self._open_vim_help_dialog()
            return "break"
        if ch in basic_motions:
            cnt, has_c = self._vim_consume_count()
            return self._vim_move_cursor(ch, count=cnt, has_count=has_c)
        if ch in ("g", "f", "t", "F", "T", "d", "c", "y", "r", ">", "<"):
            self._vim_pending = ch
            self._update_vim_bar()
            return "break"

        cnt, has_c = self._vim_consume_count()

        # Enter Insert mode
        if ch == "i":
            self._set_vim_mode("insert")
            return "break"
        if ch == "a":
            idx = t.index("insert")
            if t.compare(idx, "<", f"{idx} lineend"):
                t.mark_set("insert", f"{idx}+1c")
            self._set_vim_mode("insert")
            return "break"
        if ch == "I":
            self._vim_move_cursor("^")
            self._set_vim_mode("insert")
            return "break"
        if ch == "A":
            t.mark_set("insert", "insert lineend")
            self._set_vim_mode("insert")
            return "break"
        if ch == "o":
            t.edit_separator()
            t.mark_set("insert", "insert lineend")
            t.insert("insert", "\n")
            t.edit_separator()
            self._set_vim_mode("insert")
            return "break"
        if ch == "O":
            t.edit_separator()
            t.mark_set("insert", "insert linestart")
            t.insert("insert", "\n")
            t.mark_set("insert", "insert-1c")
            t.edit_separator()
            self._set_vim_mode("insert")
            return "break"
        if ch == "s":
            idx = t.index("insert")
            line_no, col_no = (int(x) for x in idx.split("."))
            line_len = len(t.get(f"{line_no}.0", f"{line_no}.end"))
            if col_no < line_len:
                self._vim_apply_operator("c", idx, f"{line_no}.{min(line_len, col_no + cnt)}")
            else:
                self._set_vim_mode("insert")
            return "break"
        if ch == "S":
            self._vim_exec_line_op("c", cnt)
            return "break"

        # Single-key Normal edits (all count-aware)
        if ch == "x":
            idx = t.index("insert")
            line_no, col_no = (int(x) for x in idx.split("."))
            line_len = len(t.get(f"{line_no}.0", f"{line_no}.end"))
            if col_no < line_len:
                self._vim_last_edit = {"kind": "x", "count": cnt}
                self._vim_apply_operator("d", idx, f"{line_no}.{min(line_len, col_no + cnt)}")
            return "break"
        if ch == "X":
            idx = t.index("insert")
            line_no, col_no = (int(x) for x in idx.split("."))
            if col_no > 0:
                self._vim_last_edit = {"kind": "X", "count": cnt}
                self._vim_apply_operator("d", f"{line_no}.{max(0, col_no - cnt)}", idx)
            return "break"
        if ch == "D":
            idx = t.index("insert")
            cur_l = int(idx.split(".")[0])
            end_l = int(t.index("end-1c").split(".")[0])
            tgt_l = min(end_l, cur_l + cnt - 1)
            self._vim_last_edit = {"kind": "D", "count": cnt}
            self._vim_apply_operator("d", idx, f"{tgt_l}.end")
            return "break"
        if ch == "C":
            idx = t.index("insert")
            cur_l = int(idx.split(".")[0])
            end_l = int(t.index("end-1c").split(".")[0])
            tgt_l = min(end_l, cur_l + cnt - 1)
            self._vim_apply_operator("c", idx, f"{tgt_l}.end")
            return "break"
        if ch == "Y":
            self._vim_exec_line_op("y", cnt, record=False)
            return "break"
        if ch == "~":
            self._vim_toggle_case(cnt)
            return "break"
        if ch == "J":
            self._vim_join_lines(cnt)
            return "break"
        if ch == "p":
            self._vim_last_edit = {"kind": "paste", "after": True, "count": cnt}
            self._vim_paste(after=True, count=cnt)
            return "break"
        if ch == "P":
            self._vim_last_edit = {"kind": "paste", "after": False, "count": cnt}
            self._vim_paste(after=False, count=cnt)
            return "break"
        if ch == ".":
            self._vim_replay_last_edit(override_count=(cnt if has_c else None))
            return "break"
        if ch == "u":
            for _ in range(cnt):
                self._on_prompt_undo()
            self._update_vim_bar()
            return "break"
        if ch == "U":
            for _ in range(cnt):
                self._on_prompt_redo()
            self._update_vim_bar()
            return "break"
        if ch == "v":
            self._set_vim_mode("visual")
            return "break"
        if ch == "V":
            self._set_vim_mode("visual_line")
            return "break"
        # Swallow any other bare key in Normal mode so stray characters never insert
        self._update_vim_bar()
        return "break"

    def _toggle_thinking_shortcut(self) -> str:
        if not self._model_supports_thinking:
            self.status_var.set("Current model does not support thinking mode")
            return "break"
        self.thinking_var.set(not self.thinking_var.get())
        self._on_thinking_toggled()
        return "break"

    def _toggle_search_shortcut(self) -> str:
        self.auto_search_var.set(not self.auto_search_var.get())
        self._on_search_toggled()
        return "break"

    def _toggle_images_shortcut(self) -> str:
        if not self.formatted_mode_var.get():
            self.status_var.set("Enable \uf15c Markdown view (Ctrl+M) to toggle inline images")
            return "break"
        self.images_var.set(not self.images_var.get())
        self._on_images_toggled()
        return "break"

    def _toggle_comfy_shortcut(self) -> str:
        self.comfy_var.set(not self.comfy_var.get())
        self._on_comfy_toggled()
        return "break"

    def _cycle_session(self, delta: int) -> str:
        ThemedDropdown.close_any()
        keys = list(self.sessions.keys())
        if len(keys) <= 1:
            return "break"
        self._remote_locks = _scan_remote_session_locks()
        current = self.session_var.get()
        start_idx = keys.index(current) if current in keys else 0
        for step in range(1, len(keys)):
            cand = keys[(start_idx + delta * step) % len(keys)]
            if cand != current and cand not in self._remote_locks:
                self._switch_to_session(cand, forced=False)
                self.prompt_text.focus_set()
                return "break"
        self.status_var.set("No other unlocked sessions available")
        return "break"

    def _change_font_size(self, delta: int) -> str:
        self._set_font_size(self._font_size + delta)
        return "break"

    # ---------------------------
    # Results Search (Ctrl+F) & Global Search Across Sessions (Ctrl+Shift+F)
    # ---------------------------

    def _update_find_bar_theme(self) -> None:
        if not hasattr(self, "find_bar"):
            return
        code_bg = self._computed_colors["code_bg"]
        panel = self._theme["panel"]
        text = self._theme["text"]
        accent = self._theme["accent"]
        muted = self._theme["muted"]
        border = self._computed_colors["border_subtle"]
        find_font = ("monospace", max(MIN_FONT_SIZE, self._font_size - 1))
        self.find_bar.configure(bg=code_bg, highlightbackground=border)
        self.find_icon_lbl.configure(bg=code_bg, fg=accent, font=find_font)
        self.find_count_lbl.configure(bg=code_bg, fg=muted, font=find_font)
        self.find_entry.configure(
            bg=panel,
            fg=text,
            insertbackground=accent,
            selectbackground=accent,
            selectforeground=self._computed_colors["dark_fg"],
            highlightbackground=border,
            highlightcolor=accent,
            font=find_font,
        )

    def _open_results_find_bar(
        self,
        *,
        initial_query: str | None = None,
        use_regex: bool | None = None,
        case_sensitive: bool | None = None,
        target_line_hint: str | None = None,
    ) -> str:
        """Open the inline Find-in-Results bar above output_text (Ctrl+F)."""
        self._close_slash_popup()
        self._close_ac_popup()
        self._close_history_popup()
        self._close_prompt_context_menu()
        ThemedDropdown.close_any()

        if initial_query is not None:
            self.find_query_var.set(initial_query)
        elif not self._find_bar_open:
            # Pre-fill with active single-line selection if any
            for w in (self.output_text, self.prompt_text):
                try:
                    if w.tag_ranges("sel"):
                        sel = w.get("sel.first", "sel.last").strip()
                        if sel and "\n" not in sel and len(sel) <= 80:
                            self.find_query_var.set(sel)
                            break
                except Exception:
                    pass
        if use_regex is not None:
            self.find_regex_var.set(bool(use_regex))
        if case_sensitive is not None:
            self.find_case_var.set(bool(case_sensitive))

        if not self._find_bar_open:
            self._find_bar_open = True
            self._update_find_bar_theme()
            self._layout_body(force=True)

        self.find_entry.focus_set()
        self.find_entry.selection_range(0, "end")
        self.find_entry.icursor("end")
        if self.find_query_var.get().strip():
            self._apply_results_find(scroll=True, target_line_hint=target_line_hint)
        else:
            self.find_count_lbl.configure(text="", fg=self._theme["muted"])
        return "break"

    def _close_results_find_bar(self) -> None:
        if self._find_after_id is not None:
            try:
                self.after_cancel(self._find_after_id)
            except Exception:
                pass
            self._find_after_id = None
        if not self._find_bar_open:
            return
        self._find_bar_open = False
        self._find_matches = []
        self._find_cur_idx = -1
        try:
            self.output_text.tag_remove("search_hit", "1.0", "end")
            self.output_text.tag_remove("search_hit_cur", "1.0", "end")
        except Exception:
            pass
        self._layout_body(force=True)
        self.prompt_text.focus_set()

    def _on_find_entry_key(self, event: tk.Event) -> None:
        ks = getattr(event, "keysym", "")
        if ks in ("Return", "KP_Enter", "Escape", "F3", "Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R"):
            return
        if self._find_after_id is not None:
            try:
                self.after_cancel(self._find_after_id)
            except Exception:
                pass
        self._find_after_id = self.after(90, lambda: self._apply_results_find(scroll=True))

    def _apply_results_find(self, *, scroll: bool = True, target_line_hint: str | None = None) -> None:
        self._find_after_id = None
        t = self.output_text
        try:
            t.tag_remove("search_hit", "1.0", "end")
            t.tag_remove("search_hit_cur", "1.0", "end")
        except Exception:
            return
        self._find_matches = []
        self._find_cur_idx = -1

        query = self.find_query_var.get()
        use_regex = bool(self.find_regex_var.get())
        case_sens = bool(self.find_case_var.get())
        if not query.strip():
            self.find_count_lbl.configure(text="", fg=self._theme["muted"])
            return

        compiled_rx: re.Pattern[str] | None = None
        if use_regex:
            try:
                compiled_rx = re.compile(query, 0 if case_sens else re.IGNORECASE)
            except re.error:
                self.find_count_lbl.configure(text="Invalid regex", fg=self._computed_colors["danger"])
                return

        full_txt = t.get("1.0", "end-1c")
        if not full_txt:
            self.find_count_lbl.configure(text="0 / 0", fg=self._theme["muted"])
            return

        hint_norm = " ".join(target_line_hint.split()).lower() if target_line_hint else ""
        hint_match_idx: int | None = None

        matches: list[tuple[str, str]] = []
        for line_idx, line_txt in enumerate(full_txt.splitlines(), start=1):
            if not line_txt:
                continue
            score, spans = _find_line_matches(
                line_txt,
                query,
                use_regex=use_regex,
                case_sensitive=case_sens,
                compiled_rx=compiled_rx,
            )
            if score <= 0 or not spans:
                continue
            if hint_norm and hint_match_idx is None:
                norm_ln = " ".join(line_txt.split()).lower()
                if hint_norm in norm_ln or norm_ln in hint_norm:
                    hint_match_idx = len(matches)
            for s, e in spans:
                st_idx = f"{line_idx}.{s}"
                en_idx = f"{line_idx}.{e}"
                matches.append((st_idx, en_idx))
                t.tag_add("search_hit", st_idx, en_idx)

        self._find_matches = matches
        if not matches:
            self.find_count_lbl.configure(text="0 / 0", fg=self._computed_colors["warn"])
            return

        if hint_match_idx is not None:
            self._find_cur_idx = hint_match_idx
        else:
            self._find_cur_idx = 0
        self._highlight_current_find_match(scroll=scroll)

    def _highlight_current_find_match(self, *, scroll: bool = True) -> None:
        t = self.output_text
        t.tag_remove("search_hit_cur", "1.0", "end")
        if not self._find_matches or not (0 <= self._find_cur_idx < len(self._find_matches)):
            return
        st, en = self._find_matches[self._find_cur_idx]
        t.tag_add("search_hit_cur", st, en)
        t.tag_raise("search_hit")
        t.tag_raise("search_hit_cur")
        t.tag_raise("sel")
        self.find_count_lbl.configure(
            text=f"{self._find_cur_idx + 1} / {len(self._find_matches)}",
            fg=self._theme["accent"],
        )
        if scroll:
            self._output_autoscroll = False
            try:
                t.see(st)
                # Nudge view slightly so matched line isn't jammed on the very top/bottom pixel
                t.update_idletasks()
                self._update_scroll_bottom_btn()
            except Exception:
                pass

    def _step_results_find(self, delta: int) -> None:
        if not self._find_matches:
            self._apply_results_find(scroll=True)
            return
        self._find_cur_idx = (self._find_cur_idx + delta) % len(self._find_matches)
        self._highlight_current_find_match(scroll=True)

    def _collect_session_search_records(self, session_name: str, *, include_all: bool = False) -> list[dict[str, object]]:
        """Collect searchable records for one session (Results only by default; everything when include_all=True)."""
        records: list[dict[str, object]] = []
        raw_tr = self.sessions.get(session_name, "")
        if raw_tr:
            turns = _parse_transcript_turns(raw_tr)
            if turns:
                for t in turns:
                    t_num = int(t["index"]) + 1
                    where = f"ComfyUI #{t_num}" if t.get("is_comfy_direct") else f"Entry #{t_num}"
                    body = str(t.get("body") or "")
                    for ln in body.splitlines():
                        s_ln = ln.strip()
                        if not s_ln or s_ln in ("[thinking]", "[/thinking]"):
                            continue
                        records.append(
                            {
                                "session": session_name,
                                "where": where,
                                "text": ln,
                                "is_result": True,
                                "turn_idx": int(t["index"]),
                            }
                        )
            else:
                for ln in raw_tr.splitlines():
                    if ln.strip():
                        records.append(
                            {
                                "session": session_name,
                                "where": "Results",
                                "text": ln,
                                "is_result": True,
                                "turn_idx": -1,
                            }
                        )

        if not include_all:
            return records

        # Include all session metadata, settings, model names, skills, ComfyUI config, history & drafts
        records.append({"session": session_name, "where": "Session", "text": f"Session name: {session_name}", "is_result": False})
        api = self._session_api_base(session_name)
        records.append({"session": session_name, "where": "API", "text": f"API URL: {api}", "is_result": False})

        active_model = self.session_models.get(session_name, "") or self._session_model_for_api(session_name, api)
        if active_model:
            records.append({"session": session_name, "where": "Model", "text": f"Active model: {active_model}", "is_result": False})

        # Per-API & per-model saved settings
        mcfg_map = self.session_model_settings.get(session_name, {})
        if isinstance(mcfg_map, dict):
            for api_k, api_entry in mcfg_map.items():
                if not isinstance(api_entry, dict):
                    continue
                sel_m = str(api_entry.get("_selected_model") or "")
                models_d = api_entry.get("models")
                if isinstance(models_d, dict):
                    for m_name, m_set in models_d.items():
                        if not isinstance(m_set, dict):
                            continue
                        bits = [f"{k}={v}" for k, v in m_set.items() if v is not None]
                        summary = f"Model {m_name} ({api_k}): " + (", ".join(bits) if bits else "defaults")
                        records.append({"session": session_name, "where": "Settings", "text": summary, "is_result": False})
                elif sel_m:
                    records.append({"session": session_name, "where": "Settings", "text": f"Selected model ({api_k}): {sel_m}", "is_result": False})

        # Attached skills
        for sp in self.session_skills.get(session_name, []):
            p = Path(sp)
            records.append({"session": session_name, "where": "Skills", "text": f"Skill: {p.parent.name}/{p.name} ({sp})", "is_result": False})

        # Modes & context info
        modes_txt = (
            f"Online={'ON' if self.session_online.get(session_name, False) else 'OFF'}, "
            f"Images={'ON' if self.session_images.get(session_name, True) else 'OFF'}, "
            f"Diffusion={'ON' if self.session_comfy_enabled.get(session_name, False) else 'OFF'}"
        )
        records.append({"session": session_name, "where": "Modes", "text": modes_txt, "is_result": False})

        ctx_used = int(self.session_ctx_used.get(session_name, 0))
        comp_info = self.session_compress_info.get(session_name, "")
        if ctx_used or comp_info:
            records.append(
                {
                    "session": session_name,
                    "where": "Context",
                    "text": f"Ctx used: {ctx_used:,} tok" + (f" • {comp_info}" if comp_info else ""),
                    "is_result": False,
                }
            )

        # ComfyUI session settings
        comfy_raw = self.session_comfy_settings.get(session_name)
        if isinstance(comfy_raw, dict) and comfy_raw:
            bits = [f"{k}={v}" for k, v in comfy_raw.items() if v is not None and str(v).strip() != ""]
            if bits:
                records.append({"session": session_name, "where": "ComfyUI cfg", "text": "ComfyUI: " + ", ".join(bits), "is_result": False})

        # Session Workspace settings
        ws_raw = self.session_workspaces.get(session_name)
        if isinstance(ws_raw, dict) and ws_raw.get("dir"):
            ws_lbl = f"Workspace: {ws_raw.get('dir')} (enabled={ws_raw.get('enabled')}, mode={ws_raw.get('mode')})"
            records.append({"session": session_name, "where": "Workspace", "text": ws_lbl, "is_result": False})

        # Prompt history & unsent draft
        for h_item in self._get_session_prompt_history(session_name):
            records.append({"session": session_name, "where": "History", "text": h_item, "is_result": False})
        draft = self._session_drafts.get(session_name, "")
        if draft:
            records.append({"session": session_name, "where": "Draft", "text": draft, "is_result": False})

        return records

    def _run_global_search_query(
        self,
        query: str,
        *,
        use_regex: bool = False,
        case_sensitive: bool = False,
        include_all: bool = False,
        max_results: int = 300,
    ) -> tuple[list[dict[str, object]], str | None]:
        """Search across all sessions (returns `(matches, error_message)`)."""
        if not query or not query.strip():
            return [], None
        compiled_rx: re.Pattern[str] | None = None
        if use_regex:
            try:
                compiled_rx = re.compile(query, 0 if case_sensitive else re.IGNORECASE)
            except re.error as exc:
                return [], f"Invalid regex: {exc}"

        active_sess = self.session_var.get()
        hits: list[dict[str, object]] = []
        for sess_idx, sess_name in enumerate(self.sessions.keys()):
            recs = self._collect_session_search_records(sess_name, include_all=include_all)
            for rec_idx, rec in enumerate(recs):
                txt = str(rec["text"])
                score, spans = _find_line_matches(
                    txt,
                    query,
                    use_regex=use_regex,
                    case_sensitive=case_sensitive,
                    compiled_rx=compiled_rx,
                )
                if score <= 0:
                    continue
                hits.append(
                    {
                        "session": sess_name,
                        "where": str(rec["where"]),
                        "text": txt,
                        "snippet": _make_match_snippet(txt, spans, max_len=115),
                        "spans": spans,
                        "score": score,
                        "is_result": bool(rec.get("is_result")),
                        "is_active": sess_name == active_sess,
                        "sess_idx": sess_idx,
                        "rec_idx": rec_idx,
                    }
                )
        # Active session first, then strongest match score, then session order & newest within session
        hits.sort(key=lambda h: (0 if h["is_active"] else 1, -int(h["score"]), int(h["sess_idx"]), -int(h["rec_idx"])))
        return hits[:max_results], None

    def _center_dialog(self, win: tk.Toplevel) -> None:
        """Center a Toplevel dialog over the main application window."""
        try:
            win.update_idletasks()
            w = win.winfo_width() if win.winfo_width() > 1 else win.winfo_reqwidth()
            h = win.winfo_height() if win.winfo_height() > 1 else win.winfo_reqheight()
            px = self.winfo_rootx() + max(20, (self.winfo_width() - w) // 2)
            py = self.winfo_rooty() + max(20, (self.winfo_height() - h) // 2)
            win.geometry(f"+{px}+{py}")
        except Exception:
            pass

    def _open_global_search_dialog(self) -> str:
        """Open themed Global Search across all sessions (Ctrl+Shift+F)."""
        ThemedDropdown.close_any()
        self._close_slash_popup()
        self._close_ac_popup()
        self._close_history_popup()
        self._close_prompt_context_menu()
        self._hide_tooltip()
        self._sync_sessions_from_disk_if_changed()

        if self._global_search_win is not None:
            try:
                if self._global_search_win.winfo_exists():
                    self._global_search_win.lift()
                    self._global_search_win.focus_force()
                    return "break"
            except Exception:
                self._global_search_win = None

        bg = self._theme["bg"]
        panel = self._theme["panel"]
        text = self._theme["text"]
        accent = self._theme["accent"]
        muted = self._theme["muted"]
        danger = self._computed_colors["danger"]
        border = self._computed_colors["border_subtle"]
        dark_fg = self._computed_colors["dark_fg"]
        ui_sz = self._font_size
        small_sz = max(MIN_FONT_SIZE, ui_sz - 1)
        mono_font = ("monospace", small_sz)

        win = tk.Toplevel(self)
        self._global_search_win = win
        win.title("Global Search — All Sessions")
        win.configure(bg=bg)
        win.geometry("860x540")
        win.minsize(620, 380)
        win.transient(self)

        def _close() -> None:
            self._global_search_win = None
            try:
                win.destroy()
            except Exception:
                pass

        win.protocol("WM_DELETE_WINDOW", _close)

        outer = tk.Frame(win, bg=bg)
        outer.pack(fill="both", expand=True, padx=14, pady=12)

        # Top search controls
        top_row = tk.Frame(outer, bg=bg)
        top_row.pack(fill="x", pady=(0, 8))
        tk.Label(
            top_row,
            text="\uf002",
            bg=bg,
            fg=accent,
            font=("monospace", ui_sz + 1, "bold"),
        ).pack(side="left", padx=(0, 8))

        initial_q = self.find_query_var.get().strip() if self._find_bar_open else ""
        q_var = tk.StringVar(value=initial_q)
        regex_var = tk.BooleanVar(value=bool(self.find_regex_var.get()) if self._find_bar_open else False)
        case_var = tk.BooleanVar(value=bool(self.find_case_var.get()) if self._find_bar_open else False)
        all_data_var = tk.BooleanVar(value=False)

        q_entry = tk.Entry(
            top_row,
            textvariable=q_var,
            bg=panel,
            fg=text,
            insertbackground=accent,
            insertofftime=300 if self.cursor_blink_var.get() else 0,
            selectbackground=accent,
            selectforeground=dark_fg,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=border,
            highlightcolor=accent,
            font=mono_font,
        )
        q_entry.pack(side="left", fill="x", expand=True, ipady=4, padx=(0, 8))

        opts_row = tk.Frame(outer, bg=bg)
        opts_row.pack(fill="x", pady=(0, 8))

        regex_cb = ttk.Checkbutton(opts_row, text=".*", variable=regex_var, cursor="hand2")
        regex_cb.pack(side="left", padx=(0, 12))
        self._attach_tooltip(regex_cb, "Use regular expression (Regex)")
        case_cb = ttk.Checkbutton(opts_row, text="Aa", variable=case_var, cursor="hand2")
        case_cb.pack(side="left", padx=(0, 14))
        self._attach_tooltip(case_cb, "Match case")
        all_cb = ttk.Checkbutton(
            opts_row,
            text="All session data (settings, models, skills, API, history, drafts)",
            variable=all_data_var,
            cursor="hand2",
        )
        all_cb.pack(side="left")

        summary_lbl = tk.Label(
            opts_row,
            text="Type to search Results across all sessions",
            bg=bg,
            fg=muted,
            font=("sans-serif", small_sz),
            anchor="e",
        )
        summary_lbl.pack(side="right")

        # Results Treeview
        tree_wrap = tk.Frame(outer, bg=panel, highlightthickness=1, highlightbackground=border, bd=0)
        tree_wrap.pack(fill="both", expand=True, pady=(0, 8))
        tree_scroll = ttk.Scrollbar(tree_wrap, orient="vertical", style="Vertical.TScrollbar")
        tree = ttk.Treeview(
            tree_wrap,
            columns=("session", "where", "snippet"),
            show="headings",
            selectmode="browse",
            yscrollcommand=tree_scroll.set,
        )
        tree_scroll.configure(command=tree.yview)
        tree.heading("session", text="Session", anchor="w")
        tree.heading("where", text="Where", anchor="w")
        tree.heading("snippet", text="Match", anchor="w")
        tree.column("session", width=150, minwidth=90, stretch=False)
        tree.column("where", width=110, minwidth=80, stretch=False)
        tree.column("snippet", width=540, minwidth=200, stretch=True)
        tree.pack(side="left", fill="both", expand=True)
        tree_scroll.pack(side="right", fill="y")

        # Full-line preview box at bottom
        preview = tk.Text(
            outer,
            height=3,
            wrap="word",
            state="disabled",
            bg=panel,
            fg=text,
            relief="flat",
            highlightthickness=1,
            highlightbackground=border,
            padx=8,
            pady=5,
            font=mono_font,
        )
        preview.tag_configure("gs_hit", background=self._computed_colors["warn"], foreground=dark_fg)
        preview.pack(fill="x", pady=(0, 8))

        bot = tk.Frame(outer, bg=bg)
        bot.pack(fill="x")
        tk.Label(
            bot,
            text="↑/↓ select • Enter or double-click to jump • Esc close",
            bg=bg,
            fg=muted,
            font=("sans-serif", max(MIN_FONT_SIZE, ui_sz - 2)),
        ).pack(side="left")

        current_hits: list[dict[str, object]] = []
        iid_to_hit: dict[str, dict[str, object]] = {}
        search_after: list[str | None] = [None]

        def _update_preview(_e: object = None) -> None:
            sel = tree.selection()
            hit = iid_to_hit.get(sel[0]) if sel else None
            preview.configure(state="normal")
            preview.delete("1.0", "end")
            if hit is not None:
                txt = str(hit["text"])
                preview.insert("1.0", txt)
                for s, e in hit.get("spans") or []:  # type: ignore[union-attr]
                    preview.tag_add("gs_hit", f"1.0+{int(s)}c", f"1.0+{int(e)}c")
            preview.configure(state="disabled")

        def _jump_to_selected(_e: object = None) -> None:
            sel = tree.selection()
            if not sel:
                return
            hit = iid_to_hit.get(sel[0])
            if not hit:
                return
            target_sess = str(hit["session"])
            is_res = bool(hit.get("is_result"))
            matched_txt = str(hit["text"])
            where = str(hit["where"])
            q_str = q_var.get()
            rx_flag = bool(regex_var.get())
            cs_flag = bool(case_var.get())
            _close()

            if target_sess != self.session_var.get():
                self._remote_locks = _scan_remote_session_locks()
                if target_sess in self._remote_locks:
                    self._open_locked_session_dialog(target_sess, on_startup=False)
                    return
                self._switch_to_session(target_sess, forced=False)

            if is_res:
                self._open_results_find_bar(
                    initial_query=q_str,
                    use_regex=rx_flag,
                    case_sensitive=cs_flag,
                    target_line_hint=matched_txt,
                )
            else:
                flat = " ".join(matched_txt.split())
                if len(flat) > 90:
                    flat = flat[:87].rstrip() + "…"
                self.status_var.set(f"\uf002  [{target_sess} • {where}] {flat}")

        ttk.Button(bot, text="Close", command=_close, style="TButton").pack(side="right", padx=(8, 0))
        ttk.Button(bot, text="Jump to Match", command=_jump_to_selected, style="Accent.TButton").pack(side="right")

        def _do_search() -> None:
            search_after[0] = None
            q = q_var.get()
            tree.delete(*tree.get_children())
            iid_to_hit.clear()
            current_hits.clear()
            if not q.strip():
                scope_lbl = "all session data" if all_data_var.get() else "Results"
                summary_lbl.configure(text=f"Type to search {scope_lbl} across all sessions", fg=muted)
                _update_preview()
                return
            hits, err = self._run_global_search_query(
                q,
                use_regex=bool(regex_var.get()),
                case_sensitive=bool(case_var.get()),
                include_all=bool(all_data_var.get()),
            )
            if err:
                summary_lbl.configure(text=err, fg=danger)
                _update_preview()
                return
            current_hits.extend(hits)
            sess_seen: set[str] = set()
            for idx, h in enumerate(hits):
                s_name = str(h["session"])
                sess_seen.add(s_name)
                iid = f"gs_{idx}"
                iid_to_hit[iid] = h
                tree.insert("", "end", iid=iid, values=(s_name, str(h["where"]), str(h["snippet"])))
            if hits:
                first_iid = "gs_0"
                tree.selection_set(first_iid)
                tree.focus(first_iid)
                tree.see(first_iid)
                n_s = len(sess_seen)
                scope_suffix = " (all data)" if all_data_var.get() else ""
                summary_lbl.configure(
                    text=f"{len(hits)} {'match' if len(hits) == 1 else 'matches'} across {n_s} {'session' if n_s == 1 else 'sessions'}{scope_suffix}",
                    fg=accent,
                )
            else:
                summary_lbl.configure(text="0 matches", fg=self._computed_colors["warn"])
            _update_preview()

        def _schedule_search(_e: object = None) -> None:
            if search_after[0] is not None:
                try:
                    win.after_cancel(search_after[0])
                except Exception:
                    pass
            search_after[0] = win.after(110, _do_search)

        def _move_tree(delta: int) -> str:
            kids = tree.get_children()
            if not kids:
                return "break"
            sel = tree.selection()
            cur = kids.index(sel[0]) if (sel and sel[0] in kids) else 0
            nxt = kids[(cur + delta) % len(kids)]
            tree.selection_set(nxt)
            tree.focus(nxt)
            tree.see(nxt)
            _update_preview()
            return "break"

        regex_cb.configure(command=_do_search)
        case_cb.configure(command=_do_search)
        all_cb.configure(command=_do_search)
        tree.bind("<<TreeviewSelect>>", _update_preview)
        tree.bind("<Double-Button-1>", _jump_to_selected)
        tree.bind("<Return>", _jump_to_selected)
        q_entry.bind("<KeyRelease>", lambda e: None if getattr(e, "keysym", "") in ("Up", "Down", "Return", "KP_Enter", "Escape") else _schedule_search())
        q_entry.bind("<Down>", lambda _e: _move_tree(1))
        q_entry.bind("<Up>", lambda _e: _move_tree(-1))
        q_entry.bind("<Return>", lambda _e: (_jump_to_selected(), "break")[1])
        q_entry.bind("<KP_Enter>", lambda _e: (_jump_to_selected(), "break")[1])
        win.bind("<Escape>", lambda _e: (_close(), "break")[1])

        self._center_dialog(win)
        q_entry.focus_set()
        q_entry.selection_range(0, "end")
        if initial_q:
            _do_search()
        return "break"

    def _set_font_size(self, size: int) -> str:
        clamped = max(MIN_FONT_SIZE, min(MAX_FONT_SIZE, int(size)))
        if clamped != self._font_size:
            self._font_size = clamped
            self._apply_theme_live()
            self._save_config()
        self.status_var.set(f"Font size: {self._font_size}pt — saved")
        return "break"

    def _images_display_enabled(self) -> bool:
        return bool(self.images_var.get())

    def _web_image_network_allowed(self) -> bool:
        return bool(self.auto_search_var.get()) and bool(self.images_var.get())

    def _session_comfy_config(self, session_name: str | None = None) -> dict[str, object]:
        sess = session_name if session_name is not None else self.session_var.get()
        cfg = _sanitize_comfy_settings(self.session_comfy_settings.get(sess, {}))
        if not cfg.get("url"):
            cfg["url"] = self._comfy_default_url
        if not cfg.get("workflow"):
            wf_path = _resolve_comfy_workflow_path("")
            if wf_path is not None:
                cfg["workflow"] = wf_path.name
        return cfg

    def _update_comfy_controls(self) -> None:
        enabled = bool(self.comfy_var.get())
        if hasattr(self, "comfy_btn"):
            if enabled:
                self.comfy_btn.configure(text="\uf1fc  ComfyUI", style="AccentOutline.TButton")
            else:
                self.comfy_btn.configure(text="\uf1fc  ComfyUI", style="TButton")
        if hasattr(self, "direct_comfy_btn"):
            self.direct_comfy_btn.configure(state="disabled" if self._busy else "normal")
        self._update_skills_button()
        if hasattr(self, "body_host") and self._last_body_w > 0:
            self._layout_body()

    def _comfy_tooltip_text(self) -> str:
        enabled = bool(self.comfy_var.get())
        cfg = self._session_comfy_config()
        url = str(cfg.get("url") or self._comfy_default_url)
        wf_name = str(cfg.get("workflow") or "")
        wf_disp = Path(wf_name).stem if wf_name else "(none)"
        state = "ON (private LAN)" if enabled else "OFF"
        parts = [f"Diffusion / ComfyUI image generation: {state} (toggle Ctrl+Shift+G, config Alt+G)", f"Server: {url} • Workflow: {wf_disp}"]
        ov: list[str] = []
        if cfg.get("megapixels") is not None:
            ov.append(f"{cfg['megapixels']} MP")
        if cfg.get("aspect_ratio"):
            ov.append(str(cfg["aspect_ratio"]))
        if int(cfg.get("batch_count") or 1) > 1:
            ov.append(f"batch ×{int(cfg['batch_count'])}")
        if cfg.get("steps") is not None:
            ov.append(f"{cfg['steps']} steps")
        if cfg.get("cfg") is not None:
            ov.append(f"cfg {cfg['cfg']}")
        ov.append(f"thumb {self._comfy_thumb_px}px")
        if ov:
            parts.append("Settings: " + " • ".join(ov))
        return "\n".join(parts)

    # ---------------------------
    # Session Workspace (local Markdown / text / data folder sandbox)
    # ---------------------------

    def _session_workspace_config(self, session_name: str | None = None) -> dict[str, object]:
        sess = session_name if session_name is not None else self.session_var.get()
        return _sanitize_workspace_config(self.session_workspaces.get(sess, {}))

    def _active_workspace_root(self, session_name: str | None = None) -> Path | None:
        cfg = self._session_workspace_config(session_name)
        if not cfg.get("enabled"):
            return None
        raw_dir = str(cfg.get("dir") or "").strip()
        if not raw_dir:
            return None
        try:
            p = Path(raw_dir).expanduser().resolve(strict=True)
            return p if p.is_dir() else None
        except Exception:
            return None

    def _update_workspace_button(self) -> None:
        if not hasattr(self, "workspace_btn"):
            return
        root = self._active_workspace_root()
        if root is not None:
            files = _list_workspace_files(root)
            self.workspace_btn.configure(
                text=f"\uf07b  Workspace ({len(files)})",
                style="AccentOutline.TButton",
            )
        else:
            self.workspace_btn.configure(text="\uf07b  Workspace", style="TButton")
        self._refresh_ws_doc_controls()
        self._update_skills_button()

    # ---------------------------
    # Second Column: Live Workspace Document & Inline Approval/Diff Pane
    # ---------------------------

    def _is_ws_doc_pane_visible(self) -> bool:
        if self._pending_ws_approval is not None:
            return True
        if self._active_workspace_root() is None:
            return False
        return bool(self._session_workspace_config().get("pane_open", False))

    def _update_ws_doc_pane_theme(self) -> None:
        if not hasattr(self, "ws_doc_header"):
            return
        code_bg = self._computed_colors["code_bg"]
        border = self._computed_colors["border_subtle"]
        accent = self._theme["accent"]
        muted = self._theme["muted"]
        ap_font = ("monospace", max(MIN_FONT_SIZE, self._font_size - 1), "bold")
        info_font = ("monospace", max(MIN_FONT_SIZE, self._font_size - 2))
        self.ws_doc_header.configure(bg=code_bg, highlightbackground=border)
        if hasattr(self, "ws_doc_approval_bar"):
            self.ws_doc_approval_bar.configure(bg=code_bg, highlightbackground=accent)
            self.ws_doc_approval_lbl.configure(bg=code_bg, fg=accent, font=ap_font)
        if hasattr(self, "ws_doc_info_bar"):
            self.ws_doc_info_bar.configure(bg=code_bg, highlightbackground=border)
            self.ws_doc_info_left.configure(bg=code_bg, fg=muted, font=info_font)
            self.ws_doc_info_right.configure(bg=code_bg, font=info_font)

    def _update_ws_doc_info_bar(
        self,
        rel: str = "",
        content: str = "",
        *,
        is_diff_view: bool = False,
        added: int = 0,
        removed: int = 0,
    ) -> None:
        if not hasattr(self, "ws_doc_info_left"):
            return
        sess = self.session_var.get()
        cfg = self._session_workspace_config(sess)
        accent = self._theme["accent"]
        muted = self._theme["muted"]
        warn = self._computed_colors["warn"]
        success = self._computed_colors["success"]

        if not rel or rel == "(no documents)":
            self.ws_doc_info_left.configure(text="No document selected")
            self.ws_doc_info_right.configure(text="", fg=muted)
            return

        ext = Path(rel).suffix.lower()
        fmt_map = {
            ".md": "Markdown",
            ".markdown": "Markdown",
            ".txt": "Text",
            ".rst": "reST",
            ".org": "Org",
            ".log": "Log",
            ".json": "JSON",
            ".yaml": "YAML",
            ".yml": "YAML",
            ".toml": "TOML",
            ".csv": "CSV",
            ".tsv": "TSV",
            ".ini": "INI",
            ".conf": "Conf",
            ".xml": "XML",
        }
        base_fmt = fmt_map.get(ext, ext.lstrip(".").upper() or "Text")
        if is_diff_view:
            view_fmt = f"Diff ({base_fmt})"
        elif self.formatted_mode_var.get():
            view_fmt = base_fmt
        else:
            view_fmt = f"Raw ({base_fmt})"

        n_lines = len(content.splitlines()) if content else 0
        n_words = len(content.split()) if content else 0
        n_bytes = len(content.encode("utf-8")) if content else 0
        est_tok = max(1, n_bytes // 4) if n_bytes else 0
        sz_str = f"{n_bytes} B" if n_bytes < 1024 else f"{n_bytes / 1024:.1f} KB"
        if is_diff_view and (added or removed):
            left_txt = f"{view_fmt} • +{added}/-{removed}L"
        else:
            left_txt = f"{view_fmt} • {n_lines}L • {n_words}W • ~{est_tok:,} tok • {sz_str}"
        self.ws_doc_info_left.configure(text=left_txt)

        ed = self._editing_workspace_file
        editing_this = ed is not None and str(ed.get("rel") or "") == rel and ed.get("session") == sess
        if self._pending_ws_approval is not None:
            self.ws_doc_info_right.configure(text="Approval pending", fg=accent)
        elif editing_this:
            is_dirty = self.prompt_text.get("1.0", "end-1c") != str(ed.get("orig_content", ""))
            if is_dirty:
                self.ws_doc_info_right.configure(text="● unsaved • Ctrl+Enter commit", fg=warn)
            else:
                self.ws_doc_info_right.configure(text="Editing in Prompt", fg=accent)
        else:
            mode_lbl = "YOLO" if cfg.get("mode") == "yolo" else "Approval/Diff"
            last_info = self._ws_doc_last_diffs.get(f"{sess}::{rel}")
            if last_info:
                a_l = int(last_info.get("added") or 0)
                r_l = int(last_info.get("removed") or 0)
                self.ws_doc_info_right.configure(text=f"+{a_l}/-{r_l}L • {mode_lbl}", fg=success)
            else:
                self.ws_doc_info_right.configure(text=mode_lbl, fg=muted)

    def _refresh_ws_doc_controls(self) -> None:
        sess = self.session_var.get()
        root = self._active_workspace_root(sess)
        cfg = self._session_workspace_config(sess)
        if hasattr(self, "ws_doc_toggle_btn"):
            if root is not None:
                if not self.ws_doc_toggle_btn.winfo_manager():
                    self.ws_doc_toggle_btn.pack(side="left", padx=(0, 6), before=self.find_results_btn)
                is_open = bool(cfg.get("pane_open", False)) or (self._pending_ws_approval is not None)
                self.ws_doc_toggle_btn.configure(style="AccentOutline.TButton" if is_open else "SymbolOutline.TButton")
            else:
                if self.ws_doc_toggle_btn.winfo_manager():
                    self.ws_doc_toggle_btn.pack_forget()

        if not hasattr(self, "ws_doc_combo"):
            return
        if root is None:
            self.ws_doc_combo.set_values([])
            self.ws_doc_var.set("")
            if hasattr(self, "ws_doc_diff_btn") and self.ws_doc_diff_btn.winfo_manager():
                self.ws_doc_diff_btn.pack_forget()
            return

        files = _list_workspace_files(root)
        rels = [str(f["rel"]) for f in files]
        self.ws_doc_combo.set_values(rels)
        active_doc = str(cfg.get("active_doc") or "").strip()
        if active_doc and active_doc not in rels:
            # Allow newly created file currently in Prompt or pending approval
            ed = self._editing_workspace_file
            pend = self._pending_ws_approval
            if not (
                (ed is not None and str(ed.get("rel") or "") == active_doc)
                or (pend is not None and str(pend.get("rel") or "") == active_doc)
            ):
                active_doc = rels[0] if rels else ""
        elif not active_doc and rels:
            active_doc = rels[0]
            if sess in self.session_workspaces:
                self.session_workspaces[sess]["active_doc"] = active_doc
        self.ws_doc_var.set(active_doc if active_doc else "(no documents)")

        # Show "Diff" toggle pill if this doc has a recent recorded diff OR unsaved Prompt edits vs disk
        ed = self._editing_workspace_file
        has_unsaved_prompt_diff = (
            ed is not None
            and str(ed.get("rel") or "") == active_doc
            and ed.get("session") == sess
            and self.prompt_text.get("1.0", "end-1c") != str(ed.get("orig_content", ""))
        )
        has_last_diff = bool(
            active_doc
            and self._pending_ws_approval is None
            and (f"{sess}::{active_doc}" in self._ws_doc_last_diffs or has_unsaved_prompt_diff)
        )
        if hasattr(self, "ws_doc_diff_btn"):
            if has_last_diff:
                if not self.ws_doc_diff_btn.winfo_manager():
                    self.ws_doc_diff_btn.pack(side="right", padx=(2, 2), pady=2, before=self.ws_doc_edit_btn)
                self.ws_doc_diff_btn.configure(
                    text="Doc" if self._ws_doc_show_diff else "Diff",
                    style="AccentOutline.TButton" if self._ws_doc_show_diff else "TButton",
                )
            elif self.ws_doc_diff_btn.winfo_manager():
                self.ws_doc_diff_btn.pack_forget()

    def _set_ws_doc_pane_open(self, open_flag: bool, *, save: bool = True) -> None:
        sess = self.session_var.get()
        if not sess:
            return
        if self._active_workspace_root(sess) is None:
            if open_flag:
                self._open_workspace_dialog()
            return
        cfg = self._session_workspace_config(sess)
        cfg["pane_open"] = bool(open_flag)
        if open_flag and not cfg.get("active_doc"):
            root = self._active_workspace_root(sess)
            if root is not None:
                files = _list_workspace_files(root)
                if files:
                    cfg["active_doc"] = str(files[0]["rel"])
        self.session_workspaces[sess] = cfg
        self._dirty_sessions.add(sess)
        if not open_flag:
            self._ws_doc_show_diff = False
        self._refresh_ws_doc_controls()
        if open_flag:
            self._render_ws_doc_pane()
        self._layout_body(force=True)
        if save:
            self._schedule_save_config()

    def _toggle_ws_doc_pane(self) -> str:
        if self._active_workspace_root() is None:
            self._open_workspace_dialog()
            return "break"
        cur = bool(self._session_workspace_config().get("pane_open", False))
        self._set_ws_doc_pane_open(not cur, save=True)
        self.status_var.set(f"\uf15c  Workspace document pane {'opened' if not cur else 'hidden'} — saved")
        return "break"

    def _open_ws_doc_picker(self) -> str:
        """Open the Workspace Document dropdown switcher (Alt+F), opening the Document column if hidden."""
        root = self._active_workspace_root()
        if root is None:
            self._open_workspace_dialog()
            return "break"
        files = _list_workspace_files(root)
        if not files:
            self.status_var.set("Workspace has no documents yet — use /new <file.md> or Alt+W")
            return "break"
        if not self._is_ws_doc_pane_visible():
            self._set_ws_doc_pane_open(True, save=True)
        else:
            self._refresh_ws_doc_controls()
        self.after_idle(lambda: self._focus_dropdown(self.ws_doc_combo, open_list=True))
        return "break"

    def _cycle_ws_doc(self, delta: int) -> str:
        """Cycle to previous/next document in the active session's Workspace (Alt+[/] or Alt+PgUp/PgDn)."""
        root = self._active_workspace_root()
        if root is None:
            self.status_var.set("Attach a Workspace folder first (Alt+W)")
            return "break"
        files = _list_workspace_files(root)
        if not files:
            self.status_var.set("Workspace has no documents yet")
            return "break"
        rels = [str(f["rel"]) for f in files]
        cur = self.ws_doc_var.get().strip()
        if cur in rels:
            nxt = rels[(rels.index(cur) + delta) % len(rels)]
        else:
            nxt = rels[0] if delta >= 0 else rels[-1]
        self._show_ws_doc(nxt, open_pane=True, show_diff=False, save=True, scroll_top=True)
        self.status_var.set(f"\uf15c  Workspace doc: {nxt} ({rels.index(nxt) + 1}/{len(rels)})")
        return "break"

    def _on_ws_doc_selected(self, chosen: str) -> None:
        if not chosen or chosen == "(no documents)":
            return
        self._show_ws_doc(chosen, open_pane=True, show_diff=False, save=True)

    def _show_ws_doc(
        self,
        rel_path: str,
        *,
        open_pane: bool = True,
        show_diff: bool = False,
        save: bool = True,
        scroll_top: bool = False,
    ) -> None:
        sess = self.session_var.get()
        if not sess or self._active_workspace_root(sess) is None:
            return
        cfg = self._session_workspace_config(sess)
        cfg["active_doc"] = rel_path.strip()
        if open_pane:
            cfg["pane_open"] = True
        self.session_workspaces[sess] = cfg
        self._dirty_sessions.add(sess)
        self._ws_doc_show_diff = bool(show_diff)
        self._refresh_ws_doc_controls()
        self._render_ws_doc_pane(scroll_top=scroll_top)
        self._layout_body(force=True)
        if save:
            self._schedule_save_config()

    def _toggle_ws_doc_last_diff(self) -> None:
        self._ws_doc_show_diff = not self._ws_doc_show_diff
        self._refresh_ws_doc_controls()
        self._render_ws_doc_pane(scroll_top=True)

    def _open_active_ws_doc_external(self) -> None:
        root = self._active_workspace_root()
        rel = self.ws_doc_var.get().strip()
        if root is None or not rel or rel == "(no documents)":
            return
        target, _r, _err = _resolve_workspace_path(root, rel, must_exist=True)
        if target is not None:
            _open_url_in_default_browser(target.as_uri())

    def _edit_active_ws_doc_in_prompt(self) -> None:
        rel = self.ws_doc_var.get().strip()
        if not rel or rel == "(no documents)":
            self._open_workspace_dialog()
            return
        self._open_workspace_file_in_prompt(rel, create_if_missing=False)

    def _schedule_ws_doc_live_preview(self) -> None:
        if self._ws_doc_preview_after_id is not None:
            try:
                self.after_cancel(self._ws_doc_preview_after_id)
            except Exception:
                pass
            self._ws_doc_preview_after_id = None
        if self._editing_workspace_file is None or not self._is_ws_doc_pane_visible():
            return
        if self._pending_ws_approval is not None:
            return
        self._ws_doc_preview_after_id = self.after(180, self._flush_ws_doc_live_preview)

    def _ws_doc_anchor_fraction_for_widget_y(self, target_screen_y: float, fallback: float = 0.5) -> float:
        """Convert an absolute screen Y coordinate into a [0.08..0.90] vertical anchor fraction inside ws_doc_text."""
        dt = self.ws_doc_text
        try:
            dt_y = float(dt.winfo_rooty())
            dt_h = float(dt.winfo_height())
            if dt_h > 40:
                return max(0.08, min(0.90, (target_screen_y - dt_y) / dt_h))
        except Exception:
            pass
        return fallback

    def _scroll_ws_doc_to_line(self, target_dt_line: int | None, fallback_frac: float, anchor_vp: float) -> None:
        """Scroll ws_doc_text so `target_dt_line` sits at `anchor_vp` (0=top..1=bottom) inside its viewport."""
        dt = self.ws_doc_text
        try:
            dt_total = max(1, int(dt.index("end-1c").split(".")[0]))
            first_v, last_v = dt.yview()
            vis_span = max(0.05, float(last_v) - float(first_v))
            if vis_span >= 0.99:
                return
            center_frac = ((target_dt_line - 1) / max(1, dt_total - 1)) if target_dt_line is not None else fallback_frac
            desired_top = max(0.0, min(1.0 - vis_span, center_frac - vis_span * anchor_vp))
            dt.yview_moveto(desired_top)
        except Exception:
            pass

    def _find_rendered_anchor_line(self, anchor_text: str, approx_frac: float) -> int | None:
        dt = self.ws_doc_text
        if not anchor_text:
            return None
        try:
            rendered_lines = dt.get("1.0", "end-1c").splitlines()
        except Exception:
            return None
        dt_total = len(rendered_lines)
        if dt_total <= 1:
            return None
        approx_line = max(1, min(dt_total, int(round(approx_frac * (dt_total - 1))) + 1))
        best_dist = 10**9
        best_idx: int | None = None
        for idx, r_ln in enumerate(rendered_lines, start=1):
            r_low = r_ln.lower()
            if anchor_text in r_low or (len(anchor_text) >= 12 and anchor_text[:20] in r_low):
                dist = abs(idx - approx_line)
                if dist < best_dist:
                    best_dist = dist
                    best_idx = idx
        return best_idx

    def _sync_ws_doc_scroll_to_prompt(self) -> None:
        """Scroll Column 2 (`ws_doc_text`) so the line being edited aligns horizontally with the Prompt cursor."""
        ed = self._editing_workspace_file
        if ed is None or not self._is_ws_doc_pane_visible() or self._pending_ws_approval is not None:
            return
        if self._ws_doc_show_diff:
            return
        rel = str(ed.get("rel") or "")
        if not rel or self.ws_doc_var.get().strip() != rel:
            return
        pt = self.prompt_text
        dt = self.ws_doc_text
        try:
            cur_line = int(pt.index("insert").split(".")[0])
            pt_total = max(1, int(pt.index("end-1c").split(".")[0]))
            dt_total = max(1, int(dt.index("end-1c").split(".")[0]))
        except Exception:
            return
        if dt_total <= 1:
            return
        if cur_line <= 1:
            dt.yview_moveto(0.0)
            return
        if cur_line >= pt_total:
            dt.yview_moveto(1.0)
            return

        # Compute exact horizontal alignment anchor from Prompt cursor's screen Y inside full-height Column 2!
        anchor_vp = 0.78
        try:
            pt_root_y = float(pt.winfo_rooty())
            dl = pt.dlineinfo("insert")
            if dl is not None:
                cursor_screen_y = pt_root_y + float(dl[1]) + float(dl[3]) * 0.5
            else:
                cursor_screen_y = pt_root_y + float(pt.winfo_height()) * 0.5
            anchor_vp = self._ws_doc_anchor_fraction_for_widget_y(cursor_screen_y, fallback=0.78)
        except Exception:
            pass

        frac = (cur_line - 1) / max(1, pt_total - 1)
        target_dt_line: int | None = None
        if not self.formatted_mode_var.get():
            target_dt_line = max(1, min(dt_total, cur_line))
        else:
            anchor = ""
            for probe in range(cur_line, max(0, cur_line - 5), -1):
                raw_ln = pt.get(f"{probe}.0", f"{probe}.end").strip()
                if not raw_ln:
                    continue
                cleaned = re.sub(r"^(?:#{1,6}\s+|[-*+]\s+|\d+\.\s+|>\s*)+", "", raw_ln)
                cleaned = cleaned.replace("**", "").replace("__", "").replace("`", "").strip()
                if len(cleaned) >= 4:
                    anchor = cleaned[:48].lower()
                    break
            target_dt_line = self._find_rendered_anchor_line(anchor, frac)
        self._scroll_ws_doc_to_line(target_dt_line, frac, anchor_vp)

    def _sync_ws_doc_scroll_to_results_diff(self, diff_txt: str, full_content: str) -> None:
        """Scroll Column 2 so the LLM's first changed hunk aligns horizontally with the Results viewport."""
        if not self._is_ws_doc_pane_visible() or self._pending_ws_approval is not None or self._ws_doc_show_diff:
            return
        dt = self.ws_doc_text
        try:
            dt_total = max(1, int(dt.index("end-1c").split(".")[0]))
        except Exception:
            return
        if dt_total <= 1:
            return

        # Horizontal alignment anchor matching Results viewport (~40% down Results height)
        anchor_vp = 0.30
        try:
            ot = self.output_text
            ot_h = float(ot.winfo_height())
            if ot_h > 40:
                res_screen_y = float(ot.winfo_rooty()) + ot_h * 0.40
                anchor_vp = self._ws_doc_anchor_fraction_for_widget_y(res_screen_y, fallback=0.30)
        except Exception:
            pass

        # Parse first changed hunk line number & first added text snippet from unified diff
        new_start_line: int | None = None
        first_added_anchor = ""
        for ln in diff_txt.splitlines():
            if new_start_line is None and ln.startswith("@@"):
                m_h = re.search(r"\+(\d+)", ln)
                if m_h:
                    new_start_line = max(1, int(m_h.group(1)))
            elif ln.startswith("+") and not ln.startswith("+++") and not first_added_anchor:
                raw_add = ln[1:].strip()
                cleaned = re.sub(r"^(?:#{1,6}\s+|[-*+]\s+|\d+\.\s+|>\s*)+", "", raw_add)
                cleaned = cleaned.replace("**", "").replace("__", "").replace("`", "").strip()
                if len(cleaned) >= 4:
                    first_added_anchor = cleaned[:48].lower()

        src_total = max(1, len(full_content.splitlines()))
        frac = ((new_start_line - 1) / max(1, src_total - 1)) if new_start_line is not None else 0.0
        target_dt_line: int | None = None
        if not self.formatted_mode_var.get():
            target_dt_line = max(1, min(dt_total, new_start_line)) if new_start_line is not None else 1
        elif first_added_anchor:
            target_dt_line = self._find_rendered_anchor_line(first_added_anchor, frac)
        self._scroll_ws_doc_to_line(target_dt_line, frac, anchor_vp)

    def _flush_ws_doc_live_preview(self) -> None:
        self._ws_doc_preview_after_id = None
        ed = self._editing_workspace_file
        if ed is None or not self._is_ws_doc_pane_visible() or self._pending_ws_approval is not None:
            return
        rel = str(ed.get("rel") or "")
        if rel and self.ws_doc_var.get().strip() == rel:
            self._ws_doc_show_diff = False
            self._render_ws_doc_pane(override_content=self.prompt_text.get("1.0", "end-1c"), sync_to_prompt=True)

    def _insert_diff_into_text(self, t: tk.Text, diff_txt: str, new_content: str) -> None:
        if diff_txt.strip():
            for ln in diff_txt.splitlines(keepends=True):
                if ln.startswith(("+++", "---")):
                    t.insert("end", ln, ("diff_hdr",))
                elif ln.startswith("@@"):
                    t.insert("end", ln, ("diff_hunk",))
                elif ln.startswith("+"):
                    t.insert("end", ln, ("diff_add",))
                elif ln.startswith("-"):
                    t.insert("end", ln, ("diff_del",))
                else:
                    t.insert("end", ln, ("diff_ctx",))
        elif new_content:
            for ln in new_content.splitlines(keepends=True):
                t.insert("end", f"+ {ln}", ("diff_add",))
        else:
            t.insert("end", "+ (New empty file)\n", ("diff_add",))

    def _render_ws_doc_pane(
        self,
        *,
        override_content: str | None = None,
        scroll_top: bool = False,
        sync_to_prompt: bool = False,
    ) -> None:
        """Render the 2nd-column Workspace Document (or inline Approval/Diff) using the same Markdown/Raw mode as Results."""
        if not hasattr(self, "ws_doc_text"):
            return
        t = self.ws_doc_text
        try:
            prev_y = 0.0 if scroll_top else float(t.yview()[0])
        except Exception:
            prev_y = 0.0

        t.configure(state="normal")
        for tag in list(t.tag_names()):
            if tag.startswith(("md_link_", "md_img_", "md_act_", "md_ws_edit_")):
                try:
                    t.tag_delete(tag)
                except Exception:
                    pass
        t.delete("1.0", "end")

        pend = self._pending_ws_approval
        if pend is not None:
            p_diff = str(pend.get("diff") or "")
            p_new = str(pend.get("new_content") or "")
            self._insert_diff_into_text(t, p_diff, p_new)
            t.configure(state="disabled")
            t.yview_moveto(0.0)
            self._update_ws_doc_info_bar(
                str(pend.get("rel") or ""),
                p_new,
                is_diff_view=True,
                added=int(pend.get("added") or 0),
                removed=int(pend.get("removed") or 0),
            )
            return

        sess = self.session_var.get()
        root = self._active_workspace_root(sess)
        rel = self.ws_doc_var.get().strip()
        if root is None or not rel or rel == "(no documents)":
            t.insert("end", "No Workspace document selected.\n\nUse Alt+W to attach a folder or create a document, or ask Ollama to create one.", ("md_raw",))
            t.configure(state="disabled")
            self._update_ws_doc_info_bar("", "")
            return

        diff_key = f"{sess}::{rel}"
        ed = self._editing_workspace_file
        editing_this = ed is not None and str(ed.get("rel") or "") == rel and ed.get("session") == sess
        if self._ws_doc_show_diff:
            if editing_this:
                cur_p = self.prompt_text.get("1.0", "end-1c")
                orig_p = str(ed.get("orig_content", ""))
                if cur_p != orig_p:
                    u_diff, u_add, u_rem = _build_workspace_diff(orig_p, cur_p, rel)
                    self._insert_diff_into_text(t, u_diff, cur_p)
                    t.configure(state="disabled")
                    t.yview_moveto(0.0)
                    self._update_ws_doc_info_bar(rel, cur_p, is_diff_view=True, added=u_add, removed=u_rem)
                    return
            if diff_key in self._ws_doc_last_diffs:
                info = self._ws_doc_last_diffs[diff_key]
                self._insert_diff_into_text(
                    t,
                    str(info.get("diff") or ""),
                    str(info.get("new_content") or ""),
                )
                t.configure(state="disabled")
                t.yview_moveto(0.0)
                self._update_ws_doc_info_bar(
                    rel,
                    str(info.get("new_content") or ""),
                    is_diff_view=True,
                    added=int(info.get("added") or 0),
                    removed=int(info.get("removed") or 0),
                )
                return

        content: str | None = override_content
        if content is None:
            if editing_this:
                content = self.prompt_text.get("1.0", "end-1c")
            else:
                target, _r, err = _resolve_workspace_path(root, rel, must_exist=True)
                if target is None:
                    t.insert("end", f"Document unavailable: {err}", ("md_error",))
                    t.configure(state="disabled")
                    self._update_ws_doc_info_bar(rel, "")
                    return
                try:
                    content = target.read_text(encoding="utf-8", errors="replace")
                except Exception as exc:
                    t.insert("end", f"Could not read {rel}: {exc}", ("md_error",))
                    t.configure(state="disabled")
                    self._update_ws_doc_info_bar(rel, "")
                    return

        if not content:
            t.insert("end", f"(Empty document: {rel})", ("md_raw",))
            t.configure(state="disabled")
            self._update_ws_doc_info_bar(rel, "")
            return

        if not self.formatted_mode_var.get():
            t.insert("end", content, ("md_raw",))
        else:
            ext = Path(rel).suffix.lower()
            data_exts = {".json", ".yaml", ".yml", ".toml", ".csv", ".tsv", ".ini", ".conf", ".xml"}
            if ext in data_exts:
                lang = ext.lstrip(".")
                render_src = f"```{lang}\n{content.rstrip()}\n```\n"
            else:
                render_src = content
            self._md_target = t
            try:
                self._render_md_ast(render_src, thinking=False)
            finally:
                self._md_target = None

        t.configure(state="disabled")
        self._update_ws_doc_info_bar(rel, content, is_diff_view=False)
        if sync_to_prompt:
            self._sync_ws_doc_scroll_to_prompt()
        else:
            try:
                t.yview_moveto(max(0.0, min(1.0, prev_y)))
            except Exception:
                pass

    def _on_workspace_doc_event(self, info: dict[str, object]) -> None:
        """Handle real-time document read/write events from worker thread in Column 2."""
        sess = str(info.get("session") or "")
        if sess and sess != self.session_var.get():
            return
        rel = str(info.get("rel") or "").strip()
        kind = str(info.get("kind") or "")
        if not rel:
            return
        if kind == "updated":
            diff_txt = str(info.get("diff") or "")
            new_content = str(info.get("new_content") or "")
            self._ws_doc_last_diffs[f"{self.session_var.get()}::{rel}"] = {
                "diff": diff_txt,
                "new_content": new_content,
                "added": int(info.get("added") or 0),
                "removed": int(info.get("removed") or 0),
            }
            # If user had this exact file open in Prompt, keep it synced only if unmodified
            ed = self._editing_workspace_file
            if ed is not None and str(ed.get("rel") or "") == rel and ed.get("session") == self.session_var.get():
                cur_p = self.prompt_text.get("1.0", "end-1c")
                if cur_p == str(ed.get("orig_content", "")):
                    ed["orig_content"] = new_content
                    self._set_prompt_content(new_content)
            self._show_ws_doc(rel, open_pane=True, show_diff=False, save=True, scroll_top=False)
            self._sync_ws_doc_scroll_to_results_diff(diff_txt, new_content)
            return
        self._show_ws_doc(rel, open_pane=True, show_diff=False, save=True, scroll_top=(kind == "read"))

    def _on_ws_approval_shortcut(self, approved: bool) -> None:
        """Keyboard shortcut handler (Alt+Y / Alt+N) for inline Workspace approval."""
        if self._pending_ws_approval is None:
            return
        self._resolve_inline_ws_approval(approved)

    def _resolve_inline_ws_approval(self, approved: bool) -> None:
        """Resolve an inline Approval / Diff request displayed in Column 2."""
        req = self._pending_ws_approval
        if req is None:
            return
        self._pending_ws_approval = None
        req["approved"] = approved
        ev = req.get("event")
        if isinstance(ev, threading.Event):
            ev.set()
        cb = req.get("on_done")
        if callable(cb):
            cb(approved)
        self._refresh_ws_doc_controls()
        self._render_ws_doc_pane()
        self._layout_body(force=True)

    def _workspace_tooltip_text(self) -> str:
        cfg = self._session_workspace_config()
        root = self._active_workspace_root()
        if root is None:
            return "Session Workspace: OFF (Alt+W) — attach a local folder to read, discuss & save Markdown/data docs"
        mode_lbl = "YOLO (auto-write + backups)" if cfg.get("mode") == "yolo" else "Approval / Diff"
        files = _list_workspace_files(root)
        lines = [
            f"Session Workspace: ON (Alt+W) — {len(files)} {'doc' if len(files) == 1 else 'docs'}",
            f"Folder: {root}",
            f"Save mode: {mode_lbl}",
        ]
        if self._editing_workspace_file is not None:
            lines.append(f"Editing in Prompt: {self._editing_workspace_file.get('rel', '')}")
        return "\n".join(lines)

    def _ws_edit_label_tooltip(self) -> str:
        ed = self._editing_workspace_file
        if not ed:
            return ""
        return f"{ed.get('path', '')}\nClick to open in your default external editor"

    def _update_ws_edit_bar_theme(self) -> None:
        if not hasattr(self, "ws_edit_bar"):
            return
        code_bg = self._computed_colors["code_bg"]
        accent = self._theme["accent"]
        warn = self._computed_colors["warn"]
        ws_font = ("monospace", max(MIN_FONT_SIZE, self._font_size - 1))
        ws_bold = ("monospace", max(MIN_FONT_SIZE, self._font_size - 1), "bold")
        self.ws_edit_bar.configure(bg=code_bg, highlightbackground=accent)
        self.ws_edit_label.configure(bg=code_bg, fg=accent, font=ws_bold)
        self.ws_edit_dirty_lbl.configure(bg=code_bg, fg=warn, font=ws_font)

    def _refresh_ws_edit_dirty_indicator(self) -> None:
        ed = self._editing_workspace_file
        if ed is None or not hasattr(self, "ws_edit_dirty_lbl"):
            return
        cur = self.prompt_text.get("1.0", "end-1c")
        is_dirty = cur != str(ed.get("orig_content", ""))
        self.ws_edit_dirty_lbl.configure(text="● modified" if is_dirty else "")
        self._refresh_ws_doc_controls()
        rel = str(ed.get("rel") or "")
        if rel and self.ws_doc_var.get().strip() == rel and not self._ws_doc_show_diff:
            self._update_ws_doc_info_bar(rel, cur, is_diff_view=False)

    def _open_editing_workspace_file_external(self) -> None:
        ed = self._editing_workspace_file
        if not ed:
            return
        p = ed.get("path")
        if isinstance(p, Path) and p.is_file():
            _open_url_in_default_browser(p.as_uri())

    def _open_workspace_file_in_prompt(self, path_or_rel: str, *, create_if_missing: bool = False) -> bool:
        """Load a Workspace Markdown/text/data file directly into Prompt for Vim/spellcheck editing."""
        if self._busy:
            self.status_var.set("Wait for current generation to finish before editing a workspace file")
            return False
        sess = self.session_var.get()
        root = self._active_workspace_root(sess)
        if root is None:
            self.status_var.set("Attach a Workspace folder first (Alt+W)")
            return False
        target, rel, err = _resolve_workspace_path(
            root,
            path_or_rel,
            must_exist=not create_if_missing,
            allow_new_default_md=create_if_missing,
        )
        if target is None:
            self.status_var.set(f"Workspace: {err}")
            return False

        # If switching from another edited workspace file with unsaved edits, confirm first
        if self._editing_workspace_file is not None:
            if not self._close_workspace_file_editor(force=False, announce=False):
                return False

        # Cancel any in-place chat entry edit cleanly
        if self._pending_edit_turn is not None:
            self._cancel_edit_turn(restore_draft=True, announce=False)

        if target.is_file():
            try:
                content = target.read_text(encoding="utf-8", errors="replace")
            except Exception as exc:
                self.status_var.set(f"Could not read {rel}: {exc}")
                return False
        else:
            content = ""

        self._clear_ghost_text()
        saved_draft = self.prompt_text.get("1.0", "end-1c")
        self._editing_workspace_file = {
            "session": sess,
            "root": root,
            "path": target,
            "rel": rel,
            "orig_content": content,
            "saved_draft": saved_draft,
            "is_new": not target.is_file(),
        }
        self._set_prompt_content(content)
        try:
            self.prompt_text.mark_set("insert", "1.0")
            self.prompt_text.see("1.0")
        except Exception:
            pass
        if self.vim_mode_var.get():
            self._set_vim_mode("normal", announce=False)
        self._update_ws_edit_bar_theme()
        tag_new = " (new)" if not target.is_file() else ""
        self.ws_edit_label.configure(text=f"\uf15c  {rel}{tag_new}")
        self.ws_edit_dirty_lbl.configure(text="")
        self._set_busy_ui(False)
        self._show_ws_doc(rel, open_pane=True, show_diff=False, save=True, scroll_top=True)
        self.prompt_text.focus_set()
        self.status_var.set(f"\uf040  Editing {rel} — Ctrl+Enter/:wq commits • :w saves • Esc/:q cancels • Ctrl+L/:q! discards")
        return True

    def _save_workspace_file_from_prompt(self, *, close_after: bool = False) -> bool:
        ed = self._editing_workspace_file
        if ed is None:
            return False
        root = ed["root"]
        target = ed["path"]
        rel = str(ed["rel"])
        sess = str(ed.get("session") or self.session_var.get())
        assert isinstance(root, Path) and isinstance(target, Path)
        old_content = str(ed.get("orig_content", ""))
        content = self.prompt_text.get("1.0", "end-1c")
        if len(content.encode("utf-8")) > WORKSPACE_MAX_WRITE_BYTES:
            self.status_var.set(f"File exceeds {WORKSPACE_MAX_WRITE_BYTES // 1024} KB safety cap")
            return False
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.is_file():
                _backup_workspace_file(root, target)
            target.write_text(content, encoding="utf-8")
        except Exception as exc:
            self.status_var.set(f"Failed to save {rel}: {exc}")
            return False
        if content != old_content:
            diff_txt, added, removed = _build_workspace_diff(old_content, content, rel)
            self._ws_doc_last_diffs[f"{sess}::{rel}"] = {
                "diff": diff_txt,
                "new_content": content,
                "added": added,
                "removed": removed,
            }
        ed["orig_content"] = content
        ed["is_new"] = False
        self.ws_edit_label.configure(text=f"\uf15c  {rel}")
        self._refresh_ws_edit_dirty_indicator()
        self._update_workspace_button()
        if self._is_ws_doc_pane_visible():
            self._render_ws_doc_pane(sync_to_prompt=not close_after)
        if self.vim_mode_var.get():
            self._vim_msg = f'"{rel}" {len(content.splitlines())}L written'
            self._update_vim_bar()
        if close_after:
            self._close_workspace_file_editor(force=True, announce=False)
            self.status_var.set(f"\uf0c7  Committed {rel} ({len(content.splitlines())} lines) — back to LLM chat")
        else:
            self.status_var.set(f"\uf0c7  Saved {rel} ({len(content.splitlines())} lines) — still editing")
        return True

    def _save_and_discuss_workspace_file(self) -> None:
        ed = self._editing_workspace_file
        if ed is None:
            return
        rel = str(ed["rel"])
        if not self._save_workspace_file_from_prompt(close_after=False):
            return
        self._close_workspace_file_editor(force=True, announce=False)
        self._set_prompt_content(f"I just updated `{rel}` — please read it and ")
        try:
            self.prompt_text.mark_set("insert", "end-1c")
            self.prompt_text.see("end-1c")
        except Exception:
            pass
        if self.vim_mode_var.get():
            self._set_vim_mode("insert", announce=False)
        self.prompt_text.focus_set()
        self.status_var.set(f"\uf0c7  Saved {rel} — continue your prompt to discuss with Ollama")

    def _close_workspace_file_editor(self, *, force: bool = False, announce: bool = True) -> bool:
        ed = self._editing_workspace_file
        if ed is None:
            return True
        if not force:
            cur = self.prompt_text.get("1.0", "end-1c")
            if cur != str(ed.get("orig_content", "")):
                ans = messagebox.askyesnocancel(
                    "Unsaved File Changes",
                    f"Save changes to '{ed['rel']}' before closing?",
                    parent=self,
                )
                if ans is None:
                    return False
                if ans is True:
                    if not self._save_workspace_file_from_prompt(close_after=False):
                        return False
        saved_draft = str(ed.get("saved_draft", ""))
        rel = str(ed.get("rel", ""))
        self._editing_workspace_file = None
        self._set_prompt_content(saved_draft)
        self._set_busy_ui(False)
        self._refresh_ws_doc_controls()
        if self._is_ws_doc_pane_visible():
            self._render_ws_doc_pane()
        self._layout_body(force=True)
        if announce:
            self.status_var.set(f"Cancelled {rel} edit — restored LLM chat prompt")
        self.prompt_text.focus_set()
        return True

    def _create_empty_workspace_file(
        self,
        rel_path: str,
        *,
        open_in_pane: bool = True,
        log_callout: bool = True,
    ) -> tuple[bool, str]:
        """Create an empty Markdown/text/data file inside the active session's Workspace without overwriting existing files."""
        sess = self.session_var.get()
        root = self._active_workspace_root(sess)
        if root is None:
            self.status_var.set("Attach a Workspace folder first (Alt+W)")
            return False, ""
        target, rel, err = _resolve_workspace_path(root, rel_path, must_exist=False, allow_new_default_md=True)
        if target is None:
            self.status_var.set(f"Workspace: {err}")
            return False, ""
        if target.is_file():
            if open_in_pane:
                self._show_ws_doc(rel, open_pane=True, show_diff=False, save=True, scroll_top=True)
            self.status_var.set(f"\uf15c  '{rel}' already exists — opened in Document column (use /edit to edit)")
            return False, rel
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("", encoding="utf-8")
        except Exception as exc:
            self.status_var.set(f"Could not create {rel}: {exc}")
            return False, ""
        self._update_workspace_button()
        if open_in_pane:
            self._show_ws_doc(rel, open_pane=True, show_diff=False, save=True, scroll_top=True)
        if log_callout:
            uri = _workspace_file_uri(target)
            self._append_output(f"\n\n> [!NOTE]\n> **\uf15b Created empty file:** [{rel}]({uri})\n")
        self.status_var.set(f"\uf15b  Created empty file {rel} — {target}")
        return True, rel

    def _save_latest_reply_to_workspace(self, rel_path: str) -> None:
        """Save the latest assistant reply directly to `<workspace>/<rel_path>` (respects Approval/Diff vs YOLO)."""
        sess = self.session_var.get()
        root = self._active_workspace_root(sess)
        if root is None:
            self.status_var.set("Attach a Workspace folder first (Alt+W) to use /save")
            return
        if not rel_path.strip():
            self.status_var.set("Usage: /save <filename.md>")
            return
        target, rel, err = _resolve_workspace_path(root, rel_path, must_exist=False, allow_new_default_md=True)
        if target is None:
            self.status_var.set(f"/save error: {err}")
            return

        # Pull latest assistant message cleanly (strip any [thinking] wrapper if present)
        reply_txt = ""
        msgs = self.session_messages.get(sess, [])
        for m in reversed(msgs):
            if m.get("role") == "assistant" and str(m.get("content") or "").strip():
                reply_txt = str(m["content"]).strip()
                break
        if not reply_txt:
            raw_tr = self.sessions.get(sess, "")
            turns = _parse_transcript_turns(raw_tr)
            if turns:
                reply_txt = str(turns[-1].get("reply") or "").strip()
        if not reply_txt:
            self.status_var.set("No assistant reply found in this session to save")
            return
        # Clean leading/trailing blank lines and ensure trailing newline
        new_content = reply_txt.rstrip() + "\n"
        if len(new_content.encode("utf-8")) > WORKSPACE_MAX_WRITE_BYTES:
            self.status_var.set(f"Reply exceeds {WORKSPACE_MAX_WRITE_BYTES // 1024} KB safety cap")
            return

        existed = target.is_file()
        old_content = target.read_text(encoding="utf-8", errors="replace") if existed else ""
        cfg = self._session_workspace_config(sess)
        mode = str(cfg.get("mode") or "confirm")

        def _commit_save() -> None:
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                if existed:
                    _backup_workspace_file(root, target)
                target.write_text(new_content, encoding="utf-8")
            except Exception as exc:
                self.status_var.set(f"Failed to save {rel}: {exc}")
                return
            uri = _workspace_file_uri(target)
            verb = "Updated" if existed else "Created"
            diff_txt_s, added_s, removed_s = _build_workspace_diff(old_content, new_content, rel)
            note = f"\n\n> [!NOTE]\n> **\uf0c7 {verb}:** [{rel}]({uri}) ({len(new_content.splitlines())} lines)\n"
            self._append_output(note)
            self._update_workspace_button()
            self._on_workspace_doc_event(
                {
                    "session": sess,
                    "rel": rel,
                    "kind": "updated",
                    "diff": diff_txt_s,
                    "new_content": new_content,
                    "added": added_s,
                    "removed": removed_s,
                }
            )
            self.status_var.set(f"\uf0c7  {verb} {rel} — {target}")

        if mode == "confirm":
            diff_txt, added, removed = _build_workspace_diff(old_content, new_content, rel)
            req: dict[str, object] = {
                "action": "Overwrite" if existed else "Create",
                "rel": rel,
                "path": target,
                "old_content": old_content,
                "new_content": new_content,
                "diff": diff_txt,
                "added": added,
                "removed": removed,
                "on_done": lambda ok: _commit_save() if ok else self.status_var.set(f"Cancelled saving {rel}"),
            }
            self._open_workspace_approval_dialog(req)
        else:
            _commit_save()

    def _request_workspace_write_approval(
        self,
        *,
        action: str,
        rel: str,
        target: Path,
        old_content: str,
        new_content: str,
    ) -> bool:
        """Called from the worker thread in Approval/Diff mode; blocks cleanly until user approves/rejects or stops."""
        diff_txt, added, removed = _build_workspace_diff(old_content, new_content, rel)
        ev = threading.Event()
        req: dict[str, object] = {
            "action": action,
            "rel": rel,
            "path": target,
            "old_content": old_content,
            "new_content": new_content,
            "diff": diff_txt,
            "added": added,
            "removed": removed,
            "event": ev,
            "approved": False,
        }
        self._send_to_queue("workspace_approval", req)
        while not ev.is_set():
            if self._cancel_event.is_set():
                return False
            ev.wait(0.1)
        return bool(req.get("approved", False))

    def _open_workspace_approval_dialog(self, req: dict[str, object]) -> None:
        """Display the Approval / Diff review inline inside the 2nd Workspace Document column next to Results."""
        ThemedDropdown.close_any()
        self._hide_tooltip()

        action = str(req.get("action") or "Write")
        rel = str(req.get("rel") or "")
        added = int(req.get("added") or 0)
        removed = int(req.get("removed") or 0)
        new_content = str(req.get("new_content") or "")
        delta_txt = f"+{added}/-{removed}L" if (added or removed) else f"{len(new_content.splitlines())}L"

        self._pending_ws_approval = req
        sess = self.session_var.get()
        if sess and self._active_workspace_root(sess) is not None:
            cfg = self._session_workspace_config(sess)
            cfg["pane_open"] = True
            if rel:
                cfg["active_doc"] = rel
            self.session_workspaces[sess] = cfg
        self._update_ws_doc_pane_theme()
        self.ws_doc_approval_lbl.configure(text=f"\uf0c7 Review {action}: {rel} ({delta_txt})")
        self._refresh_ws_doc_controls()
        if rel:
            self.ws_doc_var.set(rel)
        self._render_ws_doc_pane(scroll_top=True)
        self._layout_body(force=True)
        self.status_var.set(f"\uf0c7  Reviewing {action.lower()} to {rel} in Document column — Approve or Reject")

    def _open_workspace_dialog(self) -> str:
        """Open per-session Workspace settings & file browser modal (Alt+W)."""
        ThemedDropdown.close_any()
        self._close_slash_popup()
        self._close_ac_popup()
        self._close_history_popup()
        self._hide_tooltip()

        if self._workspace_win is not None:
            try:
                if self._workspace_win.winfo_exists():
                    self._workspace_win.lift()
                    self._workspace_win.focus_force()
                    return "break"
            except Exception:
                self._workspace_win = None

        sess = self.session_var.get()
        if not sess:
            self.status_var.set("Select or create a session first")
            return "break"
        cfg = self._session_workspace_config(sess)

        bg = self._theme["bg"]
        panel = self._theme["panel"]
        text = self._theme["text"]
        accent = self._theme["accent"]
        muted = self._theme["muted"]
        border = self._computed_colors["border_subtle"]
        dark_fg = self._computed_colors["dark_fg"]
        ui_sz = self._font_size
        small_sz = max(MIN_FONT_SIZE, ui_sz - 1)
        mono_font = ("monospace", small_sz)

        win = tk.Toplevel(self)
        self._workspace_win = win
        win.title(f"Workspace — {sess}")
        win.configure(bg=bg)
        win.geometry("760x540")
        win.minsize(600, 400)
        win.transient(self)

        def _close() -> None:
            self._workspace_win = None
            try:
                win.destroy()
            except Exception:
                pass

        win.protocol("WM_DELETE_WINDOW", _close)

        outer = tk.Frame(win, bg=bg)
        outer.pack(fill="both", expand=True, padx=16, pady=14)

        # Header
        hdr = tk.Frame(outer, bg=bg)
        hdr.pack(fill="x", pady=(0, 10))
        tk.Label(hdr, text="\uf07b", bg=bg, fg=accent, font=("monospace", ui_sz + 5, "bold")).pack(
            side="left", padx=(0, 8)
        )
        hdr_txt = tk.Frame(hdr, bg=bg)
        hdr_txt.pack(side="left", fill="x", expand=True)
        tk.Label(
            hdr_txt,
            text=f"Session Workspace — {sess}",
            bg=bg,
            fg=accent,
            font=("sans-serif", ui_sz + 1, "bold"),
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            hdr_txt,
            text="Local sandbox for Markdown, text, and data files (.md, .txt, .json, .yaml, .toml, .csv, etc.)",
            bg=bg,
            fg=muted,
            font=("sans-serif", max(MIN_FONT_SIZE, ui_sz - 2)),
            anchor="w",
        ).pack(fill="x", pady=(2, 0))

        dir_var = tk.StringVar(value=str(cfg.get("dir") or ""))
        enabled_var = tk.BooleanVar(value=bool(cfg.get("enabled", False)))
        mode_var = tk.StringVar(value=str(cfg.get("mode") or "confirm"))
        filter_var = tk.StringVar(value="")

        # Folder picker row
        folder_row = tk.Frame(outer, bg=bg)
        folder_row.pack(fill="x", pady=(0, 8))
        tk.Label(folder_row, text="Folder:", bg=bg, fg=text, font=("sans-serif", small_sz, "bold")).pack(
            side="left", padx=(0, 6)
        )
        dir_entry = tk.Entry(
            folder_row,
            textvariable=dir_var,
            bg=panel,
            fg=text,
            insertbackground=accent,
            selectbackground=accent,
            selectforeground=dark_fg,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=border,
            highlightcolor=accent,
            font=mono_font,
        )
        dir_entry.pack(side="left", fill="x", expand=True, ipady=4, padx=(0, 6))

        def _persist_ws(*, announce: bool = True) -> Path | None:
            raw_d = dir_var.get().strip()
            if not raw_d:
                enabled_var.set(False)
                self.session_workspaces.pop(sess, None)
                self._dirty_sessions.add(sess)
                self._save_config()
                self._update_workspace_button()
                self._layout_body(force=True)
                if announce:
                    self.status_var.set(f"Workspace detached from '{sess}' — saved")
                return None
            p = Path(raw_d).expanduser()
            if not p.is_dir():
                if announce:
                    self.status_var.set(f"Folder not found: {p}")
                return None
            canon = p.resolve()
            dir_var.set(str(canon))
            prev_cfg = self._session_workspace_config(sess)
            same_dir = str(prev_cfg.get("dir") or "") == str(canon)
            self.session_workspaces[sess] = _sanitize_workspace_config(
                {
                    "dir": str(canon),
                    "mode": mode_var.get(),
                    "enabled": enabled_var.get(),
                    "pane_open": bool(prev_cfg.get("pane_open", False)) if (enabled_var.get() and same_dir) else bool(enabled_var.get()),
                    "active_doc": str(prev_cfg.get("active_doc") or "") if same_dir else "",
                }
            )
            self._dirty_sessions.add(sess)
            self._save_config()
            self._update_workspace_button()
            if self._is_ws_doc_pane_visible():
                self._render_ws_doc_pane()
            self._layout_body(force=True)
            if announce:
                st_lbl = "ON" if enabled_var.get() else "OFF"
                m_lbl = "YOLO" if mode_var.get() == "yolo" else "Approval / Diff"
                self.status_var.set(f"\uf07b  Workspace {st_lbl} ({canon.name} • {m_lbl}) — saved")
            return canon

        def _browse_folder() -> None:
            init_d = dir_var.get().strip() or str(Path.home())
            if not Path(init_d).expanduser().is_dir():
                init_d = str(Path.home())
            chosen = filedialog.askdirectory(parent=win, initialdir=init_d, title=f"Choose Workspace Folder for {sess}")
            if chosen:
                dir_var.set(chosen)
                enabled_var.set(True)
                _persist_ws(announce=True)
                _refresh_file_list()

        def _create_new_folder() -> None:
            base_raw = dir_var.get().strip()
            base_dir = Path(base_raw).expanduser() if base_raw and Path(base_raw).expanduser().is_dir() else (Path.home() / "Documents")
            if not base_dir.is_dir():
                base_dir = Path.home()
            entered = simpledialog.askstring(
                "New Workspace Folder",
                f"New folder name (inside {base_dir}) or full path (e.g. ~/Plans/my-project):",
                initialvalue="",
                parent=win,
            )
            if not entered or not entered.strip():
                return
            raw_in = entered.strip()
            p_in = Path(raw_in).expanduser()
            target_dir = p_in if p_in.is_absolute() else (base_dir / p_in)
            try:
                target_dir.mkdir(parents=True, exist_ok=True)
            except Exception as exc:
                self.status_var.set(f"Could not create folder: {exc}")
                return
            dir_var.set(str(target_dir.resolve()))
            enabled_var.set(True)
            _persist_ws(announce=True)
            _refresh_file_list()

        def _open_folder_external() -> None:
            raw_d = dir_var.get().strip()
            if raw_d and Path(raw_d).expanduser().is_dir():
                _open_url_in_default_browser(Path(raw_d).expanduser().resolve().as_uri())

        def _detach_folder() -> None:
            if self._editing_workspace_file is not None and self._editing_workspace_file.get("session") == sess:
                if not self._close_workspace_file_editor(force=False, announce=False):
                    return
            dir_var.set("")
            enabled_var.set(False)
            _persist_ws(announce=True)
            _refresh_file_list()

        ttk.Button(folder_row, text="Browse…", command=_browse_folder, style="TButton").pack(side="left", padx=(0, 4))
        ttk.Button(folder_row, text="+ Folder…", command=_create_new_folder, style="TButton").pack(side="left", padx=(0, 4))
        ttk.Button(folder_row, text="\uf08e", command=_open_folder_external, style="TButton", width=3).pack(
            side="left", padx=(0, 4)
        )
        ttk.Button(folder_row, text="Detach", command=_detach_folder, style="Secondary.TButton").pack(side="left")

        # Enable + Mode selector row
        mode_row = tk.Frame(outer, bg=bg)
        mode_row.pack(fill="x", pady=(0, 10))
        enable_cb = ttk.Checkbutton(
            mode_row,
            text="Enable Workspace for this session",
            variable=enabled_var,
            command=lambda: (_persist_ws(announce=True), _refresh_file_list()),
            cursor="hand2",
        )
        enable_cb.pack(side="left", padx=(0, 16))
        tk.Label(mode_row, text="Write Mode:", bg=bg, fg=muted, font=("sans-serif", small_sz, "bold")).pack(
            side="left", padx=(0, 6)
        )
        rb_confirm = ttk.Radiobutton(
            mode_row,
            text="Approval / Diff",
            variable=mode_var,
            value="confirm",
            command=lambda: _persist_ws(announce=True),
            cursor="hand2",
        )
        rb_confirm.pack(side="left", padx=(0, 10))
        self._attach_tooltip(rb_confirm, "Show a unified diff confirmation modal before Ollama saves or edits any file")
        rb_yolo = ttk.Radiobutton(
            mode_row,
            text="YOLO (auto-save + backups)",
            variable=mode_var,
            value="yolo",
            command=lambda: _persist_ws(announce=True),
            cursor="hand2",
        )
        rb_yolo.pack(side="left")
        self._attach_tooltip(rb_yolo, "Write immediately on explicit save directive (still saves rolling backups in .ollama-gui-backups/)")

        # Filter + File count bar
        flt_row = tk.Frame(outer, bg=bg)
        flt_row.pack(fill="x", pady=(0, 6))
        tk.Label(flt_row, text="\uf002", bg=bg, fg=accent, font=mono_font).pack(side="left", padx=(0, 6))
        flt_entry = tk.Entry(
            flt_row,
            textvariable=filter_var,
            bg=panel,
            fg=text,
            insertbackground=accent,
            selectbackground=accent,
            selectforeground=dark_fg,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=border,
            highlightcolor=accent,
            font=mono_font,
            width=28,
        )
        flt_entry.pack(side="left", ipady=2, padx=(0, 10))
        file_count_lbl = tk.Label(flt_row, text="", bg=bg, fg=muted, font=("sans-serif", small_sz))
        file_count_lbl.pack(side="right")

        # File Browser Treeview
        tree_wrap = tk.Frame(outer, bg=panel, highlightthickness=1, highlightbackground=border, bd=0)
        tree_wrap.pack(fill="both", expand=True, pady=(0, 10))
        tree_sb = ttk.Scrollbar(tree_wrap, orient="vertical", style="Vertical.TScrollbar")
        tree = ttk.Treeview(
            tree_wrap,
            columns=("file", "size", "tokens"),
            show="headings",
            selectmode="browse",
            yscrollcommand=tree_sb.set,
        )
        tree_sb.configure(command=tree.yview)
        tree.heading("file", text="Document", anchor="w")
        tree.heading("size", text="Size", anchor="e")
        tree.heading("tokens", text="~Tokens", anchor="e")
        tree.column("file", width=470, minwidth=200, stretch=True)
        tree.column("size", width=90, minwidth=65, stretch=False, anchor="e")
        tree.column("tokens", width=90, minwidth=65, stretch=False, anchor="e")
        tree.pack(side="left", fill="both", expand=True)
        tree_sb.pack(side="right", fill="y")

        iid_to_file: dict[str, dict[str, object]] = {}

        def _fmt_size(n: int) -> str:
            if n < 1024:
                return f"{n} B"
            if n < 1024 * 1024:
                return f"{n / 1024:.1f} KB"
            return f"{n / (1024 * 1024):.1f} MB"

        def _refresh_file_list(_e: object = None) -> None:
            tree.delete(*tree.get_children())
            iid_to_file.clear()
            raw_d = dir_var.get().strip()
            if not raw_d or not Path(raw_d).expanduser().is_dir():
                file_count_lbl.configure(text="No folder attached")
                return
            all_files = _list_workspace_files(Path(raw_d).expanduser())
            q = filter_var.get().strip().lower()
            shown = [f for f in all_files if (not q or q in str(f["rel"]).lower())]
            for idx, item in enumerate(shown):
                iid = f"wsf_{idx}"
                iid_to_file[iid] = item
                tree.insert(
                    "",
                    "end",
                    iid=iid,
                    values=(str(item["rel"]), _fmt_size(int(item["size"])), f"~{int(item['est_tokens']):,}"),
                )
            file_count_lbl.configure(text=f"{len(shown)} of {len(all_files)} docs")

        def _selected_item() -> dict[str, object] | None:
            sel = tree.selection()
            return iid_to_file.get(sel[0]) if sel else None

        def _edit_selected(_e: object = None) -> None:
            item = _selected_item()
            if not item:
                return
            if not enabled_var.get():
                enabled_var.set(True)
            _persist_ws(announce=False)
            rel = str(item["rel"])
            _close()
            self._open_workspace_file_in_prompt(rel, create_if_missing=False)

        def _open_selected_external() -> None:
            item = _selected_item()
            if not item:
                return
            _open_url_in_default_browser(str(item["uri"]))

        def _discuss_selected() -> None:
            item = _selected_item()
            if not item:
                return
            if not enabled_var.get():
                enabled_var.set(True)
            _persist_ws(announce=False)
            rel = str(item["rel"])
            _close()
            self._set_prompt_content(f"/read {rel} ")
            try:
                self.prompt_text.mark_set("insert", "end-1c")
            except Exception:
                pass
            if self.vim_mode_var.get():
                self._set_vim_mode("insert", announce=False)
            self.prompt_text.focus_set()
            self.status_var.set(f"Ready to discuss {rel} — press Ctrl+Enter or add a question")

        def _new_empty_file() -> None:
            root = _persist_ws(announce=False)
            if root is None:
                self.status_var.set("Choose or create a Workspace folder first")
                return
            if not enabled_var.get():
                enabled_var.set(True)
                _persist_ws(announce=False)
            fname = simpledialog.askstring(
                "New Empty File",
                "Filename (relative to workspace, defaults to .md):",
                initialvalue="notes.md",
                parent=win,
            )
            if not fname or not fname.strip():
                return
            created, rel_created = self._create_empty_workspace_file(
                fname.strip(), open_in_pane=True, log_callout=False
            )
            _refresh_file_list()
            if rel_created:
                for iid, item in iid_to_file.items():
                    if str(item["rel"]) == rel_created:
                        tree.selection_set(iid)
                        tree.focus(iid)
                        tree.see(iid)
                        break

        def _view_selected(_e: object = None) -> None:
            item = _selected_item()
            if not item:
                return
            if not enabled_var.get():
                enabled_var.set(True)
            _persist_ws(announce=False)
            rel = str(item["rel"])
            _close()
            self._show_ws_doc(rel, open_pane=True, show_diff=False, save=True, scroll_top=True)

        # Action row
        act_row = tk.Frame(outer, bg=bg)
        act_row.pack(fill="x")
        ttk.Button(act_row, text="\uf15c  View Side-by-Side", command=_view_selected, style="Accent.TButton").pack(
            side="left", padx=(0, 6)
        )
        ttk.Button(act_row, text="\uf040  Edit in Prompt", command=_edit_selected, style="TButton").pack(
            side="left", padx=(0, 6)
        )
        ttk.Button(act_row, text="\uf075  Discuss", command=_discuss_selected, style="TButton").pack(
            side="left", padx=(0, 6)
        )
        ttk.Button(act_row, text="\uf08e  Open External", command=_open_selected_external, style="TButton").pack(
            side="left", padx=(0, 6)
        )
        ttk.Button(act_row, text="+ New File…", command=_new_empty_file, style="TButton").pack(side="left")

        close_btn = ttk.Button(act_row, text="\uf00d  Close", command=_close, style="Secondary.TButton")
        close_btn.pack(side="right")

        dir_entry.bind("<Return>", lambda _e: (_persist_ws(announce=True), _refresh_file_list(), "break")[2])
        flt_entry.bind("<KeyRelease>", _refresh_file_list)
        tree.bind("<Double-Button-1>", _view_selected)
        tree.bind("<Return>", _view_selected)
        win.bind("<Escape>", lambda _e: (_close(), "break")[1])

        _refresh_file_list()
        self._center_dialog(win)
        close_btn.focus_set()
        win.after_idle(close_btn.focus_set)
        return "break"

    def _on_comfy_toggled(self) -> None:
        enabled = bool(self.comfy_var.get())
        session = self.session_var.get()
        if enabled and not _discover_comfy_workflows():
            self.comfy_var.set(False)
            self.status_var.set(f"No ComfyUI workflows in {COMFY_WORKFLOWS_DIR} — open ComfyUI settings (Alt+G)")
            self._open_comfy_dialog()
            return
        if session:
            self.session_comfy_enabled[session] = enabled
            if enabled and session not in self.session_comfy_settings:
                wf_path = _resolve_comfy_workflow_path("")
                if wf_path is not None:
                    self.session_comfy_settings[session] = _sanitize_comfy_settings({"workflow": wf_path.name})
            self._dirty_sessions.add(session)
            self._save_config()
        self._update_comfy_controls()
        if enabled:
            cfg = self._session_comfy_config(session)
            wf_disp = Path(str(cfg.get("workflow") or "")).stem or "default"
            self.status_var.set(f"\uf1fc  Diffusion enabled ({wf_disp} @ {cfg.get('url')}) — saved")
        else:
            self.status_var.set("Diffusion disabled — saved")

    def _update_online_controls(self) -> None:
        online = bool(self.auto_search_var.get())
        formatted = bool(self.formatted_mode_var.get())
        if hasattr(self, "submit_btn") and not self._busy:
            if self._editing_workspace_file is None and self._pending_edit_turn is None:
                send_label = "\uf0ac  Send" if online else "\uf1d8  Send"
                self.submit_btn.configure(text=send_label, style="Accent.TButton", command=self._on_generate)
        if hasattr(self, "direct_search_btn"):
            self.direct_search_btn.configure(state="disabled" if self._busy else "normal")
        if hasattr(self, "images_cb"):
            self.images_cb.configure(
                state="normal" if formatted else "disabled",
                cursor="hand2" if formatted else "",
            )
        if hasattr(self, "collapse_thinking_cb"):
            self.collapse_thinking_cb.configure(
                state="normal" if formatted else "disabled",
                cursor="hand2" if formatted else "",
            )
        self._update_comfy_controls()
        if hasattr(self, "body_host") and self._last_body_w > 0:
            self._layout_body()

    def _on_search_toggled(self) -> None:
        online = bool(self.auto_search_var.get())
        session = self.session_var.get()
        if session:
            self.session_online[session] = online
            self._dirty_sessions.add(session)
            self._save_config()
        self._update_online_controls()
        if session and "![" in self.sessions.get(session, ""):
            self._schedule_render(immediate=True)
        if online:
            self.status_var.set("Online mode enabled (web search, page reading & Wikimedia photos) — saved")
        else:
            self.status_var.set("Online mode disabled (local/private only) — saved")

    def _on_images_toggled(self) -> None:
        enabled = bool(self.images_var.get())
        session = self.session_var.get()
        if session:
            self.session_images[session] = enabled
            self._dirty_sessions.add(session)
            self._save_config()
        if enabled:
            self._image_failed.clear()
        if session and "![" in self.sessions.get(session, ""):
            self._schedule_render(immediate=True)
        if enabled:
            self.status_var.set("\uf03e  Inline image rendering enabled — saved")
        else:
            self.status_var.set("\uf03e  Inline image rendering hidden (links only) — saved")

    def _on_formatted_mode_changed(self) -> None:
        formatted = bool(self.formatted_mode_var.get())
        for cb in (getattr(self, "collapse_thinking_cb", None), getattr(self, "images_cb", None)):
            if cb is not None:
                cb.configure(
                    state="normal" if formatted else "disabled",
                    cursor="hand2" if formatted else "",
                )
        self._schedule_render(immediate=True)
        if self._is_ws_doc_pane_visible():
            self._render_ws_doc_pane()
        mode_name = "Markdown" if formatted else "Raw text"
        self.status_var.set(f"View: {mode_name}")

    def _toggle_raw_mode(self) -> str:
        self.formatted_mode_var.set(not self.formatted_mode_var.get())
        self._on_formatted_mode_changed()
        return "break"

    def _on_collapse_thinking_changed(self) -> None:
        session = self.session_var.get()
        if session:
            self._thinking_block_overrides.pop(session, None)
            self._brief_callout_overrides.pop(session, None)
        self._configure_markdown_tags()
        self._save_config()
        self._schedule_render(immediate=True)
        state = "enabled (compact spacing, thinking & lookup notes folded)" if self.collapse_thinking_var.get() else "disabled (full view)"
        self.status_var.set(f"\uf066  Brief mode {state} — saved")

    def _toggle_collapse_thinking_shortcut(self) -> str:
        if not self.formatted_mode_var.get():
            self.status_var.set("Enable \uf15c Markdown view (Ctrl+M) to toggle Brief mode")
            return "break"
        self.collapse_thinking_var.set(not self.collapse_thinking_var.get())
        self._on_collapse_thinking_changed()
        return "break"

    def _is_thinking_block_collapsed(self, session_name: str, block_idx: int) -> bool:
        base = bool(self.collapse_thinking_var.get())
        overrides = self._thinking_block_overrides.get(session_name)
        if overrides and block_idx in overrides:
            return not base
        return base

    def _on_edit_last_turn_shortcut(self) -> str:
        """Enter in-place edit mode for the most recent turn in the active session (Alt+E)."""
        sess = self.session_var.get()
        if not sess:
            return "break"
        turns = _parse_transcript_turns(self.sessions.get(sess, ""))
        if not turns:
            self.status_var.set("No entries to edit yet in this session")
            return "break"
        self._begin_edit_turn(len(turns) - 1)
        return "break"

    def _begin_edit_turn(self, turn_idx: int) -> None:
        """Load Turn #turn_idx into Prompt for true in-place edit & re-run."""
        if self._busy:
            self.status_var.set("Wait for current generation to finish before editing an entry")
            return
        sess = self.session_var.get()
        if not sess or sess not in self.sessions:
            return
        raw_tr = self.sessions.get(sess, "")
        turns = _parse_transcript_turns(raw_tr)
        if not (0 <= turn_idx < len(turns)):
            return
        turn = turns[turn_idx]
        prompt_txt = str(turn.get("prompt") or "").strip()
        is_comfy = bool(turn.get("is_comfy_direct"))

        # Preserve any unsent draft from before entering edit mode (keep original draft if switching edited turn)
        if self._pending_edit_turn is not None:
            saved_draft = str(self._pending_edit_turn.get("saved_draft", ""))
        else:
            self._clear_ghost_text()
            saved_draft = self.prompt_text.get("1.0", "end-1c")

        self._pending_edit_turn = {
            "session": sess,
            "turn_idx": turn_idx,
            "is_comfy": is_comfy,
            "old_prompt": prompt_txt,
            "saved_draft": saved_draft,
        }
        self._set_prompt_content(prompt_txt)
        if self.vim_mode_var.get():
            self._set_vim_mode("insert", announce=False)
        self._set_busy_ui(False)
        kind_lbl = "ComfyUI entry" if is_comfy else f"Entry #{turn_idx + 1}"
        self.status_var.set(f"\uf040  Editing {kind_lbl} in place — Ctrl+Enter to update (Esc to cancel)")
        self.prompt_text.focus_set()

    def _cancel_edit_turn(self, *, restore_draft: bool = True, announce: bool = True) -> None:
        pending = self._pending_edit_turn
        if pending is None:
            return
        self._pending_edit_turn = None
        self._set_busy_ui(False)
        if restore_draft:
            self._set_prompt_content(str(pending.get("saved_draft", "")))
        if announce:
            self.status_var.set("Cancelled entry edit")
        self.prompt_text.focus_set()

    def _activate_edit_splice(self, session_name: str) -> tuple[list[dict[str, str]] | None, dict[str, object] | None]:
        """Consume `_pending_edit_turn` and build `_edit_splice_ctx` for live in-place streaming & context splice."""
        pending = self._pending_edit_turn
        if pending is None or pending.get("session") != session_name:
            self._pending_edit_turn = None
            return None, None
        self._pending_edit_turn = None
        turn_idx = int(pending["turn_idx"])  # type: ignore[arg-type]
        raw_tr = self.sessions.get(session_name, "")
        turns = _parse_transcript_turns(raw_tr)
        split = _split_transcript_around_turn(raw_tr, turn_idx)
        if split is None or not (0 <= turn_idx < len(turns)):
            return None, None
        prefix, orig_turn_txt, suffix = split
        msgs = self.session_messages.get(session_name, [])
        msg_span = _find_session_message_span_for_turn(msgs, turns, turn_idx)
        history_override: list[dict[str, str]] | None = None
        if msg_span is not None:
            history_override = list(msgs[: msg_span[0]])
        splice_ctx: dict[str, object] = {
            "session": session_name,
            "turn_idx": turn_idx,
            "prefix": prefix,
            "orig_turn": orig_turn_txt,
            "suffix": suffix,
            "buf": "",
            "msg_span": msg_span,
            "is_comfy": bool(pending.get("is_comfy")),
            "old_prompt": str(pending.get("old_prompt", "")),
        }
        self._edit_splice_ctx = splice_ctx
        self._thinking_block_overrides.pop(session_name, None)
        self._brief_callout_overrides.pop(session_name, None)
        self._session_vocab_cache = None
        return history_override, splice_ctx

    def _open_delete_turn_dialog(self, turn_idx: int) -> None:
        """Open a themed confirmation modal to delete an individual turn from Results & live LLM context."""
        if self._busy:
            self.status_var.set("Wait for current generation to finish before deleting an entry")
            return
        sess = self.session_var.get()
        if not sess or sess not in self.sessions:
            return
        raw_tr = self.sessions.get(sess, "")
        turns = _parse_transcript_turns(raw_tr)
        if not (0 <= turn_idx < len(turns)):
            return
        turn = turns[turn_idx]
        msgs = self.session_messages.get(sess, [])
        msg_span = _find_session_message_span_for_turn(msgs, turns, turn_idx)
        is_comfy = bool(turn.get("is_comfy_direct"))
        prompt_txt = str(turn.get("prompt") or "").strip()

        # Collect validated local ComfyUI image files belonging to this turn
        safe_files: list[tuple[str, Path]] = []
        seen_paths: set[Path] = set()
        for uri in turn.get("file_uris") or []:  # type: ignore[union-attr]
            p = self._is_safe_local_image_uri(str(uri))
            if p is not None and p.is_file() and p not in seen_paths:
                seen_paths.add(p)
                safe_files.append((str(uri), p))

        bg = self._theme["bg"]
        panel = self._theme["panel"]
        text = self._theme["text"]
        accent = self._theme["accent"]
        muted = self._theme["muted"]
        danger = self._computed_colors["danger"]
        border = self._computed_colors["border_subtle"]
        ui_sz = self._font_size
        small_sz = max(MIN_FONT_SIZE, ui_sz - 1)

        win = tk.Toplevel(self)
        win.title("Delete Entry")
        win.configure(bg=bg)
        win.resizable(False, False)
        win.transient(self)

        outer = tk.Frame(win, bg=bg)
        outer.pack(fill="both", expand=True, padx=18, pady=16)

        hdr = tk.Frame(outer, bg=bg)
        hdr.pack(fill="x", pady=(0, 8))
        tk.Label(
            hdr,
            text="\uf1f8",
            bg=bg,
            fg=danger,
            font=("monospace", ui_sz + 3, "bold"),
        ).pack(side="left", padx=(0, 8))
        tk.Label(
            hdr,
            text="Delete this entry?",
            bg=bg,
            fg=text,
            font=("sans-serif", ui_sz + 1, "bold"),
        ).pack(side="left")

        preview_flat = " ".join(prompt_txt.split()) if prompt_txt else "(empty prompt)"
        if len(preview_flat) > 120:
            preview_flat = preview_flat[:117].rstrip() + "…"
        card = tk.Frame(outer, bg=panel, highlightthickness=1, highlightbackground=border, bd=0)
        card.pack(fill="x", pady=(0, 10))
        tk.Label(
            card,
            text=str(turn.get("model_hdr") or ""),
            bg=panel,
            fg=muted,
            font=("monospace", small_sz, "bold"),
            anchor="w",
        ).pack(fill="x", padx=10, pady=(8, 2))
        tk.Label(
            card,
            text=f'"{preview_flat}"',
            bg=panel,
            fg=text,
            font=("sans-serif", small_sz),
            anchor="w",
            justify="left",
            wraplength=440,
        ).pack(fill="x", padx=10, pady=(0, 8))

        if msg_span is not None:
            removed_chars = sum(len(str(m.get("content") or "")) for m in msgs[msg_span[0] : msg_span[1]])
            est_tok = max(1, removed_chars // 4)
            ctx_note = f"Removes from Results + active LLM context (~{est_tok:,} tok)"
            ctx_col = accent
        elif is_comfy:
            ctx_note = "Removes Direct ComfyUI entry from Results (not in LLM context)"
            ctx_col = muted
        else:
            ctx_note = "Removes from Results only (older entry already compressed or not in active context)"
            ctx_col = muted
        tk.Label(
            outer,
            text=ctx_note,
            bg=bg,
            fg=ctx_col,
            font=("sans-serif", small_sz),
            anchor="w",
            justify="left",
            wraplength=460,
        ).pack(fill="x", pady=(0, 8))

        del_files_var = tk.BooleanVar(value=True)
        if safe_files:
            f_cnt = len(safe_files)
            f_lbl = f"Also delete {f_cnt} saved ComfyUI {'file' if f_cnt == 1 else 'files'} from disk"
            cb = ttk.Checkbutton(outer, text=f_lbl, variable=del_files_var, cursor="hand2")
            cb.pack(anchor="w", pady=(2, 2))
            names_preview = ", ".join(p.name for _u, p in safe_files[:3])
            if f_cnt > 3:
                names_preview += f" (+{f_cnt - 3} more)"
            tk.Label(
                outer,
                text=names_preview,
                bg=bg,
                fg=muted,
                font=("monospace", max(MIN_FONT_SIZE, ui_sz - 2)),
                anchor="w",
                wraplength=450,
            ).pack(fill="x", padx=(22, 0), pady=(0, 8))

        btn_row = tk.Frame(outer, bg=bg)
        btn_row.pack(fill="x", pady=(6, 0))

        def _confirm() -> None:
            should_del_files = bool(del_files_var.get()) if safe_files else False
            try:
                win.destroy()
            except Exception:
                pass
            if self._pending_edit_turn is not None and self._pending_edit_turn.get("session") == sess:
                self._cancel_edit_turn(restore_draft=False, announce=False)
            self._execute_delete_turn(
                sess,
                turn_idx,
                delete_files=should_del_files,
                safe_files=safe_files,
            )

        ttk.Button(btn_row, text="Cancel", command=win.destroy, style="TButton").pack(side="right", padx=(8, 0))
        ttk.Button(
            btn_row,
            text="\uf1f8  Delete Entry",
            command=_confirm,
            style="DangerOutline.TButton",
        ).pack(side="right")

        win.bind("<Escape>", lambda _e: win.destroy())
        win.bind("<Return>", lambda _e: _confirm())
        win.bind("<KP_Enter>", lambda _e: _confirm())
        self._center_dialog(win)
        win.grab_set()
        win.focus_force()

    def _execute_delete_turn(
        self,
        session_name: str,
        turn_idx: int,
        *,
        delete_files: bool = False,
        safe_files: list[tuple[str, Path]] | None = None,
    ) -> None:
        if session_name not in self.sessions:
            return
        raw_tr = self.sessions.get(session_name, "")
        turns = _parse_transcript_turns(raw_tr)
        if not (0 <= turn_idx < len(turns)):
            return
        turn = turns[turn_idx]
        prompt_txt = str(turn.get("prompt") or "").strip()

        new_tr = _remove_transcript_turn(raw_tr, turn_idx)
        if new_tr is None:
            return
        self.sessions[session_name] = new_tr

        # Sync active LLM context (uncompressed turns)
        msgs = self.session_messages.get(session_name, [])
        msg_span = _find_session_message_span_for_turn(msgs, turns, turn_idx)
        removed_from_ctx = False
        if msg_span is not None:
            removed_chars = sum(len(str(m.get("content") or "")) for m in msgs[msg_span[0] : msg_span[1]])
            del msgs[msg_span[0] : msg_span[1]]
            removed_from_ctx = True
            if not msgs:
                self.session_ctx_used[session_name] = 0
            else:
                est_tok = max(1, removed_chars // 4)
                cur_ctx = int(self.session_ctx_used.get(session_name, 0))
                self.session_ctx_used[session_name] = max(0, cur_ctx - est_tok)

        # Remove matching prompt from active session's prompt history (latest matching occurrence)
        if prompt_txt:
            phist = self._get_session_prompt_history(session_name)
            for idx_h in range(len(phist) - 1, -1, -1):
                if phist[idx_h].strip() == prompt_txt:
                    phist.pop(idx_h)
                    break

        # Delete validated ComfyUI output files if user kept checkbox checked
        deleted_files_count = 0
        if delete_files and safe_files:
            for uri, path in safe_files:
                try:
                    # Double-check safety before unlinking
                    if self._is_safe_local_image_uri(uri) == path and path.is_file():
                        path.unlink(missing_ok=True)
                        deleted_files_count += 1
                except OSError:
                    pass
                self._image_photo_cache.pop(uri, None)
                self._image_failed.discard(uri)
                try:
                    self._image_disk_cache_path(uri, is_local_comfy=True).unlink(missing_ok=True)
                except OSError:
                    pass

        self._thinking_block_overrides.pop(session_name, None)
        self._brief_callout_overrides.pop(session_name, None)
        self._session_vocab_cache = None
        self._dirty_sessions.add(session_name)
        self._save_config()

        if session_name == self.session_var.get():
            self._render_markdown(new_tr, scroll_to_end=False)
            self._update_ctx_display()

        parts: list[str] = ["Entry deleted"]
        if removed_from_ctx:
            parts.append("removed from LLM context")
        elif turn.get("is_comfy_direct"):
            parts.append("Direct ComfyUI")
        else:
            parts.append("view only — older entry compressed")
        if deleted_files_count:
            parts.append(f"{deleted_files_count} ComfyUI {'file' if deleted_files_count == 1 else 'files'} removed")
        self.status_var.set(" • ".join(parts) + " — saved")

    def _toggle_thinking_block_override(self, block_idx: int) -> None:
        session = self.session_var.get()
        if not session:
            return
        overrides = self._thinking_block_overrides.setdefault(session, set())
        if block_idx in overrides:
            overrides.remove(block_idx)
        else:
            overrides.add(block_idx)
        self._schedule_render(immediate=True)

    def _toggle_brief_callout_override(self, callout_idx: int) -> None:
        session = self.session_var.get()
        if not session:
            return
        overrides = self._brief_callout_overrides.setdefault(session, set())
        if callout_idx in overrides:
            overrides.remove(callout_idx)
        else:
            overrides.add(callout_idx)
        self._schedule_render(immediate=True)

    def _place_if_changed(
        self,
        widget: tk.Widget,
        x: int,
        y: int,
        width: int | None = None,
        height: int | None = None,
        anchor: str = "nw",
    ) -> None:
        key = (x, y, -1 if width is None else width, -1 if height is None else height, anchor)
        if self._place_cache.get(widget) == key:
            return
        self._place_cache[widget] = key
        kw: dict[str, object] = {"x": x, "y": y, "anchor": anchor}
        if width is not None:
            kw["width"] = width
        if height is not None:
            kw["height"] = height
        widget.place(**kw)

    def _default_prompt_height(self, p_hdr_h: int | None = None) -> int:
        """Compute height for a 6-line Prompt composer (toggles row + 6 lines of mono text)."""
        try:
            line_h = tkfont.Font(root=self, family="monospace", size=self._font_size).metrics("linespace")
        except Exception:
            line_h = max(18, int(self._font_size * 2.2))
        if p_hdr_h is None:
            p_hdr_h = max(24, self.prompt_toggles.winfo_reqheight()) if hasattr(self, "prompt_toggles") else 26
        # 6px top pad + header row + 6px gap + 6 text lines + 10px internal Text border/pad
        return max(72, p_hdr_h + 6 * line_h + 22)

    def _layout_body(self, force: bool = False) -> None:
        w = self.body_host.winfo_width()
        h = self.body_host.winfo_height()
        if w <= 1 or h <= 1:
            return
        if force:
            self._place_cache.clear()

        sb_w = max(12, self.prompt_scroll.winfo_reqwidth())
        hdr_h = max(
            28,
            self.response_toggles.winfo_reqheight(),
            self.telemetry_frame.winfo_reqheight(),
            self.prompt_toggles.winfo_reqheight(),
            self.session_combo.winfo_reqheight(),
        )
        o_hdr_h = hdr_h
        p_hdr_h = hdr_h
        send_h = max(
            28,
            self.submit_btn.winfo_reqheight(),
            self.direct_search_btn.winfo_reqheight(),
            self.direct_comfy_btn.winfo_reqheight(),
        )
        send_w = max(84, self.submit_btn.winfo_reqwidth())
        status_h = max(20, self.status_label.winfo_reqheight())
        bot_row_h = max(send_h, status_h)
        preload_w = max(28, self.preload_btn.winfo_reqwidth())
        model_h = max(
            28,
            self.preload_btn.winfo_reqheight(),
            self.model_combo.winfo_reqheight(),
            self.model_right.winfo_reqheight(),
        )
        model_right_w = self.model_right.winfo_reqwidth()

        # Horizontal split: Sessions + sash on left; right-anchored controls & scrollbars stay locked to W
        if self._sidebar_collapsed:
            chat_x = 0
            chat_w = w
            self._applied_sidebar_w = 0
            if self._sidebar_placed:
                self.session_frame.place_forget()
                self.h_sash.place_forget()
                self._place_cache.pop(self.session_frame, None)
                self._place_cache.pop(self.h_sash, None)
                self._sidebar_placed = False
        else:
            max_sw = max(110, w - 387)
            sw = max(110, min(max_sw, self._sidebar_width))
            self._applied_sidebar_w = sw
            chat_x = sw + 7
            chat_w = max(200, w - chat_x)
            self._place_if_changed(self.session_frame, 0, 0, sw, h)
            self._place_if_changed(self.h_sash, sw, 0, 7, h)
            self._sidebar_placed = True

        # Unified left/right rails so Top bar, Model bar, and shared Response/Telemetry header align flush
        text_left = 0 if self._sidebar_collapsed else chat_x + 6
        right_edge = w

        # Top model & settings bar (full width)
        model_y = 2
        avail_model_w = max(120, right_edge - text_left)
        mr_w = min(model_right_w, max(0, avail_model_w - preload_w - 84))
        combo_x = text_left + preload_w + 4
        combo_w = max(60, (right_edge - mr_w - 8) - combo_x)
        self._place_if_changed(self.preload_btn, text_left, model_y, preload_w, model_h)
        self._place_if_changed(self.model_combo, combo_x, model_y, combo_w, model_h)
        self._place_if_changed(self.model_right, right_edge, model_y, mr_w, model_h, anchor="ne")

        # Shared View & Telemetry bar (full width above both Chat Column and Document Column)
        o_hdr_y = model_y + model_h + 8
        o_text_y = o_hdr_y + o_hdr_h + 6
        self._place_if_changed(self.response_toggles, text_left, o_hdr_y, height=o_hdr_h)
        self._place_if_changed(self.telemetry_frame, right_edge, o_hdr_y, height=o_hdr_h, anchor="ne")

        # Full-height 2-column split below o_text_y: Chat Column (left) | doc_sash | Document Column (right, top-to-bottom)
        total_area_w = max(80, right_edge - text_left)
        show_doc_col = self._is_ws_doc_pane_visible() and total_area_w >= 500
        bot_row_y = h - bot_row_h
        status_y = bot_row_y + max(0, (bot_row_h - status_h) // 2)

        if show_doc_col:
            sash_w = 7
            min_left_col = 260
            min_doc_col = 220
            doc_col_w = int(round((total_area_w - sash_w) * self._doc_pane_ratio))
            doc_col_w = max(min_doc_col, min(total_area_w - sash_w - min_left_col, doc_col_w))
            left_col_w = max(min_left_col, total_area_w - sash_w - doc_col_w)
            chat_right = text_left + left_col_w
            doc_sash_x = chat_right
            doc_x = doc_sash_x + sash_w
            doc_full_w = max(80, right_edge - doc_x)
            doc_scroll_x = right_edge - sb_w
            doc_text_w = max(80, doc_scroll_x - doc_x)

            # Draggable vertical sash spanning from top of Results all the way to bottom of app
            self._place_if_changed(self.doc_sash, doc_sash_x, o_text_y, sash_w, max(40, h - o_text_y))

            # Column 2: Header (flush w/ top of Results) -> optional Approval bar -> Doc Text -> Bottom Info bar
            dh_h = max(30, self.ws_doc_header.winfo_reqheight(), int(round(28 * self._ui_scaling)))
            self._place_if_changed(self.ws_doc_header, doc_x, o_text_y, doc_full_w, dh_h)
            dt_y = o_text_y + dh_h + 3
            if self._pending_ws_approval is not None and hasattr(self, "ws_doc_approval_bar"):
                ap_h = max(32, self.ws_doc_approval_bar.winfo_reqheight(), int(round(30 * self._ui_scaling)))
                self._place_if_changed(self.ws_doc_approval_bar, doc_x, dt_y, doc_full_w, ap_h)
                dt_y += ap_h + 3
            else:
                if hasattr(self, "ws_doc_approval_bar"):
                    self.ws_doc_approval_bar.place_forget()
                    self._place_cache.pop(self.ws_doc_approval_bar, None)
            dt_bottom = bot_row_y - 6
            dt_h = max(40, dt_bottom - dt_y)
            self._place_if_changed(self.ws_doc_text, doc_x, dt_y, doc_text_w, dt_h)
            self._place_if_changed(self.ws_doc_scroll, doc_scroll_x, dt_y, sb_w, dt_h)
            if hasattr(self, "ws_doc_info_bar"):
                self._place_if_changed(self.ws_doc_info_bar, doc_x, bot_row_y, doc_full_w, bot_row_h)
        else:
            chat_right = right_edge
            for w_hide in (
                getattr(self, "doc_sash", None),
                getattr(self, "ws_doc_header", None),
                getattr(self, "ws_doc_approval_bar", None),
                getattr(self, "ws_doc_text", None),
                getattr(self, "ws_doc_scroll", None),
                getattr(self, "ws_doc_info_bar", None),
            ):
                if w_hide is not None:
                    w_hide.place_forget()
                    self._place_cache.pop(w_hide, None)

        chat_col_w = max(80, chat_right - text_left)
        chat_scroll_x = chat_right - sb_w
        chat_text_w = max(80, chat_scroll_x - text_left)

        # Bottom row of Chat Column: Status (left) + [Cancel][Commit] (when editing file) OR [Comfy][Search][Send/Stop]
        next_right_x = chat_right - send_w
        if self._editing_workspace_file is not None and not self._busy:
            for wb in (self.direct_search_btn, self.direct_comfy_btn):
                wb.place_forget()
                self._place_cache.pop(wb, None)
            if hasattr(self, "ws_cancel_btn"):
                cn_w = max(72, self.ws_cancel_btn.winfo_reqwidth())
                next_right_x -= 6
                self._place_if_changed(self.ws_cancel_btn, next_right_x, bot_row_y, cn_w, send_h, anchor="ne")
                self.ws_cancel_btn.lift()
                next_right_x -= cn_w
        else:
            if hasattr(self, "ws_cancel_btn"):
                self.ws_cancel_btn.place_forget()
                self._place_cache.pop(self.ws_cancel_btn, None)
            if self.auto_search_var.get():
                ds_w = max(send_h, self.direct_search_btn.winfo_reqwidth() + 4)
                next_right_x -= 6
                self._place_if_changed(self.direct_search_btn, next_right_x, bot_row_y, ds_w, send_h, anchor="ne")
                self.direct_search_btn.lift()
                next_right_x -= ds_w
            else:
                self.direct_search_btn.place_forget()
                self._place_cache.pop(self.direct_search_btn, None)
            if self.comfy_var.get():
                dc_w = max(send_h, self.direct_comfy_btn.winfo_reqwidth() + 4)
                next_right_x -= 6
                self._place_if_changed(self.direct_comfy_btn, next_right_x, bot_row_y, dc_w, send_h, anchor="ne")
                self.direct_comfy_btn.lift()
                next_right_x -= dc_w
            else:
                self.direct_comfy_btn.place_forget()
                self._place_cache.pop(self.direct_comfy_btn, None)
        status_w = max(60, (next_right_x - 10) - text_left)
        self._place_if_changed(self.status_label, text_left, status_y, status_w, status_h)
        self._place_if_changed(self.submit_btn, chat_right, bot_row_y, send_w, send_h, anchor="ne")

        # Vertical split inside Chat Column: Results (top) | v_sash | Prompt (bottom)
        prompt_bottom = bot_row_y - 8
        min_resp_bottom = o_text_y + 80
        max_ph = max(72, prompt_bottom - 7 - 6 - min_resp_bottom)
        desired_ph = self._prompt_height if self._prompt_height is not None else self._default_prompt_height(p_hdr_h)
        ph = max(72, min(max_ph, desired_ph))
        self._applied_prompt_h = ph

        prompt_top = prompt_bottom - ph
        p_hdr_y = prompt_top + 6
        p_text_y = p_hdr_y + p_hdr_h + 6
        p_text_h = max(28, prompt_bottom - p_text_y)

        toggles_w = self.prompt_toggles.winfo_reqwidth()
        max_sess_w = max(70, chat_right - (text_left + toggles_w + 10))
        sess_dd_w = min(self.session_combo.winfo_reqwidth(), max_sess_w)
        sess_h = max(28, min(p_hdr_h, self.session_combo.winfo_reqheight()))
        sess_y = p_hdr_y + max(0, (p_hdr_h - sess_h) // 2)
        self._place_if_changed(self.prompt_toggles, text_left, p_hdr_y, height=p_hdr_h)
        self._place_if_changed(self.session_combo, chat_right, sess_y, sess_dd_w, sess_h, anchor="ne")
        rail_w = max(26, int(round(24 * self._ui_scaling)))
        rail_x = chat_scroll_x - rail_w
        p_text_w = max(80, rail_x - text_left - 2)
        pt_top = p_text_y
        pt_avail_h = p_text_h
        if self._editing_workspace_file is not None and hasattr(self, "ws_edit_bar"):
            ws_h = max(28, self.ws_edit_bar.winfo_reqheight(), int(round(26 * self._ui_scaling)))
            self._place_if_changed(self.ws_edit_bar, text_left, p_text_y, chat_col_w, ws_h)
            pt_top = p_text_y + ws_h + 3
            pt_avail_h = max(24, p_text_h - ws_h - 3)
        else:
            if hasattr(self, "ws_edit_bar"):
                self.ws_edit_bar.place_forget()
                self._place_cache.pop(self.ws_edit_bar, None)
        if self.vim_mode_var.get() and hasattr(self, "vim_bar"):
            vim_h = max(22, int(round(20 * self._ui_scaling)))
            pt_h = max(20, pt_avail_h - vim_h - 1)
            self._place_if_changed(self.prompt_text, text_left, pt_top, p_text_w, pt_h)
            self._place_if_changed(self.vim_bar, text_left, pt_top + pt_h + 1, p_text_w, vim_h)
        else:
            if hasattr(self, "vim_bar"):
                self.vim_bar.place_forget()
                self._place_cache.pop(self.vim_bar, None)
            self._place_if_changed(self.prompt_text, text_left, pt_top, p_text_w, pt_avail_h)
        self._place_if_changed(self.prompt_rail, rail_x, pt_top, rail_w, pt_avail_h)
        self._place_if_changed(self.prompt_scroll, chat_scroll_x, pt_top, sb_w, pt_avail_h)

        # Horizontal sash between Results (top) and Prompt (bottom) inside Chat Column
        sash_y = prompt_top - 7
        self._place_if_changed(self.v_sash, text_left, sash_y, chat_col_w, 7)

        # Results + optional Find bar inside Chat Column
        o_text_h = max(40, (sash_y - 6) - o_text_y)
        if self._find_bar_open and hasattr(self, "find_bar"):
            fb_h = max(30, self.find_bar.winfo_reqheight(), int(round(28 * self._ui_scaling)))
            ot_y = o_text_y + fb_h + 4
            ot_h = max(40, (sash_y - 6) - ot_y)
            self._place_if_changed(self.find_bar, text_left, o_text_y, chat_col_w, fb_h)
            self._place_if_changed(self.output_text, text_left, ot_y, chat_text_w, ot_h)
            self._place_if_changed(self.output_scroll, chat_scroll_x, ot_y, sb_w, ot_h)
        else:
            if hasattr(self, "find_bar"):
                self.find_bar.place_forget()
                self._place_cache.pop(self.find_bar, None)
            self._place_if_changed(self.output_text, text_left, o_text_y, chat_text_w, o_text_h)
            self._place_if_changed(self.output_scroll, chat_scroll_x, o_text_y, sb_w, o_text_h)

    def _bind_sash_events(self, sash: tk.Frame, line: tk.Frame, axis: str) -> None:
        def _on_enter(_e: tk.Event) -> None:
            line.configure(bg=self._theme["accent"])

        def _on_leave(_e: tk.Event) -> None:
            if self._dragging_sash != axis:
                line.configure(bg=self._computed_colors["sash"])

        def _on_press(e: tk.Event) -> str:
            ThemedDropdown.close_any()
            self._hide_tooltip()
            self._dragging_sash = axis
            line.configure(bg=self._theme["accent"])
            if axis == "h":
                self._h_drag_start_x = e.x_root
                self._h_drag_start_w = max(110, self._applied_sidebar_w or self._sidebar_width)
            elif axis == "doc":
                self._doc_drag_start_x = e.x_root
                self._doc_drag_start_ratio = self._doc_pane_ratio
            else:
                self._v_drag_start_y = e.y_root
                self._v_drag_start_h = max(72, self._applied_prompt_h or self._default_prompt_height())
            return "break"

        def _on_motion(e: tk.Event) -> str:
            if self._dragging_sash != axis:
                return "break"
            if axis == "h":
                avail_w = self.body_host.winfo_width()
                max_w = max(110, avail_w - 387)
                new_w = max(110, min(max_w, self._h_drag_start_w + (e.x_root - self._h_drag_start_x)))
                if new_w != self._applied_sidebar_w:
                    self._sidebar_width = new_w
                    self._layout_body()
            elif axis == "doc":
                avail_w = self.body_host.winfo_width()
                text_left = 0 if self._sidebar_collapsed else (self._applied_sidebar_w + 13)
                span_w = max(200, avail_w - text_left - 7)
                # Dragging sash left (negative delta) grows the right Document column
                delta_r = (self._doc_drag_start_x - e.x_root) / span_w
                new_r = max(0.25, min(0.72, self._doc_drag_start_ratio + delta_r))
                if abs(new_r - self._doc_pane_ratio) >= 0.004:
                    self._doc_pane_ratio = new_r
                    self._layout_body()
            else:
                avail_h = self.body_host.winfo_height()
                max_h = max(72, avail_h - 240)
                # Prompt is below the sash: dragging UP (negative delta) grows Prompt
                new_h = max(72, min(max_h, self._v_drag_start_h - (e.y_root - self._v_drag_start_y)))
                if new_h != self._applied_prompt_h:
                    self._prompt_height = new_h
                    self._layout_body()
            return "break"

        def _on_release(_e: tk.Event) -> str:
            if self._dragging_sash == axis:
                self._dragging_sash = None
                line.configure(bg=self._computed_colors["sash"])
                self._capture_pane_positions()
                self._schedule_save_config("Layout saved")
            return "break"

        def _on_double_click(_e: tk.Event) -> str:
            if axis == "v":
                self._prompt_height = None
                self._pane_positions.pop("composer_height", None)
                self._layout_body()
                self._schedule_save_config("Prompt height reset — saved")
            elif axis == "doc":
                self._doc_pane_ratio = 0.50
                self._capture_pane_positions()
                self._layout_body()
                self._schedule_save_config("Document split reset to 50/50 — saved")
            return "break"

        for w in (sash, line):
            w.bind("<Enter>", _on_enter)
            w.bind("<Leave>", _on_leave)
            w.bind("<ButtonPress-1>", _on_press)
            w.bind("<B1-Motion>", _on_motion)
            w.bind("<ButtonRelease-1>", _on_release)
            w.bind("<Double-Button-1>", _on_double_click)

    def _on_body_configure(self, event: tk.Event) -> None:
        w = int(event.width)
        h = int(event.height)
        if w == self._last_body_w and h == self._last_body_h:
            return
        self._last_body_w = w
        self._last_body_h = h
        ThemedDropdown.close_any()
        self._close_slash_popup()
        self._close_ac_popup()
        self._close_history_popup()
        self._close_prompt_context_menu()
        self._hide_tooltip()
        self._layout_body()

    def _schedule_save_config(self, status_msg: str | None = None) -> None:
        if status_msg is not None:
            self._pending_save_status = status_msg
        if self._save_config_after_id is not None:
            try:
                self.after_cancel(self._save_config_after_id)
            except Exception:
                pass
        def _flush() -> None:
            self._save_config_after_id = None
            msg = self._pending_save_status
            self._pending_save_status = None
            self._save_config()
            if msg and not self._busy:
                self.status_var.set(msg)
        self._save_config_after_id = self.after(180, _flush)

    def _toggle_sidebar(self) -> str:
        ThemedDropdown.close_any()
        self._close_slash_popup()
        self._close_ac_popup()
        self._close_history_popup()
        self._close_prompt_context_menu()
        self._hide_tooltip()
        if self._sidebar_collapsed:
            self._sidebar_collapsed = False
            self.sidebar_toggle_btn.configure(text="«")
        else:
            if self._sidebar_width >= 110:
                self._pane_positions["sidebar"] = self._sidebar_width
            self._sidebar_collapsed = True
            self.sidebar_toggle_btn.configure(text="»")
        self._layout_body()
        msg = "Sessions sidebar hidden — saved" if self._sidebar_collapsed else "Sessions sidebar shown — saved"
        self._schedule_save_config(msg)
        return "break"

    def _capture_pane_positions(self) -> None:
        if self._sidebar_width >= 110:
            self._pane_positions["sidebar"] = int(self._sidebar_width)
        if self._prompt_height is not None and self._prompt_height >= 72:
            self._pane_positions["composer_height"] = int(self._prompt_height)
        self._pane_positions["doc_pane_ratio"] = round(float(self._doc_pane_ratio), 3)

    def _save_pane_positions(self) -> None:
        self._capture_pane_positions()
        self._schedule_save_config()

    def _start_omarchy_theme_watcher(self) -> None:
        self.after(2000, self._poll_omarchy_theme)

    def _poll_omarchy_theme(self) -> None:
        if self._follow_omarchy_theme:
            gen = _read_omarchy_generation()
            if gen and gen != self._omarchy_generation:
                self._omarchy_generation = gen
                current = _load_omarchy_current_theme()
                if current:
                    name, colors = current
                    self._theme.update(colors)
                    self._apply_theme_live()
                    self._save_config()
                    self.status_var.set(f"Synced Omarchy theme: {name}")
        self.after(2000, self._poll_omarchy_theme)

    def _start_ps_watcher(self) -> None:
        self._trigger_ps_poll()
        self.after(3000, self._poll_ps_loop)

    def _poll_ps_loop(self) -> None:
        self._trigger_ps_poll()
        self.after(3000, self._poll_ps_loop)

    def _trigger_ps_poll(self) -> None:
        if self._ps_polling:
            return
        self._ps_polling = True
        threading.Thread(target=self._fetch_ps_thread, args=(self.api_base,), daemon=True).start()

    def _fetch_ps_thread(self, api_base: str) -> None:
        try:
            with request.urlopen(f"{api_base}/api/ps", timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            models = data.get("models", []) if isinstance(data, dict) else []
            self._send_to_queue("ps", (api_base, models))
        except Exception:
            self._send_to_queue("ps", (api_base, None))

    def _on_ps_loaded(self, payload: object) -> None:
        self._ps_polling = False
        if isinstance(payload, tuple) and len(payload) == 2:
            api_base, models = payload
            if api_base != self.api_base:
                self._trigger_ps_poll()
                return
        else:
            models = payload
        if not isinstance(models, list) or not models:
            self._gpu_pct = None
            self.gpu_var.set("GPU --")
            self._gpu_tooltip_text = "No model loaded in Ollama"
            self._update_gpu_label_style()
            return

        selected = self.model_var.get().strip()
        chosen = next((m for m in models if isinstance(m, dict) and m.get("name") == selected), models[0])
        if not isinstance(chosen, dict):
            return
        size = int(chosen.get("size") or 0)
        size_vram = int(chosen.get("size_vram") or 0)
        ctx_len = int(chosen.get("context_length") or 0)
        name = str(chosen.get("name") or "")

        if size > 0:
            pct = max(0, min(100, round((size_vram / size) * 100)))
            self._gpu_pct = pct
            self.gpu_var.set(f"GPU {pct}%" if pct > 0 else "CPU 100%")
            vram_gb = size_vram / (1024 ** 3)
            total_gb = size / (1024 ** 3)
            spill_gb = max(0.0, total_gb - vram_gb)
            lines = [f"{name}", f"VRAM: {vram_gb:.2f} / {total_gb:.2f} GiB ({pct}% GPU)"]
            if spill_gb >= 0.05:
                lines.append(f"CPU spill: {spill_gb:.2f} GiB")
            if ctx_len > 0:
                lines.append(f"Loaded ctx: {ctx_len:,}")
            self._gpu_tooltip_text = "\n".join(lines)
        else:
            self._gpu_pct = None
            self.gpu_var.set("GPU --")
            self._gpu_tooltip_text = name or "Model loaded"
        self._update_gpu_label_style()

    def _update_gpu_label_style(self) -> None:
        if not hasattr(self, "gpu_label"):
            return
        bg = self._theme["bg"]
        if self._gpu_pct is None:
            fg = self._theme["muted"]
        elif self._gpu_pct >= 100:
            fg = self._computed_colors.get("success", self._theme["accent"])
        elif self._gpu_pct > 0:
            fg = self._computed_colors.get("warn", "#e5c07b")
        else:
            fg = self._computed_colors.get("danger", "#e06c75")
        self.gpu_label.configure(
            bg=bg,
            fg=fg,
            font=("monospace", max(MIN_FONT_SIZE, self._font_size - 2), "bold"),
        )

    def _start_queue_processor(self) -> None:
        self.after(100, self._process_queue)

    def _process_queue(self) -> None:
        while True:
            try:
                message_type, payload = self.ui_queue.get_nowait()
            except queue.Empty:
                break

            if message_type == "models":
                self._update_models_ui(payload)
            elif message_type == "model_info":
                self._on_model_info_loaded(payload)
            elif message_type == "ps":
                self._on_ps_loaded(payload)
            elif message_type == "tps":
                self.tps_var.set(payload)
            elif message_type == "compressed":
                self._on_compressed(payload)
            elif message_type == "metrics":
                self._on_metrics(payload)
            elif message_type == "append":
                self._append_output(payload)
            elif message_type == "status":
                self.status_var.set(payload)
            elif message_type == "done":
                self._on_generation_finished(payload)
            elif message_type == "comfy_done":
                self._on_direct_comfy_finished(payload)
            elif message_type == "compact_done":
                self._on_compact_finished(payload)
            elif message_type == "preload_done":
                self._on_preload_finished(payload)
            elif message_type == "image_loaded":
                self._on_image_loaded(payload)
            elif message_type == "image_failed":
                self._on_image_failed(payload)
            elif message_type == "prefetch_images":
                if isinstance(payload, list):
                    for img_u in payload:
                        if isinstance(img_u, str) and img_u:
                            self._request_image_load(img_u)
            elif message_type == "workspace_approval":
                if isinstance(payload, dict):
                    self._open_workspace_approval_dialog(payload)
            elif message_type == "workspace_refresh":
                self._update_workspace_button()
            elif message_type == "workspace_doc_event":
                if isinstance(payload, dict):
                    self._on_workspace_doc_event(payload)

        # Keep processing messages regularly.
        self.after(100, self._process_queue)

    def _send_to_queue(self, message_type: str, payload: object) -> None:
        self.ui_queue.put((message_type, payload))

    def _refresh_models(self) -> None:
        self._model_info_cache.clear()
        self._models_req_id += 1
        req_id = self._models_req_id
        api_base = self.api_base
        if self._pending_api_saved:
            self.status_var.set(f"API saved ({api_base}) — loading models...")
        else:
            self.status_var.set(f"Loading models from {api_base}...")
        threading.Thread(target=self._fetch_models_thread, args=(api_base, req_id), daemon=True).start()

    def _on_preload_model(self) -> None:
        self._on_ctx_changed(announce=False)
        if self._busy:
            self.status_var.set("Busy — wait for current request to finish")
            return
        model = self.model_var.get().strip()
        if not model:
            messagebox.showwarning("Model required", "Please select a model to preload.")
            return
        self._cancel_event.clear()
        self._set_busy_ui(True)
        ctx_limit = self._active_ctx_limit()
        ctx_note = f" (ctx: {ctx_limit:,})" if ctx_limit > 0 else ""
        self.status_var.set(f"Preloading {model}{ctx_note}...")
        threading.Thread(
            target=self._preload_model_thread,
            args=(self.api_base, model, self._ctx_override, ctx_limit),
            daemon=True,
        ).start()

    def _preload_model_thread(
        self, api_base: str, model: str, num_ctx: int | None, ctx_limit: int
    ) -> None:
        payload: dict[str, object] = {"model": model, "prompt": "", "stream": False}
        if num_ctx is not None:
            payload["options"] = {"num_ctx": num_ctx}
        req = request.Request(
            f"{api_base}/api/generate",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        t0 = time.monotonic()
        try:
            with request.urlopen(req, timeout=600) as resp:
                self._active_resp = resp
                resp.read()
            self._active_resp = None
            elapsed = time.monotonic() - t0
            self._send_to_queue(
                "preload_done",
                {"ok": True, "model": model, "elapsed": elapsed, "ctx_limit": ctx_limit},
            )
        except Exception as exc:
            self._active_resp = None
            if self._cancel_event.is_set():
                self._send_to_queue("preload_done", {"ok": False, "cancelled": True})
            else:
                self._send_to_queue("preload_done", {"ok": False, "error": str(exc)})

    def _on_preload_finished(self, info: object) -> None:
        self._set_busy_ui(False)
        self._trigger_ps_poll()
        if not isinstance(info, dict):
            return
        if info.get("cancelled"):
            self.status_var.set("Preload cancelled")
            return
        if not info.get("ok"):
            self.status_var.set(f"Preload failed: {info.get('error', 'unknown error')}")
            return
        model = str(info.get("model", ""))
        elapsed = float(info.get("elapsed", 0.0))
        ctx_limit = int(info.get("ctx_limit", 0))
        ctx_note = f" • ctx: {ctx_limit:,}" if ctx_limit > 0 else ""
        self.status_var.set(f"Preloaded {model} in {elapsed:.1f}s{ctx_note}")

    def _fetch_models_thread(self, api_base: str, req_id: int) -> None:
        try:
            with request.urlopen(f"{api_base}/api/tags", timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                models = [m.get("name", "") for m in data.get("models", []) if m.get("name")]
                self._send_to_queue(
                    "models",
                    {"api_base": api_base, "req_id": req_id, "ok": True, "models": models},
                )
        except Exception as exc:  # Broad to show any connection issue
            self._send_to_queue(
                "models",
                {"api_base": api_base, "req_id": req_id, "ok": False, "error": str(exc)},
            )

    def _update_models_ui(self, payload: object) -> None:
        if isinstance(payload, dict):
            req_api = str(payload.get("api_base", ""))
            req_id = int(payload.get("req_id", -1))
            if req_id != self._models_req_id or req_api != self.api_base:
                return
            if not payload.get("ok"):
                self._available_models = []
                self.model_combo.set_values([])
                self._model_serving_ctx = 0
                self._model_max_ctx = 0
                self._model_default_temp = None
                self._model_default_rep = None
                self._update_ctx_display()
                err = str(payload.get("error", "")).strip()
                err_short = (err[:90] + "…") if len(err) > 90 else err
                suffix = f" ({err_short})" if err_short else ""
                api_prefix = "API saved — could" if self._pending_api_saved else "Could"
                self._pending_api_saved = False
                self.status_var.set(f"{api_prefix} not load models from {req_api}{suffix}")
                return
            models = list(payload.get("models", []))
        else:
            models = list(payload) if isinstance(payload, list) else []

        was_api_saved = self._pending_api_saved
        self._pending_api_saved = False
        self._available_models = list(models)
        if not models:
            self.model_var.set("")
            self.model_combo.set_values([])
            self._model_serving_ctx = 0
            self._model_max_ctx = 0
            self._model_default_temp = None
            self._model_default_rep = None
            self._update_ctx_display()
            prefix = f"API saved ({self.api_base}) — loaded" if was_api_saved else "Loaded"
            self.status_var.set(f"{prefix} 0 models from {self.api_base}")
            return

        self.model_combo.set_values(models)
        session = self.session_var.get()
        saved_model = self._session_model_for_api(session, self.api_base) if session else ""
        if saved_model and saved_model in models:
            self.model_var.set(saved_model)
        elif self.model_var.get() not in models:
            self.model_var.set(models[0])
        chosen = self.model_var.get().strip()
        if session and chosen:
            self.session_models[session] = chosen
            per_api = self.session_model_settings.setdefault(session, {})
            api_entry = per_api.setdefault(self.api_base, {"models": {}})
            api_entry["_selected_model"] = chosen
            api_entry.setdefault("models", {})
            self._apply_model_settings(session, self.api_base, chosen)
        if was_api_saved:
            self.status_var.set(f"API saved ({self.api_base}) — loaded {len(models)} models")
        else:
            self.status_var.set(f"Loaded {len(models)} models")
        self._fetch_model_info(chosen)

    def _on_model_selected(self, _value: str = "") -> None:
        model = self.model_var.get().strip()
        session = self.session_var.get()
        if model:
            if model not in self._model_info_cache:
                self._model_serving_ctx = 0
                self._model_max_ctx = 0
                self._model_default_temp = None
                self._model_default_rep = None
            if session:
                self.session_models[session] = model
                per_api = self.session_model_settings.setdefault(session, {})
                api_entry = per_api.setdefault(self.api_base, {"models": {}})
                api_entry["_selected_model"] = model
                api_entry.setdefault("models", {})
                self._apply_model_settings(session, self.api_base, model)
                self._dirty_sessions.add(session)
                self._save_config()
                self.status_var.set(f"Model set to {model} — saved")
            self._fetch_model_info(model)
        self.prompt_text.focus_set()

    def _fetch_model_info(self, model: str) -> None:
        if not model:
            return
        if model in self._model_info_cache:
            serving_ctx, max_ctx, supports_thinking, supports_tools, default_temp, default_rep = self._model_info_cache[model]
            self._on_model_info_loaded(
                (self.api_base, model, serving_ctx, max_ctx, supports_thinking, supports_tools, default_temp, default_rep)
            )
            return
        threading.Thread(
            target=self._fetch_model_info_thread, args=(self.api_base, model), daemon=True
        ).start()

    def _fetch_model_info_thread(self, api_base: str, model: str) -> None:
        serving_ctx = 0
        max_ctx = 0
        supports_thinking = False
        supports_tools = False
        default_temp = OLLAMA_DEFAULT_TEMP
        default_rep = OLLAMA_DEFAULT_REPEAT_PENALTY
        try:
            body = json.dumps({"name": model}).encode("utf-8")
            req = request.Request(
                f"{api_base}/api/show",
                data=body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            caps = data.get("capabilities", [])
            if isinstance(caps, list):
                supports_thinking = any(str(c).lower() == "thinking" for c in caps)
                supports_tools = any(str(c).lower() == "tools" for c in caps)
            model_info = data.get("model_info", {})
            if isinstance(model_info, dict):
                for k, v in model_info.items():
                    if k.endswith(".context_length") and isinstance(v, int) and v > 0:
                        max_ctx = v
                        break
            if not max_ctx:
                details_ctx = data.get("details", {}).get("context_length")
                if isinstance(details_ctx, int) and details_ctx > 0:
                    max_ctx = details_ctx

            params = str(data.get("parameters", ""))
            m_temp = re.search(r"^\s*temperature\s+([0-9]*\.?[0-9]+)", params, re.MULTILINE | re.IGNORECASE)
            if m_temp:
                try:
                    default_temp = float(m_temp.group(1))
                except ValueError:
                    pass
            m_rep = re.search(r"^\s*repeat_penalty\s+([0-9]*\.?[0-9]+)", params, re.MULTILINE | re.IGNORECASE)
            if m_rep:
                try:
                    default_rep = float(m_rep.group(1))
                except ValueError:
                    pass

            srv = data.get("serving_context_length")
            if isinstance(srv, int) and srv > 0:
                serving_ctx = srv
            else:
                m = re.search(r"num_ctx\s+(\d+)", params)
                if m:
                    serving_ctx = int(m.group(1))
                else:
                    serving_ctx = max_ctx or 4096
            if not max_ctx:
                max_ctx = serving_ctx
        except Exception:
            serving_ctx = 4096
            max_ctx = 4096
            supports_thinking = False
            supports_tools = False
            default_temp = OLLAMA_DEFAULT_TEMP
            default_rep = OLLAMA_DEFAULT_REPEAT_PENALTY
        self._send_to_queue(
            "model_info",
            (api_base, model, serving_ctx, max_ctx, supports_thinking, supports_tools, default_temp, default_rep),
        )

    def _auto_ctx_label(self) -> str:
        return f"{self._model_serving_ctx:,} {AUTO_SYMBOL}" if self._model_serving_ctx else AUTO_SYMBOL

    def _auto_temp_label(self) -> str:
        return f"{self._model_default_temp:g} {AUTO_SYMBOL}" if self._model_default_temp is not None else AUTO_SYMBOL

    def _auto_rep_label(self) -> str:
        return f"{self._model_default_rep:g} {AUTO_SYMBOL}" if self._model_default_rep is not None else AUTO_SYMBOL

    @staticmethod
    def _is_auto_value(raw: str) -> bool:
        s = raw.strip()
        return not s or s.lower().startswith("auto") or AUTO_SYMBOL in s

    def _on_model_info_loaded(self, payload: object) -> None:
        api_base, model, serving_ctx, max_ctx, supports_thinking, supports_tools, default_temp, default_rep = payload  # type: ignore[misc]
        if api_base != self.api_base:
            return
        self._model_info_cache[model] = (
            serving_ctx,
            max_ctx,
            supports_thinking,
            supports_tools,
            default_temp,
            default_rep,
        )
        if model != self.model_var.get().strip():
            return
        self._model_serving_ctx = serving_ctx
        self._model_max_ctx = max_ctx
        self._model_supports_thinking = bool(supports_thinking)
        self._model_supports_tools = bool(supports_tools)
        self._model_default_temp = float(default_temp)
        self._model_default_rep = float(default_rep)
        if hasattr(self, "thinking_cb"):
            self.thinking_cb.configure(state="normal" if self._model_supports_thinking else "disabled")

        auto_label = self._auto_ctx_label()
        presets = [
            1024, 2048, 4096, 6144, 8192, 10240, 12288, 16384,
            20480, 24576, 28672, 32768, 40960, 49152, 65536,
            81920, 98304, 114688, 131072, 163840, 196608, 229376, 262144,
        ]
        opts = [auto_label]
        for p in presets:
            if not max_ctx or p <= max_ctx:
                opts.append(f"{p:,}")
        if max_ctx and max_ctx not in presets:
            opts.append(f"{max_ctx:,}")
        self.ctx_combo.set_values(opts)

        if self._ctx_override is None:
            self.ctx_var.set(auto_label)
        else:
            self.ctx_var.set(f"{self._ctx_override:,}")

        temp_auto = self._auto_temp_label()
        self.temp_combo.set_values([temp_auto, "0.0", "0.2", "0.5", "0.7", "0.8", "1.0", "1.2", "1.5"])
        if self._temp_override is None:
            self.temp_var.set(temp_auto)
        else:
            self.temp_var.set(f"{self._temp_override:g}")

        rep_auto = self._auto_rep_label()
        self.rep_combo.set_values([rep_auto, "1.0", "1.05", "1.1", "1.12", "1.15", "1.18", "1.2", "1.25"])
        if self._repeat_penalty_override is None:
            self.rep_var.set(rep_auto)
        else:
            self.rep_var.set(f"{self._repeat_penalty_override:g}")

        self._update_ctx_display()

    def _active_ctx_limit(self) -> int:
        if self._ctx_override is not None:
            return self._ctx_override
        return self._model_serving_ctx

    def _on_ctx_changed(self, return_focus: bool = False, announce: bool = True) -> None:
        old_val = self._ctx_override
        raw = self.ctx_var.get().strip()
        auto_label = self._auto_ctx_label()
        if self._is_auto_value(raw):
            self._ctx_override = None
            self.ctx_var.set(auto_label)
        else:
            cleaned = raw.replace(",", "").replace("_", "").strip().lower()
            try:
                if cleaned.endswith("k"):
                    val = int(round(float(cleaned[:-1].strip()) * 1024))
                else:
                    val = int(cleaned)
                if val < 256:
                    val = 256
                if self._model_max_ctx and val > self._model_max_ctx:
                    val = self._model_max_ctx
                self._ctx_override = val
                self.ctx_var.set(f"{val:,}")
            except ValueError:
                self.ctx_var.set(auto_label if self._ctx_override is None else f"{self._ctx_override:,}")
        self._store_current_model_settings()
        self._update_ctx_display()
        self._save_config()
        if announce and (self._ctx_override != old_val or return_focus):
            disp = f"Auto ({auto_label})" if self._ctx_override is None else f"{self._ctx_override:,}"
            self.status_var.set(f"Context set to {disp} — saved")
        if return_focus:
            self.prompt_text.focus_set()

    def _on_temp_changed(self, return_focus: bool = False, announce: bool = True) -> None:
        old_val = self._temp_override
        raw = self.temp_var.get().strip()
        auto_label = self._auto_temp_label()
        if self._is_auto_value(raw):
            self._temp_override = None
            self.temp_var.set(auto_label)
        else:
            try:
                val = max(0.0, min(2.0, float(raw)))
                self._temp_override = val
                self.temp_var.set(f"{val:g}")
            except ValueError:
                self.temp_var.set(auto_label if self._temp_override is None else f"{self._temp_override:g}")
        self._store_current_model_settings()
        self._save_config()
        if announce and (self._temp_override != old_val or return_focus):
            disp = f"Auto ({auto_label})" if self._temp_override is None else f"{self._temp_override:g}"
            self.status_var.set(f"Temperature set to {disp} — saved")
        if return_focus:
            self.prompt_text.focus_set()

    def _on_rep_changed(self, return_focus: bool = False, announce: bool = True) -> None:
        old_val = self._repeat_penalty_override
        raw = self.rep_var.get().strip()
        auto_label = self._auto_rep_label()
        if self._is_auto_value(raw):
            self._repeat_penalty_override = None
            self.rep_var.set(auto_label)
        else:
            try:
                val = max(0.5, min(2.0, float(raw)))
                self._repeat_penalty_override = val
                self.rep_var.set(f"{val:g}")
            except ValueError:
                self.rep_var.set(
                    auto_label if self._repeat_penalty_override is None else f"{self._repeat_penalty_override:g}"
                )
        self._store_current_model_settings()
        self._save_config()
        if announce and (self._repeat_penalty_override != old_val or return_focus):
            disp = f"Auto ({auto_label})" if self._repeat_penalty_override is None else f"{self._repeat_penalty_override:g}"
            self.status_var.set(f"Repeat penalty set to {disp} — saved")
        if return_focus:
            self.prompt_text.focus_set()

    def _reset_ctx_to_auto(self) -> None:
        self._ctx_override = None
        auto_label = self._auto_ctx_label()
        self.ctx_var.set(auto_label)
        self._store_current_model_settings()
        self._update_ctx_display()
        self._save_config()
        self.status_var.set(f"Context reset to Auto ({auto_label}) — saved")
        self.prompt_text.focus_set()

    def _reset_temp_to_auto(self) -> None:
        self._temp_override = None
        auto_label = self._auto_temp_label()
        self.temp_var.set(auto_label)
        self._store_current_model_settings()
        self._save_config()
        self.status_var.set(f"Temperature reset to Auto ({auto_label}) — saved")
        self.prompt_text.focus_set()

    def _reset_rep_to_auto(self) -> None:
        self._repeat_penalty_override = None
        auto_label = self._auto_rep_label()
        self.rep_var.set(auto_label)
        self._store_current_model_settings()
        self._save_config()
        self.status_var.set(f"Repeat penalty reset to Auto ({auto_label}) — saved")
        self.prompt_text.focus_set()

    def _on_thinking_toggled(self) -> None:
        self._store_current_model_settings()
        self._save_config()
        state = "enabled" if self.thinking_var.get() else "disabled"
        self.status_var.set(f"Thinking {state} — saved")

    def _set_busy_ui(self, busy: bool) -> None:
        self._busy = busy
        if hasattr(self, "submit_btn"):
            if busy:
                self.submit_btn.configure(text="\uf04d  Stop", style="Danger.TButton", command=self._on_stop_generation)
            elif self._editing_workspace_file is not None:
                self.submit_btn.configure(
                    text="\uf00c  Commit",
                    style="Accent.TButton",
                    command=lambda: self._save_workspace_file_from_prompt(close_after=True),
                )
            elif self._pending_edit_turn is not None:
                self.submit_btn.configure(text="\uf040  Update", style="Accent.TButton", command=self._on_generate)
            else:
                send_label = "\uf0ac  Send" if self.auto_search_var.get() else "\uf1d8  Send"
                self.submit_btn.configure(text=send_label, style="Accent.TButton", command=self._on_generate)
        if hasattr(self, "direct_search_btn"):
            self.direct_search_btn.configure(state="disabled" if busy else "normal")
        if hasattr(self, "direct_comfy_btn"):
            self.direct_comfy_btn.configure(state="disabled" if busy else "normal")

    def _on_stop_generation(self) -> str:
        if not self._busy:
            return "break"
        self._cancel_event.set()
        self.status_var.set("Stopping generation...")
        if self._pending_ws_approval is not None:
            self._resolve_inline_ws_approval(False)
        resp = self._active_resp
        self._active_resp = None
        if resp is not None:
            try:
                resp.close()  # type: ignore[attr-defined]
            except Exception:
                pass
        return "break"

    @staticmethod
    def _detect_repetition_loop(tail: str) -> bool:
        """Detect runaway repetition loops (4x identical 16..300-char block or 5x identical line)."""
        if len(tail) < 160:
            return False
        # 1. Exact 4x consecutive repeating suffix block (period 16..300 chars)
        max_p = min(300, len(tail) // 4)
        for p in range(16, max_p + 1):
            unit = tail[-p:]
            stripped = unit.strip()
            if len(stripped) < 12:
                continue
            # Ignore decorative dividers like ---- or ==== or ****
            if len(set(stripped)) <= 2:
                continue
            if tail[-4 * p :] == unit * 4:
                return True
        # 2. 5 consecutive identical non-empty lines (>= 15 chars)
        lines = [ln.strip() for ln in tail.splitlines() if ln.strip()]
        if len(lines) >= 5:
            last5 = lines[-5:]
            if len(last5[0]) >= 15 and len(set(last5[0])) > 2 and len(set(last5)) == 1:
                return True
        return False

    def _update_ctx_display(self) -> None:
        session_name = self.session_var.get()
        used = int(self.session_ctx_used.get(session_name, 0))
        limit = self._active_ctx_limit()
        if limit > 0:
            pct = min(999, round((used / limit) * 100))
            self.ctx_label_var.set(f"Ctx: {used:,} / {limit:,} ({pct}%)")
            ratio = min(1.0, used / limit)
        else:
            self.ctx_label_var.set(f"Ctx: {used:,} / --")
            ratio = 0.0
        self._draw_ctx_bar(ratio)

    def _draw_ctx_bar(self, ratio: float) -> None:
        if not hasattr(self, "ctx_bar"):
            return
        c = self.ctx_bar
        c.delete("all")
        w = int(c["width"])
        h = int(c["height"])
        bg = self._theme["bg"]
        panel = self._theme["panel"]
        border = self._computed_colors.get("border_subtle", self._theme["muted"])
        if ratio >= 0.9:
            fill = self._computed_colors.get("danger", "#e06c75")
        elif ratio >= 0.75:
            fill = self._computed_colors.get("warn", "#e5c07b")
        else:
            fill = self._theme["accent"]

        c.configure(bg=bg)
        c.create_rectangle(0, 1, w - 1, h - 2, fill=panel, outline=border, width=1)
        if ratio > 0:
            fill_w = max(3, int((w - 2) * min(1.0, ratio)))
            c.create_rectangle(1, 2, fill_w, h - 3, fill=fill, outline="")

    def _on_submit_shortcut(self, _event: object) -> str:
        self._on_generate(direct_web_search=False)
        return "break"

    def _on_direct_search_shortcut(self, _event: object) -> str:
        if not self.auto_search_var.get():
            self.status_var.set("Enable \uf0ac Online (Ctrl+Shift+W) to use direct web search")
            return "break"
        self._on_generate(direct_web_search=True)
        return "break"

    def _on_direct_search(self) -> None:
        self._on_generate(direct_web_search=True)

    def _on_direct_comfy_shortcut(self, _event: object) -> str:
        if not self.comfy_var.get():
            self.status_var.set("Enable \uf1fc Diffusion (Ctrl+Shift+G) to render directly in ComfyUI")
            return "break"
        self._on_direct_comfy()
        return "break"

    def _on_render_latest_prompt_shortcut(self, _event: object = None) -> str:
        self._close_slash_popup()
        if not self.comfy_var.get():
            self.status_var.set("Enable \uf1fc Diffusion (Ctrl+Shift+G) to render prompt cards")
            return "break"
        card = self._get_latest_prompt_card()
        if not card:
            self.status_var.set("No ```prompt card drafted yet in this session")
            return "break"
        self._render_prompt_card_direct(card)
        return "break"

    def _render_prompt_card_direct(self, prompt_text: str, overrides: dict[str, object] | None = None) -> None:
        if not self.comfy_var.get():
            self.status_var.set("Enable \uf1fc Diffusion (Ctrl+Shift+G) first to render in ComfyUI")
            return
        self._on_direct_comfy(override_prompt=prompt_text, extra_overrides=overrides)

    def _on_direct_comfy(
        self,
        override_prompt: str | None = None,
        extra_overrides: dict[str, object] | None = None,
    ) -> None:
        ThemedDropdown.close_any()
        self._close_slash_popup()
        if self._busy:
            self.status_var.set("Busy — click Stop (Ctrl+.) to cancel")
            return
        if not self.session_var.get():
            self.status_var.set("Select or create a session first")
            return
        if not self.comfy_var.get():
            self.status_var.set("Enable \uf1fc Diffusion (Ctrl+Shift+G) first")
            return
        if override_prompt is not None:
            prompt = override_prompt.strip()
        else:
            self._clear_ghost_text()
            prompt = self.prompt_text.get("1.0", "end").strip()
            if not prompt:
                messagebox.showwarning("Prompt required", "Please enter an image prompt to send to ComfyUI.")
                return

        if not prompt:
            self.status_var.set("Prompt is empty")
            return

        session_name = self.session_var.get()
        is_editing = (
            override_prompt is None
            and self._pending_edit_turn is not None
            and self._pending_edit_turn.get("session") == session_name
        )
        if is_editing:
            self._activate_edit_splice(session_name)
            self._clear_prompt_after_send()
        self._cancel_event.clear()
        self._active_resp = None
        self._output_autoscroll = not (is_editing and bool((self._edit_splice_ctx or {}).get("suffix")))
        if self._output_autoscroll:
            self._update_scroll_bottom_btn(1.0)
        self._set_busy_ui(True)
        self._autoname_session_from_prompt(prompt)
        session_name = self.session_var.get()
        if override_prompt is None:
            self._record_session_prompt(session_name, prompt)
        comfy_cfg = self._session_comfy_config(session_name)
        tool_args: dict[str, object] = {"prompt": prompt}
        if extra_overrides:
            for k in ("megapixels", "aspect_ratio", "batch_count", "workflow", "seed"):
                if extra_overrides.get(k) is not None:
                    tool_args[k] = extra_overrides[k]
        wf_name = str(tool_args.get("workflow") or comfy_cfg.get("workflow") or "")
        wf_label = Path(wf_name).stem if wf_name else "ComfyUI"
        self.status_var.set(f"\uf1fc  Sending exact prompt to ComfyUI ({wf_label})...")
        self.prompt_text.focus_set()

        threading.Thread(
            target=self._direct_comfy_thread,
            args=(prompt, tool_args, comfy_cfg, session_name, wf_label),
            daemon=True,
        ).start()

    def _direct_comfy_thread(
        self,
        prompt: str,
        tool_args: dict[str, object],
        comfy_cfg: dict[str, object],
        session_name: str,
        wf_label: str,
    ) -> None:
        self._send_to_queue("append", f"\n\n[model: ComfyUI ({wf_label})]\n> {prompt}\n\n")
        try:
            _tool_res, callout = self._execute_web_tool_call(
                "generate_image",
                tool_args,
                images_enabled=False,
                comfy_enabled=True,
                comfy_cfg=comfy_cfg,
                session_name=session_name,
            )
            if callout:
                self._send_to_queue("append", callout)
            if self._cancel_event.is_set():
                self._send_to_queue("append", "[stopped] ComfyUI generation cancelled.\n")
                self._send_to_queue("comfy_done", "cancelled")
            else:
                self._send_to_queue("comfy_done", None)
        except Exception as exc:
            self._send_to_queue("append", f"\n[error] ComfyUI request failed: {exc}\n")
            self._send_to_queue("comfy_done", exc)

    def _on_direct_comfy_finished(self, error_obj: object) -> None:
        splice = self._edit_splice_ctx
        self._edit_splice_ctx = None
        if splice is not None and error_obj in ("cancelled", True) or (splice is not None and error_obj):
            if not str(splice.get("buf") or "").strip():
                sess = str(splice.get("session") or "")
                if sess in self.sessions:
                    self.sessions[sess] = _join_transcript_splice(
                        str(splice.get("prefix") or ""),
                        str(splice.get("orig_turn") or ""),
                        str(splice.get("suffix") or ""),
                    )
        self._set_busy_ui(False)
        self._schedule_render(immediate=True)
        if error_obj == "cancelled":
            self.status_var.set("Stopped ComfyUI generation")
        elif error_obj:
            self.status_var.set("ComfyUI generation failed")
        elif splice is not None:
            self.status_var.set("\uf040  Updated ComfyUI entry in place — saved")
        self._save_config()

    def _on_generate(self, direct_web_search: bool = False) -> None:
        ThemedDropdown.close_any()
        self._close_slash_popup()
        self._close_ac_popup()
        self._clear_ghost_text()
        self._close_history_popup()
        self._on_ctx_changed(announce=False)
        self._on_temp_changed(announce=False)
        self._on_rep_changed(announce=False)
        if self._busy:
            self.status_var.set("Busy — click Stop (Ctrl+.) to cancel")
            return
        if not self.session_var.get():
            self.status_var.set("Select or create a session first")
            return
        # If editing a Workspace file in Prompt, Ctrl+Enter commits (saves & returns cleanly to LLM chat)!
        if self._editing_workspace_file is not None and not direct_web_search:
            self._save_workspace_file_from_prompt(close_after=True)
            return

        raw_prompt = self.prompt_text.get("1.0", "end").strip()
        if not raw_prompt:
            messagebox.showwarning("Prompt required", "Please enter a prompt.")
            return

        # If editing a Direct ComfyUI turn in place and user pressed Ctrl+Enter / Update, re-run directly in ComfyUI!
        cur_sess = self.session_var.get()
        if (
            not direct_web_search
            and self._pending_edit_turn is not None
            and self._pending_edit_turn.get("session") == cur_sess
            and bool(self._pending_edit_turn.get("is_comfy"))
            and not raw_prompt.startswith("/")
        ):
            self._on_direct_comfy()
            return

        # Handle deterministic local `/` slash commands first (zero LLM round-trip)
        slash_cmd, slash_arg = (None, raw_prompt) if direct_web_search else _parse_slash_command(raw_prompt)
        if slash_cmd == "/copy":
            self._clear_prompt_after_send()
            self._on_copy_latest_prompt_shortcut()
            return
        if slash_cmd == "/compact":
            self._clear_prompt_after_send()
            self._on_compact_now()
            return
        if slash_cmd == "/vim":
            self._clear_prompt_after_send()
            self._toggle_vim_mode()
            return
        if slash_cmd == "/spell":
            self._clear_prompt_after_send()
            self._toggle_spellcheck()
            return
        if slash_cmd == "/ws":
            self._clear_prompt_after_send()
            self._open_workspace_dialog()
            return
        if slash_cmd == "/new":
            if not slash_arg:
                self.status_var.set("Usage: /new <filename.md>")
                return
            self._clear_prompt_after_send()
            self._create_empty_workspace_file(slash_arg, open_in_pane=True, log_callout=True)
            return
        if slash_cmd == "/edit":
            if not slash_arg:
                self._open_workspace_dialog()
                return
            self._clear_prompt_after_send()
            self._open_workspace_file_in_prompt(slash_arg, create_if_missing=True)
            return
        if slash_cmd == "/open":
            root = self._active_workspace_root()
            if root is None:
                self.status_var.set("Attach a Workspace folder first (Alt+W) to use /open")
                return
            if not slash_arg:
                _open_url_in_default_browser(root.as_uri())
                self._clear_prompt_after_send()
                return
            target, rel, err = _resolve_workspace_path(root, slash_arg, must_exist=True)
            if target is None:
                self.status_var.set(f"/open error: {err}")
                return
            self._clear_prompt_after_send()
            _open_url_in_default_browser(target.as_uri())
            self.status_var.set(f"\uf08e  Opened {rel} ({target})")
            return
        if slash_cmd == "/save":
            if not slash_arg:
                self.status_var.set("Usage: /save <filename.md>")
                return
            self._clear_prompt_after_send()
            self._save_latest_reply_to_workspace(slash_arg)
            return
        if slash_cmd == "/workflow":
            if not slash_arg:
                self._open_comfy_dialog()
                return
            wf_path = _resolve_comfy_workflow_path(slash_arg)
            if wf_path is None:
                avail = ", ".join(p.stem for p in _discover_comfy_workflows()) or "none"
                self.status_var.set(f"Workflow '{slash_arg}' not found (available: {avail})")
                return
            sess = self.session_var.get()
            cfg = self._session_comfy_config(sess)
            cfg["workflow"] = wf_path.name
            self.session_comfy_settings[sess] = _sanitize_comfy_settings(cfg)
            self._dirty_sessions.add(sess)
            self._save_config()
            self._update_comfy_controls()
            self.prompt_text.delete("1.0", "end")
            self.status_var.set(f"\uf1fc  Switched ComfyUI workflow to '{wf_path.stem}' — saved")
            return
        if slash_cmd == "/render":
            if not self.comfy_var.get():
                self.status_var.set("Enable \uf1fc Diffusion (Ctrl+Shift+G) first to use /render")
                return
            card = self._get_latest_prompt_card()
            overrides, leftover = _parse_render_overrides(slash_arg)
            if card and not leftover:
                self._clear_prompt_after_send()
                self._render_prompt_card_direct(card, overrides=overrides)
                return
            # No static prompt block found (or extra natural tweaks were supplied):
            # seamlessly route through Ollama as /draw instead of blocking Ctrl+Enter!
            slash_cmd = "/draw"
            slash_arg = (
                f"Render the latest image prompt from our conversation in ComfyUI ({slash_arg})."
                if slash_arg
                else "Render the latest image prompt from our conversation in ComfyUI."
            )
        if slash_cmd == "/comfy":
            if not self.comfy_var.get():
                self.status_var.set("Enable \uf1fc Diffusion (Ctrl+Shift+G) first to use /comfy")
                return
            if not slash_arg:
                self.status_var.set("Usage: /comfy <exact image prompt>")
                return
            self._record_session_prompt(self.session_var.get(), raw_prompt)
            self._on_direct_comfy(override_prompt=slash_arg)
            return

        # LLM-backed slash commands validate required toggles before clearing Prompt
        if slash_cmd == "/draw" and not self.comfy_var.get():
            self.status_var.set("Enable \uf1fc Diffusion (Ctrl+Shift+G) first to use /draw")
            return
        if slash_cmd == "/pic" and not self.auto_search_var.get():
            self.status_var.set("Enable \uf0ac Online (Ctrl+Shift+W) first to use /pic")
            return
        if slash_cmd == "/web" and not self.auto_search_var.get():
            self.status_var.set("Enable \uf0ac Online (Ctrl+Shift+W) first to use /web")
            return
        if slash_cmd == "/read":
            ws_root = self._active_workspace_root()
            if ws_root is None:
                self.status_var.set("Attach a Workspace folder first (Alt+W) to use /read")
                return
            if not slash_arg:
                self.status_var.set("Usage: /read <filename.md> [optional question]")
                return
        if slash_cmd == "/write":
            ws_root = self._active_workspace_root()
            if ws_root is None:
                self.status_var.set("Attach a Workspace folder first (Alt+W) to use /write")
                return
            if not slash_arg:
                self.status_var.set("Usage: /write <edit instruction for active Workspace document>")
                return

        prompt = slash_arg if (slash_cmd in ("/draw", "/prompt", "/pic", "/web", "/write") and slash_arg) else raw_prompt
        if slash_cmd == "/read":
            parts_r = slash_arg.split(None, 1)
            fname_r = parts_r[0]
            q_r = parts_r[1].strip() if len(parts_r) > 1 else ""
            prompt = (
                f"Read `{fname_r}` from our workspace and {q_r}"
                if q_r
                else f"Read `{fname_r}` from our workspace and summarize its key points so we can discuss it."
            )
        elif slash_cmd == "/draw" and not slash_arg:
            prompt = "Render the image prompt we just discussed in ComfyUI."
        elif slash_cmd in ("/prompt", "/pic", "/web") and not slash_arg:
            self.status_var.set(f"Usage: {slash_cmd} <your request>")
            return

        model = self.model_var.get().strip()
        if not model:
            messagebox.showwarning("Model required", "Please select a model.")
            return

        online_enabled = bool(self.auto_search_var.get())
        # When Online is enabled, Wikimedia photo lookup & og:image extraction are enabled automatically
        images_enabled = online_enabled
        comfy_enabled = bool(self.comfy_var.get())
        ws_root_active = self._active_workspace_root()
        ws_enabled = ws_root_active is not None
        if direct_web_search and online_enabled:
            search_mode = "direct"
        elif online_enabled:
            search_mode = "online"
        else:
            search_mode = "off"

        tool_route = _route_turn_tools(
            prompt,
            slash_cmd=slash_cmd,
            online_enabled=online_enabled,
            images_enabled=images_enabled,
            comfy_enabled=comfy_enabled,
            workspace_enabled=ws_enabled,
            workspace_pane_open=self._is_ws_doc_pane_visible(),
        )

        session_name = self.session_var.get()
        edit_hist_override, splice_ctx = self._activate_edit_splice(session_name)
        is_editing = splice_ctx is not None

        if not direct_web_search or is_editing:
            self._clear_prompt_after_send()

        self._cancel_event.clear()
        self._active_resp = None
        self._output_autoscroll = not (is_editing and bool((splice_ctx or {}).get("suffix")))
        if self._output_autoscroll:
            self._update_scroll_bottom_btn(1.0)
        self._set_busy_ui(True)
        self._just_compressed = False
        self._last_turn_had_metrics = False
        self.tps_var.set("… tk/s")
        if is_editing:
            self.status_var.set(f"\uf040  Updating entry in place with {model}...")
        elif search_mode == "direct":
            self.status_var.set(f"\uf002  Searching web for {model}...")
        elif search_mode == "online":
            self.status_var.set(f"\uf0ac  Generating with {model} (Online)...")
        else:
            self.status_var.set(f"Generating with {model}...")
        self._autoname_session_from_prompt(prompt)
        session_name = self.session_var.get()
        if session_name:
            self._record_session_prompt(session_name, raw_prompt)
            self.session_models[session_name] = model
            self.session_apis[session_name] = self.api_base
            self._store_current_model_settings()
        self._active_gen_session = session_name
        self._active_gen_model = model
        history = edit_hist_override if edit_hist_override is not None else list(self.session_messages.get(session_name, []))
        skill_paths = list(self.session_skills.get(session_name, []))
        comfy_cfg = self._session_comfy_config(session_name) if comfy_enabled else None
        ws_cfg = self._session_workspace_config(session_name) if ws_enabled else None
        last_ctx_used = int(self.session_ctx_used.get(session_name, 0))
        ctx_limit = self._active_ctx_limit()
        self.prompt_text.focus_set()
        threading.Thread(
            target=self._generate_with_optional_search,
            args=(
                model,
                prompt,
                self.api_base,
                search_mode,
                images_enabled,
                comfy_enabled,
                comfy_cfg,
                ws_cfg,
                tool_route,
                self._model_supports_tools,
                session_name,
                history,
                skill_paths,
                self._ctx_override,
                self._temp_override,
                self._repeat_penalty_override,
                self.thinking_var.get() if self._model_supports_thinking else None,
                self.auto_compress_var.get(),
                last_ctx_used,
                ctx_limit,
            ),
            daemon=True,
        ).start()

    def _on_compact_now(self) -> None:
        if self._busy:
            self.status_var.set("Busy — wait for current request to finish")
            return
        model = self.model_var.get().strip()
        if not model:
            messagebox.showwarning("Model required", "Please select a model.")
            return
        session_name = self.session_var.get()
        history = list(self.session_messages.get(session_name, []))
        if len(history) < 2:
            self.status_var.set("Nothing to compact yet (need at least 1 completed turn)")
            return
        self._start_background_compact(session_name, model, history, reason="manual")

    def _start_background_compact(
        self,
        session_name: str,
        model: str,
        history: list[dict[str, str]],
        reason: str = "auto",
    ) -> None:
        self._cancel_event.clear()
        self._set_busy_ui(True)
        old_ctx = int(self.session_ctx_used.get(session_name, 0))
        keep_tail = COMPRESS_KEEP_TAIL if len(history) > COMPRESS_KEEP_TAIL else 0
        self.status_var.set(f"\uf187  Compressing context ({len(history) - keep_tail} messages)...")
        threading.Thread(
            target=self._compact_only_thread,
            args=(self.api_base, model, session_name, history, self._ctx_override, old_ctx, keep_tail, reason),
            daemon=True,
        ).start()

    def _compress_messages_sync(
        self,
        api_base: str,
        model: str,
        history: list[dict[str, str]],
        num_ctx: int | None,
        keep_tail: int,
    ) -> tuple[list[dict[str, str]], int, int] | None:
        """Summarize older messages using Ollama and return (new_history, est_tokens, summarized_count)."""
        if not history:
            return None
        if keep_tail > 0 and len(history) > keep_tail:
            to_summarize = history[:-keep_tail]
            tail = history[-keep_tail:]
        else:
            to_summarize = list(history)
            tail = []

        if not to_summarize:
            return None

        parts: list[str] = []
        for msg in to_summarize:
            role = msg.get("role", "user")
            content = str(msg.get("content", "")).strip()
            if not content:
                continue
            if role == "system":
                parts.append(f"[Prior Summary]\n{content}")
            elif role == "user":
                parts.append(f"User: {content}")
            else:
                parts.append(f"Assistant: {content}")

        transcript = "\n\n".join(parts)
        if not transcript.strip():
            return None

        # Guard against sending a transcript larger than the active context window
        max_chars = int((num_ctx or self._model_serving_ctx or 8192) * 3.0)
        if len(transcript) > max_chars:
            transcript = transcript[-max_chars:]

        sys_prompt = (
            "You are a precise conversation compactor. Summarize the conversation below into a dense, "
            "structured memory recap so the assistant can seamlessly continue without losing important context.\n"
            "Preserve: user goals, preferences, constraints, key facts/decisions, exact filenames/commands/code "
            "details, numbers, and any open threads. Omit filler and pleasantries. Be concise."
        )
        req_messages = [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": f"Summarize this conversation history:\n\n{transcript}"},
        ]

        def _call(disable_think: bool) -> tuple[str, int]:
            payload: dict[str, object] = {
                "model": model,
                "messages": req_messages,
                "stream": False,
                "options": {
                    "temperature": 0.2,
                    **({"num_ctx": num_ctx} if num_ctx is not None else {}),
                },
            }
            if disable_think:
                payload["think"] = False
            req = request.Request(
                f"{api_base}/api/chat",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with request.urlopen(req, timeout=600) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            msg = data.get("message") or {}
            summary = str(msg.get("content") or "").strip()
            eval_count = int(data.get("eval_count") or 0)
            return summary, eval_count

        summary_text = ""
        summary_tokens = 0
        try:
            summary_text, summary_tokens = _call(disable_think=True)
            if not summary_text:
                summary_text, summary_tokens = _call(disable_think=False)
        except Exception:
            try:
                summary_text, summary_tokens = _call(disable_think=False)
            except Exception:
                return None

        if not summary_text:
            return None

        summary_msg = {
            "role": "system",
            "content": f"Summary of earlier conversation in this session:\n\n{summary_text}",
        }
        new_history = [summary_msg, *tail]
        if summary_tokens <= 0:
            summary_tokens = max(1, len(summary_text) // 4)
        tail_tokens = sum(max(1, len(str(m.get("content", ""))) // 4) for m in tail)
        est_tokens = summary_tokens + tail_tokens
        return new_history, est_tokens, len(to_summarize)

    def _compact_only_thread(
        self,
        api_base: str,
        model: str,
        session_name: str,
        history: list[dict[str, str]],
        num_ctx: int | None,
        old_ctx: int,
        keep_tail: int,
        reason: str,
    ) -> None:
        result = self._compress_messages_sync(api_base, model, history, num_ctx, keep_tail)
        if result is None:
            self._send_to_queue("compact_done", {"ok": False, "reason": reason})
            return
        new_history, est_tokens, summarized_count = result
        self._send_to_queue(
            "compressed",
            {
                "session": session_name,
                "new_history": new_history,
                "old_ctx": old_ctx,
                "new_ctx": est_tokens,
                "summarized_count": summarized_count,
                "reason": reason,
            },
        )
        self._send_to_queue(
            "compact_done",
            {
                "ok": True,
                "old_ctx": old_ctx,
                "new_ctx": est_tokens,
                "summarized_count": summarized_count,
                "reason": reason,
            },
        )

    def _on_compressed(self, info: object) -> None:
        if not isinstance(info, dict):
            return
        session = str(info.get("session", ""))
        new_history = info.get("new_history")
        old_ctx = int(info.get("old_ctx", 0))
        new_ctx = int(info.get("new_ctx", 0))
        summarized_count = int(info.get("summarized_count", 0))
        reason = str(info.get("reason", "auto"))

        if session and session in self.sessions and isinstance(new_history, list):
            self._just_compressed = True
            self.session_messages[session] = new_history
            self.session_ctx_used[session] = new_ctx
            if reason == "auto":
                label = "Auto-compressed"
            elif reason == "fork":
                label = "Fork-compressed"
            else:
                label = "Compressed"
            tok_note = f"{old_ctx:,} → ~{new_ctx:,} tok" if old_ctx > 0 else f"~{new_ctx:,} tok"
            badge = f"\uf187  {label} {summarized_count} msgs ({tok_note})"
            self.session_compress_info[session] = badge
            if session == self.session_var.get():
                self.status_var.set(badge)
                self._update_ctx_display()
            self._save_config()

    def _on_compact_finished(self, info: object) -> None:
        self._set_busy_ui(False)
        if not isinstance(info, dict) or not info.get("ok"):
            self.status_var.set("Context compression failed")
            return
        old_ctx = int(info.get("old_ctx", 0))
        new_ctx = int(info.get("new_ctx", 0))
        cnt = int(info.get("summarized_count", 0))
        reason = str(info.get("reason", "auto"))
        if reason == "auto":
            prefix = "Auto-compressed"
        elif reason == "fork":
            prefix = "Fork-compressed"
        else:
            prefix = "Compressed"
        tok_note = f"{old_ctx:,} → ~{new_ctx:,} tok" if old_ctx > 0 else f"~{new_ctx:,} tok"
        self.status_var.set(f"\uf187  {prefix} {cnt} msgs ({tok_note})")

    def _execute_web_tool_call(
        self,
        fn_name: str,
        raw_args: object,
        images_enabled: bool = False,
        comfy_enabled: bool = False,
        comfy_cfg: dict[str, object] | None = None,
        ws_cfg: dict[str, object] | None = None,
        allow_ws_write: bool = False,
        session_name: str = "",
    ) -> tuple[str, str]:
        """Execute web search, page fetch, Wikimedia image search, ComfyUI image generation, or Workspace doc tools."""
        if isinstance(raw_args, str):
            try:
                args = json.loads(raw_args)
            except Exception:
                args = {}
        elif isinstance(raw_args, dict):
            args = raw_args
        else:
            args = {}

        norm_fn = fn_name.strip().lower().replace("-", "_")
        is_search = norm_fn in ("web_search", "search", "search_web", "internet_search", "ddg_search", "google_search")
        is_fetch = norm_fn in ("web_fetch", "fetch", "fetch_url", "fetch_page", "open_url", "read_page", "read_url", "browse")
        is_image = norm_fn in (
            "image_search",
            "search_images",
            "search_image",
            "find_image",
            "find_images",
            "get_image",
            "get_images",
            "wikimedia_search",
            "wikipedia_image",
        )
        is_comfy = norm_fn in (
            "generate_image",
            "comfy_generate",
            "comfyui_generate",
            "create_image",
            "render_image",
            "text_to_image",
            "txt2img",
        )

        if is_comfy:
            if not comfy_enabled:
                return "ComfyUI image generation is disabled for this session.", ""
            prompt_txt = str(
                args.get("prompt") or args.get("positive_prompt") or args.get("description") or ""
            ).strip()
            if not prompt_txt:
                return "Error: empty image prompt.", ""
            cfg = _sanitize_comfy_settings(comfy_cfg or {})
            base_url = str(cfg.get("url") or self._comfy_default_url or DEFAULT_COMFY_URL).strip().rstrip("/")
            # Ensure live ResolutionSelector aspect ratios are loaded once per server URL
            probed = getattr(self, "_comfy_probed_urls", None)
            if isinstance(probed, set) and base_url and base_url not in probed:
                probed.add(base_url)
                try:
                    sinfo = _comfy_fetch_server_info(base_url)
                    ars = sinfo.get("aspect_ratios")
                    if isinstance(ars, list) and ars:
                        self._comfy_live_aspect_ratios = list(ars)
                    samps = sinfo.get("samplers")
                    if isinstance(samps, list) and samps:
                        self._comfy_live_samplers = list(samps)
                    scheds = sinfo.get("schedulers")
                    if isinstance(scheds, list) and scheds:
                        self._comfy_live_schedulers = list(scheds)
                except Exception:
                    pass
            req_wf = str(args.get("workflow") or cfg.get("workflow") or "").strip()
            wf_path = _resolve_comfy_workflow_path(req_wf)
            if wf_path is None:
                return (
                    f"Error: ComfyUI workflow '{req_wf or '(none)'}' not found in {COMFY_WORKFLOWS_DIR}.",
                    f"> [!WARNING]\n> **\uf1fc ComfyUI:** No matching workflow found (`{req_wf or 'none'}`).\n\n",
                )
            wf_label = wf_path.stem
            try:
                wf_raw = json.loads(wf_path.read_text(encoding="utf-8"))
            except Exception as exc:
                return f"Error reading workflow '{wf_path.name}': {exc}", ""

            neg_arg = args.get("negative_prompt")
            neg_prompt = str(neg_arg) if isinstance(neg_arg, str) and neg_arg.strip() else None

            mp_val = cfg.get("megapixels")
            if args.get("megapixels") is not None:
                try:
                    mp_val = float(args["megapixels"])
                except Exception:
                    pass
            ar_val = cfg.get("aspect_ratio")
            if args.get("aspect_ratio") is not None and str(args["aspect_ratio"]).strip():
                ar_val = str(args["aspect_ratio"]).strip()
            seed_val: int | None = None
            if args.get("seed") is not None:
                try:
                    seed_val = int(args["seed"])
                except Exception:
                    seed_val = None
            raw_batch = args.get("batch_count") or args.get("count") or args.get("batch")
            if raw_batch is not None:
                try:
                    batch_count = max(1, min(4, int(raw_batch)))
                except Exception:
                    batch_count = max(1, min(4, int(cfg.get("batch_count") or 1)))
            else:
                batch_count = max(1, min(4, int(cfg.get("batch_count") or 1)))
            max_mp = float(cfg.get("max_mp") or DEFAULT_COMFY_MAX_MP)

            safe_sess = re.sub(r"[^a-zA-Z0-9._-]+", "_", session_name or "default").strip("._-") or "default"
            out_root = Path(self._comfy_output_dir or str(COMFY_OUTPUT_DIR)).expanduser()
            out_dir = out_root / safe_sess
            out_dir.mkdir(parents=True, exist_ok=True)

            rendered_items: list[dict[str, object]] = []
            batch_err: str | None = None
            cancelled_mid = False
            total_elapsed = 0.0

            for b_idx in range(batch_count):
                if self._cancel_event.is_set():
                    cancelled_mid = True
                    break
                is_last = b_idx == (batch_count - 1)
                clean_cache_flag: bool | None = None if batch_count == 1 else is_last
                run_seed = (seed_val + b_idx) if seed_val is not None else None
                run_label = f"{wf_label} {b_idx + 1}/{batch_count}" if batch_count > 1 else wf_label

                try:
                    patched_wf, meta = _prepare_comfy_workflow(
                        wf_raw,
                        prompt=prompt_txt,
                        negative_prompt=neg_prompt,
                        seed=run_seed,
                        megapixels=float(mp_val) if mp_val is not None else None,
                        aspect_ratio=str(ar_val) if ar_val is not None else None,
                        max_mp=max_mp,
                        steps=int(cfg["steps"]) if cfg.get("steps") is not None else None,
                        cfg=float(cfg["cfg"]) if cfg.get("cfg") is not None else None,
                        sampler_name=str(cfg["sampler_name"]) if cfg.get("sampler_name") else None,
                        scheduler=str(cfg["scheduler"]) if cfg.get("scheduler") else None,
                        clean_cache=clean_cache_flag,
                        valid_aspect_ratios=self._comfy_live_aspect_ratios or COMFY_DEFAULT_ASPECT_RATIOS,
                    )
                except Exception as exc:
                    batch_err = str(exc)[:140]
                    break

                self._send_to_queue("status", f"\uf1fc  ComfyUI ({run_label}): submitting to {base_url}...")
                try:
                    png_bytes, _remote_fn, img_w, img_h, elapsed = _comfy_run_workflow(
                        base_url,
                        patched_wf,
                        run_label,
                        self._cancel_event,
                        lambda msg: self._send_to_queue("status", msg),
                    )
                except _ComfyCancelledError:
                    cancelled_mid = True
                    break
                except Exception as exc:
                    batch_err = str(exc).strip()[:140]
                    break

                total_elapsed += elapsed
                ts = time.strftime("%Y%m%d_%H%M%S")
                batch_tag = f"_b{b_idx + 1}" if batch_count > 1 else ""
                out_file = out_dir / f"{ts}_{wf_label}{batch_tag}_{meta['seed']}.png"
                out_file.write_bytes(png_bytes)
                file_uri = out_file.resolve().as_uri()

                # Pre-generate thumbnail immediately at configured ComfyUI preview size!
                try:
                    max_w, max_h = self._comfy_thumb_bounds()
                    thumb_bytes = _resize_local_image_bytes(png_bytes, max_w, max_h)
                    self._send_to_queue("image_loaded", {"url": file_uri, "png_bytes": thumb_bytes})
                except Exception:
                    pass

                rendered_items.append(
                    {
                        "file": out_file,
                        "uri": file_uri,
                        "w": img_w,
                        "h": img_h,
                        "seed": meta["seed"],
                        "elapsed": elapsed,
                        "aspect_ratio": meta.get("aspect_ratio"),
                        "megapixels": meta.get("megapixels"),
                    }
                )

            if not rendered_items:
                if cancelled_mid:
                    return "ComfyUI generation cancelled by user.", ""
                err_short = batch_err or "Unknown ComfyUI error"
                self._send_to_queue("status", f"\uf1fc  ComfyUI error: {err_short[:70]}")
                callout = f"> [!WARNING]\n> **\uf1fc ComfyUI ({wf_label}) failed:** {err_short}\n\n"
                return f"ComfyUI failed: {err_short}. Inform the user plainly.", callout

            first = rendered_items[0]
            img_w, img_h = int(first["w"]), int(first["h"])
            dim_str = f"{img_w}×{img_h}" if (img_w and img_h) else "rendered"
            actual_mp = round((img_w * img_h) / 1_000_000.0, 2) if (img_w and img_h) else first.get("megapixels")
            mp_str = f" ({actual_mp} MP)" if actual_mp else ""
            count_note = f" ×{len(rendered_items)}" if len(rendered_items) > 1 else ""
            self._send_to_queue(
                "status", f"\uf1fc  ComfyUI ({wf_label}{count_note}): done in {total_elapsed:.1f}s ({dim_str})"
            )

            embed_parts: list[str] = []
            seed_parts: list[str] = []
            file_lines: list[str] = []
            for idx, item in enumerate(rendered_items, start=1):
                u = str(item["uri"])
                alt_txt = f"{wf_label} #{idx} ({dim_str})" if len(rendered_items) > 1 else f"{wf_label} ({dim_str})"
                embed_parts.append(f"[![{alt_txt}]({u})]({u})")
                if len(rendered_items) > 1:
                    seed_parts.append(f"#{idx}: `{item['seed']}`")
                else:
                    seed_parts.append(f"seed `{item['seed']}`")
                file_lines.append(f"  #{idx}: {item['file']} (seed={item['seed']})")

            open_link = (
                f" • [Open file]({first['uri']})"
                if len(rendered_items) == 1
                else f" • [Open folder]({out_dir.resolve().as_uri()})"
            )
            warn_tail = f"\n> [!WARNING]\n> **\uf1fc ComfyUI stopped after {len(rendered_items)}/{batch_count}:** {batch_err}\n" if batch_err else ""
            callout = (
                " ".join(embed_parts)
                + "\n"
                + f"*\uf1fc **{wf_label}{count_note}** • {dim_str}{mp_str} • "
                + ", ".join(seed_parts)
                + f" • {total_elapsed:.1f}s{open_link}*\n\n"
                + warn_tail
            )
            tool_res = (
                f"[ComfyUI generated {len(rendered_items)} image(s) — ALREADY DISPLAYED inline to the user]\n"
                f"Workflow: {wf_label}\n"
                f"Dimensions: {dim_str}{mp_str}\n"
                f"Aspect ratio: {first.get('aspect_ratio') or 'default'}\n"
                f"Total elapsed: {total_elapsed:.1f}s\n"
                + "Files & seeds:\n"
                + "\n".join(file_lines)
                + f"\nPrompt used: {prompt_txt}\n"
                "Do NOT re-embed the image URLs in your reply — they are already shown above. Simply confirm briefly."
            )
            return tool_res, callout

        if is_image:
            if not images_enabled:
                return "Inline images are disabled for this session.", ""
            raw_q = args.get("query") or args.get("q") or args.get("subject") or args.get("keywords") or ""
            query = _build_search_query(str(raw_q), max_len=120)
            if not query:
                return "Error: empty image query.", ""
            raw_cnt = args.get("count") or args.get("limit") or args.get("max_images") or 3
            try:
                count = max(1, min(3, int(raw_cnt)))
            except Exception:
                count = 3
            self._send_to_queue("status", f'\uf03e  Finding images for "{query}"...')
            try:
                imgs = _fetch_wikimedia_images(query, max_images=count)
                if not imgs:
                    callout = f"> [!NOTE]\n> **\uf03e Image lookup (`{query}`):** No Wikimedia photos found.\n\n"
                    return (
                        f"No free-license photos found on Wikipedia/Wikimedia Commons for '{query}'. "
                        "Explain plainly to the user if no photo is available, or read an article if relevant."
                    ), callout
                lines = [f"[Image results for '{query}' from Wikipedia & Wikimedia Commons]"]
                pills: list[str] = []
                for idx, item in enumerate(imgs, start=1):
                    title = item["title"]
                    thumb_url = item["thumb_url"]
                    full_url = item["full_url"]
                    page_url = item["page_url"]
                    src = item["source"]
                    lines.append(f"{idx}. {title} ({src})")
                    lines.append(f"   Markdown embed: [![{title}]({thumb_url})]({full_url})")
                    lines.append(f"   Source page: {page_url}")
                    safe_title = title.replace("[", "(").replace("]", ")")
                    if len(safe_title) > 38:
                        safe_title = safe_title[:35].rstrip() + "…"
                    pills.append(f"[{safe_title}]({page_url})")
                self._send_to_queue("prefetch_images", [it["thumb_url"] for it in imgs])
                callout = f"> [!NOTE]\n> **\uf03e Images (`{query}`):** " + " • ".join(pills) + "\n\n"
                return "\n".join(lines), callout
            except Exception as exc:
                err_short = str(exc).strip()[:80]
                self._send_to_queue("status", f"Image lookup failed ({err_short})")
                callout = f"> [!WARNING]\n> **Image lookup failed ({err_short})**.\n\n"
                return f"Image lookup failed ({err_short}).", callout

        if is_search:
            raw_q = args.get("query") or args.get("q") or args.get("search_query") or args.get("keywords") or ""
            query = _build_search_query(str(raw_q))
            if not query:
                return "Error: empty search query.", ""
            self._send_to_queue("status", f'\uf0ac  Searching "{query}"...')
            try:
                results = self._fetch_ddg_results(query)
                if not results:
                    callout = f"> [!NOTE]\n> **\uf0ac Web search (`{query}`):** No results found.\n\n"
                    return f"No web results found for query: {query}", callout
                today = time.strftime("%Y-%m-%d")
                top = results[:5]
                lines = [f"[Web search results for '{query}' — Current date: {today}]"]
                pills = []
                for i, (title, url, snippet) in enumerate(top, start=1):
                    lines.append(f"{i}. {title}")
                    lines.append(f"   URL: {url}")
                    if snippet:
                        lines.append(f"   Snippet: {snippet}")
                    safe_title = title.replace("[", "(").replace("]", ")")
                    if len(safe_title) > 46:
                        safe_title = safe_title[:43].rstrip() + "…"
                    pills.append(f"[{safe_title}]({url})")
                callout = f"> [!NOTE]\n> **\uf0ac Web search (`{query}`):** " + " • ".join(pills) + "\n\n"
                return "\n".join(lines), callout
            except _WebSearchBlockedError as exc:
                self._send_to_queue("status", f"{exc} — continuing with local model")
                callout = f"> [!WARNING]\n> **{exc}** — continuing with local model.\n\n"
                return f"Search unavailable ({exc}). Answer from local knowledge and note live search was blocked.", callout
            except Exception as exc:
                err_short = str(exc).strip()[:80]
                self._send_to_queue("status", f"Web search failed ({err_short})")
                callout = f"> [!WARNING]\n> **Web search failed ({err_short})**.\n\n"
                return f"Search failed ({err_short}). Answer from local knowledge.", callout

        if is_fetch:
            raw_u = args.get("url") or args.get("link") or args.get("href") or args.get("uri") or ""
            target_url = str(raw_u).strip()
            if not target_url:
                return "Error: empty URL.", ""
            host = parse.urlparse(target_url).netloc or target_url[:40]
            self._send_to_queue("status", f"\uf0ac  Reading {host}...")
            try:
                page_text, og_image = _fetch_web_page_with_meta(target_url, max_chars=WEB_FETCH_MAX_CHARS)
                short_disp = target_url.replace("https://", "").replace("http://", "")
                if len(short_disp) > 54:
                    short_disp = short_disp[:51].rstrip() + "…"
                callout = f"> [!NOTE]\n> **\uf0ac Read page:** [{short_disp}]({target_url})\n\n"
                tool_body = f"[Fetched text from {target_url}]\n{page_text}"
                if images_enabled and og_image:
                    tool_body += (
                        f"\n\n[Page preview image: {og_image}]\n"
                        f"(Embed as [![Preview]({og_image})]({target_url}) only if visually helpful to the user.)"
                    )
                return tool_body, callout
            except _WebSearchBlockedError as exc:
                self._send_to_queue("status", f"{exc} ({host})")
                callout = f"> [!WARNING]\n> **Could not read {host} ({exc})**.\n\n"
                return f"Could not fetch {target_url}: {exc}. Use available search snippets instead.", callout
            except Exception as exc:
                err_short = str(exc).strip()[:80]
                self._send_to_queue("status", f"Could not read {host} ({err_short})")
                callout = f"> [!WARNING]\n> **Could not read {host} ({err_short})**.\n\n"
                return f"Could not fetch {target_url}: {err_short}. Use available search snippets instead.", callout

        # Workspace document tools (strictly jailed to session workspace folder & allowed Markdown/text/data extensions)
        is_ws_list = norm_fn in ("list_workspace_files", "list_files", "workspace_list", "ls_workspace")
        is_ws_read = norm_fn in ("read_workspace_file", "read_file", "read_doc", "open_file")
        is_ws_write = norm_fn in ("write_workspace_file", "write_file", "save_file", "create_file", "save_workspace_file")
        is_ws_edit = norm_fn in ("edit_workspace_file", "edit_file", "update_file", "replace_in_file")
        is_ws_append = norm_fn in ("append_workspace_file", "append_file", "append_to_file")

        if is_ws_list or is_ws_read or is_ws_write or is_ws_edit or is_ws_append:
            ws_dir_raw = str((ws_cfg or {}).get("dir") or "").strip() if isinstance(ws_cfg, dict) else ""
            if not (ws_cfg and ws_cfg.get("enabled") and ws_dir_raw):
                return "Session Workspace is not enabled. Ask the user to attach a Workspace folder (Alt+W).", ""
            ws_root = Path(ws_dir_raw).expanduser()
            ws_mode = str(ws_cfg.get("mode") or "confirm").strip().lower()

            if is_ws_list:
                subdir = str(args.get("subdir") or "").strip()
                self._send_to_queue("status", "\uf07b  Listing workspace documents...")
                files = _list_workspace_files(ws_root, subdir=subdir)
                if not files:
                    return (
                        f"Workspace ({ws_root.name}) currently has 0 allowed Markdown/text/data files"
                        + (f" under '{subdir}'." if subdir else "."),
                        "",
                    )
                lines = [f"[Workspace files in {ws_root.name} ({len(files)} docs)]"]
                for idx, item in enumerate(files, start=1):
                    lines.append(
                        f"{idx}. [{item['rel']}]({item['uri']}) — {int(item['size']):,} B (~{int(item['est_tokens']):,} tok)"
                    )
                callout = f"> [!NOTE]\n> **\uf07b Workspace:** Listed {len(files)} {'document' if len(files) == 1 else 'documents'}\n\n"
                return "\n".join(lines), callout

            if is_ws_read:
                rel_in = str(args.get("path") or args.get("file") or args.get("filename") or "").strip()
                target, rel, err = _resolve_workspace_path(ws_root, rel_in, must_exist=True)
                if target is None:
                    return f"Cannot read workspace file: {err}", f"> [!WARNING]\n> **Workspace read blocked:** {err}\n\n"
                self._send_to_queue("status", f"\uf15c  Reading {rel}...")
                try:
                    raw_txt = target.read_text(encoding="utf-8", errors="replace")
                except Exception as exc:
                    return f"Failed to read {rel}: {exc}", f"> [!WARNING]\n> **Could not read {rel}:** {exc}\n\n"
                all_lines = raw_txt.splitlines()
                total_lines = len(all_lines)
                try:
                    s_ln = max(1, int(args.get("start_line") or 1))
                except (TypeError, ValueError):
                    s_ln = 1
                try:
                    e_ln = int(args.get("end_line") or 0)
                except (TypeError, ValueError):
                    e_ln = 0
                if e_ln <= 0 or e_ln > total_lines:
                    e_ln = total_lines
                sliced = "\n".join(all_lines[s_ln - 1 : e_ln])
                trunc_note = ""
                if len(sliced) > WORKSPACE_MAX_READ_CHARS:
                    sliced = sliced[:WORKSPACE_MAX_READ_CHARS]
                    trunc_note = f"\n\n[Truncated at {WORKSPACE_MAX_READ_CHARS:,} chars — use start_line/end_line to read further.]"
                uri = _workspace_file_uri(target)
                self._send_to_queue(
                    "workspace_doc_event",
                    {"session": session_name, "rel": rel, "kind": "read"},
                )
                callout = f"> [!NOTE]\n> **\uf15c Read:** [{rel}]({uri}) ({total_lines} lines)\n\n"
                header = f"[Workspace file: [{rel}]({uri}) | lines {s_ln}–{e_ln} of {total_lines}]\n"
                return header + sliced + trunc_note, callout

            # Write / Edit / Append tools require write arming on this turn
            if not allow_ws_write:
                return (
                    "File writes are read-only during general discussion. Do not modify files until the user "
                    "explicitly asks to save, write, create, update, or append to a document.",
                    "",
                )

            rel_in = str(args.get("path") or args.get("file") or args.get("filename") or "").strip()
            target, rel, err = _resolve_workspace_path(
                ws_root,
                rel_in,
                must_exist=is_ws_edit,
                allow_new_default_md=(is_ws_write or is_ws_append),
            )
            if target is None:
                return f"Cannot write workspace file: {err}", f"> [!WARNING]\n> **Workspace write blocked:** {err}\n\n"

            existed = target.is_file()
            old_content = ""
            if existed:
                try:
                    old_content = target.read_text(encoding="utf-8", errors="replace")
                except Exception as exc:
                    return f"Failed to read existing {rel}: {exc}", ""

            if is_ws_write:
                new_content = str(args.get("content") if args.get("content") is not None else "")
                action_lbl = "Overwrite" if existed else "Create"
            elif is_ws_append:
                add_txt = str(args.get("content") if args.get("content") is not None else "")
                if not add_txt:
                    return "append_workspace_file requires non-empty `content`.", ""
                sep = "" if (not old_content or old_content.endswith("\n")) else "\n"
                new_content = old_content + sep + add_txt
                action_lbl = "Append" if existed else "Create"
            else:  # is_ws_edit
                old_snip = str(args.get("old_text") if args.get("old_text") is not None else "")
                new_snip = str(args.get("new_text") if args.get("new_text") is not None else "")
                if not old_snip:
                    return "edit_workspace_file requires non-empty `old_text`.", ""
                occ = old_content.count(old_snip)
                if occ == 0:
                    return (
                        f"Could not find `old_text` in {rel}. Read the file first and copy the exact surrounding text.",
                        f"> [!WARNING]\n> **Edit failed on {rel}:** snippet not found.\n\n",
                    )
                if occ > 1:
                    return (
                        f"`old_text` matched {occ} places in {rel}. Include more surrounding lines so it matches uniquely.",
                        f"> [!WARNING]\n> **Edit failed on {rel}:** snippet matched {occ} places.\n\n",
                    )
                new_content = old_content.replace(old_snip, new_snip, 1)
                action_lbl = "Edit"

            if len(new_content.encode("utf-8")) > WORKSPACE_MAX_WRITE_BYTES:
                return f"Write rejected: content exceeds {WORKSPACE_MAX_WRITE_BYTES // 1024} KB safety limit.", ""

            if ws_mode == "confirm":
                self._send_to_queue("status", f"\uf0c7  Waiting for approval to {action_lbl.lower()} {rel}...")
                approved = self._request_workspace_write_approval(
                    action=action_lbl,
                    rel=rel,
                    target=target,
                    old_content=old_content,
                    new_content=new_content,
                )
                if not approved:
                    self._send_to_queue("status", f"Rejected {action_lbl.lower()} on {rel}")
                    callout = f"> [!WARNING]\n> **\uf00d Skipped {action_lbl.lower()}:** `{rel}` (rejected by user)\n\n"
                    return (
                        f"User rejected the proposed {action_lbl.lower()} to {rel}. "
                        "Do not retry immediately — acknowledge cleanly and ask how they want to adjust it.",
                        callout,
                    )

            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                if existed:
                    _backup_workspace_file(ws_root, target)
                target.write_text(new_content, encoding="utf-8")
            except Exception as exc:
                return f"Failed to write {rel}: {exc}", f"> [!WARNING]\n> **Write failed ({rel}):** {exc}\n\n"

            self._send_to_queue("workspace_refresh", None)
            uri = _workspace_file_uri(target)
            diff_txt_w, added_l, removed_l = _build_workspace_diff(old_content, new_content, rel)
            self._send_to_queue(
                "workspace_doc_event",
                {
                    "session": session_name,
                    "rel": rel,
                    "kind": "updated",
                    "diff": diff_txt_w,
                    "new_content": new_content,
                    "added": added_l,
                    "removed": removed_l,
                },
            )
            delta = f"+{added_l}/-{removed_l} lines" if existed else f"{len(new_content.splitlines())} lines"
            past = {"Create": "Created", "Overwrite": "Updated", "Edit": "Edited", "Append": "Appended to"}.get(
                action_lbl, "Saved"
            )
            self._send_to_queue("status", f"\uf0c7  {past} {rel} ({delta})")
            callout = f"> [!NOTE]\n> **\uf0c7 {past}:** [{rel}]({uri}) ({delta})\n\n"
            return (
                f"{past} [{rel}]({uri}) successfully ({delta}). "
                f"Reference it in your reply using the exact link [{rel}]({uri}).",
                callout,
            )

        return f"Unknown tool: {fn_name}", ""

    def _generate_with_optional_search(
        self,
        model: str,
        prompt: str,
        api_base: str,
        search_mode: str,
        images_enabled: bool,
        comfy_enabled: bool,
        comfy_cfg: dict[str, object] | None,
        ws_cfg: dict[str, object] | None,
        tool_route: dict[str, object] | None,
        model_supports_tools: bool,
        session_name: str,
        history: list[dict[str, str]],
        skill_paths: list[str],
        num_ctx: int | None,
        temperature: float | None,
        repeat_penalty: float | None,
        think_mode: bool | None,
        auto_compress: bool,
        last_ctx_used: int,
        ctx_limit: int,
    ) -> None:
        combined_prompt = prompt
        web_display_note = ""

        # If Online AI-first mode is requested on a model without tool-calling support, fall back cleanly to direct search
        effective_mode = search_mode
        if search_mode == "online" and not model_supports_tools:
            effective_mode = "direct"
            self._send_to_queue("status", f"{model} lacks tool calling — running direct web search...")

        if effective_mode == "direct":
            self._send_to_queue("status", "\uf002  Searching web (DuckDuckGo Lite)...")
            try:
                query = _build_search_query(prompt)
                results = self._fetch_ddg_results(query)
                if results:
                    today = time.strftime("%Y-%m-%d")
                    top_results = results[:5]
                    lines = [f"[Web search results — Current date: {today}]"]
                    link_pills: list[str] = []
                    for i, (title, url, snippet) in enumerate(top_results, start=1):
                        lines.append(f"{i}. {title}")
                        lines.append(f"   URL: {url}")
                        if snippet:
                            lines.append(f"   Snippet: {snippet}")
                        safe_title = title.replace("[", "(").replace("]", ")")
                        if len(safe_title) > 48:
                            safe_title = safe_title[:45].rstrip() + "…"
                        link_pills.append(f"[{safe_title}]({url})")
                    search_block = "\n".join(lines)
                    img_extra = ""
                    if images_enabled and _VISUAL_PROMPT_RE.search(prompt):
                        try:
                            imgs = _fetch_wikimedia_images(query, max_images=3)
                        except Exception:
                            imgs = []
                        if imgs:
                            img_lines = ["\n\n[Available Wikimedia photos]"]
                            for idx, item in enumerate(imgs, start=1):
                                img_lines.append(
                                    f"{idx}. {item['title']} ({item['source']}) — embed: [![{item['title']}]({item['thumb_url']})]({item['full_url']}) | source: {item['page_url']}"
                                )
                            img_extra = (
                                "\n".join(img_lines)
                                + "\nEmbed 1 to 3 relevant photos inline using those exact Markdown embeds on a single line separated by spaces."
                            )
                    combined_prompt = (
                        f"{search_block}{img_extra}\n\n"
                        "Organize and summarize these web search results clearly (using concise headings or bullets where helpful), "
                        "cite sources as clickable Markdown [Title](url) links, and state plainly if the snippets do not cover part of the request.\n\n"
                        f"User request:\n{prompt}"
                    )
                    web_display_note = (
                        f"> [!NOTE]\n> **\uf002 Web search ({len(top_results)} results):** "
                        + " • ".join(link_pills)
                        + "\n\n"
                    )
                    self._send_to_queue(
                        "status", f"Attached {len(top_results)} web results — summarizing with {model}..."
                    )
                else:
                    web_display_note = "> [!NOTE]\n> **\uf002 Web search:** No results found — proceeding with local model.\n\n"
                    self._send_to_queue("status", f"Web search returned 0 results — generating with {model}...")
            except _WebSearchBlockedError as exc:
                web_display_note = f"> [!WARNING]\n> **{exc}** — proceeding without web search.\n\n"
                self._send_to_queue("status", f"{exc} — proceeding without web search")
            except Exception as exc:
                err_short = str(exc).strip()
                if len(err_short) > 80:
                    err_short = err_short[:77].rstrip() + "…"
                web_display_note = (
                    f"> [!WARNING]\n> **Web search failed ({err_short})** — proceeding without web search.\n\n"
                )
                self._send_to_queue("status", f"Web search failed ({err_short}) — proceeding without web search")

        if self._cancel_event.is_set():
            self._send_to_queue("done", "cancelled")
            return

        ws_enabled_turn = bool(ws_cfg and ws_cfg.get("enabled") and str(ws_cfg.get("dir") or "").strip())
        effective_skill_paths = _merge_effective_skill_paths(
            skill_paths,
            online_enabled=(search_mode != "off"),
            images_enabled=images_enabled,
            comfy_enabled=comfy_enabled,
            workspace_enabled=ws_enabled_turn,
        )
        skill_sys_msg, skill_tokens = _build_skill_system_message(effective_skill_paths)

        # Proactive auto-compression if adding this prompt would cross the threshold
        projected_ctx = max(last_ctx_used, skill_tokens) + max(1, len(combined_prompt) // 4)
        if (
            auto_compress
            and ctx_limit > 0
            and len(history) >= COMPRESS_KEEP_TAIL + 2
            and projected_ctx >= int(ctx_limit * AUTO_COMPRESS_THRESHOLD)
        ):
            self._send_to_queue(
                "status",
                f"\uf187  Context near limit — auto-compressing {len(history) - COMPRESS_KEEP_TAIL} earlier messages...",
            )
            comp = self._compress_messages_sync(api_base, model, history, num_ctx, COMPRESS_KEEP_TAIL)
            if comp is not None:
                history, est_tokens, summarized_count = comp
                self._just_compressed = True
                self._send_to_queue(
                    "compressed",
                    {
                        "session": session_name,
                        "new_history": history,
                        "old_ctx": last_ctx_used,
                        "new_ctx": est_tokens + skill_tokens,
                        "summarized_count": summarized_count,
                        "reason": "auto",
                    },
                )
                self._send_to_queue("status", f"Generating with {model}...")

        if self._cancel_event.is_set():
            self._send_to_queue("done", "cancelled")
            return

        self._send_to_queue("append", f"\n\n[model: {model}]\n> {prompt}\n\n{web_display_note}")

        route = tool_route if isinstance(tool_route, dict) else {
            "allow_web": effective_mode == "online",
            "allow_web_images": images_enabled,
            "allow_comfy": comfy_enabled,
            "mode_hint": "",
        }
        allow_web = bool(route.get("allow_web", False)) and effective_mode == "online" and model_supports_tools
        allow_web_imgs = bool(route.get("allow_web_images", False)) and allow_web and images_enabled
        allow_comfy = bool(route.get("allow_comfy", False)) and comfy_enabled and model_supports_tools
        require_comfy = bool(route.get("require_comfy", False)) and allow_comfy
        allow_ws_read = bool(route.get("allow_ws_read", False)) and ws_enabled_turn and model_supports_tools
        allow_ws_write = bool(route.get("allow_ws_write", False)) and allow_ws_read
        route_hint = str(route.get("mode_hint") or "").strip()

        use_any_tools = allow_web or allow_comfy or allow_ws_read
        active_tool_schemas: list[dict[str, object]] = []
        if allow_web:
            active_tool_schemas.extend(OLLAMA_WEB_TOOLS)
            if allow_web_imgs:
                active_tool_schemas.append(OLLAMA_IMAGE_TOOL)
        if allow_ws_read:
            active_tool_schemas.extend(OLLAMA_WORKSPACE_READ_TOOLS)
            if allow_ws_write:
                active_tool_schemas.extend(OLLAMA_WORKSPACE_WRITE_TOOLS)
        comfy_wf_names = [p.stem for p in _discover_comfy_workflows()] if allow_comfy else []
        comfy_default_wf = Path(str((comfy_cfg or {}).get("workflow") or "")).stem if comfy_cfg else ""
        if allow_comfy:
            active_tool_schemas.append(
                _build_comfy_tool_schema(
                    comfy_wf_names,
                    comfy_default_wf,
                    self._comfy_live_aspect_ratios or COMFY_DEFAULT_ASPECT_RATIOS,
                )
            )

        messages: list[dict[str, object]] = []
        sys_parts: list[str] = []
        if skill_sys_msg is not None and skill_sys_msg.get("content"):
            sys_parts.append(str(skill_sys_msg["content"]))
        if allow_web:
            today = time.strftime("%Y-%m-%d")
            if allow_web_imgs:
                cap_note = (
                    "Tools available right now: `web_search`, `web_fetch`, and `image_search`. "
                    "For any visual, appearance, or photo request (e.g. 'show me a picture of X' or 'what does X look like'), "
                    "call `image_search` FIRST and copy its exact `Markdown embed:` strings verbatim — never invent or simulate image URLs."
                )
            else:
                cap_note = "Tools available right now: `web_search` and `web_fetch`."
            sys_parts.append(
                f"[Online mode — Current date: {today}]\n"
                f"{cap_note} Follow the active skill instructions above and never mention internal tool names in your reply."
            )
        if allow_comfy:
            wf_summary = ", ".join(comfy_wf_names) if comfy_wf_names else (comfy_default_wf or "default")
            sys_parts.append(
                f"[ComfyUI image generation armed for this turn — user's configured default workflow: {comfy_default_wf or (comfy_wf_names[0] if comfy_wf_names else 'default')}; "
                f"available workflows: {wf_summary}]\n"
                "Call `generate_image` AT MOST ONCE for this request, and OMIT `workflow`, `aspect_ratio`, "
                "`megapixels`, and `batch_count` unless the user explicitly asked to change them (even if a prompt-crafting skill suggests a ratio). "
                "Never mention internal tool names in your reply."
            )
        elif comfy_enabled and not model_supports_tools:
            self._send_to_queue("status", f"{model} does not support tool calling — use [] (Alt+Enter) for direct ComfyUI")
        elif comfy_enabled:
            sys_parts.append(
                "[ComfyUI Prompt-Drafting mode]\n"
                "Do NOT claim to render an image on this turn. When articulating, refining, or proposing an image prompt for review, "
                "place the exact ready-to-render prompt inside a fenced ```prompt block (prompt text only, no extra commentary inside the block) "
                "so the user can render or copy it in one click."
            )
        if allow_ws_read and ws_cfg:
            ws_root_p = Path(str(ws_cfg.get("dir") or "")).expanduser()
            ws_files = _list_workspace_files(ws_root_p, max_files=30)
            if ws_files:
                file_summary = ", ".join(str(f["rel"]) for f in ws_files[:25])
                if len(ws_files) > 25:
                    file_summary += f" (+{len(ws_files) - 25} more)"
            else:
                file_summary = "(empty folder)"
            active_doc_rel = str(ws_cfg.get("active_doc") or "").strip()
            preloaded_block = ""
            if active_doc_rel:
                act_p, act_rel, _act_err = _resolve_workspace_path(ws_root_p, active_doc_rel, must_exist=True)
                if act_p is not None and act_p.is_file():
                    try:
                        act_txt = act_p.read_text(encoding="utf-8", errors="replace")
                        # Pre-inject active open doc on edit turns (or compact docs <= 24 KB) so Gemma edits in 1 fast round!
                        if len(act_txt) <= (32_000 if allow_ws_write else 16_000):
                            act_lines = len(act_txt.splitlines())
                            preloaded_block = (
                                f"\n\n[Currently open document in Column 2: '{act_rel}' ({act_lines} lines) — "
                                f"ALREADY LOADED BELOW, do NOT call read_workspace_file on '{act_rel}']\n"
                                f"<<<DOCUMENT:{act_rel}>>>\n{act_txt}\n<<<END_DOCUMENT>>>"
                            )
                    except Exception:
                        pass
            if allow_ws_write:
                write_note = (
                    "Editing IS armed for THIS turn only (auto-disarms immediately after your edit). "
                    f"Target document: '{active_doc_rel or '(specify path)'}'. "
                    "For targeted edits, call `edit_workspace_file` IMMEDIATELY on round 1 using a short, unique 1-3 line `old_text` snippet — "
                    "NEVER rewrite the whole file with `write_workspace_file` for a small change."
                )
            else:
                write_note = (
                    "Workspace is READ-ONLY on this turn (discussion/planning only). "
                    "Do NOT attempt to call any write/edit/append tools — discuss or propose changes in chat text only."
                )
            sys_parts.append(
                f"[Local Planning Workspace active: '{ws_root_p.name}' — files: {file_summary}"
                + (f" — active open doc: '{active_doc_rel}'" if active_doc_rel else "")
                + f"]\n{write_note} Never mention internal tool names in your reply.{preloaded_block}"
            )
        elif ws_enabled_turn and not model_supports_tools:
            self._send_to_queue("status", f"{model} lacks tool calling — use /save or /edit for Workspace files")
        if route_hint:
            sys_parts.append(route_hint)
        if sys_parts:
            messages.append({"role": "system", "content": "\n\n---\n\n".join(sys_parts)})
        messages.extend(history)
        messages.append({"role": "user", "content": combined_prompt})

        options: dict[str, object] = {}
        if num_ctx is not None:
            options["num_ctx"] = num_ctx
        if temperature is not None:
            options["temperature"] = temperature
        if repeat_penalty is not None:
            options["repeat_penalty"] = repeat_penalty
            options["repeat_last_n"] = REPEAT_LAST_N

        url = f"{api_base}/api/chat"
        first_token_ts: float | None = None
        last_tps_emit = 0.0
        stream_chunks = 0
        assistant_chunks: list[str] = []
        stopped_reason: str | None = None
        final_metrics: dict[str, object] | None = None
        max_rounds = (MAX_TOOL_ROUNDS + 1) if use_any_tools else 1
        tools_active = use_any_tools
        comfy_ran_this_turn = False
        retried_comfy_tool = False
        ws_write_ran_this_turn = False

        try:
            for round_idx in range(max_rounds):
                if self._cancel_event.is_set():
                    stopped_reason = "cancelled"
                    break

                # When the user explicitly asked to render, buffer round-0 prose until we know
                # whether the model actually emitted generate_image (prevents fake "Done!" text).
                defer_round_content = bool(
                    require_comfy and tools_active and round_idx == 0 and not comfy_ran_this_turn and not retried_comfy_tool
                )
                buffered_round_content: list[str] = []

                payload: dict[str, object] = {"model": model, "messages": messages, "stream": True}
                if think_mode is not None:
                    # Skip verbose thinking on post-ComfyUI / post-Workspace-edit closing confirmation OR fast retry
                    skip_think = (
                        (round_idx > 0 and comfy_ran_this_turn)
                        or (round_idx > 0 and ws_write_ran_this_turn)
                        or (retried_comfy_tool and not comfy_ran_this_turn)
                    )
                    payload["think"] = False if skip_think else think_mode
                if options:
                    payload["options"] = options
                if tools_active and active_tool_schemas and round_idx < MAX_TOOL_ROUNDS:
                    payload["tools"] = active_tool_schemas

                data = json.dumps(payload).encode("utf-8")
                req = request.Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST")

                round_content_parts: list[str] = []
                round_tool_calls: list[dict[str, object]] = []
                loop_tail = ""
                in_thinking = False
                retry_without_tools = False

                try:
                    resp_ctx = request.urlopen(req, timeout=600)
                except error.HTTPError as exc:
                    if tools_active and round_idx == 0 and exc.code == 400:
                        # Model rejected tools payload despite capabilities list: retry cleanly without tools
                        tools_active = False
                        retry_without_tools = True
                        self._send_to_queue("status", f"{model} rejected tools — answering locally...")
                        resp_ctx = None
                    else:
                        raise

                if retry_without_tools:
                    payload.pop("tools", None)
                    req = request.Request(
                        url,
                        data=json.dumps(payload).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    resp_ctx = request.urlopen(req, timeout=600)

                assert resp_ctx is not None
                with resp_ctx as resp:
                    self._active_resp = resp
                    for raw_line in resp:
                        if self._cancel_event.is_set():
                            stopped_reason = "cancelled"
                            break
                        try:
                            line = raw_line.decode("utf-8").strip()
                            if not line:
                                continue
                            chunk = json.loads(line)
                        except (json.JSONDecodeError, UnicodeDecodeError):
                            continue

                        msg = chunk.get("message") or {}
                        thinking = msg.get("thinking") or ""
                        content = msg.get("content") or ""
                        tcalls = msg.get("tool_calls")
                        if isinstance(tcalls, list) and tcalls:
                            for tc in tcalls:
                                if isinstance(tc, dict):
                                    round_tool_calls.append(tc)

                        if thinking:
                            if first_token_ts is None:
                                first_token_ts = time.monotonic()
                            if not in_thinking:
                                in_thinking = True
                                self._send_to_queue("append", "[thinking]\n")
                            self._send_to_queue("append", thinking)
                            loop_tail = (loop_tail + thinking)[-2400:]
                            stream_chunks += 1

                        if content:
                            if first_token_ts is None:
                                first_token_ts = time.monotonic()
                            if in_thinking:
                                in_thinking = False
                                loop_tail = ""
                                self._send_to_queue("append", "\n[/thinking]\n\n")
                            if defer_round_content:
                                buffered_round_content.append(content)
                            else:
                                self._send_to_queue("append", content)
                                assistant_chunks.append(content)
                            round_content_parts.append(content)
                            loop_tail = (loop_tail + content)[-2400:]
                            stream_chunks += 1

                        # Automatic repetition-loop circuit breaker (checked every 16 chunks)
                        if stream_chunks >= 24 and stream_chunks % 16 == 0 and self._detect_repetition_loop(loop_tail):
                            stopped_reason = "loop"
                            if in_thinking:
                                in_thinking = False
                                self._send_to_queue("append", "\n[/thinking]\n")
                            self._send_to_queue(
                                "append",
                                "\n\n[stopped] Repetition loop detected — stopped automatically.\n",
                            )
                            try:
                                resp.close()
                            except Exception:
                                pass
                            break

                        if first_token_ts is not None and stream_chunks > 1:
                            now = time.monotonic()
                            if now - last_tps_emit >= 0.15:
                                elapsed = now - first_token_ts
                                if elapsed > 0.05:
                                    self._send_to_queue("tps", f"{stream_chunks / elapsed:.1f} tk/s")
                                    last_tps_emit = now

                        if chunk.get("done"):
                            if in_thinking:
                                in_thinking = False
                                self._send_to_queue("append", "\n[/thinking]\n\n")
                            eval_count = int(chunk.get("eval_count") or 0)
                            eval_dur_ns = int(chunk.get("eval_duration") or 0)
                            prompt_eval_count = int(chunk.get("prompt_eval_count") or 0)
                            prompt_eval_dur_ns = int(chunk.get("prompt_eval_duration") or 0)
                            total_dur_ns = int(chunk.get("total_duration") or 0)

                            eval_tps = (eval_count / (eval_dur_ns / 1e9)) if (eval_count > 0 and eval_dur_ns > 0) else 0.0
                            prompt_tps = (
                                (prompt_eval_count / (prompt_eval_dur_ns / 1e9))
                                if (prompt_eval_count > 0 and prompt_eval_dur_ns > 0)
                                else 0.0
                            )
                            ctx_used = prompt_eval_count + eval_count
                            final_metrics = {
                                "session": session_name,
                                "user_text": combined_prompt,
                                "assistant_text": "".join(assistant_chunks),
                                "eval_count": eval_count,
                                "eval_tps": eval_tps,
                                "prompt_eval_count": prompt_eval_count,
                                "prompt_tps": prompt_tps,
                                "total_sec": total_dur_ns / 1e9 if total_dur_ns > 0 else 0.0,
                                "ctx_used": ctx_used,
                            }
                            break

                self._active_resp = None
                if stopped_reason is not None:
                    break

                # If the model requested web/ComfyUI tools (and we have rounds left), execute them and continue!
                if round_tool_calls and tools_active and round_idx < MAX_TOOL_ROUNDS:
                    if buffered_round_content:
                        flushed = "".join(buffered_round_content)
                        self._send_to_queue("append", flushed)
                        assistant_chunks.append(flushed)
                        buffered_round_content.clear()
                    messages.append(
                        {
                            "role": "assistant",
                            "content": "".join(round_content_parts),
                            "tool_calls": round_tool_calls,
                        }
                    )
                    comfy_invoked_this_turn = False
                    ws_write_invoked_this_turn = False
                    for tc in round_tool_calls:
                        if self._cancel_event.is_set():
                            stopped_reason = "cancelled"
                            break
                        fn_obj = tc.get("function") if isinstance(tc.get("function"), dict) else {}
                        fn_name = str(fn_obj.get("name") or "")
                        fn_args = fn_obj.get("arguments")
                        norm_tc = fn_name.strip().lower().replace("-", "_")
                        is_comfy_tc = norm_tc in (
                            "generate_image",
                            "comfy_generate",
                            "comfyui_generate",
                            "create_image",
                            "render_image",
                            "text_to_image",
                            "txt2img",
                        )
                        is_ws_write_tc = norm_tc in (
                            "write_workspace_file",
                            "write_file",
                            "save_file",
                            "create_file",
                            "save_workspace_file",
                            "edit_workspace_file",
                            "edit_file",
                            "update_file",
                            "replace_in_file",
                            "append_workspace_file",
                            "append_file",
                            "append_to_file",
                        )
                        if is_comfy_tc and comfy_invoked_this_turn:
                            messages.append(
                                {
                                    "role": "tool",
                                    "tool_name": fn_name,
                                    "content": "Skipped duplicate generate_image call in the same turn — image already handled above.",
                                }
                            )
                            continue
                        if is_comfy_tc:
                            comfy_invoked_this_turn = True
                        if is_ws_write_tc and allow_ws_write:
                            ws_write_invoked_this_turn = True
                        tool_text, callout = self._execute_web_tool_call(
                            fn_name,
                            fn_args,
                            images_enabled=images_enabled,
                            comfy_enabled=comfy_enabled,
                            comfy_cfg=comfy_cfg,
                            ws_cfg=ws_cfg,
                            allow_ws_write=allow_ws_write,
                            session_name=session_name,
                        )
                        if callout:
                            self._send_to_queue("append", callout)
                        messages.append(
                            {
                                "role": "tool",
                                "tool_name": fn_name,
                                "content": tool_text,
                            }
                        )
                    if comfy_invoked_this_turn:
                        comfy_ran_this_turn = True
                        # Remove generate_image for subsequent rounds in this turn so the model confirms cleanly instead of looping renders
                        active_tool_schemas = [
                            sch
                            for sch in active_tool_schemas
                            if (sch.get("function") or {}).get("name") != "generate_image"  # type: ignore[union-attr]
                        ]
                    if ws_write_invoked_this_turn:
                        ws_write_ran_this_turn = True
                        allow_ws_write = False
                        # Disarm workspace write tools immediately after an edit (just like ComfyUI!) so chat resumes cleanly
                        active_tool_schemas = [
                            sch
                            for sch in active_tool_schemas
                            if (sch.get("function") or {}).get("name") not in ("write_workspace_file", "edit_workspace_file", "append_workspace_file")  # type: ignore[union-attr]
                        ]
                    if stopped_reason is not None:
                        break
                    self._send_to_queue("status", f"\uf0ac  Synthesizing answer with {model}...")
                    continue

                # Guard against long-history imitation where the model says "The render is complete" without calling generate_image!
                if (
                    defer_round_content
                    and not round_tool_calls
                    and tools_active
                    and not comfy_ran_this_turn
                    and not retried_comfy_tool
                    and round_idx < MAX_TOOL_ROUNDS
                ):
                    retried_comfy_tool = True
                    missed_txt = "".join(round_content_parts).strip()
                    buffered_round_content.clear()
                    if missed_txt:
                        messages.append({"role": "assistant", "content": missed_txt})
                    messages.append(
                        {
                            "role": "user",
                            "content": (
                                "Nothing was rendered because you did not emit a `generate_image` tool call. "
                                "Call `generate_image` RIGHT NOW with the intended image prompt (omit workflow/aspect_ratio/megapixels/batch_count unless explicitly requested)."
                            ),
                        }
                    )
                    self._send_to_queue("status", f"\uf1fc  Triggering ComfyUI render with {model}...")
                    continue

                if buffered_round_content:
                    flushed = "".join(buffered_round_content)
                    self._send_to_queue("append", flushed)
                    assistant_chunks.append(flushed)
                    buffered_round_content.clear()

                # No tool calls emitted -> final answer complete!
                break

            if stopped_reason == "cancelled":
                self._send_to_queue("append", "\n\n[stopped] Generation cancelled.\n")
                self._send_to_queue("done", "cancelled")
            elif stopped_reason == "loop":
                self._send_to_queue("done", "loop")
            else:
                if final_metrics is not None:
                    hist_asst = "".join(assistant_chunks).strip()
                    if comfy_ran_this_turn:
                        hist_asst = (
                            f"[Executed generate_image tool — rendered in ComfyUI]\n{hist_asst}"
                            if hist_asst
                            else "[Executed generate_image tool — rendered in ComfyUI]"
                        )
                    final_metrics["assistant_text"] = hist_asst
                    self._send_to_queue("metrics", final_metrics)
                self._send_to_queue("done", None)
        except error.URLError as exc:
            self._active_resp = None
            if self._cancel_event.is_set():
                if in_thinking:
                    self._send_to_queue("append", "\n[/thinking]\n")
                self._send_to_queue("append", "\n\n[stopped] Generation cancelled.\n")
                self._send_to_queue("done", "cancelled")
            else:
                self._send_to_queue("append", f"\n[error] Request failed: {exc}\n")
                self._send_to_queue("done", exc)
        except Exception as exc:  # Catch-all to avoid crashing the UI thread
            self._active_resp = None
            if self._cancel_event.is_set():
                if in_thinking:
                    self._send_to_queue("append", "\n[/thinking]\n")
                self._send_to_queue("append", "\n\n[stopped] Generation cancelled.\n")
                self._send_to_queue("done", "cancelled")
            else:
                self._send_to_queue("append", f"\n[error] Unexpected error: {exc}\n")
                self._send_to_queue("done", exc)

    def _on_metrics(self, info: object) -> None:
        if not isinstance(info, dict):
            return
        self._last_turn_had_metrics = True
        session = str(info.get("session", ""))
        user_text = str(info.get("user_text", ""))
        assistant_text = str(info.get("assistant_text", ""))
        eval_count = int(info.get("eval_count", 0))
        eval_tps = float(info.get("eval_tps", 0.0))
        prompt_eval_count = int(info.get("prompt_eval_count", 0))
        prompt_tps = float(info.get("prompt_tps", 0.0))
        total_sec = float(info.get("total_sec", 0.0))
        ctx_used = int(info.get("ctx_used", 0))

        if session and session in self.sessions:
            msgs = self.session_messages.setdefault(session, [])
            splice = self._edit_splice_ctx
            if splice is not None and splice.get("session") == session:
                msg_span = splice.get("msg_span")
                replacement: list[dict[str, str]] = []
                if user_text:
                    replacement.append({"role": "user", "content": user_text})
                if assistant_text:
                    replacement.append({"role": "assistant", "content": assistant_text})
                if isinstance(msg_span, tuple) and len(msg_span) == 2 and replacement:
                    s_i, e_i = int(msg_span[0]), int(msg_span[1])
                    if 0 <= s_i <= e_i <= len(msgs):
                        msgs[s_i:e_i] = replacement
                # Only overwrite ctx_used when editing the latest turn (otherwise keep approximate full context)
                if ctx_used > 0 and not splice.get("suffix"):
                    self.session_ctx_used[session] = ctx_used
            else:
                if user_text:
                    msgs.append({"role": "user", "content": user_text})
                if assistant_text:
                    msgs.append({"role": "assistant", "content": assistant_text})
                if ctx_used > 0:
                    self.session_ctx_used[session] = ctx_used

        if eval_tps > 0:
            self.tps_var.set(f"{eval_tps:.1f} tk/s")
        else:
            self.tps_var.set("-- tk/s")

        self._update_ctx_display()

        parts = ["Done"]
        if eval_count > 0:
            parts.append(f"{eval_count:,} tok @ {eval_tps:.1f} tk/s" if eval_tps > 0 else f"{eval_count:,} tok")
        if prompt_eval_count > 0:
            p_str = f"prompt: {prompt_eval_count:,} tok"
            if prompt_tps > 0:
                p_str += f" ({prompt_tps:.0f} tk/s)"
            parts.append(p_str)
        if total_sec > 0:
            parts.append(f"{total_sec:.1f}s")
        self.status_var.set(" • ".join(parts))
        self._save_config()

    # ---------------------------
    # Inline image cache & Markdown rendering (markdown-it-py AST)
    # ---------------------------

    def _image_thumb_bounds(self) -> tuple[int, int]:
        max_h = max(140, min(280, int(round(105 * getattr(self, "_ui_scaling", DEFAULT_UI_SCALING)))))
        max_w = int(round(max_h * 1.85))
        return max_w, max_h

    def _comfy_thumb_bounds(self) -> tuple[int, int]:
        px = int(getattr(self, "_comfy_thumb_px", DEFAULT_COMFY_THUMB_PX) or DEFAULT_COMFY_THUMB_PX)
        max_h = max(MIN_COMFY_THUMB_PX, min(MAX_COMFY_THUMB_PX, px))
        max_w = int(round(max_h * 1.85))
        return max_w, max_h

    def _image_disk_cache_path(self, url: str, is_local_comfy: bool = False) -> Path:
        max_w, max_h = self._comfy_thumb_bounds() if is_local_comfy else self._image_thumb_bounds()
        key = hashlib.sha256(f"{url}|{max_w}x{max_h}".encode("utf-8")).hexdigest()[:32]
        return IMAGE_CACHE_DIR / f"{key}.png"

    def _store_photo_in_cache(self, url: str, photo: tk.PhotoImage) -> None:
        self._image_photo_cache[url] = photo
        self._image_photo_cache.move_to_end(url)
        while len(self._image_photo_cache) > IMAGE_MEMORY_CACHE_MAX:
            self._image_photo_cache.popitem(last=False)

    def _is_safe_local_image_uri(self, uri: str) -> Path | None:
        if not uri.startswith("file://"):
            return None
        try:
            raw_path = Path(parse.unquote(parse.urlparse(uri).path)).resolve()
            if not raw_path.is_file():
                return None
            if raw_path.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp", ".gif"):
                return None
            allowed_roots = [COMFY_OUTPUT_DIR.resolve()]
            cfg_out = getattr(self, "_comfy_output_dir", "")
            if cfg_out:
                allowed_roots.append(Path(cfg_out).expanduser().resolve())
            for root in allowed_roots:
                try:
                    raw_path.relative_to(root)
                    return raw_path
                except ValueError:
                    continue
        except Exception:
            return None
        return None

    def _request_image_load(self, url: str) -> None:
        if not url or url in self._image_photo_cache or url in self._image_loading or url in self._image_failed:
            return
        if not self._images_display_enabled():
            return
        local_path = self._is_safe_local_image_uri(url)
        is_comfy = local_path is not None
        # Fast-path: already resized on disk cache (instant, zero network — allowed even when Online is OFF)
        cache_path = self._image_disk_cache_path(url, is_local_comfy=is_comfy)
        if cache_path.is_file():
            try:
                png_bytes = cache_path.read_bytes()
                if png_bytes:
                    photo = tk.PhotoImage(
                        data=base64.b64encode(png_bytes).decode("ascii"),
                        master=self,
                    )
                    self._store_photo_in_cache(url, photo)
                    try:
                        os.utime(cache_path, None)
                    except Exception:
                        pass
                    return
            except Exception:
                try:
                    cache_path.unlink(missing_ok=True)
                except Exception:
                    pass

        # Privacy guard: never download uncached remote http(s) images when Online is OFF
        if not is_comfy and not self._web_image_network_allowed():
            return

        self._image_loading.add(url)
        max_w, max_h = self._comfy_thumb_bounds() if is_comfy else self._image_thumb_bounds()

        def _worker() -> None:
            acquired = self._image_dl_sem.acquire(timeout=30)
            if not acquired:
                self._send_to_queue("image_failed", {"url": url, "error": "queue timeout"})
                return
            try:
                if local_path is not None:
                    png_bytes = _resize_local_image_bytes(local_path.read_bytes(), max_w, max_h)
                else:
                    png_bytes = _download_and_resize_thumbnail(url, max_w, max_h)
                try:
                    IMAGE_CACHE_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
                    tmp = cache_path.with_suffix(f".tmp.{_MY_PID}")
                    tmp.write_bytes(png_bytes)
                    os.replace(tmp, cache_path)
                    _prune_image_disk_cache()
                except Exception:
                    pass
                self._send_to_queue("image_loaded", {"url": url, "png_bytes": png_bytes})
            except Exception as exc:
                self._send_to_queue("image_failed", {"url": url, "error": str(exc)[:80]})
            finally:
                self._image_dl_sem.release()

        threading.Thread(target=_worker, daemon=True).start()

    def _on_image_loaded(self, info: object) -> None:
        if not isinstance(info, dict):
            return
        url = str(info.get("url") or "")
        png_bytes = info.get("png_bytes")
        self._image_loading.discard(url)
        if not url or not isinstance(png_bytes, (bytes, bytearray)):
            return
        try:
            photo = tk.PhotoImage(
                data=base64.b64encode(bytes(png_bytes)).decode("ascii"),
                master=self,
            )
        except Exception:
            self._image_failed.add(url)
            self._schedule_render(immediate=not self._busy)
            return
        self._store_photo_in_cache(url, photo)
        self._image_failed.discard(url)
        self._schedule_render(immediate=not self._busy)

    def _on_image_failed(self, info: object) -> None:
        if not isinstance(info, dict):
            return
        url = str(info.get("url") or "")
        self._image_loading.discard(url)
        if not url:
            return
        if len(self._image_failed) >= 128:
            self._image_failed.clear()
        self._image_failed.add(url)
        self._schedule_render(immediate=not self._busy)

    def _make_ws_edit_pill_tag(self, rel_path: str) -> str:
        t = self._md_target or self.output_text
        self._link_counter += 1
        etag = f"md_ws_edit_{self._link_counter}"
        accent_col = self._theme["accent"]
        muted_col = self._theme["muted"]
        t.tag_configure(etag, foreground=muted_col)
        t.tag_bind(
            etag,
            "<ButtonRelease-1>",
            lambda _e, rp=rel_path: None if t.tag_ranges("sel") else self._open_workspace_file_in_prompt(rp),
        )
        t.tag_bind(
            etag,
            "<Enter>",
            lambda _e, tg=etag, c=accent_col: (t.configure(cursor="hand2"), t.tag_configure(tg, foreground=c)),
        )
        t.tag_bind(
            etag,
            "<Leave>",
            lambda _e, tg=etag, c=muted_col: (t.configure(cursor=""), t.tag_configure(tg, foreground=c)),
        )
        return etag

    def _make_link_tag(self, url: str) -> str:
        t = self._md_target or self.output_text
        self._link_counter += 1
        link_tag = f"md_link_{self._link_counter}"
        t.tag_configure(link_tag, foreground=self._theme["accent"], underline=True)
        t.tag_bind(
            link_tag,
            "<ButtonRelease-1>",
            lambda _e, u=url: None if t.tag_ranges("sel") else _open_url_in_default_browser(u),
        )
        t.tag_bind(link_tag, "<Enter>", lambda _e: t.configure(cursor="hand2"))
        t.tag_bind(link_tag, "<Leave>", lambda _e: t.configure(cursor=""))
        return link_tag

    def _make_image_tag(self, click_url: str) -> str:
        t = self._md_target or self.output_text
        self._link_counter += 1
        img_tag = f"md_img_{self._link_counter}"
        t.tag_bind(
            img_tag,
            "<ButtonRelease-1>",
            lambda _e, u=click_url: None if t.tag_ranges("sel") else _open_url_in_default_browser(u),
        )
        t.tag_bind(img_tag, "<Enter>", lambda _e: t.configure(cursor="hand2"))
        t.tag_bind(img_tag, "<Leave>", lambda _e: t.configure(cursor=""))
        return img_tag

    def _emit_inline_spans(
        self,
        spans: list[tuple[str, dict[str, object]]],
        base_tags: tuple[str, ...],
        thinking: bool = False,
        monospace: bool = False,
        table_header: bool = False,
        in_heading: bool = False,
    ) -> None:
        t = self._md_target or self.output_text
        if monospace:
            code_tag = "md_table_code"
            code_bold_tag = "md_table_code"
            bold_tag = "md_table_hdr_bold" if table_header else "md_table_bold"
            italic_tag = "md_table_italic"
            bi_tag = "md_table_hdr_bold" if table_header else "md_table_bold_italic"
            strike_tag = "md_table_strike"
            link_base = "md_table_link"
        elif thinking:
            code_tag = "md_think_code"
            code_bold_tag = "md_think_code"
            bold_tag = "md_think_bold"
            italic_tag = "md_think_italic"
            bi_tag = "md_think_bold"
            strike_tag = "md_think_strike"
            link_base = "md_link"
        else:
            code_tag = "md_inline_code"
            code_bold_tag = "md_inline_code_bold"
            bold_tag = "md_bold"
            italic_tag = "md_italic"
            bi_tag = "md_bold_italic"
            strike_tag = "md_strike"
            link_base = "md_link"

        link_tag_cache: dict[str, str] = {}
        show_inline_imgs = (not monospace) and (not thinking) and self._images_display_enabled()

        for idx, (text, st) in enumerate(spans):
            img_src = st.get("image_src")
            if isinstance(img_src, str) and img_src:
                alt = str(st.get("image_alt") or text or "image").strip()
                click_url = str(st.get("link") or img_src).strip()
                is_local_img = self._is_safe_local_image_uri(img_src) is not None
                if show_inline_imgs:
                    photo = self._image_photo_cache.get(img_src)
                    if photo is None and img_src not in self._image_failed:
                        self._request_image_load(img_src)
                        photo = self._image_photo_cache.get(img_src)
                    if photo is not None:
                        self._image_photo_cache.move_to_end(img_src)
                        self._rendered_images.append(photo)
                        img_idx = t.index("end-1c")
                        t.image_create("end", image=photo, padx=4, pady=4, align="center")
                        img_tag = self._make_image_tag(click_url)
                        t.tag_add(img_tag, img_idx, f"{img_idx}+1c")
                        continue
                    short_alt = alt if len(alt) <= 36 else alt[:33].rstrip() + "…"
                    is_loading = img_src in self._image_loading
                    label_txt = (
                        f"[\uf03e  Loading {short_alt}…]"
                        if is_loading and (is_local_img or self._web_image_network_allowed())
                        else f"[\uf03e  {short_alt}]"
                    )
                    ltag = link_tag_cache.get(click_url)
                    if ltag is None:
                        ltag = self._make_link_tag(click_url)
                        link_tag_cache[click_url] = ltag
                    t.insert("end", label_txt, base_tags + (link_base, ltag))
                    continue
                # Images toggle OFF (or table/thinking): render clean clickable text link
                short_alt = alt if len(alt) <= 48 else alt[:45].rstrip() + "…"
                ltag = link_tag_cache.get(click_url)
                if ltag is None:
                    ltag = self._make_link_tag(click_url)
                    link_tag_cache[click_url] = ltag
                t.insert("end", f"[\uf03e  {short_alt}]", base_tags + (link_base, ltag))
                continue

            if not text:
                continue

            # Coalesce a softbreak directly between two inline images into spacing for a compact filmstrip row
            if (
                show_inline_imgs
                and text == "\n"
                and st.get("is_break")
                and idx > 0
                and idx + 1 < len(spans)
                and spans[idx - 1][1].get("image_src")
                and spans[idx + 1][1].get("image_src")
            ):
                t.insert("end", "  ", base_tags)
                continue

            extra: list[str] = []
            is_bold = bool(st.get("bold"))
            is_italic = bool(st.get("italic"))
            is_strike = bool(st.get("strike"))
            is_code = bool(st.get("code"))
            is_math = bool(st.get("math"))
            href = st.get("link")

            if is_code:
                extra.append(code_bold_tag if is_bold else code_tag)
            elif is_math:
                if not monospace and not in_heading:
                    if is_bold and is_italic:
                        extra.append(bi_tag)
                    elif is_bold:
                        extra.append(bold_tag)
                    elif is_italic:
                        extra.append(italic_tag)
                    else:
                        extra.append("md_math")
            elif not in_heading:
                if is_bold and is_italic:
                    extra.append(bi_tag)
                elif is_bold:
                    extra.append(bold_tag)
                elif is_italic:
                    extra.append(italic_tag)
            elif is_italic:
                extra.append(italic_tag)

            if is_strike:
                extra.append(strike_tag)

            ws_edit_rel: str | None = None
            display_text = text
            if isinstance(href, str) and href:
                ltag = link_tag_cache.get(href)
                if ltag is None:
                    ltag = self._make_link_tag(href)
                    link_tag_cache[href] = ltag
                extra.extend((link_base, ltag))
                if href.startswith("file://") and (not monospace) and (not thinking):
                    ws_root = self._active_workspace_root()
                    if ws_root is not None:
                        res_p, res_rel, _res_err = _resolve_workspace_path(ws_root, href, must_exist=True)
                        if res_p is not None and res_rel:
                            ws_edit_rel = res_rel
                            if display_text.startswith(("file://", "/")) and len(display_text) > len(res_rel):
                                display_text = res_rel

            t.insert("end", display_text, base_tags + tuple(extra))
            if ws_edit_rel is not None:
                etag = self._make_ws_edit_pill_tag(ws_edit_rel)
                t.insert("end", " ", base_tags)
                t.insert("end", " \uf040 ", base_tags + ("md_card_action_copy", etag))

    @staticmethod
    def _split_spans_into_lines(
        spans: list[tuple[str, dict[str, object]]],
    ) -> list[list[tuple[str, dict[str, object]]]]:
        """Split flattened inline spans on line breaks (<br> / hardbreak) for multi-line table cells."""
        lines: list[list[tuple[str, dict[str, object]]]] = [[]]
        for text, st in spans:
            if "\n" not in text:
                lines[-1].append((text, st))
                continue
            parts = text.split("\n")
            for idx, part in enumerate(parts):
                if idx > 0:
                    lines.append([])
                if part:
                    lines[-1].append((part, st))

        # Trim leading/trailing spaces on each visual sub-line so columns align crisply
        cleaned: list[list[tuple[str, dict[str, object]]]] = []
        for row_spans in lines:
            row_copy = list(row_spans)
            while row_copy:
                txt, st = row_copy[0]
                if st.get("code"):
                    break
                trimmed = txt.lstrip()
                if trimmed:
                    row_copy[0] = (trimmed, st)
                    break
                row_copy.pop(0)
            while row_copy:
                txt, st = row_copy[-1]
                if st.get("code"):
                    break
                trimmed = txt.rstrip()
                if trimmed:
                    row_copy[-1] = (trimmed, st)
                    break
                row_copy.pop()
            cleaned.append(row_copy)
        return cleaned

    def _render_md_table(self, tokens: list[object], start_idx: int, thinking: bool = False) -> int:
        """Consume a table_open..table_close token slice and render an aligned monospace table."""
        t = self._md_target or self.output_text
        i = start_idx + 1
        n = len(tokens)
        in_thead = False
        header_rows: list[list[list[list[tuple[str, dict[str, object]]]]]] = []
        body_rows: list[list[list[list[tuple[str, dict[str, object]]]]]] = []
        alignments: list[str] = []
        current_row: list[list[list[tuple[str, dict[str, object]]]]] = []
        current_cell_spans: list[tuple[str, dict[str, object]]] = []
        in_cell = False

        while i < n:
            tok = tokens[i]
            ttype = tok.type
            if ttype == "table_close":
                i += 1
                break
            if ttype == "thead_open":
                in_thead = True
            elif ttype == "thead_close":
                in_thead = False
            elif ttype == "tr_open":
                current_row = []
            elif ttype == "tr_close":
                if in_thead:
                    header_rows.append(current_row)
                else:
                    body_rows.append(current_row)
            elif ttype in ("th_open", "td_open"):
                in_cell = True
                current_cell_spans = []
                if in_thead:
                    style = str(tok.attrs.get("style", "")) if isinstance(tok.attrs, dict) else ""
                    if "right" in style:
                        alignments.append("right")
                    elif "center" in style:
                        alignments.append("center")
                    else:
                        alignments.append("left")
            elif ttype in ("th_close", "td_close"):
                current_row.append(self._split_spans_into_lines(current_cell_spans))
                in_cell = False
            elif ttype == "inline" and in_cell:
                current_cell_spans.extend(_flatten_inline_tokens(tok.children))
            i += 1

        all_rows = header_rows + body_rows
        if not all_rows:
            return i

        ncols = max((len(r) for r in all_rows), default=0)
        if ncols == 0:
            return i
        while len(alignments) < ncols:
            alignments.append("left")

        widths = [1] * ncols
        for row in all_rows:
            for c_idx in range(min(ncols, len(row))):
                for sub_spans in row[c_idx]:
                    vis_len = sum(len(txt) for txt, _ in sub_spans)
                    widths[c_idx] = max(widths[c_idx], vis_len)

        def _emit_row(
            row: list[list[list[tuple[str, dict[str, object]]]]],
            row_tag: str,
            is_header: bool,
        ) -> None:
            height = max((len(row[c]) if c < len(row) else 1 for c in range(ncols)), default=1)
            for sub_i in range(height):
                for c_idx in range(ncols):
                    if c_idx > 0:
                        t.insert("end", " │ ", (row_tag,))
                    cell_subs = row[c_idx] if c_idx < len(row) else []
                    sub_spans = cell_subs[sub_i] if sub_i < len(cell_subs) else []
                    vis_len = sum(len(txt) for txt, _ in sub_spans)
                    pad = max(0, widths[c_idx] - vis_len)
                    align = alignments[c_idx]
                    if align == "right":
                        left_pad, right_pad = pad, 0
                    elif align == "center":
                        left_pad = pad // 2
                        right_pad = pad - left_pad
                    else:
                        left_pad, right_pad = 0, pad
                    if left_pad > 0:
                        t.insert("end", " " * left_pad, (row_tag,))
                    if sub_spans:
                        self._emit_inline_spans(
                            sub_spans,
                            (row_tag,),
                            thinking=thinking,
                            monospace=True,
                            table_header=is_header,
                        )
                    if right_pad > 0:
                        t.insert("end", " " * right_pad, (row_tag,))
                t.insert("end", "\n", (row_tag,))

        for hrow in header_rows:
            _emit_row(hrow, "md_table_hdr", is_header=True)
        if header_rows:
            t.insert("end", "─┼─".join("─" * w for w in widths) + "\n", ("md_table_row",))
        for brow in body_rows:
            _emit_row(brow, "md_table_row", is_header=False)
        return i

    @staticmethod
    def _summarize_tool_note_blockquote(tokens: list[object], open_idx: int) -> tuple[str, int] | None:
        """If tokens[open_idx] is a tool-activity `[!NOTE]` blockquote, return (1-line summary, next_idx)."""
        n = len(tokens)
        depth = 0
        close_idx = -1
        for k in range(open_idx, n):
            tt = tokens[k].type
            if tt == "blockquote_open":
                depth += 1
            elif tt == "blockquote_close":
                depth -= 1
                if depth == 0:
                    close_idx = k
                    break
        if close_idx == -1:
            return None

        # Collect inline spans inside the blockquote
        all_spans: list[tuple[str, dict[str, object]]] = []
        for k in range(open_idx + 1, close_idx):
            if tokens[k].type == "inline":
                all_spans.extend(_flatten_inline_tokens(tokens[k].children))
        if not all_spans:
            return None

        first_txt = all_spans[0][0].strip()
        am = _ALERT_RE.match(first_txt)
        if not am or am.group(1).upper() != "NOTE":
            return None

        full_text = " ".join(txt.strip() for txt, _st in all_spans if txt.strip())
        # Only fold our tool-activity notes (web search, page read, Wikimedia image lookup) — never warnings or user quotes!
        if not any(
            marker in full_text
            for marker in ("\uf0ac Web search", "\uf002 Web search", "\uf0ac Read page", "\uf03e Images", "\uf03e Image lookup")
        ):
            return None

        link_urls = {str(st.get("link")) for _t, st in all_spans if st.get("link")}
        n_links = len(link_urls)
        link_suffix = f" — {n_links} {'link' if n_links == 1 else 'links'}" if n_links else ""

        # Extract concise header like " Web search (query)" or " Read page"
        body_clean = re.sub(r"^\[!NOTE\]\s*", "", full_text, flags=re.IGNORECASE).strip()
        body_clean = body_clean.replace("( ", "(").replace(" )", ")").replace(" :", ":")
        if ":" in body_clean:
            head, tail = body_clean.split(":", 1)
            head = head.strip()
            if "Read page" in head:
                short_tail = tail.strip().split()[0] if tail.strip() else ""
                if len(short_tail) > 44:
                    short_tail = short_tail[:41].rstrip() + "…"
                summary = f"▸  {head} — {short_tail}" if short_tail else f"▸  {head}"
            else:
                if len(head) > 62:
                    head = head[:59].rstrip() + "…"
                summary = f"▸  {head}{link_suffix}"
        else:
            short_body = body_clean if len(body_clean) <= 68 else body_clean[:65].rstrip() + "…"
            summary = f"▸  {short_body}{link_suffix}"
        return summary, close_idx + 1

    def _render_md_ast(self, md_text: str, thinking: bool = False) -> None:
        """Render a CommonMark + GFM + LaTeX Markdown chunk using markdown-it-py's token AST."""
        t = self._md_target or self.output_text
        body_tag = "md_think_body" if thinking else "md_body"
        qtag = "md_think_body" if thinking else "md_quote"
        bullet_tag = "md_think_bullet" if thinking else "md_bullet"
        brief = (self._md_target is None) and (not thinking) and bool(getattr(self, "collapse_thinking_var", None) and self.collapse_thinking_var.get())
        cur_session = self.session_var.get()

        if _MD_PARSER is None:
            t.insert("end", md_text + ("\n" if not md_text.endswith("\n") else ""), (body_tag,))
            return

        tokens = _MD_PARSER.parse(md_text)
        n = len(tokens)
        i = 0
        quote_depth = 0
        list_stack: list[dict[str, object]] = []
        pending_list_prefix: tuple[str, int] | None = None
        first_block_in_quote = False
        need_block_gap = False
        last_was_prompt_label = False

        def _extract_blockquote_plain(start_idx: int) -> str | None:
            depth = 0
            parts: list[str] = []
            j = start_idx
            while j < n:
                tk_j = tokens[j]
                if tk_j.type == "blockquote_open":
                    depth += 1
                elif tk_j.type == "blockquote_close":
                    depth -= 1
                    if depth == 0:
                        break
                elif tk_j.type == "inline" and tk_j.children:
                    spans_j = _flatten_inline_tokens(tk_j.children)
                    line_s = "".join(s for s, _st in spans_j).strip()
                    if line_s:
                        parts.append(line_s)
                j += 1
            joined = "\n".join(parts).strip()
            if not joined or _ALERT_RE.match(joined):
                return None
            return joined

        def _insert_prompt_action_bar(prompt_txt: str) -> None:
            t.insert("end", " \uf1fc prompt ", ("md_code_lang",))
            t.insert("end", "  ", ("md_code_lang",))
            self._link_counter += 1
            r_tag = f"md_act_{self._link_counter}"
            t.tag_bind(
                r_tag,
                "<ButtonRelease-1>",
                lambda _e, txt=prompt_txt: None if t.tag_ranges("sel") else self._render_prompt_card_direct(txt),
            )
            t.tag_bind(r_tag, "<Enter>", lambda _e: t.configure(cursor="hand2"))
            t.tag_bind(r_tag, "<Leave>", lambda _e: t.configure(cursor=""))
            t.insert("end", " \uf1fc Render ", ("md_code_lang", "md_card_action", r_tag))
            t.insert("end", "  ", ("md_code_lang",))
            self._link_counter += 1
            c_tag = f"md_act_{self._link_counter}"
            t.tag_bind(
                c_tag,
                "<ButtonRelease-1>",
                lambda _e, txt=prompt_txt: None
                if t.tag_ranges("sel")
                else self._copy_text_with_status(txt, f"Copied prompt ({len(txt)} chars)"),
            )
            t.tag_bind(c_tag, "<Enter>", lambda _e: t.configure(cursor="hand2"))
            t.tag_bind(c_tag, "<Leave>", lambda _e: t.configure(cursor=""))
            t.insert("end", " \uf0c5 Copy ", ("md_code_lang", "md_card_action_copy", c_tag))
            t.insert("end", "\n", ("md_code_lang",))

        def _maybe_gap() -> None:
            nonlocal need_block_gap
            if not need_block_gap:
                return
            need_block_gap = False
            if brief and quote_depth == 0 and not list_stack:
                return
            if quote_depth > 0:
                t.insert("end", "\n", (qtag,))
            elif not list_stack:
                t.insert("end", "\n", (body_tag,))

        while i < n:
            tok = tokens[i]
            ttype = tok.type

            if ttype == "blockquote_open":
                was_prompt_lbl = last_was_prompt_label
                last_was_prompt_label = False
                if quote_depth == 0 and brief:
                    tool_note = self._summarize_tool_note_blockquote(tokens, i)
                    if tool_note is not None:
                        summary_txt, next_i = tool_note
                        c_idx = self._callout_block_counter
                        self._callout_block_counter += 1
                        overrides = self._brief_callout_overrides.get(cur_session)
                        expanded = bool(overrides and c_idx in overrides)
                        tog_tag = f"md_callout_tog_{c_idx}"
                        t.tag_bind(
                            tog_tag,
                            "<ButtonRelease-1>",
                            lambda _e, idx=c_idx: None if t.tag_ranges("sel") else self._toggle_brief_callout_override(idx),
                        )
                        t.tag_bind(tog_tag, "<Enter>", lambda _e: t.configure(cursor="hand2"))
                        t.tag_bind(tog_tag, "<Leave>", lambda _e: t.configure(cursor=""))
                        if not expanded:
                            t.insert("end", summary_txt + "\n", ("md_brief_callout", tog_tag))
                            need_block_gap = False
                            i = next_i
                            continue
                        # Expanded individually while in Brief mode: render clickable collapse header then normal blockquote
                        t.insert("end", summary_txt.replace("▸", "▾", 1) + "\n", ("md_brief_callout", tog_tag))
                if quote_depth == 0:
                    _maybe_gap()
                    if (not thinking) and was_prompt_lbl:
                        bq_prompt = _extract_blockquote_plain(i)
                        if bq_prompt:
                            _insert_prompt_action_bar(bq_prompt)
                quote_depth += 1
                first_block_in_quote = True
                i += 1
                continue

            if ttype == "blockquote_close":
                quote_depth = max(0, quote_depth - 1)
                first_block_in_quote = False
                if quote_depth == 0:
                    need_block_gap = True
                i += 1
                continue

            if ttype == "bullet_list_open":
                if not list_stack:
                    _maybe_gap()
                list_stack.append({"kind": "bullet", "num": 1})
                first_block_in_quote = False
                i += 1
                continue

            if ttype == "ordered_list_open":
                if not list_stack:
                    _maybe_gap()
                start_val = 1
                if isinstance(tok.attrs, dict) and "start" in tok.attrs:
                    try:
                        start_val = int(tok.attrs["start"])
                    except (TypeError, ValueError):
                        start_val = 1
                list_stack.append({"kind": "ordered", "num": start_val})
                first_block_in_quote = False
                i += 1
                continue

            if ttype in ("bullet_list_close", "ordered_list_close"):
                if list_stack:
                    list_stack.pop()
                if not list_stack:
                    need_block_gap = True
                i += 1
                continue

            if ttype == "list_item_open":
                if list_stack:
                    top = list_stack[-1]
                    if top["kind"] == "bullet":
                        marker = "• "
                    else:
                        marker = f"{top['num']}. "
                        top["num"] = int(top["num"]) + 1
                    indent_lvl = min(2, max(0, len(list_stack) - 1))
                    pending_list_prefix = (marker, indent_lvl)
                i += 1
                continue

            if ttype == "list_item_close":
                pending_list_prefix = None
                i += 1
                continue

            if ttype == "heading_open":
                _maybe_gap()
                first_block_in_quote = False
                try:
                    level = min(4, max(1, int(tok.tag[1:])))
                except (ValueError, IndexError):
                    level = 3
                if quote_depth > 0:
                    htags: tuple[str, ...] = (qtag, "md_quote_hdr")
                elif thinking:
                    htags = ("md_think_h",)
                else:
                    htags = (f"md_h{level}",)

                i += 1
                heading_plain = ""
                if i < n and tokens[i].type == "inline":
                    spans = _flatten_inline_tokens(tokens[i].children)
                    heading_plain = "".join(s for s, _st in spans).strip()
                    self._emit_inline_spans(spans, htags, thinking=thinking, in_heading=True)
                    i += 1
                if i < n and tokens[i].type == "heading_close":
                    i += 1
                t.insert("end", "\n", htags)
                last_was_prompt_label = (quote_depth == 0) and (not thinking) and bool(_PROMPT_LABEL_LINE_RE.match(heading_plain))
                need_block_gap = False
                continue

            if ttype == "paragraph_open":
                is_hidden = bool(tok.hidden)
                if not is_hidden:
                    _maybe_gap()

                if quote_depth > 0:
                    p_tags: tuple[str, ...] = (qtag,)
                elif list_stack:
                    indent_lvl = min(2, max(0, len(list_stack) - 1))
                    ltag = f"md_think_list_{indent_lvl}" if thinking else f"md_list_{indent_lvl}"
                    p_tags = (ltag,)
                else:
                    p_tags = (body_tag,)

                if pending_list_prefix is not None:
                    marker, indent_lvl = pending_list_prefix
                    pending_list_prefix = None
                    if quote_depth > 0:
                        prefix = "  " * indent_lvl + marker
                        t.insert("end", prefix, (qtag, bullet_tag))
                    else:
                        t.insert("end", marker, p_tags + (bullet_tag,))

                i += 1
                spans: list[tuple[str, dict[str, object]]] = []
                if i < n and tokens[i].type == "inline":
                    spans = _flatten_inline_tokens(tokens[i].children)
                    i += 1
                close_hidden = is_hidden
                if i < n and tokens[i].type == "paragraph_close":
                    close_hidden = bool(tokens[i].hidden)
                    i += 1

                # GitHub-style callout header inside blockquotes: > [!NOTE] ...
                if quote_depth > 0 and first_block_in_quote and spans:
                    first_txt, first_st = spans[0]
                    if not first_st.get("code") and not first_st.get("math"):
                        am = _ALERT_RE.match(first_txt.strip())
                        if am:
                            kind = am.group(1).upper()
                            rest = (am.group(2) or "").strip()
                            t.insert("end", kind, (qtag, "md_quote_hdr"))
                            remaining = list(spans[1:])
                            if rest:
                                t.insert("end", ": ", (qtag, "md_quote_hdr"))
                                remaining.insert(0, (rest, first_st))
                            elif remaining and remaining[0][0] == "\n":
                                t.insert("end", "\n", (qtag, "md_quote_hdr"))
                                remaining.pop(0)
                            elif remaining:
                                t.insert("end", ": ", (qtag, "md_quote_hdr"))
                            spans = remaining
                first_block_in_quote = False

                self._emit_inline_spans(spans, p_tags, thinking=thinking)
                t.insert("end", "\n", p_tags)
                if quote_depth == 0 and not list_stack and not thinking:
                    para_plain = "".join(s for s, _st in spans).strip()
                    last_was_prompt_label = bool(_PROMPT_LABEL_LINE_RE.match(para_plain))
                else:
                    last_was_prompt_label = False
                need_block_gap = not close_hidden
                continue

            if ttype in ("fence", "code_block"):
                _maybe_gap()
                first_block_in_quote = False
                was_prompt_lbl = last_was_prompt_label
                last_was_prompt_label = False
                info = (tok.info or "").strip().split()[0] if tok.info else ""
                code_body = tok.content
                clean_body = code_body.strip()
                is_prompt_card = (
                    (not thinking)
                    and bool(clean_body)
                    and (
                        info.lower() in ("prompt", "comfy", "comfyui")
                        or (was_prompt_lbl and info.lower() in ("", "text", "txt", "markdown", "md"))
                    )
                )
                if is_prompt_card:
                    _insert_prompt_action_bar(clean_body)
                elif (not thinking) and (info or clean_body):
                    hdr_lbl = f" {info} " if info else " code "
                    t.insert("end", hdr_lbl, ("md_code_lang",))
                    if clean_body:
                        t.insert("end", "  ", ("md_code_lang",))
                        self._link_counter += 1
                        c_tag = f"md_act_{self._link_counter}"
                        t.tag_bind(
                            c_tag,
                            "<ButtonRelease-1>",
                            lambda _e, txt=clean_body: None
                            if t.tag_ranges("sel")
                            else self._copy_text_with_status(txt, "Copied code block to clipboard"),
                        )
                        t.tag_bind(c_tag, "<Enter>", lambda _e: t.configure(cursor="hand2"))
                        t.tag_bind(c_tag, "<Leave>", lambda _e: t.configure(cursor=""))
                        t.insert("end", " \uf0c5 Copy ", ("md_code_lang", "md_card_action_copy", c_tag))
                    t.insert("end", "\n", ("md_code_lang",))
                elif info:
                    t.insert("end", f" {info} \n", ("md_code_lang",))
                if code_body and not code_body.endswith("\n"):
                    code_body += "\n"
                t.insert("end", code_body, ("md_code_block",))
                need_block_gap = True
                i += 1
                continue

            if ttype == "math_block":
                _maybe_gap()
                first_block_in_quote = False
                rendered = "\n".join(_latex_to_unicode(ml) for ml in tok.content.splitlines() if ml.strip())
                if rendered:
                    t.insert("end", rendered + "\n", ("md_math_block",))
                    need_block_gap = True
                i += 1
                continue

            if ttype == "hr":
                _maybe_gap()
                first_block_in_quote = False
                last_was_prompt_label = False
                if quote_depth > 0:
                    t.insert("end", "─" * (28 if brief else 40) + "\n", (qtag, "md_hr"))
                else:
                    t.insert("end", "─" * (28 if brief else 48) + "\n", ("md_hr",))
                need_block_gap = not brief
                i += 1
                continue

            if ttype == "table_open":
                _maybe_gap()
                first_block_in_quote = False
                i = self._render_md_table(tokens, i, thinking=thinking)
                need_block_gap = True
                continue

            if ttype == "html_block":
                first_block_in_quote = False
                raw_html = tok.content
                if _BR_TAG_RE.match(raw_html.strip()):
                    t.insert("end", "\n", (qtag if quote_depth > 0 else body_tag,))
                else:
                    _maybe_gap()
                    if raw_html and not raw_html.endswith("\n"):
                        raw_html += "\n"
                    t.insert("end", raw_html, (qtag if quote_depth > 0 else body_tag,))
                    need_block_gap = True
                i += 1
                continue

            i += 1

    def _on_output_yscroll(self, first: str, last: str) -> None:
        self.output_scroll.set(first, last)
        try:
            last_f = float(last)
        except Exception:
            last_f = 1.0
        self._update_scroll_bottom_btn(last_f)

    def _on_output_scrollbar_cmd(self, *args: object) -> None:
        self.output_text.yview(*args)
        self._sync_output_autoscroll_from_user_scroll()

    def _on_output_user_scroll(self, direction: int) -> None:
        if direction < 0:
            try:
                first, last = self.output_text.yview()
                if (last - first) < 0.999 or first > 0.0:
                    self._output_autoscroll = False
            except Exception:
                pass
        self.after_idle(self._sync_output_autoscroll_from_user_scroll)

    def _sync_output_autoscroll_from_user_scroll(self) -> None:
        try:
            first, last = self.output_text.yview()
        except Exception:
            return
        if last >= 0.999:
            self._output_autoscroll = True
        elif first > 0.0 or last < 0.999:
            self._output_autoscroll = False
        self._update_scroll_bottom_btn(last)

    def _update_scroll_bottom_btn(self, last: float | None = None) -> None:
        if not hasattr(self, "scroll_bottom_btn"):
            return
        if last is None:
            try:
                last = float(self.output_text.yview()[1])
            except Exception:
                last = 1.0
        show = (not self._output_autoscroll) and (last < 0.999)
        if show and not self._scroll_btn_visible:
            self.scroll_bottom_btn.place(relx=1.0, rely=1.0, x=-4, y=-4, anchor="se")
            self.scroll_bottom_btn.lift()
            self._scroll_btn_visible = True
        elif not show and self._scroll_btn_visible:
            self.scroll_bottom_btn.place_forget()
            self._scroll_btn_visible = False

    def _scroll_output_to_bottom(self, focus_prompt: bool = True) -> None:
        self._output_autoscroll = True
        self.output_text.yview_moveto(1.0)
        self.output_text.see("end")
        self._update_scroll_bottom_btn(1.0)
        if focus_prompt:
            self.prompt_text.focus_set()

    def _render_markdown(self, raw_text: str, scroll_to_end: bool = False) -> None:
        t = self.output_text
        if scroll_to_end:
            self._output_autoscroll = True
        at_bottom = self._output_autoscroll
        saved_index = t.index("@0,0")

        t.configure(state="normal")
        # Clean up dynamic link, image, action, callout, turn & thinking-toggle tags from prior render
        for tag in t.tag_names():
            if tag.startswith(("md_link_", "md_img_", "md_act_", "md_think_tog_", "md_callout_tog_", "md_turn_", "md_ws_edit_")):
                t.tag_delete(tag)
        self._link_counter = 0
        self._callout_block_counter = 0
        self._rendered_images.clear()
        t.delete("1.0", "end")

        content = raw_text.lstrip("\n")
        if not content:
            t.configure(state="disabled")
            self._update_scroll_bottom_btn(1.0)
            return

        if not self.formatted_mode_var.get():
            t.insert("1.0", content, ("md_raw",))
            t.tag_raise("sel")
            if at_bottom:
                t.yview_moveto(1.0)
                t.see("end")
            else:
                t.yview(saved_index)
            if self._find_bar_open and self.find_query_var.get().strip():
                self._apply_results_find(scroll=False)
            t.configure(state="disabled")
            self._update_scroll_bottom_btn()
            return

        segments = _split_transcript_segments(content)
        cur_session = self.session_var.get()
        brief_mode = bool(self.collapse_thinking_var.get())
        think_block_idx = 0
        turn_idx = 0
        s_idx = 0
        n_segs = len(segments)
        accent_col = self._theme["accent"]
        danger_col = self._computed_colors["danger"]
        muted_col = self._theme["muted"]
        while s_idx < n_segs:
            kind, payload = segments[s_idx]
            if kind == "model_hdr":
                cur_turn = turn_idx
                turn_idx += 1
                if s_idx > 0 and not brief_mode:
                    t.insert("end", "\n", ("md_body",))
                t.insert("end", payload, ("md_model_hdr",))
                t.insert("end", "   ", ("md_turn_action",))
                e_tag = f"md_turn_edit_{cur_turn}"
                t.tag_bind(
                    e_tag,
                    "<ButtonRelease-1>",
                    lambda _e, idx=cur_turn: None
                    if t.tag_ranges("sel")
                    else self._begin_edit_turn(idx),
                )
                t.tag_bind(
                    e_tag,
                    "<Enter>",
                    lambda _e, tg=e_tag, c=accent_col: (t.configure(cursor="hand2"), t.tag_configure(tg, foreground=c)),
                )
                t.tag_bind(
                    e_tag,
                    "<Leave>",
                    lambda _e, tg=e_tag, c=muted_col: (t.configure(cursor=""), t.tag_configure(tg, foreground=c)),
                )
                t.insert("end", " \uf040 ", ("md_turn_action", e_tag))
                t.insert("end", " ", ("md_turn_action",))
                d_tag = f"md_turn_del_{cur_turn}"
                t.tag_bind(
                    d_tag,
                    "<ButtonRelease-1>",
                    lambda _e, idx=cur_turn: None
                    if t.tag_ranges("sel")
                    else self._open_delete_turn_dialog(idx),
                )
                t.tag_bind(
                    d_tag,
                    "<Enter>",
                    lambda _e, tg=d_tag, c=danger_col: (t.configure(cursor="hand2"), t.tag_configure(tg, foreground=c)),
                )
                t.tag_bind(
                    d_tag,
                    "<Leave>",
                    lambda _e, tg=d_tag, c=muted_col: (t.configure(cursor=""), t.tag_configure(tg, foreground=c)),
                )
                t.insert("end", " \uf1f8 ", ("md_turn_action", d_tag))
                t.insert("end", "\n", ("md_model_hdr",))
                s_idx += 1
            elif kind == "user_prompt":
                t.insert("end", payload + "\n", ("md_user_prompt",))
                if not brief_mode:
                    t.insert("end", "\n", ("md_body",))
                s_idx += 1
            elif kind == "thinking_start":
                b_idx = think_block_idx
                think_block_idx += 1
                s_idx += 1
                body_parts: list[str] = []
                has_end = False
                while s_idx < n_segs and segments[s_idx][0] in ("thinking_md", "thinking_end"):
                    sk, sp = segments[s_idx]
                    s_idx += 1
                    if sk == "thinking_md":
                        body_parts.append(sp)
                    elif sk == "thinking_end":
                        has_end = True
                        break
                think_body = "".join(body_parts)
                collapsed = self._is_thinking_block_collapsed(cur_session, b_idx)
                tog_tag = f"md_think_tog_{b_idx}"
                t.tag_bind(
                    tog_tag,
                    "<ButtonRelease-1>",
                    lambda _e, idx=b_idx: None if t.tag_ranges("sel") else self._toggle_thinking_block_override(idx),
                )
                t.tag_bind(tog_tag, "<Enter>", lambda _e: t.configure(cursor="hand2"))
                t.tag_bind(tog_tag, "<Leave>", lambda _e: t.configure(cursor=""))
                if collapsed:
                    word_cnt = len(think_body.split())
                    if not has_end:
                        hdr_txt = f"▸  \uf0eb  Thinking… ({word_cnt} words, streaming)\n"
                    elif word_cnt > 0:
                        unit = "word" if word_cnt == 1 else "words"
                        hdr_txt = f"▸  \uf0eb  Thinking ({word_cnt} {unit})\n"
                    else:
                        hdr_txt = "▸  \uf0eb  Thinking\n"
                    t.insert("end", hdr_txt, ("md_think_hdr", tog_tag))
                    if has_end and not brief_mode:
                        t.insert("end", "\n", ("md_body",))
                else:
                    hdr_txt = "▾  \uf0eb  Thinking…\n" if not has_end else "▾  \uf0eb  Thinking\n"
                    t.insert("end", hdr_txt, ("md_think_hdr", tog_tag))
                    if think_body:
                        self._render_md_ast(think_body, thinking=True)
                    if has_end and not brief_mode:
                        t.insert("end", "\n", ("md_body",))
            elif kind == "thinking_md":
                self._render_md_ast(payload, thinking=True)
                s_idx += 1
            elif kind == "thinking_end":
                t.insert("end", "\n", ("md_body",))
                s_idx += 1
            elif kind == "error":
                t.insert("end", payload + "\n", ("md_error",))
                s_idx += 1
            elif kind == "compressed":
                t.insert("end", payload.replace("[compressed]", "\uf187", 1).strip() + "\n", ("md_compressed",))
                s_idx += 1
            elif kind == "stopped":
                t.insert("end", payload.replace("[stopped]", "■", 1).strip() + "\n", ("md_stopped",))
                s_idx += 1
            elif kind == "md":
                self._render_md_ast(payload, thinking=False)
                s_idx += 1
            else:
                s_idx += 1

        t.tag_raise("sel")
        if at_bottom:
            t.yview_moveto(1.0)
            t.see("end")
        else:
            t.yview(saved_index)
        if self._find_bar_open and self.find_query_var.get().strip():
            self._apply_results_find(scroll=False)
        t.configure(state="disabled")
        self._update_scroll_bottom_btn()

    def _schedule_render(self, immediate: bool = False, scroll_to_end: bool = False) -> None:
        if self._selecting_output:
            self._render_deferred = True
            return
        if immediate:
            if self._render_after_id is not None:
                try:
                    self.after_cancel(self._render_after_id)
                except Exception:
                    pass
                self._render_after_id = None
            session_name = self.session_var.get()
            self._render_markdown(self.sessions.get(session_name, ""), scroll_to_end=scroll_to_end)
            return

        if self._render_after_id is None:
            def _do() -> None:
                self._render_after_id = None
                if self._selecting_output:
                    self._render_deferred = True
                    return
                session_name = self.session_var.get()
                self._render_markdown(self.sessions.get(session_name, ""), scroll_to_end=False)

            self._render_after_id = self.after(120, _do)

    def _append_output(self, text: str) -> None:
        session_name = self.session_var.get()
        if not session_name:
            return
        splice = self._edit_splice_ctx
        if splice is not None and splice.get("session") == session_name:
            buf = str(splice.get("buf", "")) + text
            splice["buf"] = buf
            self.sessions[session_name] = _join_transcript_splice(
                str(splice.get("prefix", "")),
                buf,
                str(splice.get("suffix", "")),
            )
            self._schedule_render(immediate=False)
            return
        existing = self.sessions.get(session_name, "")
        if not existing.strip():
            existing = ""
            text = text.lstrip("\n")
        self.sessions[session_name] = existing + text
        self._schedule_render(immediate=False)

    def _on_generation_finished(self, error_obj: object) -> None:
        splice = self._edit_splice_ctx
        self._edit_splice_ctx = None
        if splice is not None and error_obj:
            if not str(splice.get("buf") or "").strip():
                sess = str(splice.get("session") or "")
                if sess in self.sessions:
                    self.sessions[sess] = _join_transcript_splice(
                        str(splice.get("prefix") or ""),
                        str(splice.get("orig_turn") or ""),
                        str(splice.get("suffix") or ""),
                    )
        self._set_busy_ui(False)
        # Flush final Markdown render immediately on completion
        self._schedule_render(immediate=True)
        self._trigger_ps_poll()
        if error_obj == "cancelled":
            self.status_var.set("Stopped by user")
            self._save_config()
            return
        if error_obj == "loop":
            self.status_var.set("Stopped: repetition loop detected")
            self._save_config()
            return
        if error_obj:
            self.tps_var.set("-- tk/s")
            self.status_var.set("Generation failed")
            return
        if splice is not None:
            self.status_var.set("\uf040  Updated entry in place — saved")
        elif not self._last_turn_had_metrics:
            self.status_var.set("Generation complete")

        # Post-turn auto-compression if this turn pushed context >= threshold
        session = getattr(self, "_active_gen_session", "") or self.session_var.get()
        limit = self._active_ctx_limit()
        used = int(self.session_ctx_used.get(session, 0))
        msgs = list(self.session_messages.get(session, []))
        model = getattr(self, "_active_gen_model", "") or self.model_var.get().strip()
        if (
            self.auto_compress_var.get()
            and not self._just_compressed
            and model
            and limit > 0
            and used >= int(limit * AUTO_COMPRESS_THRESHOLD)
            and len(msgs) >= COMPRESS_KEEP_TAIL + 2
        ):
            self._start_background_compact(session, model, msgs, reason="auto")

    def _parse_ddg_results(self, html: str) -> list[tuple[str, str, str]]:
        """Extract (title, normalized_url, snippet) tuples from DuckDuckGo Lite HTML."""
        anchors = re.findall(r'<a\b[^>]*class=["\'][^"\']*result-link[^"\']*["\'][^>]*>.*?</a>', html, re.S | re.I)
        snippets = re.findall(
            r'<td\b[^>]*class=["\'][^"\']*result-snippet[^"\']*["\'][^>]*>(.*?)</td>',
            html,
            re.S | re.I,
        )
        items: list[tuple[str, str, str]] = []
        for idx, anchor in enumerate(anchors):
            m_href = re.search(r'href=["\']([^"\']+)["\']', anchor, re.I)
            if not m_href:
                continue
            raw_href = unescape(m_href.group(1)).strip()
            if "duckduckgo.com/y.js" in raw_href:
                continue  # Skip sponsored ad entries
            clean_title = unescape(" ".join(re.sub(r"<.*?>", "", anchor).split())).strip()
            if not clean_title:
                continue
            normalized = self._normalize_ddg_link(raw_href)
            if not normalized.startswith(("http://", "https://")):
                continue
            raw_snip = snippets[idx] if idx < len(snippets) else ""
            clean_snip = unescape(" ".join(re.sub(r"<.*?>", "", raw_snip).split())).strip()
            items.append((clean_title, normalized, clean_snip))
            if len(items) >= 8:
                break
        return items

    def _normalize_ddg_link(self, href: str) -> str:
        # DuckDuckGo redirect links look like //duckduckgo.com/l/?uddg=<encoded>
        if "duckduckgo.com/l/?" in href:
            parsed = parse.urlparse(href)
            qs = parse.parse_qs(parsed.query)
            if "uddg" in qs and qs["uddg"]:
                return parse.unquote(qs["uddg"][0])
        # Add https if protocol-relative
        if href.startswith("//"):
            return "https:" + href
        return href

    def _fetch_ddg_results(self, query: str) -> list[tuple[str, str, str]]:
        q = parse.quote_plus(query)
        url = f"https://lite.duckduckgo.com/lite/?q={q}"
        req = request.Request(url, headers={"User-Agent": "ollama-gui/1.0 (local desktop client)"})
        try:
            with request.urlopen(req, timeout=15) as resp:
                status = getattr(resp, "status", 200)
                html = resp.read().decode("utf-8", errors="replace")
        except error.HTTPError as exc:
            if exc.code in (202, 403, 429):
                raise _WebSearchBlockedError(f"Web search rate-limited/blocked (HTTP {exc.code})") from exc
            raise
        if status in (202, 403, 429):
            raise _WebSearchBlockedError(f"Web search rate-limited/blocked (HTTP {status})")
        results = self._parse_ddg_results(html)
        if not results:
            low = html.lower()
            if any(tok in low for tok in ("anomaly", "captcha", "bot-check", "challenge", "too many requests")):
                raise _WebSearchBlockedError("Web search rate-limited/blocked by anti-bot challenge")
        return results

    # ---------------------------
    # Session management & config
    # ---------------------------

    def _session_api_base(self, session_name: str) -> str:
        saved = self.session_apis.get(session_name, "").strip().rstrip("/")
        return saved or self._default_api_base

    def _session_model_for_api(self, session_name: str, api_base: str) -> str:
        norm_api = api_base.strip().rstrip("/") or self._default_api_base
        per_api = self.session_model_settings.get(session_name)
        if isinstance(per_api, dict):
            api_entry = per_api.get(norm_api)
            if isinstance(api_entry, dict):
                sel = api_entry.get("_selected_model")
                if isinstance(sel, str) and sel.strip():
                    return sel.strip()
        if norm_api == self._session_api_base(session_name):
            return self.session_models.get(session_name, "").strip()
        return ""

    def _get_model_settings(self, session_name: str, api_base: str, model: str) -> dict[str, object]:
        norm_api = api_base.strip().rstrip("/") or self._default_api_base
        per_api = self.session_model_settings.get(session_name)
        if isinstance(per_api, dict):
            api_entry = per_api.get(norm_api)
            if isinstance(api_entry, dict):
                models_map = api_entry.get("models")
                if isinstance(models_map, dict) and model and model in models_map:
                    return _sanitize_model_settings_entry(models_map[model])
        if self._legacy_model_settings is not None:
            legacy = dict(self._legacy_model_settings)
            if session_name and model:
                per_api_w = self.session_model_settings.setdefault(session_name, {})
                api_entry_w = per_api_w.setdefault(norm_api, {"models": {}})
                api_entry_w["_selected_model"] = model
                api_entry_w.setdefault("models", {})[model] = dict(legacy)
                self._legacy_model_settings = None
            return legacy
        return _fresh_model_settings()

    def _apply_model_settings(self, session_name: str, api_base: str, model: str) -> None:
        cfg = self._get_model_settings(session_name, api_base, model)
        ctx = cfg.get("ctx_override")
        self._ctx_override = int(ctx) if isinstance(ctx, int) and ctx >= 256 else None
        temp = cfg.get("temp_override")
        self._temp_override = float(temp) if isinstance(temp, (int, float)) else None
        rep = cfg.get("repeat_penalty_override")
        self._repeat_penalty_override = float(rep) if isinstance(rep, (int, float)) else None
        self.thinking_var.set(bool(cfg.get("thinking_enabled", True)))

        self.ctx_var.set(self._auto_ctx_label() if self._ctx_override is None else f"{self._ctx_override:,}")
        self.temp_var.set(self._auto_temp_label() if self._temp_override is None else f"{self._temp_override:g}")
        self.rep_var.set(
            self._auto_rep_label() if self._repeat_penalty_override is None else f"{self._repeat_penalty_override:g}"
        )
        self._update_ctx_display()

    def _store_current_model_settings(self) -> None:
        session = self.session_var.get()
        if not session:
            return
        api_base = self.api_base.strip().rstrip("/") or self._default_api_base
        model = self.model_var.get().strip()
        self.session_apis[session] = api_base
        per_api = self.session_model_settings.setdefault(session, {})
        api_entry = per_api.setdefault(api_base, {"models": {}})
        api_entry.setdefault("models", {})
        if model:
            api_entry["_selected_model"] = model
            api_entry["models"][model] = {
                "ctx_override": self._ctx_override,
                "temp_override": self._temp_override,
                "repeat_penalty_override": self._repeat_penalty_override,
                "thinking_enabled": bool(self.thinking_var.get()),
            }
            self.session_models[session] = model
        self._dirty_sessions.add(session)

    def _load_config(self) -> None:
        if CONFIG_PATH.exists():
            try:
                data, mtime_ns = _read_config_disk_locked()
                self._last_config_mtime_ns = mtime_ns
                self._default_api_base = (
                    str(data.get("api_base", DEFAULT_API_BASE)).strip().rstrip("/") or DEFAULT_API_BASE
                )
                self.api_base = self._default_api_base
                self.api_var.set(self.api_base)
                self.sessions = data.get("sessions", {})
                if not isinstance(self.sessions, dict):
                    self.sessions = {}
                else:
                    self.sessions = {
                        k: (v.lstrip("\n") if isinstance(v, str) else "")
                        for k, v in self.sessions.items()
                    }
                saved_theme = data.get("theme", {})
                for k in DEFAULT_THEME:
                    if k in saved_theme:
                        self._theme[k] = saved_theme[k]
                self._follow_omarchy_theme = bool(data.get("follow_omarchy_theme", False))
                saved_font = data.get("font_size", DEFAULT_FONT_SIZE)
                if isinstance(saved_font, (int, float)):
                    self._font_size = max(MIN_FONT_SIZE, min(MAX_FONT_SIZE, int(saved_font)))
                saved_panes = data.get("pane_positions", {})
                if isinstance(saved_panes, dict):
                    self._pane_positions = {
                        k: int(v) for k, v in saved_panes.items() if isinstance(v, (int, float))
                    }
                self._sidebar_collapsed = bool(data.get("sidebar_collapsed", False))
                saved_msgs = data.get("session_messages", {})
                if isinstance(saved_msgs, dict):
                    self.session_messages = {
                        k: v for k, v in saved_msgs.items() if isinstance(v, list)
                    }
                saved_ctx = data.get("session_ctx_used", {})
                if isinstance(saved_ctx, dict):
                    self.session_ctx_used = {
                        k: int(v) for k, v in saved_ctx.items() if isinstance(v, (int, float))
                    }
                saved_skills = data.get("session_skills", {})
                if isinstance(saved_skills, dict):
                    self.session_skills = {
                        k: [str(p) for p in v if isinstance(p, str)]
                        for k, v in saved_skills.items()
                        if isinstance(v, list)
                    }
                saved_online = data.get("session_online", {})
                if isinstance(saved_online, dict):
                    self.session_online = {
                        k: bool(v) for k, v in saved_online.items() if isinstance(k, str)
                    }
                saved_images = data.get("session_images", {})
                if isinstance(saved_images, dict):
                    self.session_images = {
                        k: bool(v) for k, v in saved_images.items() if isinstance(k, str)
                    }
                saved_comfy_on = data.get("session_comfy_enabled", {})
                if isinstance(saved_comfy_on, dict):
                    self.session_comfy_enabled = {
                        k: bool(v) for k, v in saved_comfy_on.items() if isinstance(k, str)
                    }
                saved_comfy_cfg = data.get("session_comfy_settings", {})
                if isinstance(saved_comfy_cfg, dict):
                    self.session_comfy_settings = {
                        k: _sanitize_comfy_settings(v)
                        for k, v in saved_comfy_cfg.items()
                        if isinstance(k, str) and isinstance(v, dict)
                    }
                saved_ws = data.get("session_workspaces", {})
                if isinstance(saved_ws, dict):
                    self.session_workspaces = {
                        k: _sanitize_workspace_config(v)
                        for k, v in saved_ws.items()
                        if isinstance(k, str) and isinstance(v, dict)
                    }
                raw_comfy_url = data.get("comfy_url")
                if isinstance(raw_comfy_url, str) and raw_comfy_url.strip():
                    self._comfy_default_url = raw_comfy_url.strip().rstrip("/")
                raw_comfy_out = data.get("comfy_output_dir")
                if isinstance(raw_comfy_out, str) and raw_comfy_out.strip():
                    self._comfy_output_dir = raw_comfy_out.strip()
                raw_thumb_px = data.get("comfy_thumb_px")
                if isinstance(raw_thumb_px, (int, float)) and not isinstance(raw_thumb_px, bool):
                    self._comfy_thumb_px = max(MIN_COMFY_THUMB_PX, min(MAX_COMFY_THUMB_PX, int(raw_thumb_px)))
                saved_models = data.get("session_models", {})
                if isinstance(saved_models, dict):
                    self.session_models = {
                        k: str(v) for k, v in saved_models.items() if isinstance(v, str) and v.strip()
                    }
                saved_apis = data.get("session_apis", {})
                if isinstance(saved_apis, dict):
                    self.session_apis = {
                        k: str(v).strip().rstrip("/")
                        for k, v in saved_apis.items()
                        if isinstance(v, str) and v.strip()
                    }
                saved_comp_info = data.get("session_compress_info", {})
                if isinstance(saved_comp_info, dict):
                    self.session_compress_info = {
                        k: re.sub(r"^(?:⚡|\uf187)\s*", "\uf187  ", str(v))
                        for k, v in saved_comp_info.items()
                        if isinstance(v, str) and v.strip()
                    }
                saved_phist = data.get("session_prompt_history", {})
                if isinstance(saved_phist, dict):
                    self._session_prompt_history = {
                        k: [str(x).strip() for x in v if isinstance(x, str) and x.strip()][-200:]
                        for k, v in saved_phist.items()
                        if isinstance(k, str) and isinstance(v, list)
                    }
                saved_drafts = data.get("session_drafts", {})
                if isinstance(saved_drafts, dict):
                    self._session_drafts = {
                        k: str(v)
                        for k, v in saved_drafts.items()
                        if isinstance(k, str) and isinstance(v, str) and v
                    }
                legacy_settings = _sanitize_model_settings_entry(data)
                if "session_model_settings" in data and isinstance(data.get("session_model_settings"), dict):
                    self.session_model_settings = {
                        k: _sanitize_session_model_settings_map(v)
                        for k, v in data["session_model_settings"].items()
                        if isinstance(k, str)
                    }
                    self._legacy_model_settings = None
                else:
                    # Migrate legacy global model settings into existing sessions once
                    self.session_model_settings = {}
                    migrated_any = False
                    for s_name in self.sessions:
                        s_model = self.session_models.get(s_name, "").strip()
                        if s_model:
                            s_api = self._session_api_base(s_name)
                            self.session_model_settings[s_name] = {
                                s_api: {
                                    "_selected_model": s_model,
                                    "models": {s_model: dict(legacy_settings)},
                                }
                            }
                            migrated_any = True
                    self._legacy_model_settings = None if migrated_any else dict(legacy_settings)
                self.auto_compress_var.set(bool(data.get("auto_compress", True)))
                self.collapse_thinking_var.set(bool(data.get("collapse_thinking", False)))
                if isinstance(data.get("thinking_enabled"), bool):
                    self.thinking_var.set(bool(data["thinking_enabled"]))
                if isinstance(data.get("vim_mode_enabled"), bool):
                    self.vim_mode_var.set(bool(data["vim_mode_enabled"]))
                if isinstance(data.get("spellcheck_enabled"), bool):
                    self.spellcheck_var.set(bool(data["spellcheck_enabled"]) and self._spell_checker.available)
                if isinstance(data.get("cursor_blink"), bool):
                    self.cursor_blink_var.set(bool(data["cursor_blink"]))
            except Exception:
                self._default_api_base = DEFAULT_API_BASE
                self.api_base = DEFAULT_API_BASE
                self.sessions = {}
                self.session_apis = {}
                self.session_model_settings = {}
                self._legacy_model_settings = None
        else:
            # First run: default to following Omarchy's active theme if present
            if _load_omarchy_current_theme() is not None:
                self._follow_omarchy_theme = True

        if not self.sessions:
            self.sessions = {"Session 1": ""}
        # Top session in the ordered list is always the default on launch.
        initial_session = next(iter(self.sessions.keys()))
        self.session_var.set(initial_session)
        self.api_base = self._session_api_base(initial_session)
        self.api_var.set(self.api_base)
        initial_model = self._session_model_for_api(initial_session, self.api_base)
        if initial_model:
            self.model_var.set(initial_model)
        self.auto_search_var.set(bool(self.session_online.get(initial_session, False)))
        self.images_var.set(bool(self.session_images.get(initial_session, True)))
        self.comfy_var.set(bool(self.session_comfy_enabled.get(initial_session, False)))
        self._apply_model_settings(initial_session, self.api_base, initial_model)

    def _claim_session(self, session_name: str | None) -> None:
        self._claimed_session = session_name if session_name else None
        _write_instance_presence(self._claimed_session)

    def _reload_session_from_disk(self, session_name: str) -> None:
        """Refresh one session's transcript & metadata from disk under a shared flock."""
        data, mtime_ns = _read_config_disk_locked()
        if not data:
            return
        self._last_config_mtime_ns = mtime_ns
        disk_sessions = data.get("sessions")
        if not isinstance(disk_sessions, dict) or session_name not in disk_sessions:
            return
        raw_txt = disk_sessions.get(session_name, "")
        self.sessions[session_name] = raw_txt.lstrip("\n") if isinstance(raw_txt, str) else ""

        disk_msgs = data.get("session_messages")
        if isinstance(disk_msgs, dict) and isinstance(disk_msgs.get(session_name), list):
            self.session_messages[session_name] = list(disk_msgs[session_name])
        else:
            self.session_messages.setdefault(session_name, [])

        disk_ctx = data.get("session_ctx_used")
        if isinstance(disk_ctx, dict) and isinstance(disk_ctx.get(session_name), (int, float)):
            self.session_ctx_used[session_name] = int(disk_ctx[session_name])

        disk_skills = data.get("session_skills")
        if isinstance(disk_skills, dict) and isinstance(disk_skills.get(session_name), list):
            self.session_skills[session_name] = [str(p) for p in disk_skills[session_name] if isinstance(p, str)]

        disk_online = data.get("session_online")
        if isinstance(disk_online, dict) and session_name in disk_online:
            self.session_online[session_name] = bool(disk_online[session_name])
        else:
            self.session_online.pop(session_name, None)

        disk_images = data.get("session_images")
        if isinstance(disk_images, dict) and session_name in disk_images:
            self.session_images[session_name] = bool(disk_images[session_name])
        else:
            self.session_images.pop(session_name, None)

        disk_comfy_on = data.get("session_comfy_enabled")
        if isinstance(disk_comfy_on, dict) and session_name in disk_comfy_on:
            self.session_comfy_enabled[session_name] = bool(disk_comfy_on[session_name])
        else:
            self.session_comfy_enabled.pop(session_name, None)

        disk_comfy_cfg = data.get("session_comfy_settings")
        if isinstance(disk_comfy_cfg, dict) and isinstance(disk_comfy_cfg.get(session_name), dict):
            self.session_comfy_settings[session_name] = _sanitize_comfy_settings(disk_comfy_cfg[session_name])
        else:
            self.session_comfy_settings.pop(session_name, None)

        disk_ws = data.get("session_workspaces")
        if isinstance(disk_ws, dict) and isinstance(disk_ws.get(session_name), dict):
            self.session_workspaces[session_name] = _sanitize_workspace_config(disk_ws[session_name])
        else:
            self.session_workspaces.pop(session_name, None)

        disk_models = data.get("session_models")
        if isinstance(disk_models, dict) and isinstance(disk_models.get(session_name), str) and disk_models[session_name].strip():
            self.session_models[session_name] = disk_models[session_name]

        disk_apis = data.get("session_apis")
        if isinstance(disk_apis, dict) and isinstance(disk_apis.get(session_name), str) and disk_apis[session_name].strip():
            self.session_apis[session_name] = disk_apis[session_name].strip().rstrip("/")
        else:
            self.session_apis.pop(session_name, None)

        disk_phist = data.get("session_prompt_history")
        if isinstance(disk_phist, dict) and isinstance(disk_phist.get(session_name), list):
            self._session_prompt_history[session_name] = [
                str(x).strip() for x in disk_phist[session_name] if isinstance(x, str) and x.strip()
            ][-200:]
        else:
            self._session_prompt_history.pop(session_name, None)

        disk_drafts = data.get("session_drafts")
        if isinstance(disk_drafts, dict) and isinstance(disk_drafts.get(session_name), str) and disk_drafts[session_name]:
            self._session_drafts[session_name] = disk_drafts[session_name]
        else:
            self._session_drafts.pop(session_name, None)

        disk_mcfg = data.get("session_model_settings")
        if isinstance(disk_mcfg, dict) and isinstance(disk_mcfg.get(session_name), dict):
            self.session_model_settings[session_name] = _sanitize_session_model_settings_map(disk_mcfg[session_name])
        else:
            self.session_model_settings.pop(session_name, None)

        disk_comp = data.get("session_compress_info")
        if isinstance(disk_comp, dict) and isinstance(disk_comp.get(session_name), str) and disk_comp[session_name].strip():
            self.session_compress_info[session_name] = re.sub(r"^(?:⚡|\uf187)\s*", "\uf187  ", disk_comp[session_name])
        else:
            self.session_compress_info.pop(session_name, None)

    def _sync_sessions_from_disk_if_changed(self) -> bool:
        """Sync non-claimed sessions & newly created/deleted sessions if another window wrote config."""
        if not CONFIG_PATH.exists():
            return False
        try:
            mtime_ns = CONFIG_PATH.stat().st_mtime_ns
        except OSError:
            return False
        if mtime_ns == self._last_config_mtime_ns:
            return False
        data, mtime_ns = _read_config_disk_locked()
        if not data:
            return False
        self._last_config_mtime_ns = mtime_ns
        disk_sessions = data.get("sessions")
        if not isinstance(disk_sessions, dict) or not disk_sessions:
            return False

        owned = self._claimed_session
        old_keys = list(self.sessions.keys())
        rebuilt: dict[str, str] = {}
        for k, v in disk_sessions.items():
            if not isinstance(k, str):
                continue
            if k == owned and k in self.sessions:
                rebuilt[k] = self.sessions[k]
            else:
                rebuilt[k] = v.lstrip("\n") if isinstance(v, str) else ""
        if owned and owned in self.sessions and owned not in rebuilt:
            rebuilt[owned] = self.sessions[owned]
        if not rebuilt:
            return False
        self.sessions = rebuilt

        for attr, key in (
            ("session_messages", "session_messages"),
            ("session_ctx_used", "session_ctx_used"),
            ("session_skills", "session_skills"),
            ("session_online", "session_online"),
            ("session_images", "session_images"),
            ("session_comfy_enabled", "session_comfy_enabled"),
            ("session_comfy_settings", "session_comfy_settings"),
            ("session_workspaces", "session_workspaces"),
            ("session_models", "session_models"),
            ("session_apis", "session_apis"),
            ("session_model_settings", "session_model_settings"),
            ("session_compress_info", "session_compress_info"),
        ):
            disk_map = data.get(key)
            if not isinstance(disk_map, dict):
                continue
            local_map = getattr(self, attr)
            for k in list(rebuilt.keys()):
                if k == owned:
                    continue
                if k in disk_map:
                    val = disk_map[k]
                    if attr == "session_ctx_used" and isinstance(val, (int, float)):
                        local_map[k] = int(val)
                    elif attr in ("session_online", "session_images", "session_comfy_enabled"):
                        local_map[k] = bool(val)
                    elif attr == "session_comfy_settings" and isinstance(val, dict):
                        local_map[k] = _sanitize_comfy_settings(val)
                    elif attr == "session_workspaces" and isinstance(val, dict):
                        local_map[k] = _sanitize_workspace_config(val)
                    elif attr == "session_apis" and isinstance(val, str) and val.strip():
                        local_map[k] = val.strip().rstrip("/")
                    elif attr == "session_model_settings" and isinstance(val, dict):
                        local_map[k] = _sanitize_session_model_settings_map(val)
                    elif attr == "session_compress_info" and isinstance(val, str):
                        local_map[k] = re.sub(r"^(?:⚡|\uf187)\s*", "\uf187  ", val)
                    else:
                        local_map[k] = val
                else:
                    local_map.pop(k, None)
        return list(self.sessions.keys()) != old_keys

    def _start_presence_watcher(self) -> None:
        self.after(1500, self._poll_remote_locks)

    def _poll_remote_locks(self) -> None:
        try:
            new_locks = _scan_remote_session_locks()
            keys_changed = self._sync_sessions_from_disk_if_changed()
            if new_locks != self._remote_locks or keys_changed:
                self._remote_locks = new_locks
                if keys_changed:
                    self._refresh_session_list_items()
                else:
                    self._apply_active_session_tag(self.session_var.get())
        except Exception:
            pass
        self.after(1500, self._poll_remote_locks)

    def _save_config(self) -> None:
        """Atomically merge-write config under an exclusive flock so multiple windows never clobber each other."""
        try:
            with open(CONFIG_LOCK_PATH, "a+", encoding="utf-8") as lock_f:
                fcntl.flock(lock_f.fileno(), fcntl.LOCK_EX)
                try:
                    disk: dict[str, object] = {}
                    if CONFIG_PATH.exists():
                        try:
                            parsed = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
                            if isinstance(parsed, dict):
                                disk = parsed
                        except Exception:
                            disk = {}

                    d_sessions = dict(disk.get("sessions", {})) if isinstance(disk.get("sessions"), dict) else {}
                    d_msgs = dict(disk.get("session_messages", {})) if isinstance(disk.get("session_messages"), dict) else {}
                    d_ctx = dict(disk.get("session_ctx_used", {})) if isinstance(disk.get("session_ctx_used"), dict) else {}
                    d_skills = dict(disk.get("session_skills", {})) if isinstance(disk.get("session_skills"), dict) else {}
                    d_online = dict(disk.get("session_online", {})) if isinstance(disk.get("session_online"), dict) else {}
                    d_images = dict(disk.get("session_images", {})) if isinstance(disk.get("session_images"), dict) else {}
                    d_comfy_on = dict(disk.get("session_comfy_enabled", {})) if isinstance(disk.get("session_comfy_enabled"), dict) else {}
                    d_comfy_cfg = dict(disk.get("session_comfy_settings", {})) if isinstance(disk.get("session_comfy_settings"), dict) else {}
                    d_ws = dict(disk.get("session_workspaces", {})) if isinstance(disk.get("session_workspaces"), dict) else {}
                    d_models = dict(disk.get("session_models", {})) if isinstance(disk.get("session_models"), dict) else {}
                    d_apis = dict(disk.get("session_apis", {})) if isinstance(disk.get("session_apis"), dict) else {}
                    d_mcfg = dict(disk.get("session_model_settings", {})) if isinstance(disk.get("session_model_settings"), dict) else {}
                    d_comp = dict(disk.get("session_compress_info", {})) if isinstance(disk.get("session_compress_info"), dict) else {}
                    d_phist = dict(disk.get("session_prompt_history", {})) if isinstance(disk.get("session_prompt_history"), dict) else {}
                    d_drafts = dict(disk.get("session_drafts", {})) if isinstance(disk.get("session_drafts"), dict) else {}

                    # Apply explicit renames in order
                    for old_n, new_n in self._renamed_sessions:
                        if old_n in d_sessions and new_n not in d_sessions:
                            d_sessions = {(new_n if k == old_n else k): v for k, v in d_sessions.items()}
                        for dm in (d_msgs, d_ctx, d_skills, d_online, d_images, d_comfy_on, d_comfy_cfg, d_ws, d_models, d_apis, d_mcfg, d_comp, d_phist, d_drafts):
                            if old_n in dm:
                                dm[new_n] = dm.pop(old_n)

                    # Apply explicit deletions
                    for del_n in self._deleted_sessions:
                        for dm in (d_sessions, d_msgs, d_ctx, d_skills, d_online, d_images, d_comfy_on, d_comfy_cfg, d_ws, d_models, d_apis, d_mcfg, d_comp, d_phist, d_drafts):
                            dm.pop(del_n, None)

                    # Write only sessions owned/mutated by this window (or all on first save)
                    owned = set(self._dirty_sessions)
                    if self._claimed_session and self._claimed_session in self.sessions:
                        owned.add(self._claimed_session)
                    if not d_sessions:
                        owned.update(self.sessions.keys())

                    # First-time migration: persist seeded session_model_settings for legacy sessions if missing on disk
                    if not d_mcfg and self.session_model_settings:
                        for s_mig, cfg_mig in self.session_model_settings.items():
                            if s_mig in d_sessions and s_mig not in d_mcfg:
                                d_mcfg[s_mig] = copy.deepcopy(cfg_mig)

                    for s in owned:
                        if s not in self.sessions:
                            continue
                        d_sessions[s] = self.sessions[s]
                        if s in self.session_messages:
                            d_msgs[s] = self.session_messages[s]
                        if s in self.session_ctx_used:
                            d_ctx[s] = self.session_ctx_used[s]
                        if s in self.session_skills:
                            d_skills[s] = self.session_skills[s]
                        if s in self.session_online:
                            d_online[s] = bool(self.session_online[s])
                        else:
                            d_online.pop(s, None)
                        if s in self.session_images:
                            d_images[s] = bool(self.session_images[s])
                        else:
                            d_images.pop(s, None)
                        if s in self.session_comfy_enabled:
                            d_comfy_on[s] = bool(self.session_comfy_enabled[s])
                        else:
                            d_comfy_on.pop(s, None)
                        if s in self.session_comfy_settings:
                            d_comfy_cfg[s] = copy.deepcopy(self.session_comfy_settings[s])
                        else:
                            d_comfy_cfg.pop(s, None)
                        if s in self.session_workspaces:
                            d_ws[s] = copy.deepcopy(self.session_workspaces[s])
                        else:
                            d_ws.pop(s, None)
                        if s in self.session_models:
                            d_models[s] = self.session_models[s]
                        if s in self.session_apis:
                            d_apis[s] = self.session_apis[s]
                        else:
                            d_apis.pop(s, None)
                        if s in self.session_model_settings:
                            d_mcfg[s] = copy.deepcopy(self.session_model_settings[s])
                        else:
                            d_mcfg.pop(s, None)
                        if s in self.session_compress_info:
                            d_comp[s] = self.session_compress_info[s]
                        else:
                            d_comp.pop(s, None)
                        if s in self._session_prompt_history and self._session_prompt_history[s]:
                            d_phist[s] = list(self._session_prompt_history[s][-200:])
                        if s in self._session_drafts and self._session_drafts[s]:
                            d_drafts[s] = self._session_drafts[s]
                        else:
                            d_drafts.pop(s, None)

                    # Apply explicit ordering changes while preserving any sessions added by other windows
                    if self._order_dirty:
                        ordered: dict[str, object] = {}
                        for k in self.sessions:
                            if k in d_sessions:
                                ordered[k] = d_sessions[k]
                        for k, v in d_sessions.items():
                            if k not in ordered:
                                ordered[k] = v
                        d_sessions = ordered

                    payload = {
                        "api_base": self._default_api_base,
                        "sessions": d_sessions,
                        "session_messages": d_msgs,
                        "session_ctx_used": d_ctx,
                        "session_skills": d_skills,
                        "session_online": d_online,
                        "session_images": d_images,
                        "session_comfy_enabled": d_comfy_on,
                        "session_comfy_settings": d_comfy_cfg,
                        "session_workspaces": d_ws,
                        "comfy_url": self._comfy_default_url,
                        "comfy_output_dir": self._comfy_output_dir,
                        "comfy_thumb_px": self._comfy_thumb_px,
                        "session_models": d_models,
                        "session_apis": d_apis,
                        "session_model_settings": d_mcfg,
                        "session_compress_info": d_comp,
                        "session_prompt_history": d_phist,
                        "session_drafts": d_drafts,
                        "active_session": self.session_var.get() or disk.get("active_session", ""),
                        "theme": self._theme,
                        "follow_omarchy_theme": self._follow_omarchy_theme,
                        "font_size": self._font_size,
                        "ui_scaling": self._ui_scaling,
                        "pane_positions": self._pane_positions,
                        "sidebar_collapsed": self._sidebar_collapsed,
                        "ctx_override": self._ctx_override,
                        "temp_override": self._temp_override,
                        "repeat_penalty_override": self._repeat_penalty_override,
                        "auto_compress": self.auto_compress_var.get(),
                        "collapse_thinking": self.collapse_thinking_var.get(),
                        "thinking_enabled": self.thinking_var.get(),
                        "vim_mode_enabled": self.vim_mode_var.get(),
                        "spellcheck_enabled": self.spellcheck_var.get(),
                        "cursor_blink": self.cursor_blink_var.get(),
                    }
                    tmp_path = CONFIG_PATH.with_name(f".ollama_gui.json.tmp.{_MY_PID}")
                    tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
                    os.replace(tmp_path, CONFIG_PATH)
                    self._last_config_mtime_ns = CONFIG_PATH.stat().st_mtime_ns
                    self._dirty_sessions.clear()
                    self._deleted_sessions.clear()
                    self._renamed_sessions.clear()
                    self._order_dirty = False
                finally:
                    fcntl.flock(lock_f.fileno(), fcntl.LOCK_UN)
        except Exception:
            # Avoid crashing on save failure; best effort.
            pass

    def _selected_session_name(self) -> str:
        sel = self.session_list.selection()
        if sel and sel[0] in self._iid_to_session:
            return self._iid_to_session[sel[0]]
        return self.session_var.get()

    def _apply_active_session_tag(self, active_name: str) -> None:
        self._reordering = True
        try:
            selected_iid: str | None = None
            for iid in self.session_list.get_children():
                name = self._iid_to_session.get(iid, "")
                is_remote = name in self._remote_locks
                display = f"\uf023  {name}" if is_remote else name
                if name and name == active_name:
                    self.session_list.item(iid, text=display, tags=("active_session",))
                    selected_iid = iid
                elif is_remote:
                    self.session_list.item(iid, text=display, tags=("remote_locked",))
                else:
                    self.session_list.item(iid, text=display, tags=())
            if selected_iid is not None:
                self.session_list.selection_set(selected_iid)
                self.session_list.focus(selected_iid)
                self.session_list.see(selected_iid)
            else:
                self.session_list.selection_remove(self.session_list.selection())
        finally:
            self._reordering = False
        self._sync_session_combo(active_name)

    def _sync_session_combo(self, active_name: str) -> None:
        if not hasattr(self, "session_combo"):
            return
        display_items: list[str] = []
        mapping: dict[str, str] = {}
        for name in self.sessions:
            display = f"\uf023  {name}" if name in self._remote_locks else name
            display_items.append(display)
            mapping[display] = name
        self._session_display_to_name = mapping
        self.session_combo.set_values(display_items)
        self.session_combo_var.set(active_name if active_name else "")

    def _on_session_combo_selected(self, chosen_display: str = "") -> None:
        raw = chosen_display or self.session_combo_var.get()
        target = self._session_display_to_name.get(raw, raw)
        if target not in self.sessions and raw.startswith("\uf023  "):
            stripped = raw[len("\uf023  "):]
            if stripped in self.sessions:
                target = stripped
        current = self.session_var.get()
        if not target or target not in self.sessions or target == current:
            self.session_combo_var.set(current)
            return

        # Fresh-check live presence so remotely locked sessions open the decision modal
        self._remote_locks = _scan_remote_session_locks()
        if target in self._remote_locks:
            self.session_combo_var.set(current)
            self._apply_active_session_tag(current)
            self._open_locked_session_dialog(target, on_startup=False)
            return

        self._switch_to_session(target, forced=False)
        self.prompt_text.focus_set()

    def _refresh_session_list_items(self) -> None:
        """Rebuild sidebar Treeview rows without reloading the active transcript."""
        self._reordering = True
        try:
            for iid in self.session_list.get_children():
                self.session_list.delete(iid)
            self._iid_to_session.clear()
            for name in self.sessions:
                display = f"\uf023  {name}" if name in self._remote_locks else name
                iid = self.session_list.insert("", "end", text=display)
                self._iid_to_session[iid] = name
        finally:
            self._reordering = False
        self._apply_active_session_tag(self.session_var.get())

    def _populate_sessions(self) -> None:
        self._reordering = True
        try:
            for iid in self.session_list.get_children():
                self.session_list.delete(iid)
            self._iid_to_session.clear()
            for name in self.sessions:
                display = f"\uf023  {name}" if name in self._remote_locks else name
                iid = self.session_list.insert("", "end", text=display)
                self._iid_to_session[iid] = name
            target = self.session_var.get()
            if target and target not in self.sessions:
                target = next(iter(self.sessions.keys()))
                self.session_var.set(target)
        finally:
            self._reordering = False
        self._apply_active_session_tag(target)
        if target:
            self._load_session_text(target)
        else:
            self._render_markdown("", scroll_to_end=False)
            self._update_ctx_display()
            self._update_skills_button()

    def _switch_to_session(self, target: str, forced: bool = False) -> None:
        """Reload target from disk, claim it in presence, render, and highlight."""
        prev_session = self.session_var.get()
        if prev_session and prev_session != target:
            if self._editing_workspace_file is not None:
                if not self._close_workspace_file_editor(force=False, announce=False):
                    return
            if self._pending_edit_turn is not None:
                self._cancel_edit_turn(restore_draft=True, announce=False)
            self._stash_session_draft(prev_session)
        self._close_history_popup()
        self._close_slash_popup()
        self._close_ac_popup()
        prev_api = self.api_base
        self._reload_session_from_disk(target)
        self._claim_session(target)
        self.session_var.set(target)
        self._apply_active_session_tag(target)
        self._load_session_text(target)
        self._save_config()
        if forced:
            pids = ", ".join(str(p) for p in self._remote_locks.get(target, []))
            suffix = f" (also open in PID {pids})" if pids else ""
            self.status_var.set(f"\uf09c  Forced open '{target}'{suffix}")
        elif self.api_base == prev_api and not self._busy:
            self.status_var.set(f"Switched to '{target}' — saved")

    def _on_session_selected(self, _: object) -> None:
        if self._reordering:
            return
        sel = self.session_list.selection()
        if not sel:
            return
        new_session = self._iid_to_session.get(sel[0], "")
        if not new_session or new_session == self.session_var.get():
            return

        # Fresh-check live presence right on click so we never miss another window's lock
        self._remote_locks = _scan_remote_session_locks()
        if new_session in self._remote_locks:
            # Snap visual selection back to our current session before opening the decision modal
            self._apply_active_session_tag(self.session_var.get())
            self._open_locked_session_dialog(new_session, on_startup=False)
            return

        self._switch_to_session(new_session, forced=False)

    def _move_session(self, from_idx: int, to_idx: int, save: bool = True) -> bool:
        keys = list(self.sessions.keys())
        if not (0 <= from_idx < len(keys)) or not (0 <= to_idx < len(keys)) or from_idx == to_idx:
            return False

        moved_name = keys.pop(from_idx)
        keys.insert(to_idx, moved_name)
        self.sessions = {k: self.sessions[k] for k in keys}
        self._order_dirty = True

        self._refresh_session_list_items()

        if save:
            self._save_config()
            if to_idx == 0:
                self.status_var.set(f"Default session set to '{moved_name}' — saved")
            else:
                self.status_var.set(f"Moved '{moved_name}' — saved")
        return True

    def _move_selected_session(self, delta: int) -> str:
        name = self._selected_session_name()
        keys = list(self.sessions.keys())
        if name not in keys:
            return "break"
        idx = keys.index(name)
        self._move_session(idx, idx + delta, save=True)
        return "break"

    def _on_session_drag_start(self, event: tk.Event) -> None:
        children = self.session_list.get_children()
        if len(children) <= 1:
            self._drag_start_idx = None
            return
        row_id = self.session_list.identify_row(event.y)
        if not row_id or row_id not in children:
            self._drag_start_idx = None
            return
        row_name = self._iid_to_session.get(row_id, "")
        if row_name in self._remote_locks and row_name != self.session_var.get():
            self._drag_start_idx = None
            return
        self._drag_start_idx = children.index(row_id)
        self._drag_changed = False

    def _on_session_drag_motion(self, event: tk.Event) -> None:
        if self._drag_start_idx is None:
            return
        children = self.session_list.get_children()
        row_id = self.session_list.identify_row(event.y)
        if not row_id or row_id not in children:
            return
        target_idx = children.index(row_id)
        if target_idx != self._drag_start_idx:
            if self._move_session(self._drag_start_idx, target_idx, save=False):
                self._drag_start_idx = target_idx
                self._drag_changed = True

    def _on_session_drag_end(self, _event: tk.Event) -> None:
        if self._drag_changed and self._drag_start_idx is not None:
            self._save_config()
            name = self.session_var.get()
            if self._drag_start_idx == 0:
                self.status_var.set(f"Default session set to '{name}' — saved")
            else:
                self.status_var.set(f"Moved '{name}' — saved")
        self._drag_start_idx = None
        self._drag_changed = False

    def _load_session_text(self, session_name: str) -> None:
        self.auto_search_var.set(bool(self.session_online.get(session_name, False)))
        self.images_var.set(bool(self.session_images.get(session_name, True)))
        self.comfy_var.set(bool(self.session_comfy_enabled.get(session_name, False)))
        self._ws_doc_show_diff = False
        self._update_online_controls()
        self._update_workspace_button()
        if self._is_ws_doc_pane_visible():
            self._render_ws_doc_pane(scroll_top=True)
        self._layout_body(force=True)

        content = self.sessions.get(session_name, "").lstrip("\n")
        self._output_autoscroll = True
        self._render_markdown(content, scroll_to_end=True)
        self.after_idle(lambda: self._scroll_output_to_bottom(focus_prompt=False))

        target_api = self._session_api_base(session_name)
        api_changed = target_api != self.api_base
        saved_model = self._session_model_for_api(session_name, target_api)
        if api_changed:
            self.api_base = target_api
            self.api_var.set(target_api)
            self._available_models = []
            self._model_info_cache.clear()
            self._model_serving_ctx = 0
            self._model_max_ctx = 0
            self._model_default_temp = None
            self._model_default_rep = None
            self._gpu_pct = None
            self.gpu_var.set("GPU --")
            self._gpu_tooltip_text = "No model loaded in Ollama"
            self._update_gpu_label_style()
            self.model_combo.set_values([])
            self.model_var.set(saved_model)
            self._apply_model_settings(session_name, target_api, saved_model)
        else:
            if self.api_var.get().strip().rstrip("/") != self.api_base:
                self.api_var.set(self.api_base)
            model_changed = False
            if saved_model and (not self._available_models or saved_model in self._available_models):
                if self.model_var.get().strip() != saved_model:
                    self.model_var.set(saved_model)
                    model_changed = True
            active_model = self.model_var.get().strip()
            if model_changed and active_model not in self._model_info_cache:
                self._model_serving_ctx = 0
                self._model_max_ctx = 0
                self._model_default_temp = None
                self._model_default_rep = None
            self._apply_model_settings(session_name, target_api, active_model)
            if model_changed and active_model:
                self._fetch_model_info(active_model)

        saved_comp = self.session_compress_info.get(session_name, "")
        if api_changed:
            self._refresh_models()
            self._trigger_ps_poll()
        elif saved_comp and not self._busy:
            self.status_var.set(saved_comp)
        self._update_ctx_display()
        self._update_skills_button()
        self._restore_session_draft(session_name)

    def _new_session(self) -> None:
        name = simpledialog.askstring("New Session", "Name for the session:", parent=self)
        if not name:
            return
        if name in self.sessions:
            messagebox.showinfo("Exists", "A session with that name already exists.")
            return
        self.sessions[name] = ""
        self.session_messages[name] = []
        self.session_ctx_used[name] = 0
        self.session_skills[name] = []
        self.session_online[name] = False
        self.session_images[name] = True
        self.session_comfy_enabled[name] = False
        cur_model = self.model_var.get().strip()
        if cur_model:
            self.session_models[name] = cur_model
            self.session_model_settings[name] = {
                self.api_base: {
                    "_selected_model": cur_model,
                    "models": {
                        cur_model: {
                            "ctx_override": self._ctx_override,
                            "temp_override": self._temp_override,
                            "repeat_penalty_override": self._repeat_penalty_override,
                            "thinking_enabled": bool(self.thinking_var.get()),
                        }
                    },
                }
            }
        self.session_apis[name] = self.api_base
        self._dirty_sessions.add(name)
        self._order_dirty = True
        self._claim_session(name)
        self.session_var.set(name)
        self._populate_sessions()
        self._save_config()
        self.status_var.set(f"Created session '{name}' — saved")

    def _unique_copy_name(self, source: str) -> str:
        default_name = f"{source} (copy)"
        suffix = 2
        while default_name in self.sessions:
            default_name = f"{source} (copy {suffix})"
            suffix += 1
        return default_name

    def _create_session_copy(self, source: str, new_name: str, keep_history: bool) -> None:
        """Create a Fork (with auto-compress) or Fresh copy of source and switch to it."""
        self._reload_session_from_disk(source)

        rebuilt: dict[str, str] = {}
        for k, v in self.sessions.items():
            rebuilt[k] = v
            if k == source:
                rebuilt[new_name] = v if keep_history else ""
        if new_name not in rebuilt:
            rebuilt[new_name] = self.sessions.get(source, "") if keep_history else ""
        self.sessions = rebuilt

        if keep_history:
            self.session_messages[new_name] = [dict(m) for m in self.session_messages.get(source, [])]
            self.session_ctx_used[new_name] = int(self.session_ctx_used.get(source, 0))
            if source in self.session_compress_info:
                self.session_compress_info[new_name] = self.session_compress_info[source]
        else:
            self.session_messages[new_name] = []
            self.session_ctx_used[new_name] = 0
            self.session_compress_info.pop(new_name, None)

        self.session_skills[new_name] = list(self.session_skills.get(source, []))
        self.session_online[new_name] = bool(self.session_online.get(source, False))
        self.session_images[new_name] = bool(self.session_images.get(source, True))
        self.session_comfy_enabled[new_name] = bool(self.session_comfy_enabled.get(source, False))
        if source in self.session_comfy_settings:
            self.session_comfy_settings[new_name] = copy.deepcopy(self.session_comfy_settings[source])
        if source in self.session_workspaces:
            self.session_workspaces[new_name] = copy.deepcopy(self.session_workspaces[source])
        src_api = self._session_api_base(source)
        src_model = self._session_model_for_api(source, src_api) or self.model_var.get().strip()
        if src_model:
            self.session_models[new_name] = src_model
        self.session_apis[new_name] = src_api
        if source in self.session_model_settings:
            self.session_model_settings[new_name] = copy.deepcopy(self.session_model_settings[source])
        elif src_model:
            self.session_model_settings[new_name] = {
                src_api: {
                    "_selected_model": src_model,
                    "models": {src_model: self._get_model_settings(source, src_api, src_model)},
                }
            }

        self._dirty_sessions.add(new_name)
        self._order_dirty = True
        self._claim_session(new_name)
        self.session_var.set(new_name)
        self._populate_sessions()
        self._save_config()

        if keep_history:
            fork_history = list(self.session_messages.get(new_name, []))
            fork_model = self.session_models.get(new_name, self.model_var.get().strip())
            if len(fork_history) >= 2 and fork_model and not self._busy:
                self._start_background_compact(new_name, fork_model, fork_history, reason="fork")
                self.status_var.set(f"\uf126  Forked '{source}' → '{new_name}' (saved) — compressing context...")
            else:
                self.status_var.set(f"\uf126  Forked '{source}' → '{new_name}' — saved")
        else:
            self.status_var.set(f"\uf06c  Fresh copy '{new_name}' created — saved")

    def _open_locked_session_dialog(self, target_session: str, on_startup: bool = False) -> None:
        """Decision modal when a session is already open in another live ollama-gui window."""
        if self._lock_dialog_open:
            return
        self._lock_dialog_open = True
        ThemedDropdown.close_any()
        self._close_slash_popup()
        self._close_ac_popup()
        self._close_history_popup()
        self._close_prompt_context_menu()
        self._hide_tooltip()

        self._sync_sessions_from_disk_if_changed()
        self._remote_locks = _scan_remote_session_locks()
        pids = self._remote_locks.get(target_session, [])
        if not pids:
            self._lock_dialog_open = False
            self._switch_to_session(target_session, forced=False)
            return

        pid_text = ", ".join(str(p) for p in pids)
        available = [s for s in self.sessions if s not in self._remote_locks and s != self._claimed_session]

        bg = self._theme["bg"]
        panel = self._theme["panel"]
        text = self._theme["text"]
        accent = self._theme["accent"]
        muted = self._theme["muted"]
        warn = self._computed_colors["warn"]
        border = self._computed_colors["border_subtle"]
        ui_sz = self._font_size
        small_sz = max(MIN_FONT_SIZE, ui_sz - 1)

        win = tk.Toplevel(self)
        win.title("Session Already Open")
        win.configure(bg=bg)
        win.resizable(False, False)
        win.transient(self)

        def _dismiss(close_app: bool = False) -> None:
            ThemedDropdown.close_any()
            self._lock_dialog_open = False
            try:
                win.destroy()
            except Exception:
                pass
            if close_app:
                self._on_close()

        # Header
        tk.Label(
            win,
            text=f"\uf023  '{target_session}' is open in another window",
            bg=bg,
            fg=warn,
            font=("sans-serif", ui_sz + 1, "bold"),
        ).pack(anchor="w", padx=18, pady=(14, 4))

        tk.Label(
            win,
            text=f"Currently active in PID {pid_text}. Choose how you'd like to continue:",
            bg=bg,
            fg=muted,
            justify="left",
            font=("sans-serif", small_sz),
        ).pack(anchor="w", padx=18, pady=(0, 12))

        # Card 1: Switch to an existing unlocked session
        pick_card = tk.Frame(win, bg=panel, highlightthickness=1, highlightbackground=border)
        pick_card.pack(fill="x", padx=18, pady=(0, 10))
        tk.Label(
            pick_card,
            text="Switch to an available session",
            bg=panel,
            fg=text,
            font=("sans-serif", small_sz, "bold"),
        ).pack(anchor="w", padx=12, pady=(10, 6))

        switch_btn: ttk.Button | None = None
        if available:
            pick_row = tk.Frame(pick_card, bg=panel)
            pick_row.pack(fill="x", padx=12, pady=(0, 10))
            pick_var = tk.StringVar(value=available[0])

            def _do_switch() -> None:
                chosen = pick_var.get().strip()
                if not chosen or chosen not in self.sessions:
                    return
                _dismiss(close_app=False)
                self._switch_to_session(chosen, forced=False)

            avail_dd = ThemedDropdown(
                pick_row,
                textvariable=pick_var,
                values=available,
                readonly=True,
                width=24,
                font=self._fonts["ui"],
                theme=self._theme,
                computed=self._computed_colors,
                max_visible=8,
                min_popup_width=240,
            )
            avail_dd.pack(side="left", fill="x", expand=True, padx=(0, 10))
            switch_btn = ttk.Button(
                pick_row,
                text="\uf061  Open",
                command=_do_switch,
                style="AccentOutline.TButton",
            )
            switch_btn.pack(side="right")
        else:
            tk.Label(
                pick_card,
                text="All existing sessions are currently open in other windows.",
                bg=panel,
                fg=muted,
                font=("sans-serif", small_sz),
            ).pack(anchor="w", padx=12, pady=(0, 10))

        # Card 2: Branch from the locked session (Fork / Fresh)
        branch_card = tk.Frame(win, bg=panel, highlightthickness=1, highlightbackground=border)
        branch_card.pack(fill="x", padx=18, pady=(0, 12))
        tk.Label(
            branch_card,
            text=f"Or branch from '{target_session}'",
            bg=panel,
            fg=text,
            font=("sans-serif", small_sz, "bold"),
        ).pack(anchor="w", padx=12, pady=(10, 2))
        tk.Label(
            branch_card,
            text="Fork compresses & carries over history; Fresh starts empty (both keep model & skills).",
            bg=panel,
            fg=muted,
            justify="left",
            font=("sans-serif", max(MIN_FONT_SIZE, small_sz - 1)),
        ).pack(anchor="w", padx=12, pady=(0, 8))

        name_var = tk.StringVar(value=self._unique_copy_name(target_session))
        name_row = tk.Frame(branch_card, bg=panel)
        name_row.pack(fill="x", padx=12, pady=(0, 6))
        tk.Label(
            name_row,
            text="Name:",
            bg=panel,
            fg=text,
            font=("sans-serif", small_sz),
        ).pack(side="left", padx=(0, 8))
        name_entry = tk.Entry(
            name_row,
            textvariable=name_var,
            bg=bg,
            fg=text,
            insertbackground=accent,
            selectbackground=accent,
            selectforeground=self._computed_colors["accent_fg"],
            relief="flat",
            highlightthickness=1,
            highlightbackground=border,
            highlightcolor=accent,
            font=self._fonts["ui"],
            width=30,
        )
        name_entry.pack(side="left", fill="x", expand=True, ipady=4)

        err_var = tk.StringVar(value="")
        tk.Label(
            branch_card,
            textvariable=err_var,
            bg=panel,
            fg=self._computed_colors["danger"],
            font=("sans-serif", max(MIN_FONT_SIZE, small_sz - 1)),
        ).pack(anchor="w", padx=12, pady=(0, 2))

        def _do_branch(keep_history: bool) -> None:
            new_name = name_var.get().strip()
            if not new_name:
                err_var.set("Please enter a session name.")
                name_entry.focus_set()
                return
            if new_name in self.sessions:
                err_var.set("A session with that name already exists.")
                name_entry.focus_set()
                name_entry.select_range(0, "end")
                return
            _dismiss(close_app=False)
            self._create_session_copy(target_session, new_name, keep_history=keep_history)

        branch_btns = tk.Frame(branch_card, bg=panel)
        branch_btns.pack(fill="x", padx=12, pady=(2, 10))
        fork_btn = ttk.Button(
            branch_btns,
            text="\uf126  Fork",
            command=lambda: _do_branch(keep_history=True),
            style="Accent.TButton",
        )
        fork_btn.pack(side="right")
        fresh_btn = ttk.Button(
            branch_btns,
            text="\uf06c  Fresh",
            command=lambda: _do_branch(keep_history=False),
            style="Success.TButton",
        )
        fresh_btn.pack(side="right", padx=(0, 8))

        # Bottom footer: Close / Cancel (left, default focus) | Force (right, red danger)
        def _do_force() -> None:
            _dismiss(close_app=False)
            self._switch_to_session(target_session, forced=True)

        footer = tk.Frame(win, bg=bg)
        footer.pack(fill="x", padx=18, pady=(2, 16))
        cancel_label = "\uf00d  Close" if on_startup else "\uf00d  Cancel"
        cancel_btn = ttk.Button(
            footer,
            text=cancel_label,
            command=lambda: _dismiss(close_app=on_startup),
            style="Secondary.TButton",
        )
        cancel_btn.pack(side="left")
        force_btn = ttk.Button(
            footer,
            text="\uf09c  Force",
            command=_do_force,
            style="Danger.TButton",
        )
        force_btn.pack(side="right")
        self._attach_tooltip(
            force_btn,
            "Open this session anyway alongside the other window (concurrent edits may conflict)",
        )

        def _on_escape(_e: tk.Event) -> str:
            if ThemedDropdown.close_any():
                return "break"
            _dismiss(close_app=on_startup)
            return "break"

        def _on_return(_e: tk.Event) -> str:
            focused = win.focus_get()
            if focused is cancel_btn:
                _dismiss(close_app=on_startup)
            elif focused is force_btn:
                _do_force()
            elif focused is fork_btn:
                _do_branch(keep_history=True)
            elif focused is fresh_btn:
                _do_branch(keep_history=False)
            elif switch_btn is not None and focused is switch_btn:
                switch_btn.invoke()
            return "break"

        win.protocol("WM_DELETE_WINDOW", lambda: _dismiss(close_app=on_startup))
        win.bind("<Escape>", _on_escape)
        win.bind("<Return>", _on_return)

        win.update_idletasks()
        px = self.winfo_rootx() + max(20, (self.winfo_width() - win.winfo_reqwidth()) // 2)
        py = self.winfo_rooty() + max(20, (self.winfo_height() - win.winfo_reqheight()) // 2)
        win.geometry(f"+{px}+{py}")
        win.grab_set()
        cancel_btn.focus_set()
        win.after_idle(cancel_btn.focus_set)

    def _duplicate_session(self) -> None:
        ThemedDropdown.close_any()
        self._close_slash_popup()
        self._close_ac_popup()
        self._close_history_popup()
        self._close_prompt_context_menu()
        self._hide_tooltip()
        source = self._selected_session_name()
        if not source or source not in self.sessions:
            return

        default_name = f"{source} (copy)"
        suffix = 2
        while default_name in self.sessions:
            default_name = f"{source} (copy {suffix})"
            suffix += 1

        bg = self._theme["bg"]
        panel = self._theme["panel"]
        text = self._theme["text"]
        accent = self._theme["accent"]
        muted = self._theme["muted"]
        ui_sz = self._font_size
        small_sz = max(MIN_FONT_SIZE, ui_sz - 1)

        win = tk.Toplevel(self)
        win.title("Duplicate Session")
        win.configure(bg=bg)
        win.resizable(False, False)
        win.transient(self)

        tk.Label(
            win,
            text=f"Duplicate '{source}'",
            bg=bg,
            fg=accent,
            font=("sans-serif", ui_sz + 1, "bold"),
        ).pack(anchor="w", padx=16, pady=(14, 4))

        tk.Label(
            win,
            text="Carry over & compress conversation history (Fork) or start empty (Fresh).\nBoth options keep the current model and attached skills.",
            bg=bg,
            fg=muted,
            justify="left",
            font=("sans-serif", small_sz),
        ).pack(anchor="w", padx=16, pady=(0, 10))

        name_var = tk.StringVar(value=default_name)
        name_row = tk.Frame(win, bg=bg)
        name_row.pack(fill="x", padx=16, pady=(0, 14))
        tk.Label(
            name_row,
            text="Name:",
            bg=bg,
            fg=text,
            font=("sans-serif", ui_sz),
        ).pack(side="left", padx=(0, 8))
        name_entry = tk.Entry(
            name_row,
            textvariable=name_var,
            bg=panel,
            fg=text,
            insertbackground=accent,
            selectbackground=accent,
            selectforeground=self._computed_colors["accent_fg"],
            relief="flat",
            highlightthickness=1,
            highlightbackground=self._computed_colors["border_subtle"],
            highlightcolor=accent,
            font=self._fonts["ui"],
            width=30,
        )
        name_entry.pack(side="left", fill="x", expand=True, ipady=4)

        err_var = tk.StringVar(value="")
        err_lbl = tk.Label(
            win,
            textvariable=err_var,
            bg=bg,
            fg=self._computed_colors["danger"],
            font=("sans-serif", small_sz),
        )
        err_lbl.pack(anchor="w", padx=16, pady=(0, 4))

        def _commit(keep_history: bool) -> None:
            new_name = name_var.get().strip()
            if not new_name:
                err_var.set("Please enter a session name.")
                name_entry.focus_set()
                return
            if new_name in self.sessions:
                err_var.set("A session with that name already exists.")
                name_entry.focus_set()
                name_entry.select_range(0, "end")
                return
            win.destroy()
            self._create_session_copy(source, new_name, keep_history=keep_history)

        btn_row = tk.Frame(win, bg=bg)
        btn_row.pack(fill="x", padx=16, pady=(4, 14))
        cancel_btn = ttk.Button(
            btn_row,
            text="\uf00d  Cancel",
            command=win.destroy,
            style="Secondary.TButton",
        )
        cancel_btn.pack(side="left")
        fork_btn = ttk.Button(
            btn_row,
            text="\uf126  Fork",
            command=lambda: _commit(keep_history=True),
            style="Accent.TButton",
        )
        fork_btn.pack(side="right")
        fresh_btn = ttk.Button(
            btn_row,
            text="\uf06c  Fresh",
            command=lambda: _commit(keep_history=False),
            style="Success.TButton",
        )
        fresh_btn.pack(side="right", padx=(0, 8))

        def _on_return(_e: tk.Event) -> str:
            focused = win.focus_get()
            if focused is fork_btn:
                _commit(keep_history=True)
            elif focused is fresh_btn:
                _commit(keep_history=False)
            elif focused is cancel_btn:
                win.destroy()
            return "break"

        win.bind("<Return>", _on_return)
        win.bind("<Escape>", lambda _e: win.destroy())

        win.update_idletasks()
        px = self.winfo_rootx() + max(20, (self.winfo_width() - win.winfo_reqwidth()) // 2)
        py = self.winfo_rooty() + max(20, (self.winfo_height() - win.winfo_reqheight()) // 2)
        win.geometry(f"+{px}+{py}")
        win.grab_set()
        cancel_btn.focus_set()
        win.after_idle(cancel_btn.focus_set)

    def _on_session_double_click(self, _event: tk.Event) -> str:
        self._drag_start_idx = None
        self._drag_changed = False
        self._rename_session()
        return "break"

    def _rename_session(self) -> str:
        current = self._selected_session_name()
        if not current or current not in self.sessions:
            return "break"
        self._remote_locks = _scan_remote_session_locks()
        if current in self._remote_locks:
            self.status_var.set(f"\uf023  Cannot rename '{current}' — open in another window")
            return "break"

        new_name = simpledialog.askstring(
            "Rename Session",
            f"New name for '{current}':",
            initialvalue=current,
            parent=self,
        )
        if not new_name:
            return "break"
        new_name = new_name.strip()
        if not new_name or new_name == current:
            return "break"
        if new_name in self.sessions:
            messagebox.showinfo("Exists", "A session with that name already exists.")
            return "break"

        # Preserve exact session position when renaming in place
        self.sessions = {
            (new_name if k == current else k): v for k, v in self.sessions.items()
        }
        if current in self.session_messages:
            self.session_messages[new_name] = self.session_messages.pop(current)
        if current in self.session_ctx_used:
            self.session_ctx_used[new_name] = self.session_ctx_used.pop(current)
        if current in self.session_skills:
            self.session_skills[new_name] = self.session_skills.pop(current)
        if current in self.session_online:
            self.session_online[new_name] = self.session_online.pop(current)
        if current in self.session_images:
            self.session_images[new_name] = self.session_images.pop(current)
        if current in self.session_comfy_enabled:
            self.session_comfy_enabled[new_name] = self.session_comfy_enabled.pop(current)
        if current in self.session_comfy_settings:
            self.session_comfy_settings[new_name] = self.session_comfy_settings.pop(current)
        if current in self.session_workspaces:
            self.session_workspaces[new_name] = self.session_workspaces.pop(current)
        if self._editing_workspace_file is not None and self._editing_workspace_file.get("session") == current:
            self._editing_workspace_file["session"] = new_name
        if current in self.session_models:
            self.session_models[new_name] = self.session_models.pop(current)
        if current in self.session_apis:
            self.session_apis[new_name] = self.session_apis.pop(current)
        if current in self.session_model_settings:
            self.session_model_settings[new_name] = self.session_model_settings.pop(current)
        if current in self.session_compress_info:
            self.session_compress_info[new_name] = self.session_compress_info.pop(current)
        if getattr(self, "_active_gen_session", None) == current:
            self._active_gen_session = new_name

        self._renamed_sessions.append((current, new_name))
        self._dirty_sessions.add(new_name)
        if self._claimed_session == current:
            self._claim_session(new_name)
        self.session_var.set(new_name)
        self._populate_sessions()
        self._save_config()
        self.status_var.set(f"Renamed '{current}' → '{new_name}' — saved")
        return "break"

    def _delete_session(self) -> None:
        ThemedDropdown.close_any()
        self._close_slash_popup()
        self._close_ac_popup()
        self._close_history_popup()
        self._close_prompt_context_menu()
        self._hide_tooltip()
        if len(self.sessions) <= 1:
            messagebox.showinfo("Keep at least one", "You must have at least one session.")
            return
        name = self._selected_session_name()
        if not name or name not in self.sessions:
            return
        self._remote_locks = _scan_remote_session_locks()
        if name in self._remote_locks:
            self.status_var.set(f"\uf023  Cannot delete '{name}' — open in another window")
            return

        bg = self._theme["bg"]
        text = self._theme["text"]
        muted = self._theme["muted"]
        warn = self._computed_colors["warn"]
        ui_sz = self._font_size
        small_sz = max(MIN_FONT_SIZE, ui_sz - 1)

        msg_count = len(self.session_messages.get(name, []))
        ctx_tok = int(self.session_ctx_used.get(name, 0))
        has_text = bool(self.sessions.get(name, "").strip())
        if msg_count > 0:
            tok_part = f" (~{ctx_tok:,} tok)" if ctx_tok > 0 else ""
            impact = f"This permanently deletes the transcript and {msg_count} messages{tok_part}.\nThis action cannot be undone."
        elif has_text:
            impact = "This permanently deletes the session transcript.\nThis action cannot be undone."
        else:
            impact = "This session is empty, but deleting it cannot be undone."

        win = tk.Toplevel(self)
        win.title("Delete Session")
        win.configure(bg=bg)
        win.resizable(False, False)
        win.transient(self)

        tk.Label(
            win,
            text=f"\uf071  Delete '{name}'?",
            bg=bg,
            fg=warn,
            font=("sans-serif", ui_sz + 1, "bold"),
        ).pack(anchor="w", padx=16, pady=(14, 6))

        tk.Label(
            win,
            text=impact,
            bg=bg,
            fg=text,
            justify="left",
            font=("sans-serif", small_sz),
        ).pack(anchor="w", padx=16, pady=(0, 14))

        def _confirm_delete() -> None:
            win.destroy()
            if name not in self.sessions or len(self.sessions) <= 1:
                return
            self.sessions.pop(name, None)
            self.session_messages.pop(name, None)
            self.session_ctx_used.pop(name, None)
            self.session_skills.pop(name, None)
            self.session_online.pop(name, None)
            self.session_images.pop(name, None)
            self.session_comfy_enabled.pop(name, None)
            self.session_comfy_settings.pop(name, None)
            self.session_workspaces.pop(name, None)
            self.session_models.pop(name, None)
            self.session_apis.pop(name, None)
            self.session_model_settings.pop(name, None)
            self.session_compress_info.pop(name, None)
            self._deleted_sessions.add(name)
            self._dirty_sessions.discard(name)
            self._remote_locks = _scan_remote_session_locks()
            unlocked = [k for k in self.sessions if k not in self._remote_locks]
            nxt = unlocked[0] if unlocked else next(iter(self.sessions.keys()))
            if nxt in self._remote_locks:
                self._claim_session(None)
                self.session_var.set("")
                self._populate_sessions()
                self._save_config()
                self.status_var.set(f"\uf1f8  Deleted '{name}' — saved")
                self.after_idle(lambda: self._open_locked_session_dialog(nxt, on_startup=False))
            else:
                self._claim_session(nxt)
                self.session_var.set(nxt)
                self._populate_sessions()
                self._save_config()
                self.status_var.set(f"\uf1f8  Deleted '{name}' — saved")

        btn_row = tk.Frame(win, bg=bg)
        btn_row.pack(fill="x", padx=16, pady=(2, 14))
        cancel_btn = ttk.Button(
            btn_row,
            text="\uf00d  Cancel",
            command=win.destroy,
            style="Secondary.TButton",
        )
        cancel_btn.pack(side="left")
        delete_btn = ttk.Button(
            btn_row,
            text="\uf1f8  Delete",
            command=_confirm_delete,
            style="Danger.TButton",
        )
        delete_btn.pack(side="right")

        def _on_del_return(_e: tk.Event) -> str:
            focused = win.focus_get()
            if focused is delete_btn:
                _confirm_delete()
            elif focused is cancel_btn:
                win.destroy()
            return "break"

        win.bind("<Escape>", lambda _e: win.destroy())
        win.bind("<Return>", _on_del_return)

        win.update_idletasks()
        px = self.winfo_rootx() + max(20, (self.winfo_width() - win.winfo_reqwidth()) // 2)
        py = self.winfo_rooty() + max(20, (self.winfo_height() - win.winfo_reqheight()) // 2)
        win.geometry(f"+{px}+{py}")
        win.grab_set()
        cancel_btn.focus_set()
        win.after_idle(cancel_btn.focus_set)

    def _update_api_base(self) -> None:
        new_api = self.api_var.get().strip().rstrip("/")
        if not new_api:
            messagebox.showwarning("API required", "API URL cannot be empty.")
            return
        self.api_var.set(new_api)
        session = self.session_var.get()
        changed = new_api != self.api_base
        if changed and session:
            # Preserve the outgoing URL's current model & settings before switching URLs
            self._store_current_model_settings()
        saved_model_for_new = self._session_model_for_api(session, new_api) if (changed and session) else ""
        self.api_base = new_api
        if session:
            self.session_apis[session] = new_api
            if changed:
                if saved_model_for_new:
                    self.session_models[session] = saved_model_for_new
                else:
                    self.session_models.pop(session, None)
            self._dirty_sessions.add(session)
        else:
            self._default_api_base = new_api
        if changed:
            self._available_models = []
            self._model_info_cache.clear()
            self._model_serving_ctx = 0
            self._model_max_ctx = 0
            self._model_default_temp = None
            self._model_default_rep = None
            self._gpu_pct = None
            self.gpu_var.set("GPU --")
            self._gpu_tooltip_text = "No model loaded in Ollama"
            self._update_gpu_label_style()
            self.model_combo.set_values([])
            self.model_var.set(saved_model_for_new)
            if session:
                self._apply_model_settings(session, new_api, saved_model_for_new)
        else:
            self._store_current_model_settings()
        self._save_config()
        if changed or not self._available_models:
            self._pending_api_saved = True
            self._refresh_models()
            self._trigger_ps_poll()
        else:
            label = f"API saved for '{session}': {self.api_base}" if session else f"API saved: {self.api_base}"
            self.status_var.set(label)

    def _apply_theme_live(self) -> None:
        """Re-run style setup and update all non-ttk widgets immediately."""
        self._setup_style()
        bg = self._theme["bg"]
        panel = self._theme["panel"]
        text = self._theme["text"]
        accent = self._theme["accent"]
        accent_fg = self._computed_colors["accent_fg"]
        sash_color = self._computed_colors["sash"]

        self.configure(bg=bg)
        if self.brand_icon_label is not None:
            self.brand_icon_label.configure(bg=bg)
        for sash in (self.h_sash, self.v_sash, self.doc_sash):
            sash.configure(bg=bg)
        for line in (self.h_sash_line, self.v_sash_line, self.doc_sash_line):
            line.configure(bg=sash_color)
        self.prompt_text.configure(
            bg=panel,
            fg=text,
            insertbackground=accent,
            selectbackground=accent,
            selectforeground=self._computed_colors["dark_fg"],
            highlightbackground=self._computed_colors["border_subtle"],
            highlightcolor=accent,
            font=self._fonts["mono"],
        )
        self._configure_prompt_tags()
        self._update_prompt_rail_styles()
        self._update_find_bar_theme()
        self._update_ws_edit_bar_theme()
        self.output_text.configure(
            bg=panel,
            fg=text,
            insertbackground=accent,
            selectbackground=accent,
            selectforeground=self._computed_colors["dark_fg"],
            highlightbackground=self._computed_colors["border_subtle"],
            highlightcolor=accent,
            font=self._fonts["ui"],
        )
        if hasattr(self, "ws_doc_text"):
            self.ws_doc_text.configure(
                bg=panel,
                fg=text,
                insertbackground=accent,
                selectbackground=accent,
                selectforeground=self._computed_colors["dark_fg"],
                highlightbackground=self._computed_colors["border_subtle"],
                highlightcolor=accent,
                font=self._fonts["ui"],
            )
            self._update_ws_doc_pane_theme()
        self._configure_markdown_tags()
        self._schedule_render(immediate=True)
        self._render_ws_doc_pane()

        self.session_list.tag_configure(
            "active_session",
            font=self._fonts["ui_bold"],
            background=accent,
            foreground=self._computed_colors["dark_fg"],
        )
        self.session_list.tag_configure(
            "remote_locked",
            font=self._fonts["ui_bold"],
            foreground=self._computed_colors["warn"],
        )
        self._apply_active_session_tag(self.session_var.get())
        for dd in (self.model_combo, self.ctx_combo, self.temp_combo, self.rep_combo, self.session_combo, self.ws_doc_combo):
            dd.apply_theme(self._theme, self._computed_colors, self._fonts["ui"])
        for cb in (self.formatted_cb, self.collapse_thinking_cb, self.thinking_cb, self.comfy_cb, self.search_cb, self.images_cb):
            cb.configure(style=self._toggle_style)
        self.api_entry.configure(font=self._fonts["ui"])
        self._update_ctx_display()
        self._update_gpu_label_style()
        self._update_skills_button()
        self.after_idle(lambda: self._layout_body(force=True))

    def _active_skill_paths(self) -> list[str]:
        session = self.session_var.get()
        return list(self.session_skills.get(session, []))

    def _active_auto_feature_skills(self) -> list[tuple[str, Path]]:
        online = bool(self.auto_search_var.get())
        comfy = bool(self.comfy_var.get())
        ws_on = self._active_workspace_root() is not None
        candidates = _auto_feature_skills(online, online, comfy, ws_on)
        if not candidates:
            return []
        manual_names: set[str] = set()
        for raw_p in self._active_skill_paths():
            p = Path(raw_p).expanduser()
            if p.is_file():
                try:
                    nm, _d, _b, _e = _parse_skill_file(p)
                    if nm:
                        manual_names.add(nm.strip().lower())
                except Exception:
                    pass
        filtered: list[tuple[str, Path]] = []
        for label, bpath in candidates:
            try:
                bnm, _d, _b, _e = _parse_skill_file(bpath)
                if bnm and bnm.strip().lower() in manual_names:
                    continue
            except Exception:
                pass
            filtered.append((label, bpath))
        return filtered

    def _update_skills_button(self) -> None:
        if not hasattr(self, "skills_btn"):
            return
        manual_active = [p for p in self._active_skill_paths() if Path(p).expanduser().is_file()]
        auto_active = self._active_auto_feature_skills()
        total = len(manual_active) + len(auto_active)
        if total:
            self.skills_btn.configure(text=f"\uf19d  Skills ({total})", style="AccentOutline.TButton")
        else:
            self.skills_btn.configure(text="\uf19d  Skills", style="TButton")

    def _skills_tooltip_text(self) -> str:
        active = self._active_skill_paths()
        auto_active = self._active_auto_feature_skills()
        if not active and not auto_active:
            return f"Attach SKILL.md / SKILLS.md files to this session (Alt+K)\nDefault folder: {DEFAULT_SKILLS_DIR}"
        lines: list[str] = []
        total_tok = 0
        for raw_p in active:
            p = Path(raw_p).expanduser()
            if p.is_file():
                try:
                    name, _desc, _body, est = _parse_skill_file(p)
                    total_tok += est
                    lines.append(f"• {name} (~{est:,} tok)")
                except Exception:
                    lines.append(f"• {p.name}")
            else:
                lines.append(f"• {p.name} (missing)")
        for label, bpath in auto_active:
            try:
                name, _desc, _body, est = _parse_skill_file(bpath)
                total_tok += est
                lines.append(f"• {name} (~{est:,} tok) [auto: {label}]")
            except Exception:
                lines.append(f"• {bpath.parent.name} [auto: {label}]")
        header = f"Active skills for '{self.session_var.get()}' (~{total_tok:,} tok):"
        return "\n".join([header, *lines])

    def _open_skills_dialog(self) -> None:
        """Open a per-session SKILL.md / SKILLS.md picker dialog."""
        ThemedDropdown.close_any()
        session = self.session_var.get()
        if not session:
            return

        bg = self._theme["bg"]
        panel = self._theme["panel"]
        text = self._theme["text"]
        accent = self._theme["accent"]
        muted = self._theme["muted"]
        accent_fg = self._computed_colors["accent_fg"]
        ui_sz = self._font_size
        small_sz = max(MIN_FONT_SIZE, ui_sz - 1)

        win = tk.Toplevel(self)
        win.title(f"Skills — {session}")
        win.configure(bg=bg)
        win.geometry("620x520")
        win.minsize(480, 380)

        tk.Label(
            win,
            text=f"Skills for '{session}'",
            bg=bg,
            fg=accent,
            font=("sans-serif", ui_sz + 1, "bold"),
            pady=8,
        ).pack()

        summary_var = tk.StringVar(value="")
        tk.Label(
            win,
            textvariable=summary_var,
            bg=bg,
            fg=muted,
            font=("monospace", small_sz),
        ).pack(pady=(0, 6))

        # Scrollable list container
        list_wrap = tk.Frame(win, bg=panel, highlightthickness=1, highlightbackground=self._computed_colors["border_subtle"])
        list_wrap.pack(fill="both", expand=True, padx=14, pady=(0, 8))

        sb = ttk.Scrollbar(list_wrap, orient="vertical", style="Vertical.TScrollbar")
        sb.pack(side="right", fill="y")

        canvas = tk.Canvas(list_wrap, bg=panel, highlightthickness=0, bd=0, yscrollcommand=sb.set)
        canvas.pack(side="left", fill="both", expand=True)
        sb.configure(command=canvas.yview)

        inner = tk.Frame(canvas, bg=panel)
        inner_id = canvas.create_window((0, 0), window=inner, anchor="nw")

        inner.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(inner_id, width=e.width))
        canvas.bind("<Button-4>", lambda _e: canvas.yview_scroll(-3, "units"))
        canvas.bind("<Button-5>", lambda _e: canvas.yview_scroll(3, "units"))

        check_vars: dict[str, tk.BooleanVar] = {}

        def _norm(p: Path | str) -> str:
            try:
                return str(Path(p).expanduser().resolve())
            except Exception:
                return str(Path(p).expanduser())

        rendered_auto_paths: list[str] = []

        def _sync_selection() -> None:
            selected = [path_str for path_str, var in check_vars.items() if var.get()]
            self.session_skills[session] = selected
            self._update_skills_button()
            self._save_config()
            now_auto = [str(p) for _, p in self._active_auto_feature_skills()]
            if now_auto != rendered_auto_paths:
                _rebuild_rows()
            else:
                _refresh_summary()
            self.status_var.set(f"Skills updated ({len(selected)} manual) — saved")

        def _refresh_summary() -> None:
            selected = self.session_skills.get(session, [])
            auto_skills = self._active_auto_feature_skills()
            tot = 0
            valid = 0
            for raw_p in selected:
                p = Path(raw_p).expanduser()
                if p.is_file():
                    valid += 1
                    try:
                        _, _, _, est = _parse_skill_file(p)
                        tot += est
                    except Exception:
                        pass
            for _lbl, bp in auto_skills:
                if bp.is_file():
                    valid += 1
                    try:
                        _, _, _, est = _parse_skill_file(bp)
                        tot += est
                    except Exception:
                        pass
            if valid:
                unit = "skill" if valid == 1 else "skills"
                auto_note = f" ({len(auto_skills)} auto)" if auto_skills else ""
                summary_var.set(f"Active: {valid} {unit}{auto_note} (~{tot:,} tok) • pinned as system prompt")
            else:
                summary_var.set(f"No skills active • folder: {DEFAULT_SKILLS_DIR}")

        def _rebuild_rows() -> None:
            for child in inner.winfo_children():
                child.destroy()
            check_vars.clear()

            active_norm = {_norm(p) for p in self.session_skills.get(session, [])}
            auto_skills = self._active_auto_feature_skills()
            rendered_auto_paths[:] = [str(p) for _, p in auto_skills]
            all_paths: list[Path] = []
            seen: set[str] = set()

            for raw_p in self.session_skills.get(session, []):
                np = _norm(raw_p)
                if np not in seen:
                    seen.add(np)
                    all_paths.append(Path(np))
            for p in _discover_skill_files():
                np = _norm(p)
                if np not in seen:
                    seen.add(np)
                    all_paths.append(p)

            if not all_paths and not auto_skills:
                tk.Label(
                    inner,
                    text=(
                        "No SKILL.md / SKILLS.md files found yet.\n\n"
                        f"Drop markdown files into:\n{DEFAULT_SKILLS_DIR}\n\n"
                        "Or use '+ New Skill…' / '+ Add File…' below."
                    ),
                    bg=panel,
                    fg=muted,
                    font=("sans-serif", small_sz),
                    justify="center",
                    pady=28,
                ).pack(fill="both", expand=True)
                _refresh_summary()
                return

            home_str = str(Path.home())

            # Show auto-enabled bundled feature skills at the top (toggle-controlled)
            for feat_label, bp in auto_skills:
                try:
                    sname, sdesc, _sbody, est = _parse_skill_file(bp)
                    title = f"{sname}  (~{est:,} tok)  [auto: {feat_label}]"
                except Exception:
                    sdesc, title = "", f"{bp.parent.name}  [auto: {feat_label}]"
                auto_var = tk.BooleanVar(value=True)
                row = tk.Frame(inner, bg=panel, pady=4, padx=8)
                row.pack(fill="x", anchor="w")
                cb = tk.Checkbutton(
                    row,
                    text=title,
                    variable=auto_var,
                    state="disabled",
                    bg=panel,
                    fg=accent,
                    disabledforeground=accent,
                    selectcolor=bg,
                    activebackground=panel,
                    anchor="w",
                    font=("sans-serif", ui_sz, "bold"),
                )
                cb.pack(fill="x", anchor="w")
                bp_str = str(bp)
                short_path = bp_str.replace(home_str, "~", 1) if bp_str.startswith(home_str) else bp_str
                sub_text = f"Auto-enabled by {feat_label} toggle  •  {short_path}"
                if len(sub_text) > 110:
                    sub_text = sub_text[:107] + "…"
                sub_lbl = tk.Label(
                    row,
                    text=sub_text,
                    bg=panel,
                    fg=muted,
                    anchor="w",
                    font=("monospace", max(MIN_FONT_SIZE, ui_sz - 2)),
                    padx=22,
                )
                sub_lbl.pack(fill="x", anchor="w")
                for w in (row, cb, sub_lbl):
                    w.bind("<Button-4>", lambda _e: canvas.yview_scroll(-3, "units"))
                    w.bind("<Button-5>", lambda _e: canvas.yview_scroll(3, "units"))

            for p in all_paths:
                np = _norm(p)
                exists = p.is_file()
                if exists:
                    try:
                        sname, sdesc, _sbody, est = _parse_skill_file(p)
                        title = f"{sname}  (~{est:,} tok)"
                    except Exception:
                        sname, sdesc, title = p.stem, "", p.name
                else:
                    sdesc = "File not found on disk"
                    title = f"{p.name}  (missing)"

                var = tk.BooleanVar(value=(np in active_norm))
                check_vars[np] = var

                row = tk.Frame(inner, bg=panel, pady=4, padx=8)
                row.pack(fill="x", anchor="w")

                cb = tk.Checkbutton(
                    row,
                    text=title,
                    variable=var,
                    command=_sync_selection,
                    bg=panel,
                    fg=text if exists else self._computed_colors["danger"],
                    selectcolor=bg,
                    activebackground=panel,
                    activeforeground=accent,
                    anchor="w",
                    font=("sans-serif", ui_sz, "bold" if np in active_norm else "normal"),
                )
                cb.pack(fill="x", anchor="w")

                short_path = np.replace(home_str, "~", 1) if np.startswith(home_str) else np
                sub_text = f"{sdesc}  •  {short_path}" if sdesc else short_path
                if len(sub_text) > 110:
                    sub_text = sub_text[:107] + "…"
                sub_lbl = tk.Label(
                    row,
                    text=sub_text,
                    bg=panel,
                    fg=muted,
                    anchor="w",
                    font=("monospace", max(MIN_FONT_SIZE, ui_sz - 2)),
                    padx=22,
                )
                sub_lbl.pack(fill="x", anchor="w")
                for w in (row, cb, sub_lbl):
                    w.bind("<Button-4>", lambda _e: canvas.yview_scroll(-3, "units"))
                    w.bind("<Button-5>", lambda _e: canvas.yview_scroll(3, "units"))

            _refresh_summary()

        def _add_file() -> None:
            chosen = filedialog.askopenfilename(
                parent=win,
                title="Select SKILL.md / Markdown File",
                initialdir=str(DEFAULT_SKILLS_DIR if DEFAULT_SKILLS_DIR.is_dir() else Path.home()),
                filetypes=[("Markdown files", "*.md *.MD"), ("All files", "*")],
            )
            if not chosen:
                return
            np = _norm(chosen)
            cur = list(self.session_skills.get(session, []))
            if np not in {_norm(x) for x in cur}:
                cur.append(np)
                self.session_skills[session] = cur
            self._update_skills_button()
            self._save_config()
            _rebuild_rows()
            self.status_var.set(f"Attached skill '{Path(np).name}' — saved")

        def _new_skill() -> None:
            raw_name = simpledialog.askstring(
                "New Skill",
                "Skill name (creates ~/.config/ollama-gui/skills/<name>/SKILL.md):",
                parent=win,
            )
            if not raw_name:
                return
            slug = re.sub(r"[^a-zA-Z0-9._-]+", "-", raw_name.strip()).strip("-").lower()
            if not slug:
                return
            skill_dir = DEFAULT_SKILLS_DIR / slug
            skill_file = skill_dir / "SKILL.md"
            try:
                skill_dir.mkdir(parents=True, exist_ok=True)
                if not skill_file.exists():
                    skill_file.write_text(
                        f"---\nname: {raw_name.strip()}\ndescription: Custom skill instructions\n---\n\n"
                        f"# {raw_name.strip()}\n\n"
                        "- Add rules, context, or workflows here.\n",
                        encoding="utf-8",
                    )
            except Exception as exc:
                messagebox.showerror("Error", f"Could not create skill file:\n{exc}", parent=win)
                return
            np = _norm(skill_file)
            cur = list(self.session_skills.get(session, []))
            if np not in {_norm(x) for x in cur}:
                cur.append(np)
                self.session_skills[session] = cur
            self._update_skills_button()
            self._save_config()
            _rebuild_rows()
            self.status_var.set(f"Created & attached '{skill_file.name}' — saved")

        def _clear_all() -> None:
            self.session_skills[session] = []
            self._update_skills_button()
            self._save_config()
            _rebuild_rows()
            self.status_var.set("Cleared all skills — saved")

        _rebuild_rows()

        btn_row = tk.Frame(win, bg=bg)
        btn_row.pack(fill="x", padx=14, pady=(4, 12))
        tk.Button(
            btn_row, text="+ Add File…", bg=accent, fg=accent_fg, relief="flat",
            font=("sans-serif", small_sz, "bold"), padx=10, pady=6, cursor="hand2", command=_add_file,
        ).pack(side="left")
        tk.Button(
            btn_row, text="+ New Skill…", bg=panel, fg=text, relief="flat",
            font=("sans-serif", small_sz), padx=10, pady=6, cursor="hand2", command=_new_skill,
        ).pack(side="left", padx=(8, 0))
        tk.Button(
            btn_row, text="Clear", bg=panel, fg=muted, relief="flat",
            font=("sans-serif", small_sz), padx=10, pady=6, cursor="hand2", command=_clear_all,
        ).pack(side="left", padx=(8, 0))
        close_btn = ttk.Button(
            btn_row,
            text="\uf00d  Close",
            command=win.destroy,
            style="Secondary.TButton",
        )
        close_btn.pack(side="right")

        win.bind("<Escape>", lambda _e: win.destroy())
        close_btn.focus_set()
        win.after_idle(close_btn.focus_set)

    def _open_comfy_dialog(self) -> None:
        """Open a per-session ComfyUI server, workflow, and initial parameter settings modal (Alt+G)."""
        ThemedDropdown.close_any()
        self._close_slash_popup()
        self._close_ac_popup()
        self._close_history_popup()
        self._close_prompt_context_menu()
        self._hide_tooltip()
        session = self.session_var.get()
        if not session:
            return

        bg = self._theme["bg"]
        panel = self._theme["panel"]
        text = self._theme["text"]
        accent = self._theme["accent"]
        muted = self._theme["muted"]
        accent_fg = self._computed_colors["accent_fg"]
        border = self._computed_colors["border_subtle"]
        ui_sz = self._font_size
        small_sz = max(MIN_FONT_SIZE, ui_sz - 1)
        pick_font = ("sans-serif", small_sz)

        cfg = self._session_comfy_config(session)
        workflows = _discover_comfy_workflows()
        wf_map: dict[str, Path] = {p.stem: p for p in workflows}
        cur_wf_stem = Path(str(cfg.get("workflow") or "")).stem
        if cur_wf_stem not in wf_map and workflows:
            cur_wf_stem = workflows[0].stem

        win = tk.Toplevel(self)
        win.title(f"ComfyUI — {session}")
        win.configure(bg=bg)
        win.resizable(False, False)
        win.transient(self)

        tk.Label(
            win,
            text=f"\uf1fc  ComfyUI Settings — {session}",
            bg=bg,
            fg=accent,
            font=("sans-serif", ui_sz + 1, "bold"),
            pady=10,
        ).pack()

        tk.Label(
            win,
            text=f"Workflows folder: {str(COMFY_WORKFLOWS_DIR).replace(str(Path.home()), '~', 1)}",
            bg=bg,
            fg=muted,
            font=("monospace", max(MIN_FONT_SIZE, ui_sz - 2)),
        ).pack(pady=(0, 8))

        form = tk.Frame(win, bg=bg)
        form.pack(fill="x", padx=18, pady=(0, 6))
        form.columnconfigure(1, weight=1)

        # Row 0: Server URL + Test button
        tk.Label(form, text="Server URL:", bg=bg, fg=text, font=pick_font, anchor="w").grid(
            row=0, column=0, sticky="w", pady=5, padx=(0, 10)
        )
        url_row = tk.Frame(form, bg=bg)
        url_row.grid(row=0, column=1, sticky="ew", pady=5)
        url_var = tk.StringVar(value=str(cfg.get("url") or self._comfy_default_url))
        url_entry = ttk.Entry(url_row, textvariable=url_var, width=28, font=pick_font)
        url_entry.pack(side="left", fill="x", expand=True)

        conn_status_var = tk.StringVar(value="")

        # Row 1: Workflow dropdown + Reload button
        tk.Label(form, text="Workflow:", bg=bg, fg=text, font=pick_font, anchor="w").grid(
            row=1, column=0, sticky="w", pady=5, padx=(0, 10)
        )
        wf_row = tk.Frame(form, bg=bg)
        wf_row.grid(row=1, column=1, sticky="ew", pady=5)
        wf_var = tk.StringVar(value=cur_wf_stem)

        wf_defaults_var = tk.StringVar(value="")

        # Row 2: Auto-detected workflow defaults readout
        tk.Label(
            form,
            textvariable=wf_defaults_var,
            bg=panel,
            fg=muted,
            font=("monospace", max(MIN_FONT_SIZE, ui_sz - 2)),
            anchor="w",
            padx=8,
            pady=5,
            highlightthickness=1,
            highlightbackground=border,
        ).grid(row=2, column=0, columnspan=2, sticky="ew", pady=(2, 8))

        def _fmt_auto(val: object) -> str:
            return f"{val} {AUTO_SYMBOL}" if val is not None else AUTO_SYMBOL

        def _parse_auto_num(raw: str, as_int: bool = False) -> int | float | None:
            s = raw.strip()
            if not s or AUTO_SYMBOL in s or s.lower() == "auto":
                return None
            try:
                return int(float(s)) if as_int else round(float(s), 2)
            except ValueError:
                return None

        def _parse_auto_str(raw: str) -> str | None:
            s = raw.strip()
            if not s or AUTO_SYMBOL in s or s.lower() == "auto":
                return None
            return s

        # State vars for initial overrides (defaulting to workflow defaults ✦)
        mp_var = tk.StringVar(value=f"{cfg['megapixels']:g}" if cfg.get("megapixels") is not None else AUTO_SYMBOL)
        max_mp_var = tk.StringVar(value=f"{float(cfg.get('max_mp') or DEFAULT_COMFY_MAX_MP):g}")
        ar_var = tk.StringVar(value=str(cfg["aspect_ratio"]) if cfg.get("aspect_ratio") else AUTO_SYMBOL)
        batch_var = tk.StringVar(value=str(max(1, min(4, int(cfg.get("batch_count") or 1)))))
        thumb_px_var = tk.StringVar(value=str(self._comfy_thumb_px))
        steps_var = tk.StringVar(value=str(cfg["steps"]) if cfg.get("steps") is not None else AUTO_SYMBOL)
        cfg_var = tk.StringVar(value=f"{cfg['cfg']:g}" if cfg.get("cfg") is not None else AUTO_SYMBOL)
        sampler_var = tk.StringVar(value=str(cfg["sampler_name"]) if cfg.get("sampler_name") else AUTO_SYMBOL)
        sched_var = tk.StringVar(value=str(cfg["scheduler"]) if cfg.get("scheduler") else AUTO_SYMBOL)
        out_dir_var = tk.StringVar(value=self._comfy_output_dir)

        def _inspect_selected_defaults() -> dict[str, object]:
            stem = wf_var.get().strip()
            p = wf_map.get(stem)
            if p is None or not p.is_file():
                wf_defaults_var.set("No API workflow JSON found in ~/.config/ollama-gui/comfy-workflows/")
                return {}
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                info = _inspect_comfy_workflow(data)
                defs = info.get("defaults") if isinstance(info.get("defaults"), dict) else {}
                parts: list[str] = []
                if defs.get("megapixels") is not None:
                    parts.append(f"{defs['megapixels']} MP")
                if defs.get("aspect_ratio"):
                    parts.append(str(defs["aspect_ratio"]))
                if defs.get("steps") is not None:
                    parts.append(f"{defs['steps']} steps")
                if defs.get("cfg") is not None:
                    parts.append(f"cfg {defs['cfg']}")
                if defs.get("sampler_name"):
                    sc = f"/{defs['scheduler']}" if defs.get("scheduler") else ""
                    parts.append(f"{defs['sampler_name']}{sc}")
                pos_ok = "ok" if info.get("positive_id") else "missing!"
                wf_defaults_var.set(
                    f"Defaults ({AUTO_SYMBOL}): " + (" • ".join(parts) if parts else "standard") + f"  [prompt: {pos_ok}]"
                )
                return dict(defs)
            except Exception as exc:
                wf_defaults_var.set(f"Error reading {p.name}: {str(exc)[:60]}")
                return {}

        def _refresh_auto_labels() -> None:
            defs = _inspect_selected_defaults()
            if _parse_auto_num(mp_var.get()) is None:
                mp_var.set(_fmt_auto(defs.get("megapixels")))
            if _parse_auto_str(ar_var.get()) is None:
                ar_var.set(_fmt_auto(defs.get("aspect_ratio")))
            if _parse_auto_num(steps_var.get(), as_int=True) is None:
                steps_var.set(_fmt_auto(defs.get("steps")))
            if _parse_auto_num(cfg_var.get()) is None:
                cfg_var.set(_fmt_auto(defs.get("cfg")))
            if _parse_auto_str(sampler_var.get()) is None:
                sampler_var.set(_fmt_auto(defs.get("sampler_name")))
            if _parse_auto_str(sched_var.get()) is None:
                sched_var.set(_fmt_auto(defs.get("scheduler")))

        wf_dd = ThemedDropdown(
            wf_row,
            textvariable=wf_var,
            values=list(wf_map.keys()),
            readonly=True,
            width=26,
            font=pick_font,
            theme=self._theme,
            computed=self._computed_colors,
            on_select=lambda _v: _refresh_auto_labels(),
            max_visible=10,
            min_popup_width=240,
        )
        wf_dd.pack(side="left", fill="x", expand=True)

        def _reload_workflows() -> None:
            nonlocal wf_map
            wfs = _discover_comfy_workflows()
            wf_map = {p.stem: p for p in wfs}
            wf_dd.set_values(list(wf_map.keys()))
            if wf_var.get() not in wf_map and wfs:
                wf_var.set(wfs[0].stem)
            _refresh_auto_labels()
            conn_status_var.set(f"Found {len(wfs)} workflow(s)")

        ttk.Button(
            wf_row, text="↻", command=_reload_workflows, style="SymbolOutline.TButton", width=2
        ).pack(side="left", padx=(6, 0))

        # Row 3: Megapixels & Max MP cap
        tk.Label(form, text="Megapixels:", bg=bg, fg=text, font=pick_font, anchor="w").grid(
            row=3, column=0, sticky="w", pady=5, padx=(0, 10)
        )
        mp_row = tk.Frame(form, bg=bg)
        mp_row.grid(row=3, column=1, sticky="ew", pady=5)
        mp_dd = ThemedDropdown(
            mp_row,
            textvariable=mp_var,
            values=(AUTO_SYMBOL, "0.5", "0.75", "1.0", "1.25", "1.5", "2.0", "2.5", "3.0"),
            readonly=False,
            width=10,
            font=pick_font,
            theme=self._theme,
            computed=self._computed_colors,
            max_visible=9,
            min_popup_width=100,
        )
        mp_dd.pack(side="left")
        tk.Label(mp_row, text="Max MP cap:", bg=bg, fg=muted, font=pick_font).pack(side="left", padx=(14, 6))
        ttk.Entry(mp_row, textvariable=max_mp_var, width=6, font=pick_font).pack(side="left")

        # Row 4: Aspect Ratio
        tk.Label(form, text="Aspect Ratio:", bg=bg, fg=text, font=pick_font, anchor="w").grid(
            row=4, column=0, sticky="w", pady=5, padx=(0, 10)
        )
        ar_dd = ThemedDropdown(
            form,
            textvariable=ar_var,
            values=[AUTO_SYMBOL, *(self._comfy_live_aspect_ratios or COMFY_DEFAULT_ASPECT_RATIOS)],
            readonly=False,
            width=26,
            font=pick_font,
            theme=self._theme,
            computed=self._computed_colors,
            max_visible=10,
            min_popup_width=240,
        )
        ar_dd.grid(row=4, column=1, sticky="ew", pady=5)

        # Row 5: Batch count (1-4) & Thumbnail preview height (px)
        tk.Label(form, text="Batch / Thumb:", bg=bg, fg=text, font=pick_font, anchor="w").grid(
            row=5, column=0, sticky="w", pady=5, padx=(0, 10)
        )
        bt_row = tk.Frame(form, bg=bg)
        bt_row.grid(row=5, column=1, sticky="ew", pady=5)
        batch_dd = ThemedDropdown(
            bt_row,
            textvariable=batch_var,
            values=("1", "2", "3", "4"),
            readonly=True,
            width=5,
            font=pick_font,
            theme=self._theme,
            computed=self._computed_colors,
            max_visible=4,
            min_popup_width=70,
        )
        batch_dd.pack(side="left")
        tk.Label(bt_row, text="Thumb px:", bg=bg, fg=muted, font=pick_font).pack(side="left", padx=(14, 6))
        thumb_dd = ThemedDropdown(
            bt_row,
            textvariable=thumb_px_var,
            values=COMFY_THUMB_PRESETS,
            readonly=False,
            width=7,
            font=pick_font,
            theme=self._theme,
            computed=self._computed_colors,
            max_visible=8,
            min_popup_width=90,
        )
        thumb_dd.pack(side="left")

        # Row 6: Steps & CFG
        tk.Label(form, text="Steps / CFG:", bg=bg, fg=text, font=pick_font, anchor="w").grid(
            row=6, column=0, sticky="w", pady=5, padx=(0, 10)
        )
        sc_row = tk.Frame(form, bg=bg)
        sc_row.grid(row=6, column=1, sticky="ew", pady=5)
        steps_dd = ThemedDropdown(
            sc_row,
            textvariable=steps_var,
            values=(AUTO_SYMBOL, "4", "6", "8", "12", "16", "20", "25", "30", "40"),
            readonly=False,
            width=9,
            font=pick_font,
            theme=self._theme,
            computed=self._computed_colors,
            max_visible=10,
            min_popup_width=90,
        )
        steps_dd.pack(side="left")
        tk.Label(sc_row, text="CFG:", bg=bg, fg=muted, font=pick_font).pack(side="left", padx=(14, 6))
        cfg_dd = ThemedDropdown(
            sc_row,
            textvariable=cfg_var,
            values=(AUTO_SYMBOL, "1", "1.5", "2", "2.5", "3", "4", "5", "7"),
            readonly=False,
            width=9,
            font=pick_font,
            theme=self._theme,
            computed=self._computed_colors,
            max_visible=9,
            min_popup_width=90,
        )
        cfg_dd.pack(side="left")

        # Row 7: Sampler & Scheduler
        tk.Label(form, text="Sampler:", bg=bg, fg=text, font=pick_font, anchor="w").grid(
            row=7, column=0, sticky="w", pady=5, padx=(0, 10)
        )
        samp_row = tk.Frame(form, bg=bg)
        samp_row.grid(row=7, column=1, sticky="ew", pady=5)
        sampler_dd = ThemedDropdown(
            samp_row,
            textvariable=sampler_var,
            values=[AUTO_SYMBOL, *(self._comfy_live_samplers or COMFY_DEFAULT_SAMPLERS)],
            readonly=False,
            width=14,
            font=pick_font,
            theme=self._theme,
            computed=self._computed_colors,
            max_visible=10,
            min_popup_width=160,
        )
        sampler_dd.pack(side="left")
        tk.Label(samp_row, text="Sched:", bg=bg, fg=muted, font=pick_font).pack(side="left", padx=(10, 6))
        sched_dd = ThemedDropdown(
            samp_row,
            textvariable=sched_var,
            values=[AUTO_SYMBOL, *(self._comfy_live_schedulers or COMFY_DEFAULT_SCHEDULERS)],
            readonly=False,
            width=12,
            font=pick_font,
            theme=self._theme,
            computed=self._computed_colors,
            max_visible=10,
            min_popup_width=140,
        )
        sched_dd.pack(side="left")

        # Row 8: Local output folder
        tk.Label(form, text="Save Folder:", bg=bg, fg=text, font=pick_font, anchor="w").grid(
            row=8, column=0, sticky="w", pady=5, padx=(0, 10)
        )
        out_row = tk.Frame(form, bg=bg)
        out_row.grid(row=8, column=1, sticky="ew", pady=5)
        ttk.Entry(out_row, textvariable=out_dir_var, width=26, font=pick_font).pack(side="left", fill="x", expand=True)

        def _browse_out() -> None:
            chosen = filedialog.askdirectory(
                parent=win,
                title="Select ComfyUI Output Folder",
                initialdir=str(Path(out_dir_var.get() or str(COMFY_OUTPUT_DIR)).expanduser()),
            )
            if chosen:
                out_dir_var.set(chosen)

        ttk.Button(out_row, text="…", command=_browse_out, style="SymbolOutline.TButton", width=2).pack(
            side="left", padx=(6, 0)
        )

        # Connection test status line
        conn_lbl = tk.Label(
            win,
            textvariable=conn_status_var,
            bg=bg,
            fg=self._computed_colors["success"],
            font=("monospace", max(MIN_FONT_SIZE, ui_sz - 2)),
            anchor="w",
        )
        conn_lbl.pack(fill="x", padx=18, pady=(2, 6))

        def _test_server() -> None:
            target = url_var.get().strip().rstrip("/")
            conn_lbl.configure(fg=muted)
            conn_status_var.set(f"Testing {target}…")

            def _worker() -> None:
                try:
                    sinfo = _comfy_fetch_server_info(target)
                except Exception as exc:
                    err_s = str(exc)[:90]
                    def _err() -> None:
                        if win.winfo_exists():
                            conn_lbl.configure(fg=self._computed_colors["danger"])
                            conn_status_var.set(f"Connection failed: {err_s}")
                    self.after(0, _err)
                    return

                def _ok() -> None:
                    ars = sinfo.get("aspect_ratios")
                    samps = sinfo.get("samplers")
                    scheds = sinfo.get("schedulers")
                    if isinstance(ars, list) and ars:
                        self._comfy_live_aspect_ratios = list(ars)
                    if isinstance(samps, list) and samps:
                        self._comfy_live_samplers = list(samps)
                    if isinstance(scheds, list) and scheds:
                        self._comfy_live_schedulers = list(scheds)
                    self._comfy_probed_urls.add(target)
                    if win.winfo_exists():
                        ar_dd.set_values([AUTO_SYMBOL, *self._comfy_live_aspect_ratios])
                        sampler_dd.set_values([AUTO_SYMBOL, *self._comfy_live_samplers])
                        sched_dd.set_values([AUTO_SYMBOL, *self._comfy_live_schedulers])
                        conn_lbl.configure(fg=self._computed_colors["success"])
                        conn_status_var.set(f"Connected: {sinfo.get('gpu_summary', 'OK')}")

                self.after(0, _ok)

            threading.Thread(target=_worker, daemon=True).start()

        ttk.Button(url_row, text="Test", command=_test_server, style="TButton").pack(side="left", padx=(6, 0))

        def _reset_to_defaults() -> None:
            mp_var.set(AUTO_SYMBOL)
            ar_var.set(AUTO_SYMBOL)
            batch_var.set("1")
            thumb_px_var.set(str(DEFAULT_COMFY_THUMB_PX))
            steps_var.set(AUTO_SYMBOL)
            cfg_var.set(AUTO_SYMBOL)
            sampler_var.set(AUTO_SYMBOL)
            sched_var.set(AUTO_SYMBOL)
            max_mp_var.set(f"{DEFAULT_COMFY_MAX_MP:g}")
            _refresh_auto_labels()
            conn_lbl.configure(fg=muted)
            conn_status_var.set("Reset overrides to workflow defaults (click Save to apply)")

        def _save_and_close() -> None:
            ThemedDropdown.close_any()
            new_url = url_var.get().strip().rstrip("/") or DEFAULT_COMFY_URL
            self._comfy_default_url = new_url
            new_out = out_dir_var.get().strip() or str(COMFY_OUTPUT_DIR)
            self._comfy_output_dir = new_out

            old_thumb_px = self._comfy_thumb_px
            try:
                new_thumb_px = max(MIN_COMFY_THUMB_PX, min(MAX_COMFY_THUMB_PX, int(float(thumb_px_var.get().strip()))))
            except ValueError:
                new_thumb_px = DEFAULT_COMFY_THUMB_PX
            self._comfy_thumb_px = new_thumb_px

            try:
                batch_val = max(1, min(4, int(float(batch_var.get().strip()))))
            except ValueError:
                batch_val = 1

            chosen_stem = wf_var.get().strip()
            chosen_file = wf_map[chosen_stem].name if chosen_stem in wf_map else (f"{chosen_stem}.json" if chosen_stem else "")
            try:
                max_mp_val = max(0.5, min(16.0, float(max_mp_var.get().strip())))
            except ValueError:
                max_mp_val = DEFAULT_COMFY_MAX_MP

            new_cfg = _sanitize_comfy_settings(
                {
                    "url": new_url,
                    "workflow": chosen_file,
                    "megapixels": _parse_auto_num(mp_var.get(), as_int=False),
                    "aspect_ratio": _parse_auto_str(ar_var.get()),
                    "max_mp": max_mp_val,
                    "batch_count": batch_val,
                    "steps": _parse_auto_num(steps_var.get(), as_int=True),
                    "cfg": _parse_auto_num(cfg_var.get(), as_int=False),
                    "sampler_name": _parse_auto_str(sampler_var.get()),
                    "scheduler": _parse_auto_str(sched_var.get()),
                }
            )
            self.session_comfy_settings[session] = new_cfg
            self._dirty_sessions.add(session)
            self._save_config()
            self._update_comfy_controls()
            if new_thumb_px != old_thumb_px:
                for k in [u for u in list(self._image_photo_cache.keys()) if u.startswith("file://")]:
                    self._image_photo_cache.pop(k, None)
                self._image_failed = {u for u in self._image_failed if not u.startswith("file://")}
                if "file://" in self.sessions.get(session, ""):
                    self._schedule_render(immediate=True)
            win.destroy()
            wf_disp = Path(chosen_file).stem if chosen_file else "none"
            self.status_var.set(
                f"\uf1fc  ComfyUI ({wf_disp} • batch ×{batch_val} • thumb {new_thumb_px}px) — saved"
            )

        _refresh_auto_labels()

        btn_row = tk.Frame(win, bg=bg)
        btn_row.pack(fill="x", padx=18, pady=(4, 14))
        ttk.Button(
            btn_row,
            text=f"Reset {AUTO_SYMBOL}",
            command=_reset_to_defaults,
            style="TButton",
        ).pack(side="left")

        save_btn = ttk.Button(
            btn_row,
            text="\uf0c7  Save",
            command=_save_and_close,
            style="Accent.TButton",
        )
        save_btn.pack(side="right")
        cancel_btn = ttk.Button(
            btn_row,
            text="\uf00d  Cancel",
            command=win.destroy,
            style="Secondary.TButton",
        )
        cancel_btn.pack(side="right", padx=(0, 8))

        def _on_comfy_escape(_e: tk.Event) -> str:
            if ThemedDropdown.close_any():
                return "break"
            win.destroy()
            return "break"

        win.bind("<Escape>", _on_comfy_escape)
        cancel_btn.focus_set()
        win.after_idle(cancel_btn.focus_set)

    def _open_shortcuts_dialog(self) -> None:
        """Open a themed 3-plane Keyboard Shortcuts cheat sheet (Ctrl+/)."""
        ThemedDropdown.close_any()
        self._close_slash_popup()
        self._close_ac_popup()
        self._close_history_popup()
        self._close_prompt_context_menu()
        self._hide_tooltip()
        if self._shortcuts_win is not None:
            try:
                if self._shortcuts_win.winfo_exists():
                    self._shortcuts_win.destroy()
                    self._shortcuts_win = None
                    return
            except Exception:
                self._shortcuts_win = None

        bg = self._theme["bg"]
        panel = self._theme["panel"]
        text = self._theme["text"]
        accent = self._theme["accent"]
        muted = self._theme["muted"]
        border = self._computed_colors["border_subtle"]
        ui_sz = self._font_size
        small_sz = max(MIN_FONT_SIZE, ui_sz - 1)
        key_font = ("monospace", max(MIN_FONT_SIZE, ui_sz - 1), "bold")

        win = tk.Toplevel(self)
        self._shortcuts_win = win
        win.title("Keyboard Shortcuts")
        win.configure(bg=bg)
        win.resizable(False, False)
        win.transient(self)

        def _close() -> None:
            self._shortcuts_win = None
            try:
                win.destroy()
            except Exception:
                pass

        win.protocol("WM_DELETE_WINDOW", _close)

        hdr = tk.Frame(win, bg=bg)
        hdr.pack(fill="x", padx=18, pady=(14, 8))
        hdr_icon = self._get_app_icon_photo(max(32, int(round(22 * self._ui_scaling))))
        if hdr_icon is not None:
            tk.Label(hdr, image=hdr_icon, bg=bg, bd=0).pack(side="left", padx=(0, 10))
        hdr_text = tk.Frame(hdr, bg=bg)
        hdr_text.pack(side="left", fill="x", expand=True)
        tk.Label(
            hdr_text,
            text="Keyboard Shortcuts",
            bg=bg,
            fg=accent,
            font=("sans-serif", ui_sz + 2, "bold"),
        ).pack(anchor="w")
        tk.Label(
            hdr_text,
            text="Conflict-free 3-plane layout (no Super/Meta, Ctrl+Alt, or standard editing clashes)",
            bg=bg,
            fg=muted,
            font=("sans-serif", small_sz),
        ).pack(anchor="w", pady=(2, 0))

        sections_left = [
            (
                "Core Chat & Universal",
                [
                    ("Ctrl + Enter", "Send prompt (or Commit & return to chat when editing a doc)"),
                    ("Ctrl + Shift + Enter", "Direct web search + AI summary (Online)"),
                    ("Alt + Enter", "Direct ComfyUI render — exact prompt (Diffusion)"),
                    ("Alt + Shift + Enter", "Render latest ```prompt card in ComfyUI (/render)"),
                    ("/ (in Prompt box)", "Open live slash-command autocomplete menu"),
                    ("Ctrl + M", "Toggle Markdown / Raw text view"),
                    ("Ctrl + F", "Find in Results (Enter/F3 next, Shift+Enter prev)"),
                    ("Ctrl + Shift + F", "Global search across all sessions"),
                    ("Ctrl + .", "Stop generation or preload"),
                    ("Esc", "Close bar/popup / cancel edit / Vim Normal / focus Prompt"),
                    ("Ctrl + /", "Toggle this shortcuts sheet"),
                    ("Ctrl + ,", "Open Theme & Font editor"),
                    ("Ctrl + = / - / 0", "Zoom font in / out / reset"),
                    ("F2", "Rename active session"),
                    ("F5", "Refresh model list"),
                    ("Ctrl + PgUp / PgDn", "Previous / next unlocked session"),
                    ("Enter (in API box)", "Save API URL for session"),
                ],
            ),
            (
                "Sessions & Mode Toggles  (Ctrl + Shift)",
                [
                    ("Ctrl + Shift + S", "Toggle Sessions sidebar"),
                    ("Ctrl + Shift + N", "New session"),
                    ("Ctrl + Shift + D", "Duplicate session (Fork / Fresh)"),
                    ("Ctrl + Shift + BkSp", "Delete session (with confirmation)"),
                    ("Ctrl + Shift + A", "Compact / archive context now"),
                    ("Ctrl + Shift + T", "Toggle Thinking mode"),
                    ("Ctrl + Shift + G", "Toggle Diffusion / ComfyUI generation (LAN)"),
                    ("Ctrl + Shift + W", "Toggle Online mode (web + Wikimedia photos)"),
                    ("Ctrl + Shift + I", "Toggle inline Images display (saved per session)"),
                    ("Ctrl + Shift + H", "Toggle Brief view (folds thinking & lookup notes)"),
                    ("Ctrl + Shift + C", "Copy selection (or latest prompt card / reply)"),
                ],
            ),
        ]
        sections_right = [
            (
                "Model Bar, Server & Pickers  (Alt)",
                [
                    ("Alt + M", "Open Model dropdown"),
                    ("Alt + P", "Preload model into VRAM"),
                    ("Alt + C", "Focus Context size (num_ctx)"),
                    ("Alt + Shift + C", "Reset Context to Auto (✦)"),
                    ("Alt + T", "Focus Temperature"),
                    ("Alt + Shift + T", "Reset Temperature to Auto (✦)"),
                    ("Alt + R", "Focus Repeat penalty"),
                    ("Alt + Shift + R", "Reset Repeat penalty to Auto (✦)"),
                    ("Alt + A", "Focus API URL field"),
                    ("Alt + S", "Open Session switcher dropdown"),
                    ("Alt + K", "Open Skills picker"),
                    ("Alt + G", "Open ComfyUI settings modal"),
                    ("Alt + W", "Open Session Workspace modal & file browser"),
                    ("Alt + D", "Toggle Workspace Document column next to Results"),
                    ("Alt + F", "Open Workspace file switcher dropdown"),
                    ("Alt + [ / ]  (Alt+PgUp/Dn)", "Previous / next file in Workspace"),
                    ("Alt + Shift + E", "Pull active Workspace file into Prompt editor"),
                    ("Alt + Y / Alt + N", "Approve / Reject pending Workspace diff"),
                    ("Alt + E", "Edit last entry in place (Esc cancels)"),
                    ("Alt + Up / Down", "Reorder session (sidebar focused)"),
                ],
            ),
            (
                "Prompt Editor, History & Vim",
                [
                    ("Ctrl + R", "Reverse prompt history search (active session)"),
                    ("Ctrl + L", "Clear Prompt (or force-discard :q! when editing a doc)"),
                    ("Up / Down  (Ctrl+↑/↓)", "Recall previous / next prompt in session"),
                    ("Ctrl + Z / Ctrl+Shift+Z", "Undo / Redo in Prompt (Vim: u / U)"),
                    ("Ctrl + BkSp / Del", "Delete word left / right"),
                    ("Ctrl+C/V/X & Ctrl+Shift+V", "Copy / Paste / Cut (works in all Vim modes)"),
                    ("Tab / → (or Ctrl+Space)", "Accept Fish ghost / history hint; Ctrl+Space menu"),
                    ("Right-click (in Prompt)", "Spell suggestions, dictionary & edit menu"),
                    ("Prompt rail ( /  /  / )", "Toggle Vim (/vim), Spell (/spell), History, Cursor blink"),
                    ("Vim Help (? or :help)", "Open dedicated Prompt Vim reference sheet"),
                ],
            ),
        ]

        cols = tk.Frame(win, bg=bg)
        cols.pack(fill="both", expand=True, padx=18, pady=(2, 10))

        def _build_column(parent: tk.Widget, secs: list[tuple[str, list[tuple[str, str]]]], side_pad: tuple[int, int]) -> None:
            col = tk.Frame(parent, bg=bg)
            col.pack(side="left", fill="both", expand=True, padx=side_pad)
            for idx, (title, rows) in enumerate(secs):
                card = tk.Frame(col, bg=panel, highlightthickness=1, highlightbackground=border, bd=0)
                card.pack(fill="x", pady=(0 if idx == 0 else 10, 0))
                tk.Label(
                    card,
                    text=title,
                    bg=panel,
                    fg=accent,
                    font=("sans-serif", small_sz, "bold"),
                    anchor="w",
                ).pack(fill="x", padx=12, pady=(8, 4))
                grid = tk.Frame(card, bg=panel)
                grid.pack(fill="x", padx=12, pady=(0, 8))
                for r_i, (combo, desc) in enumerate(rows):
                    tk.Label(
                        grid,
                        text=combo,
                        bg=bg,
                        fg=text,
                        font=key_font,
                        padx=6,
                        pady=2,
                        anchor="w",
                    ).grid(row=r_i, column=0, sticky="w", pady=2, padx=(0, 10))
                    tk.Label(
                        grid,
                        text=desc,
                        bg=panel,
                        fg=text,
                        font=("sans-serif", small_sz),
                        anchor="w",
                    ).grid(row=r_i, column=1, sticky="w", pady=2)

        _build_column(cols, sections_left, (0, 8))
        _build_column(cols, sections_right, (8, 0))

        footer = tk.Frame(win, bg=bg)
        footer.pack(fill="x", padx=18, pady=(2, 14))
        close_btn = ttk.Button(
            footer,
            text="\uf00d  Close",
            command=_close,
            style="Secondary.TButton",
        )
        close_btn.pack(side="left")
        ttk.Button(
            footer,
            text="\ue62b  Vim Help",
            command=lambda: (_close(), self._open_vim_help_dialog()),
            style="TButton",
        ).pack(side="left", padx=(8, 0))
        tk.Label(
            footer,
            text="Double-click the horizontal sash to reset Prompt height to 6 lines",
            bg=bg,
            fg=muted,
            font=("sans-serif", max(MIN_FONT_SIZE, small_sz - 1)),
        ).pack(side="right")

        win.bind("<Escape>", lambda _e: (_close(), "break")[1])
        win.bind("<Control-slash>", lambda _e: (_close(), "break")[1])
        win.bind("<Control-KP_Divide>", lambda _e: (_close(), "break")[1])

        win.update_idletasks()
        px = self.winfo_rootx() + max(20, (self.winfo_width() - win.winfo_reqwidth()) // 2)
        py = self.winfo_rooty() + max(20, (self.winfo_height() - win.winfo_reqheight()) // 2)
        win.geometry(f"+{px}+{py}")
        close_btn.focus_set()
        win.after_idle(close_btn.focus_set)

    def _open_vim_help_dialog(self) -> None:
        """Open a dedicated themed reference modal for Prompt Vim mode (? in Normal, :help, or Ctrl+/ button)."""
        ThemedDropdown.close_any()
        self._hide_tooltip()
        if self._vim_help_win is not None:
            try:
                if self._vim_help_win.winfo_exists():
                    self._vim_help_win.destroy()
                    self._vim_help_win = None
                    return
            except Exception:
                self._vim_help_win = None

        bg = self._theme["bg"]
        panel = self._theme["panel"]
        text = self._theme["text"]
        accent = self._theme["accent"]
        muted = self._theme["muted"]
        border = self._computed_colors["border_subtle"]
        ui_sz = self._font_size
        small_sz = max(MIN_FONT_SIZE, ui_sz - 1)
        key_font = ("monospace", small_sz, "bold")

        win = tk.Toplevel(self)
        self._vim_help_win = win
        win.title("Prompt Vim Reference")
        win.configure(bg=bg)
        win.resizable(False, False)
        win.transient(self)

        def _close() -> None:
            self._vim_help_win = None
            try:
                win.destroy()
            except Exception:
                pass
            try:
                self.prompt_text.focus_set()
            except Exception:
                pass

        win.protocol("WM_DELETE_WINDOW", _close)

        hdr = tk.Frame(win, bg=bg)
        hdr.pack(fill="x", padx=18, pady=(14, 8))
        tk.Label(
            hdr,
            text="\ue62b",
            bg=bg,
            fg=accent,
            font=("monospace", ui_sz + 8, "bold"),
        ).pack(side="left", padx=(0, 10))
        hdr_text = tk.Frame(hdr, bg=bg)
        hdr_text.pack(side="left", fill="x", expand=True)
        tk.Label(
            hdr_text,
            text="Prompt Vim Mode Reference",
            bg=bg,
            fg=accent,
            font=("sans-serif", ui_sz + 2, "bold"),
        ).pack(anchor="w")
        tk.Label(
            hdr_text,
            text="Toggle via rail icon (\ue62b) or /vim  •  Open anytime with ? in Normal mode or :help",
            bg=bg,
            fg=muted,
            font=("sans-serif", small_sz),
        ).pack(anchor="w", pady=(2, 0))

        sections_left = [
            (
                "Modes & Entry",
                [
                    ("Esc", "Return to Normal mode (or cancel pending count/op)"),
                    ("i / a", "Insert before / append after cursor"),
                    ("I / A", "Insert at first non-blank / append at end of line"),
                    ("o / O", "Open new line below / above and enter Insert"),
                    ("s / S", "Substitute char(s) / change whole line(s)"),
                    ("v / V", "Visual (character) / Visual Line selection"),
                    (":", "Open Vim Ex command bar inside Prompt"),
                    ("?  or  :help", "Toggle this Prompt Vim reference"),
                ],
            ),
            (
                "Motions & Jumping  (all support [N] count)",
                [
                    ("h / j / k / l", "Left / down / up / right (arrows also work)"),
                    ("w / b / e", "Next word / prev word / end of word"),
                    ("W / B / E", "Next / prev / end of WORD (skips punctuation & URLs)"),
                    ("ge / gE", "Backward to end of previous word / WORD"),
                    ("0 / ^ / $", "Line start / first non-blank / line end"),
                    ("_ / + / -", "First non-blank (current / next / prev line)"),
                    ("gg / G", "Top / bottom of prompt  (5gg or 5G → jump to line 5)"),
                    ("{ / }", "Jump backward / forward by paragraph"),
                    ("%", "Jump to matching bracket  ( )  [ ]  { }"),
                    ("f / t / F / T + ch", "Find / till char forward or backward on line"),
                    ("; / ,", "Repeat last f/t/F/T forward / in reverse"),
                ],
            ),
            (
                "Counts, Repeat & Undo",
                [
                    ("[N]<cmd>", "Repeat motion or edit N times (2dd, 5j, 2W, 3x, 2p)"),
                    ("<op>[N]<mot>", "Operator + count + motion (d2w, d2W, c2B, 2d2w)"),
                    (".  /  [N].", "Dot-repeat last edit (optionally with new count N)"),
                    ("u / U", "Undo / Redo (also Ctrl+Z / Ctrl+Shift+Z)"),
                ],
            ),
        ]
        sections_right = [
            (
                "Operators & Edits  (clipboard-synced)",
                [
                    ("dd / yy / cc", "Delete / yank / change line (2dd = 2 lines, 3yy = 3)"),
                    ("D / C / Y", "Delete / change to line end; yank full line(s)"),
                    ("d / c / y + mot", "Operate over motion (dw, dW, cw, cW, df,, d%, dG, d})"),
                    ("x / X", "Delete char under / left of cursor (3x = 3 chars)"),
                    ("r<ch>", "Replace char(s) under cursor (3r- = ---)"),
                    ("~", "Toggle case of char(s) (5~ = 5 chars)"),
                    (">> / <<", "Indent / dedent line(s) by 2 spaces (2>> = 2 lines)"),
                    ("J", "Join line with next (3J joins 3 lines cleanly)"),
                    ("p / P", "Paste clipboard after / before cursor (2p pastes 2×)"),
                ],
            ),
            (
                "Text Objects  (d / c / y  or  Visual v)",
                [
                    ("iw / aw", "Inner / around word  (ciw, daw, viw)"),
                    ("iW / aW", "Inner / around WORD  (diW skips flags/paths/URLs)"),
                    ("ip / ap", "Inner / around paragraph  (dip, yip, cip)"),
                    ("i\" / a\"  i' / a'  i` / a`", "Inner / around quotes  (ci\", da')"),
                    ("i( / a(  ib / ab", "Inner / around parentheses  (da(, ci))"),
                    ("i[ / a[   i{ / a{   i< / a<", "Inner / around [ ], { } (iB/aB), < >"),
                ],
            ),
            (
                "Visual Mode Extras",
                [
                    ("y / d / x / c / p", "Yank / delete / change / replace selection"),
                    ("> / <", "Indent / dedent selected lines"),
                    ("~ / u / U", "Swap case / lowercase / UPPERCASE selection"),
                    ("o", "Swap selection anchor and cursor"),
                ],
            ),
            (
                "Ex Commands  (:)",
                [
                    (":w / :wq / :x / :send", "Send prompt (or :w save / :wq,:x commit Workspace file)"),
                    (":q / :q! / :clear", "Clear prompt (or Cancel / Force-discard Workspace file)"),
                    (":s/a/b/[gi]  :%s/a/b/[gi]", "Regex substitute on current line / whole prompt"),
                    (":<N>  /  :noh", "Jump to line N / clear selection highlight"),
                    (":set spell|nospell|novim", "Toggle spellcheck or disable Vim mode"),
                    (":render :copy :compact", "Delegates slash commands directly from : bar"),
                ],
            ),
        ]

        cols = tk.Frame(win, bg=bg)
        cols.pack(fill="both", expand=True, padx=18, pady=(2, 10))

        def _build_col(parent: tk.Widget, secs: list[tuple[str, list[tuple[str, str]]]], side_pad: tuple[int, int]) -> None:
            col = tk.Frame(parent, bg=bg)
            col.pack(side="left", fill="both", expand=True, padx=side_pad)
            for idx, (title, rows) in enumerate(secs):
                card = tk.Frame(col, bg=panel, highlightthickness=1, highlightbackground=border, bd=0)
                card.pack(fill="x", pady=(0 if idx == 0 else 8, 0))
                tk.Label(
                    card,
                    text=title,
                    bg=panel,
                    fg=accent,
                    font=("sans-serif", small_sz, "bold"),
                    anchor="w",
                ).pack(fill="x", padx=12, pady=(7, 3))
                grid = tk.Frame(card, bg=panel)
                grid.pack(fill="x", padx=12, pady=(0, 7))
                for r_i, (combo, desc) in enumerate(rows):
                    tk.Label(
                        grid,
                        text=combo,
                        bg=bg,
                        fg=text,
                        font=key_font,
                        padx=6,
                        pady=1,
                        anchor="w",
                    ).grid(row=r_i, column=0, sticky="w", pady=1, padx=(0, 10))
                    tk.Label(
                        grid,
                        text=desc,
                        bg=panel,
                        fg=text,
                        font=("sans-serif", small_sz),
                        anchor="w",
                    ).grid(row=r_i, column=1, sticky="w", pady=1)

        _build_col(cols, sections_left, (0, 8))
        _build_col(cols, sections_right, (8, 0))

        footer = tk.Frame(win, bg=bg)
        footer.pack(fill="x", padx=18, pady=(2, 14))
        close_btn = ttk.Button(
            footer,
            text="\uf00d  Close",
            command=_close,
            style="Secondary.TButton",
        )
        close_btn.pack(side="left")
        ttk.Button(
            footer,
            text="\uf11c  UI Shortcuts (Ctrl+/)",
            command=lambda: (_close(), self._open_shortcuts_dialog()),
            style="TButton",
        ).pack(side="left", padx=(8, 0))
        tk.Label(
            footer,
            text="Clipboard & app chords (Ctrl+C/V/X/A/Z/R/L/F/M/Enter) stay active in all Vim modes",
            bg=bg,
            fg=muted,
            font=("sans-serif", max(MIN_FONT_SIZE, small_sz - 1)),
        ).pack(side="right")

        win.bind("<Escape>", lambda _e: (_close(), "break")[1])
        win.bind("q", lambda _e: (_close(), "break")[1])
        win.bind("?", lambda _e: (_close(), "break")[1])

        self._center_dialog(win)
        close_btn.focus_set()
        win.after_idle(close_btn.focus_set)

    def _open_theme_dialog(self) -> None:
        """Open a floating theme & font editor with Omarchy theme sync and live preview."""
        ThemedDropdown.close_any()
        win = tk.Toplevel(self)
        win.title("Theme & Font")
        win.configure(bg=self._theme["bg"])
        win.resizable(False, False)

        color_defs = [
            ("bg",     "Background"),
            ("panel",  "Panels / Fields"),
            ("text",   "Text"),
            ("accent", "Accent"),
            ("muted",  "Muted / Labels"),
        ]

        omarchy_themes = _discover_omarchy_themes()
        current_omarchy = _load_omarchy_current_theme()

        working = dict(self._theme)
        swatches: dict[str, tk.Label] = {}
        hex_labels: dict[str, tk.Label] = {}
        font_size_var = tk.IntVar(value=self._font_size)
        follow_var = tk.BooleanVar(value=self._follow_omarchy_theme)
        ui_sz = self._font_size
        accent_fg = self._computed_colors["accent_fg"]

        def refresh_swatches() -> None:
            for k, sw in swatches.items():
                sw.configure(bg=working[k])
                hex_labels[k].configure(text=working[k])

        def preview_working(disable_auto_sync: bool = False) -> None:
            if disable_auto_sync and follow_var.get():
                follow_var.set(False)
                self._follow_omarchy_theme = False
            self._theme.update(working)
            self._apply_theme_live()
            self._save_config()

        tk.Label(
            win,
            text="Theme & Font Editor",
            bg=self._theme["bg"],
            fg=self._theme["accent"],
            font=("sans-serif", ui_sz + 1, "bold"),
            pady=8,
        ).pack()

        # Font size controls
        font_row = tk.Frame(win, bg=self._theme["bg"])
        font_row.pack(fill="x", padx=16, pady=(2, 8))
        tk.Label(
            font_row,
            text="Font Size (Ctrl +/-/0):",
            bg=self._theme["bg"],
            fg=self._theme["text"],
            font=("sans-serif", ui_sz),
        ).pack(side="left", padx=(0, 8))

        def step_font(delta: int) -> None:
            new_val = max(MIN_FONT_SIZE, min(MAX_FONT_SIZE, font_size_var.get() + delta))
            font_size_var.set(new_val)
            self._set_font_size(new_val)

        tk.Button(
            font_row, text="−", bg=self._theme["panel"], fg=self._theme["text"],
            relief="flat", font=("sans-serif", ui_sz, "bold"), width=3,
            cursor="hand2", command=lambda: step_font(-1),
        ).pack(side="left")
        tk.Label(
            font_row, textvariable=font_size_var, bg=self._theme["bg"], fg=self._theme["accent"],
            font=("monospace", ui_sz, "bold"), width=4,
        ).pack(side="left", padx=4)
        tk.Button(
            font_row, text="+", bg=self._theme["panel"], fg=self._theme["text"],
            relief="flat", font=("sans-serif", ui_sz, "bold"), width=3,
            cursor="hand2", command=lambda: step_font(1),
        ).pack(side="left")

        # Omarchy live sync section
        if current_omarchy is not None:
            om_name, om_colors = current_omarchy
            om_row = tk.Frame(win, bg=self._theme["bg"])
            om_row.pack(fill="x", padx=16, pady=(2, 6))

            def sync_current_omarchy() -> None:
                latest = _load_omarchy_current_theme()
                colors_to_use = latest[1] if latest else om_colors
                working.update(colors_to_use)
                refresh_swatches()
                self._omarchy_generation = _read_omarchy_generation()
                preview_working(disable_auto_sync=False)
                self.status_var.set(f"Applied Omarchy theme '{latest[0] if latest else om_name}' — saved")

            def on_toggle_follow() -> None:
                self._follow_omarchy_theme = follow_var.get()
                if self._follow_omarchy_theme:
                    sync_current_omarchy()
                else:
                    self._save_config()
                    self.status_var.set("Omarchy auto-sync disabled — saved")

            tk.Button(
                om_row,
                text=f"Sync Omarchy ({om_name})",
                bg=self._theme["accent"],
                fg=accent_fg,
                relief="flat",
                font=("sans-serif", max(MIN_FONT_SIZE, ui_sz - 1), "bold"),
                padx=10,
                pady=5,
                cursor="hand2",
                command=sync_current_omarchy,
            ).pack(side="left")
            tk.Checkbutton(
                om_row,
                text="Auto-sync live",
                variable=follow_var,
                command=on_toggle_follow,
                bg=self._theme["bg"],
                fg=self._theme["text"],
                selectcolor=self._theme["panel"],
                activebackground=self._theme["bg"],
                activeforeground=self._theme["accent"],
                font=("sans-serif", max(MIN_FONT_SIZE, ui_sz - 1)),
            ).pack(side="left", padx=(10, 0))

        # Theme pickers (Omarchy + Built-in) using Hyprland-safe ThemedDropdown
        pickers = tk.Frame(win, bg=self._theme["bg"])
        pickers.pack(fill="x", padx=16, pady=(4, 8))
        pick_font = ("sans-serif", max(MIN_FONT_SIZE, ui_sz - 1))

        if omarchy_themes:
            tk.Label(
                pickers, text="Omarchy Themes:", bg=self._theme["bg"], fg=self._theme["muted"],
                font=pick_font, width=16, anchor="w",
            ).grid(row=0, column=0, pady=4, sticky="w")
            om_var = tk.StringVar(value=current_omarchy[0] if current_omarchy else "")

            def on_omarchy_pick(chosen: str) -> None:
                if chosen in omarchy_themes:
                    working.update(omarchy_themes[chosen])
                    refresh_swatches()
                    preview_working(disable_auto_sync=True)
                    self.status_var.set(f"Theme '{chosen}' — saved")

            om_dd = ThemedDropdown(
                pickers,
                textvariable=om_var,
                values=list(omarchy_themes.keys()),
                readonly=True,
                width=22,
                font=pick_font,
                theme=self._theme,
                computed=self._computed_colors,
                on_select=on_omarchy_pick,
                max_visible=8,
            )
            om_dd.grid(row=0, column=1, padx=(6, 0), pady=4, sticky="ew")

        tk.Label(
            pickers, text="Extra Themes:", bg=self._theme["bg"], fg=self._theme["muted"],
            font=pick_font, width=16, anchor="w",
        ).grid(row=1, column=0, pady=4, sticky="w")
        bi_var = tk.StringVar(value="")

        def on_builtin_pick(chosen: str) -> None:
            if chosen in BUILTIN_THEMES:
                working.update(BUILTIN_THEMES[chosen])
                refresh_swatches()
                preview_working(disable_auto_sync=True)
                self.status_var.set(f"Theme '{chosen}' — saved")

        bi_dd = ThemedDropdown(
            pickers,
            textvariable=bi_var,
            values=list(BUILTIN_THEMES.keys()),
            readonly=True,
            width=22,
            font=pick_font,
            theme=self._theme,
            computed=self._computed_colors,
            on_select=on_builtin_pick,
            max_visible=8,
        )
        bi_dd.grid(row=1, column=1, padx=(6, 0), pady=4, sticky="ew")

        # Custom color swatches
        grid = tk.Frame(win, bg=self._theme["bg"])
        grid.pack(padx=16, pady=4)

        for i, (key, label) in enumerate(color_defs):
            tk.Label(
                grid, text=label, bg=self._theme["bg"], fg=self._theme["text"],
                font=("sans-serif", ui_sz), width=18, anchor="w",
            ).grid(row=i, column=0, pady=4)
            swatch = tk.Label(grid, bg=working[key], width=4, relief="ridge", cursor="hand2")
            swatch.grid(row=i, column=1, padx=(8, 4))
            hex_lbl = tk.Label(
                grid, text=working[key], bg=self._theme["bg"],
                fg=self._theme["muted"], font=("monospace", max(MIN_FONT_SIZE, ui_sz - 1)), width=9,
            )
            hex_lbl.grid(row=i, column=2)
            swatches[key] = swatch
            hex_labels[key] = hex_lbl

            def pick(k=key, lbl=label, sw=swatch, hl=hex_lbl, w=working):
                result = colorchooser.askcolor(color=w[k], title=f"Choose {k}", parent=win)
                if result and result[1]:
                    w[k] = result[1]
                    sw.configure(bg=result[1])
                    hl.configure(text=result[1])
                    preview_working(disable_auto_sync=True)
                    self.status_var.set(f"Theme color ({lbl}) updated — saved")

            swatch.bind("<Button-1>", lambda e, fn=pick: fn())
            hex_lbl.bind("<Button-1>", lambda e, fn=pick: fn())

        def apply_and_save() -> None:
            self._theme.update(working)
            self._follow_omarchy_theme = follow_var.get()
            self._font_size = max(MIN_FONT_SIZE, min(MAX_FONT_SIZE, font_size_var.get()))
            self._apply_theme_live()
            self._save_config()
            win.configure(bg=self._theme["bg"])
            self.status_var.set("Theme & font settings — saved")

        def reset_defaults() -> None:
            latest = _load_omarchy_current_theme()
            working.update(latest[1] if latest else DEFAULT_THEME)
            font_size_var.set(DEFAULT_FONT_SIZE)
            refresh_swatches()
            self._font_size = DEFAULT_FONT_SIZE
            preview_working(disable_auto_sync=False)
            self.status_var.set("Theme & font reset to defaults — saved")

        btn_row = tk.Frame(win, bg=self._theme["bg"])
        btn_row.pack(padx=16, pady=(8, 14))
        tk.Button(
            btn_row, text="Apply", bg=self._theme["accent"],
            fg=accent_fg, relief="flat", font=("sans-serif", ui_sz, "bold"),
            padx=14, pady=6, cursor="hand2", command=apply_and_save,
        ).pack(side="left")
        tk.Button(
            btn_row, text="Reset Defaults", bg=self._theme["panel"],
            fg=self._theme["text"], relief="flat", font=("sans-serif", max(MIN_FONT_SIZE, ui_sz - 1)),
            padx=10, pady=6, cursor="hand2", command=reset_defaults,
        ).pack(side="left", padx=8)
        close_btn = ttk.Button(
            btn_row,
            text="\uf00d  Close",
            command=win.destroy,
            style="Secondary.TButton",
        )
        close_btn.pack(side="left")

        def _on_theme_escape(_e: tk.Event) -> str:
            if ThemedDropdown.close_any():
                return "break"
            win.destroy()
            return "break"

        win.bind("<Escape>", _on_theme_escape)
        close_btn.focus_set()
        win.after_idle(close_btn.focus_set)

    def _on_close(self) -> None:
        self._cancel_event.set()
        if self._active_resp is not None:
            try:
                self._active_resp.close()  # type: ignore[attr-defined]
            except Exception:
                pass
            self._active_resp = None
        if self._save_config_after_id is not None:
            try:
                self.after_cancel(self._save_config_after_id)
            except Exception:
                pass
            self._save_config_after_id = None
        cur_sess = self.session_var.get()
        if cur_sess:
            self._stash_session_draft(cur_sess)
            self._dirty_sessions.add(cur_sess)
        self._capture_pane_positions()
        if self._claimed_session or self._dirty_sessions or self._deleted_sessions or self._renamed_sessions or self._order_dirty:
            self._save_config()
        _remove_instance_presence()
        self.destroy()

    def _autoname_session_from_prompt(self, prompt: str) -> None:
        """Rename the current session based on the first prompt if it's still a default name."""
        current = self.session_var.get()
        if not current:
            return
        existing_text = self.sessions.get(current, "")
        # Only rename if no prior content and the name looks like the default.
        if existing_text.strip():
            return
        if not current.lower().startswith("session"):
            return
        words = prompt.strip().split()
        if not words:
            return
        base_title = " ".join(words[:5])[:40].rstrip(".;,:-")
        if not base_title:
            return
        new_name = base_title
        suffix = 2
        while new_name in self.sessions:
            new_name = f"{base_title} ({suffix})"
            suffix += 1
        # Preserve session order when renaming in place.
        self.sessions = {
            (new_name if k == current else k): v for k, v in self.sessions.items()
        }
        if current in self.session_messages:
            self.session_messages[new_name] = self.session_messages.pop(current)
        if current in self.session_ctx_used:
            self.session_ctx_used[new_name] = self.session_ctx_used.pop(current)
        if current in self.session_skills:
            self.session_skills[new_name] = self.session_skills.pop(current)
        if current in self.session_online:
            self.session_online[new_name] = self.session_online.pop(current)
        if current in self.session_images:
            self.session_images[new_name] = self.session_images.pop(current)
        if current in self.session_comfy_enabled:
            self.session_comfy_enabled[new_name] = self.session_comfy_enabled.pop(current)
        if current in self.session_comfy_settings:
            self.session_comfy_settings[new_name] = self.session_comfy_settings.pop(current)
        if current in self.session_workspaces:
            self.session_workspaces[new_name] = self.session_workspaces.pop(current)
        if self._editing_workspace_file is not None and self._editing_workspace_file.get("session") == current:
            self._editing_workspace_file["session"] = new_name
        if current in self.session_models:
            self.session_models[new_name] = self.session_models.pop(current)
        if current in self.session_apis:
            self.session_apis[new_name] = self.session_apis.pop(current)
        if current in self.session_model_settings:
            self.session_model_settings[new_name] = self.session_model_settings.pop(current)
        if current in self.session_compress_info:
            self.session_compress_info[new_name] = self.session_compress_info.pop(current)
        self._renamed_sessions.append((current, new_name))
        self._dirty_sessions.add(new_name)
        if self._claimed_session == current:
            self._claim_session(new_name)
        self.session_var.set(new_name)
        self._populate_sessions()
        self._save_config()


def main() -> None:
    app = OllamaGUI()
    app.mainloop()


if __name__ == "__main__":
    main()
