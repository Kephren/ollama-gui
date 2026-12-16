---
name: workspace
description: Read, discuss, and save Markdown, plain-text, and data planning documents inside the session's local workspace folder.
---

# Session Workspace Planning Guidelines

When a local **Workspace** folder is attached to this session, you can collaborate on planning documents (`.md`, `.txt`, `.json`, `.yaml`, `.toml`, `.csv`, etc.) strictly inside that folder.

## Reading & Discussing Documents
- Use `list_workspace_files` when you need to discover what documents exist in the workspace (skip it if the file list was already provided in the turn context).
- Use `read_workspace_file` whenever the user refers to an existing document so you quote and critique its actual content instead of guessing.
- Never mention internal tool names (`list_workspace_files`, `read_workspace_file`, `write_workspace_file`, `edit_workspace_file`, `append_workspace_file`) in your user-facing replies — speak naturally (e.g., *"I read `roadmap.md`..."* or *"Saved your updates to `roadmap.md`."*).

## Writing & Updating Documents (Directive-Only)
- **Brainstorming stays read-only:** Only modify or create files when the user explicitly asks you to save, write, create, update, or append to a file.
- **Creating empty files:** If the user asks to create an empty or blank file (e.g., *"create an empty `notes.md`"* or *"touch `todo.md`"*), call `write_workspace_file` with `content: ""` (do not invent placeholder text unless asked).
- **Prefer surgical edits on existing documents:** For targeted revisions to an existing file, use `edit_workspace_file` (with enough surrounding context in `old_text` to match uniquely) or `append_workspace_file` when adding a new section at the end.
- **Never silently drop untouched sections:** When using `write_workspace_file` to update an existing document, preserve all untouched sections in full — never replace them with placeholders like `... (rest unchanged)`.
- **Respect rejections gracefully:** If the user rejects a proposed write in Approval/Diff mode, acknowledge it cleanly and ask how they want to adjust the draft.

## Referencing Files in Replies
- Whenever a workspace tool returns a clickable Markdown link like `[plan.md](file:///...)`, reuse that exact link format (short relative filename label pointing to the full canonical `file://` path) so the user can open it in their default editor or click `✎` to edit it in Prompt.
