# ABR — Automatic Batch Renamer

**Status:** `v1.1.0-beta` — Feature-complete public beta.

ABR is a lightweight, rootless-container Web GUI for batch-renaming **any file collection**—from digitized family photo archives, scanned documents, and music folders to Jellyfin and Plex media libraries—with **reusable saved rules**, **custom rule groups**, **one-click Jellyfin/Plex cleanup presets**, **live colorblind-safe diff previews**, **automatic file-extension protection**, and **one-click batch undo**.

## Key Features

- **Custom Rule Groups (For Any Workflow):** Assign any **Group** name (such as `Photos`, `Docs`, `Music`, or `JF`) when creating or editing rules to organize them into collapsible sections with a **one-click group toggle** at the top of the rules pane.
- **Extensions Always Preserved:** Operates strictly on filename stems (`Path.stem`) so `.jpg`, `.pdf`, `.flac`, `.mkv`, `.mp4`, and `.srt` extensions are never modified.
- **Jellyfin & Plex Ready (`+ JF` Toggle):** One-click toggle that adds and activates starter rules (`Strip [Bracketed Tags]`, `Dots -> Spaces`, `Underscores -> Spaces`, `Strip 1080p`/`2160p`, and `Insert ' - ' before S01E`) with `JF` badges and descriptions.
- **Three Clean Rule Actions:** **Replace** (`⇄`), **Add** (`＋` at index, before, or after anchor text), and **Remove** (`✂` matching text, index range, or `[bracketed]` tags) with `First` / `Last` / `All` occurrence control.
- **Collision Guard & Culprit Highlighting:** Blocks duplicate destination names before touching disk and highlights the exact rule (`⚠`) causing a collision.
- **Extension Filtering & Per-File Selection:** Ignore metadata/subtitle extensions (`Ignore ext: nfo, srt`), browse subfolders, `Shift+Click` ranges, and roll back any batch with **↩ Undo**.
* **Optional LAN Login Guard:** Binds to `127.0.0.1` by default, or exposes on your LAN with `ABR_WEB_PASSWORD` enabled to require a session login prompt.

---

## Quick Start

One command downloads the standalone installer, fetches the latest pre-built container image, and registers the systemd service:

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/deadlinkuser/abr/main/abr-install.sh)"
```

> **Note:** Run as your standard user (do **not** use `sudo`), and avoid `bash <(curl ...)` process substitution.

Then open **`http://127.0.0.1:8490`** in your browser.

### Everyday Lifecycle Commands
```bash
~/abr-install.sh --upgrade     # Backs up config/, pulls latest image, and restarts ABR
~/abr-install.sh --backup      # Saves a lightweight data/ archive to ~/backups/abr/
~/abr-install.sh --uninstall   # Removes container/service while keeping ~/containers/abr safe
```

---



## Accessing ABR

* **On the host computer:** Open **`http://127.0.0.1:8490`** in your browser.
* **From other devices on your LAN:** During setup, answer **`y`** when prompted **`Allow LAN access? (y/N)`** (and optionally set a Web GUI username/password, or configure it anytime via the top-bar **Security** button), then open **`http://<your-host-lan-ip>:8490`**.


## Reporting Issues & Feedback

* **GitHub:** Open a [GitHub Issue](https://github.com).
* **No GitHub Account?** Email **`deadlinkuser [at] proton [dot] me`** (or click **Email Feedback** in the Web UI) with a quick description of your setup and what happened.

## Companion Projects

* **[AVF — Automatic Video Finder](https://github.com/deadlinkuser/avf):** Read-only media library scanner that finds oversized or legacy-codec folders and queues them directly into AVE.
* **[easy-jellyfin-setup](https://github.com/deadlinkuser/easy-jellyfin-setup):** Rootless container installer and backup utility for Jellyfin Media Server—pair it with ABR to keep your media library compact, standardized, and direct-play friendly.
* **[AVE — Automatic Video Encoder](https://github.com/deadlinkuser/ave):** Rootless automatic video encoder container—pair it with ABR to keep your media library compact, standardized, and direct-play friendly.

---


## Credits

Conceived, user-tested, and UX-refined by **Chris** — whose real-world media library workflows shaped the compact rules sidebar, pop-up rule builder, Jellyfin/Plex toggle presets, extension filtering, and collision-rule highlighting.

## Feedback & Bug Reports

Feedback, feature ideas, and bug reports are always welcome!
* See **[REPORTING_BUGS.txt](REPORTING_BUGS.txt)** for step-by-step instructions on exporting logs.
* Submit feedback or issues anytime at **[GitHub Issues](https://github.com/deadlinkuser/abr/issues)**.

## License

Licensed under the **GNU Affero General Public License v3.0 (AGPLv3)**. See [LICENSE](LICENSE) for full terms.
