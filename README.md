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

## Companion Projects

* **[AID — All Inclusive Dashboard](https://https://github.comdeadlinkuser/aid):** Central home server hub to launch, manage, back up, and update your apps.
* **[easy-jellyfin-setup](https://https://github.comdeadlinkuser/easy-jellyfin-setup):** Rootless container installer and backup utility for Jellyfin Media Server.
* **[AVE — Automatic Video Encoder](https://https://github.comdeadlinkuser/ave):** Predictable watch-to-output video transcoding queue with optional VAAPI hardware acceleration.
* **[AVF — Automatic Video Finder](https://https://github.comdeadlinkuser/avf):** Read-only media scanner that finds oversized or legacy-codec folders and queues them into AVE.

## Accessibility & Ease-of-Use

* **Designed for Physical & Cognitive Comfort:** Built for low vision, motor impairments/tremors, color blindness, keyboard navigation, and Speech-to-Text voice control.
* **Unified Suite Interface:** Features a single slide-out `☰ Menu` drawer, `44px+` tap targets, confirmation prompts on destructive actions, wide scrollbars, and zero horizontal scrolling.

## Feedback & Support

* **GitHub Issues:** https://github.com/deadlinkuser/abr/issues
* **No GitHub Account?** Email **`deadlinkuser [at] proton [dot] me`** (or click **Email Feedback** inside the Web UI).

---

## Credits & Contributors
* **Vi** — Systems & Suite Integration (cross-app workflow integration, repository coordination, and release testing)
* **adman99** — Lead UX Testing & Feature Design (workflow feedback and real-world release testing)
