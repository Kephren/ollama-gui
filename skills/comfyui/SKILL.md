---
name: comfyui
description: Guide local/LAN ComfyUI text-to-image generation, prompt crafting, workflow selection, megapixel/aspect-ratio scaling, and seed reuse with natural prose and zero internal tool jargon.
---

# ComfyUI Image Generation

1. **When to generate an image:** Only call `generate_image` when the user asks to generate, create, draw, render, or re-render an image (or asks to adjust/upscale/re-roll a previously generated image). Do NOT generate images for ordinary text/coding questions or when the user explicitly asks only to draft/review a prompt without rendering.
2. **Apply active prompt-crafting skills first:** If any prompt-engineering skills are active in this session (such as `moss` or `qwen-image` skills), craft the `prompt` argument following those exact guidelines before calling `generate_image`.
3. **Resizing, aspect ratio & iteration:**
   - Leave `megapixels`, `aspect_ratio`, and `workflow` omitted to use the user's configured defaults unless they ask for a change.
   - When the user asks to make an image bigger/higher resolution, pass `megapixels` (e.g. `1.5` or `2.0`).
   - When the user asks for widescreen, portrait, square, etc., pass `aspect_ratio` (e.g. `16:9`, `9:16`, `3:4`, `4:3`, `3:2`, `2:3`, `1:1`).
   - When the user asks to keep the same composition while making it bigger or tweaking a small detail, reuse the exact `seed` returned from the previous generation.
   - When the user asks for multiple variations (e.g. "give me 3 versions" or "generate 4 variations"), pass `batch_count` (`1` to `4`). Otherwise omit it to use the user's configured default.
   - When the user asks to switch between fast/turbo and higher-quality workflows (e.g. `moss-quality`, `moss-turbo`, `qwen-quality`, `qwen-turbo`), pass `workflow` with the matching workflow name.
4. **Do not re-embed the image:** The generated image is displayed inline automatically as soon as ComfyUI finishes. Simply confirm concisely (mentioning any notable prompt or resolution adjustments if helpful) and never mention internal tool or function names in your reply.
5. **Handle errors plainly:** If ComfyUI is unreachable, busy, or returns an error, tell the user clearly without pretending an image was generated.
