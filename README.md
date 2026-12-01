# ABR — Automatic Batch Renamer

Lightweight, rootless Podman Web UI (`http://127.0.0.1:8490`) for batch-renaming Jellyfin/Plex media and project files with **reusable saved rules**, **one-click Jellyfin/Plex cleanup presets**, **live color-coded diff previews**, **automatic file-extension protection**, and **one-click batch undo**.

## Key Features
- **Extensions Always Preserved:** Operates strictly on filename stems (`Path.stem`) so `.mkv`, `.mp4`, `.nfo`, and `.srt` extensions are never modified.
- **Jellyfin & Plex Ready (`+ JF` Toggle):** One-click toggle that adds and activates starter rules (`Strip [Bracketed Tags]`, `Dots -> Spaces`, `Underscores -> Spaces`, `Strip 1080p`/`2160p`, and `Insert ' - ' before S01E`) with `JF` badges and descriptions.
- **Three Clean Rule Actions:** **Replace** (`⇄`), **Add** (`＋` at index, before, or after anchor text), and **Remove** (`✂` matching text, index range, or `[bracketed]` tags) with `First` / `Last` / `All` occurrence control.
- **Collision Guard & Culprit Highlighting:** Blocks duplicate destination names before touching disk and highlights the exact rule (`⚠`) causing a collision.
- **Extension Filtering & Per-File Selection:** Ignore metadata/subtitle extensions (`Ignore ext: nfo, srt`), browse subfolders, `Shift+Click` ranges, and roll back any batch with **↩ Undo**.

## Quick Install (Rootless Podman Quadlet)
```bash
git clone https://github.com
cd abr
./install.sh
```
Open **`http://127.0.0.1:8490`** in your browser.

## Credits
Conceived, user-tested, and UX-refined by **Chris** — whose real-world media library workflows shaped the compact rules sidebar, pop-up rule builder, Jellyfin/Plex toggle presets, extension filtering, and collision-rule highlighting.
