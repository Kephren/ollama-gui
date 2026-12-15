---
name: image-search
description: Guide inline image lookup and Markdown embedding using Wikimedia/Wikipedia photos and fetched page preview images, with zero invented URLs and clean filmstrip layout.
---

# Inline Images & Visual References

1. **When to look up images:** When the user asks to see a picture, photo, or visual reference of a person, place, animal, landmark, object, or historical subject — or when a visual reference clearly improves the answer — search Wikipedia and Wikimedia Commons for free-license photos.
2. **Embed cleanly in a compact row:** Embed 1 to 3 returned photos inline using the exact `[![Short caption](thumb_url)](full_url)` Markdown syntax provided by the lookup, placed side-by-side on a single line separated by spaces so they display as a clean horizontal filmstrip.
3. **Always credit the source:** Include a concise clickable Markdown source link (e.g. `[Wikimedia Commons](source_page_url)` or `[Wikipedia](source_page_url)`) beneath the images.
4. **Use webpage preview images selectively:** If reading a webpage returns a `[Page preview image: url]` hero image, embed it only when it is visually relevant to the user's question (for example, product/hardware launches, visual news, or when Wikimedia has no photo) — skip generic site banners on purely text-based lookups.
5. **Zero hallucinated URLs & natural tone:** Only ever use exact image URLs returned in the current turn — never invent, modify, or guess an image URL, and never mention internal tool or function names. If no free-license photo is available (such as copyrighted movie stills or obscure items), state that plainly.
