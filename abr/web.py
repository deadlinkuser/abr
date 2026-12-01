from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from .engine import RenameRule, RuleStore, transform_filename

DATA_DIR = Path(os.environ.get("ABR_DATA_DIR", "/data"))
DEFAULT_ROOT = Path(os.environ.get("ABR_DEFAULT_DIR", str(Path.home())))

store = RuleStore(DATA_DIR)
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
app = FastAPI(title="ABR — Automatic Batch Renamer")


def _resolve_dir(raw_path: str) -> Path:
    cleaned = raw_path.strip()
    if not cleaned:
        target = DEFAULT_ROOT
    elif cleaned == "~" or cleaned.startswith("~/"):
        rel = cleaned[2:] if cleaned.startswith("~/") else ""
        target = DEFAULT_ROOT / rel
    else:
        target = Path(cleaned)

    resolved = target.expanduser().resolve()
    if not resolved.exists() or not resolved.is_dir():
        return DEFAULT_ROOT.resolve()
    return resolved


SETTINGS_FILE = DATA_DIR / "settings.json"


def _load_ignore_exts() -> str:
    if not SETTINGS_FILE.exists():
        return ""
    try:
        import json
        return str(json.loads(SETTINGS_FILE.read_text(encoding="utf-8")).get("ignore_exts", ""))
    except Exception:
        return ""


def _save_ignore_exts(raw: str) -> None:
    import json
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps({"ignore_exts": raw.strip()}, indent=2), encoding="utf-8")


def _parse_ext_set(raw: str) -> set[str]:
    exts: set[str] = set()
    for token in raw.replace(",", " ").split():
        cleaned = token.strip().lower().lstrip(".")
        if cleaned:
            exts.add(f".{cleaned}")
    return exts


def _build_preview(directory: Path, rules: list[RenameRule], recursive: bool = False, ignore_exts: set[str] | None = None) -> list[dict[str, Any]]:
    if not directory.exists():
        return []
    files = sorted(directory.rglob("*") if recursive else directory.iterdir(), key=lambda p: str(p).lower())
    items: list[dict[str, Any]] = []
    seen_targets: dict[str, int] = {}

    skip_exts = ignore_exts or set()
    for f in files:
        if not f.is_file() or f.name.startswith(".") or f.suffix.lower() in skip_exts:
            continue
        new_name = transform_filename(f.name, rules)
        target_path = f.parent / new_name
        key = str(target_path).lower()
        seen_targets[key] = seen_targets.get(key, 0) + 1
        rel_folder = "" if f.parent == directory else str(f.parent.relative_to(directory))
        items.append(
            {
                "rel_folder": rel_folder,
                "full_path": str(f),
                "old_name": f.name,
                "new_name": new_name,
                "changed": f.name != new_name,
                "target_key": key,
            }
        )

    for item in items:
        collision = seen_targets.get(item["target_key"], 0) > 1
        if not collision and item["changed"]:
            dest = Path(item["full_path"]).parent / item["new_name"]
            if dest.exists() and dest.name != item["old_name"]:
                collision = True
        item["collision"] = collision

    return items


def _culprits(files, rules):
    cur = {str(f): f.name for f in files}
    bad, prev = set(), set()
    for r in rules:
        if not r.enabled: continue
        seen = {}
        for f in files:
            cur[str(f)] = transform_filename(cur[str(f)], [r])
            k = str(f.parent / cur[str(f)]).lower()
            seen[k] = seen.get(k, 0) + 1
        dups = {k for k, c in seen.items() if c > 1}
        if dups - prev: bad.add(r.id)
        prev = dups
    return bad

def _clean_rule_label(r: RenameRule) -> str:
    lbl = r.name.strip()
    for prefix in ("Replace ", "Add ", "Remove "):
        if lbl.startswith(prefix):
            return lbl[len(prefix):]
    return lbl


JF_SUBS = {
    "Strip [Bracketed Tags]": "Removes [tags] like [1080p]",
    "Dots -> Spaces": "Replaces '.' with spaces",
    "Underscores -> Spaces": "Replaces '_' with spaces",
    "Strip 1080p": "Removes '1080p' tag",
    "Strip 2160p": "Removes '2160p' tag",
    "Insert ' - ' before S01E": "Formats 'Show - S01E01'",
}
JF_TIPS = {
    "Strip [Bracketed Tags]": "Removes anything inside [square brackets] such as release groups or codec tags (e.g. [1080p], [AV1]).",
    "Dots -> Spaces": "Replaces every period (.) in the filename stem with a space (file extension is never touched).",
    "Underscores -> Spaces": "Replaces every underscore (_) with a space.",
    "Strip 1080p": "Removes '1080p' resolution tags from the filename (case-insensitive).",
    "Strip 2160p": "Removes '2160p' / 4K resolution tags from the filename (case-insensitive).",
    "Insert ' - ' before S01E": "Inserts ' - ' right before S01E episode codes to match Jellyfin & Plex TV naming (Show - S01E01).",
}


def _rule_badge(r: RenameRule) -> tuple[str, str]:
    custom_tip = JF_TIPS.get(r.name)
    if r.action == "replace":
        return "⇄", custom_tip or f"Replace '{r.find_text}' with '{r.replace_text}' ({r.occurrence} occurrence)"
    if r.action == "add":
        where = f"at index {r.add_position}" if r.add_mode == "position" else f"{r.add_mode} '{r.anchor_text}' ({r.occurrence})"
        return "＋", custom_tip or f"Insert '{r.add_text}' {where}"
    if r.remove_mode == "brackets":
        return "✂", custom_tip or f"Remove all [bracketed] text ({r.occurrence})"
    if r.remove_mode == "position":
        return "✂", custom_tip or f"Remove {r.remove_count} characters starting at index {r.remove_start}"
    return "✂", custom_tip or f"Remove '{r.remove_text}' ({r.occurrence} occurrence)" 


def _breadcrumbs(path: Path) -> list[dict[str, str]]:
    crumbs: list[dict[str, str]] = []
    acc = Path("/")
    crumbs.append({"label": "/", "path": "/"})
    for part in path.parts[1:]:
        acc = acc / part
        crumbs.append({"label": part, "path": str(acc)})
    return crumbs


@app.get("/api/dirs")
def api_dirs(path: str = ""):
    p = _resolve_dir(path)
    subs = [d.name for d in sorted(p.iterdir(), key=lambda x: x.name.lower()) if d.is_dir() and not d.name.startswith(".")] if p.exists() else []
    return {"path": str(p), "dirs": subs}

@app.get("/", response_class=HTMLResponse)
def index(request: Request, dir: str = "", recursive: int = 0, ignore_exts: str | None = None, msg: str = "") -> HTMLResponse:
    current_dir = _resolve_dir(dir)
    if ignore_exts is not None:
        _save_ignore_exts(ignore_exts)
    active_ignore = _load_ignore_exts()
    rules = store.load_rules()
    for r in rules:
        if r.name in JF_SUBS and not r.group: r.group = "JF"
    gnames = sorted({r.group for r in rules if r.group})
    groups = [{"name": g, "active": all(r.enabled for r in rules if r.group == g)} for g in gnames]
    sk = _parse_ext_set(active_ignore)
    preview = _build_preview(current_dir, rules, recursive=bool(recursive), ignore_exts=sk)
    fs = [Path(x["full_path"]) for x in preview]
    bad_ids = _culprits(fs, rules)
    undo_available = len(store.load_undo()) > 0
    subdirs = sorted([d.name for d in current_dir.iterdir() if d.is_dir() and not d.name.startswith(".")]) if current_dir.exists() else []
    parent_dir = str(current_dir.parent) if current_dir.parent != current_dir else ""

    changed_count = sum(1 for item in preview if item["changed"])
    collision_count = sum(1 for item in preview if item["collision"])

    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "groups": groups,
            "rules": [{"obj": r, "group": r.group, "sub": JF_SUBS.get(r.name, ""), "icon": _rule_badge(r)[0], "tip": _rule_badge(r)[1]} for r in rules],
            "breadcrumbs": _breadcrumbs(current_dir),
            "preview": preview,
            "cur_dir": str(current_dir),
            "parent_dir": parent_dir,
            "subdirs": subdirs,
            "recursive": bool(recursive),
            "ignore_exts": active_ignore,
            "changed_count": changed_count,
            "collision_count": collision_count,
            "undo_available": undo_available,
            "msg": msg,
        },
    )


@app.post("/rules/add")
def add_rule(
    name: str = Form(""),
    action: str = Form("replace"),
    occurrence: str = Form("all"),
    case_sensitive: str = Form(""),
    add_mode: str = Form("position"),
    add_text: str = Form(""),
    add_position: int = Form(0),
    anchor_text: str = Form(""),
    find_text: str = Form(""),
    replace_text: str = Form(""),
    remove_mode: str = Form("text"),
    remove_text: str = Form(""),
    remove_start: int = Form(0),
    remove_count: int = Form(1),
    dir: str = Form(""),
    recursive: int = Form(0),
) -> RedirectResponse:
    rules = store.load_rules()
    label = name.strip()
    if not label:
        if action == "add":
            label = f"Add '{add_text}' ({add_mode})"
        elif action == "replace":
            label = f"Replace '{find_text}' -> '{replace_text}' ({occurrence})"
        else:
            label = "Remove [Bracketed Tags] (" + occurrence + ")" if remove_mode == "brackets" else (f"Remove '{remove_text}' ({occurrence})" if remove_mode == "text" else f"Remove pos {remove_start} len {remove_count}")

    rules.append(
        RenameRule(
            name=label,
            action=action,  # type: ignore[arg-type]
            enabled=True,
            occurrence=occurrence,  # type: ignore[arg-type]
            case_sensitive=bool(case_sensitive),
            add_mode=add_mode,  # type: ignore[arg-type]
            add_text=add_text,
            add_position=add_position,
            anchor_text=anchor_text,
            find_text=find_text,
            replace_text=replace_text,
            remove_mode=remove_mode,  # type: ignore[arg-type]
            remove_text=remove_text,
            remove_start=remove_start,
            remove_count=remove_count,
        )
    )
    store.save_rules(rules)
    return RedirectResponse(url=f"/?dir={dir}&recursive={recursive}&msg=Saved+rule", status_code=303)


@app.post("/rules/toggle")
def toggle_rules(enabled_ids: list[str] = Form([]), dir: str = Form(""), recursive: int = Form(0)) -> RedirectResponse:
    rules = store.load_rules()
    enabled_set = set(enabled_ids)
    for r in rules:
        r.enabled = r.id in enabled_set
    store.save_rules(rules)
    return RedirectResponse(url=f"/?dir={dir}&recursive={recursive}&msg=Updated+active+rules", status_code=303)


@app.post("/rules/{rule_id}/move/{direction}")
def move_rule(rule_id: str, direction: str, dir: str = Form(""), recursive: int = Form(0)) -> RedirectResponse:
    rules = store.load_rules()
    idx = next((i for i, r in enumerate(rules) if r.id == rule_id), -1)
    if idx != -1:
        if direction == "up" and idx > 0:
            rules[idx - 1], rules[idx] = rules[idx], rules[idx - 1]
        elif direction == "down" and idx < len(rules) - 1:
            rules[idx + 1], rules[idx] = rules[idx], rules[idx + 1]
        store.save_rules(rules)
    return RedirectResponse(url=f"/?dir={dir}&recursive={recursive}", status_code=303)


@app.post("/rules/{rule_id}/edit")
async def edit_rule(rule_id: str, request: Request) -> RedirectResponse:
    f = dict(await request.form())
    rules = store.load_rules()
    for i, r in enumerate(rules):
        if r.id == rule_id:
            act = str(f.get("action", r.action))
            rules[i] = RenameRule(
                id=r.id, name=str(f.get("name", "")).strip() or r.name, action=act, enabled=r.enabled, group=str(f.get("group", "")).strip(),
                find_text=str(f.get("find_text", "")), replace_text=str(f.get("replace_text", "")),
                add_mode=str(f.get("add_mode", "position")), add_text=str(f.get("add_text", "")),
                add_position=int(f.get("add_position") or 0), anchor_text=str(f.get("anchor_text", "")),
                remove_mode=str(f.get("remove_mode", "text")), remove_text=str(f.get("remove_text", "")),
                remove_start=int(f.get("remove_start") or 0), remove_count=int(f.get("remove_count") or 1),
                occurrence=str(f.get("occurrence", "all")), case_sensitive=bool(f.get("case_sensitive")),
            )
            break
    store.save_rules(rules)
    return RedirectResponse(url=f"/?dir={f.get('dir','')}&recursive={f.get('recursive',0)}&msg=Updated+rule", status_code=303)


@app.post("/rules/{rule_id}/delete")
def delete_rule(rule_id: str, dir: str = Form(""), recursive: int = Form(0)) -> RedirectResponse:
    rules = [r for r in store.load_rules() if r.id != rule_id]
    store.save_rules(rules)
    return RedirectResponse(url=f"/?dir={dir}&recursive={recursive}&msg=Deleted+rule", status_code=303)


@app.post("/rules/group/toggle")
def toggle_group(group: str = Form(""), dir: str = Form(""), recursive: int = Form(0)) -> RedirectResponse:
    rules = store.load_rules()
    for r in rules:
        if r.name in JF_SUBS and not r.group: r.group = "JF"
    grp = [r for r in rules if r.group == group]
    turn_on = not all(r.enabled for r in grp) if grp else False
    for r in rules:
        r.enabled = (r.group == group and turn_on)
    store.save_rules(rules)
    return RedirectResponse(url=f"/?dir={dir}&recursive={recursive}", status_code=303)

@app.post("/rules/seed-jf")
def seed_jellyfin_rules(dir: str = Form(""), recursive: int = Form(0)) -> RedirectResponse:
    rules = store.load_rules()
    starters = [
        RenameRule(name="Strip [Bracketed Tags]", action="remove", enabled=True, group="JF", remove_mode="brackets", occurrence="all"),
        RenameRule(name="Dots -> Spaces", action="replace", enabled=True, group="JF", find_text=".", replace_text=" ", occurrence="all"),
        RenameRule(name="Underscores -> Spaces", action="replace", enabled=True, group="JF", find_text="_", replace_text=" ", occurrence="all"),
        RenameRule(name="Strip 1080p", action="remove", enabled=True, group="JF", remove_mode="text", remove_text="1080p", occurrence="all", case_sensitive=False),
        RenameRule(name="Strip 2160p", action="remove", enabled=True, group="JF", remove_mode="text", remove_text="2160p", occurrence="all", case_sensitive=False),
        RenameRule(name="Insert ' - ' before S01E", action="add", enabled=True, group="JF", add_mode="before", anchor_text="S01E", add_text=" - ", occurrence="first", case_sensitive=False),
    ]
    jf_names = {s.name for s in starters}
    legacy_jf = {"[Bracketed Tags] (all)", "'.' -> ' ' (all)", "'_' -> ' ' (all)", "'1080p' (all)", "'2160p' (all)", "' - ' before 'S01E' (first)"}
    all_jf = jf_names | legacy_jf

    if any(r.name in all_jf for r in rules):
        rules = [r for r in rules if r.name not in all_jf]
        store.save_rules(rules)
        return RedirectResponse(url=f"/?dir={dir}&recursive={recursive}&msg=Removed+Jellyfin+starter+rules", status_code=303)

    for r in rules:
        r.enabled = False
    rules.extend(starters)
    store.save_rules(rules)
    return RedirectResponse(url=f"/?dir={dir}&recursive={recursive}&msg=Activated+Jellyfin+starter+rules", status_code=303)


@app.post("/apply")
def apply_rename(dir: str = Form(""), recursive: int = Form(0), selected_files: list[str] = Form([])) -> RedirectResponse:
    current_dir = _resolve_dir(dir)
    rules = store.load_rules()
    preview = _build_preview(current_dir, rules, recursive=bool(recursive), ignore_exts=_parse_ext_set(_load_ignore_exts()))
    selected_set = set(selected_files)

    active_items = [item for item in preview if item["full_path"] in selected_set]
    if any(item["collision"] for item in active_items):
        return RedirectResponse(url=f"/?dir={dir}&recursive={recursive}&msg=Aborted:+filename+collision", status_code=303)

    undo_records: list[dict[str, str]] = []
    renamed = 0
    for item in active_items:
        if not item["changed"]:
            continue
        src = Path(item["full_path"])
        dst = src.parent / item["new_name"]
        if src.exists() and not dst.exists():
            shutil.move(str(src), str(dst))
            undo_records.append({"src": str(src), "dst": str(dst)})
            renamed += 1

    if undo_records:
        store.save_undo(undo_records)
    return RedirectResponse(url=f"/?dir={dir}&recursive={recursive}&msg=Renamed+{renamed}+file(s)", status_code=303)


@app.post("/undo")
def undo_last_batch(dir: str = Form(""), recursive: int = Form(0)) -> RedirectResponse:
    records = store.load_undo()
    reverted = 0
    for rec in reversed(records):
        src = Path(rec["src"])
        dst = Path(rec["dst"])
        if dst.exists() and not src.exists():
            shutil.move(str(dst), str(src))
            reverted += 1
    store.save_undo([])
    return RedirectResponse(url=f"/?dir={dir}&recursive={recursive}&msg=Reverted+{reverted}+file(s)", status_code=303)
