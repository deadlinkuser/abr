from __future__ import annotations

import json
import os
import secrets
import shutil
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from .auth import AuthManager
from .engine import RenameRule, RuleStore, transform_filename_with_hits

DATA_DIR = Path(os.environ.get("ABR_DATA_DIR", "/data"))
DEFAULT_ROOT = Path(os.environ.get("ABR_DEFAULT_DIR", str(Path.home())))
BUILD_INFO_FILE = Path("/app/BUILD_INFO")
SETTINGS_FILE = DATA_DIR / "settings.json"

SYSTEM_SKIP_DIRS = {
    "lost+found", "$recycle.bin", "system volume information",
    "__pycache__", "node_modules", ".git", "snap", "thinclient_drives", "gvfs",
}

store = RuleStore(DATA_DIR)
auth_mgr = AuthManager(DATA_DIR, "abr", os.environ.get("ABR_WEB_USER", ""), os.environ.get("ABR_WEB_PASSWORD", ""))
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
app = FastAPI(title="ABR — Automatic Batch Renamer")


@app.middleware("http")
async def session_auth_guard(request: Request, call_next):
    if not auth_mgr.is_enabled() or request.url.path in {"/login", "/logout"}:
        return await call_next(request)
    if request.session.get("abr_auth") is True:
        return await call_next(request)
    return RedirectResponse(url="login", status_code=303)


app.add_middleware(SessionMiddleware, secret_key=secrets.token_hex(32), max_age=86400 * 7, same_site="strict")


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


def _load_settings() -> dict[str, str]:
    defaults = {"ignore_exts": "log", "hidden_dirs": ""}
    if not SETTINGS_FILE.exists():
        return defaults
    try:
        raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return {**defaults, **{k: str(v) for k, v in raw.items() if k in defaults}}
    except Exception:
        pass
    return defaults


def _save_settings(ignore_exts: str | None = None, hidden_dirs: str | None = None) -> dict[str, str]:
    cur = _load_settings()
    if ignore_exts is not None:
        cur["ignore_exts"] = ignore_exts.strip()
    if hidden_dirs is not None:
        cur["hidden_dirs"] = hidden_dirs.strip()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = DATA_DIR / "settings.json.tmp"
    tmp.write_text(json.dumps(cur, indent=2), encoding="utf-8")
    os.replace(str(tmp), str(SETTINGS_FILE))
    return cur


def _parse_ext_set(raw: str) -> set[str]:
    exts: set[str] = {".log"}
    for token in raw.replace(",", " ").split():
        cleaned = token.strip().lower().lstrip(".")
        if cleaned:
            exts.add(f".{cleaned}")
    return exts


def _parse_hidden_dirs(raw: str) -> set[str]:
    return {t.strip().lower() for t in raw.split(",") if t.strip()}

def _build_preview(
    directory: Path,
    rules: list[RenameRule],
    recursive: bool = False,
    ignore_exts: set[str] | None = None,
) -> tuple[list[dict[str, Any]], set[str]]:
    if not directory.exists():
        return [], set()
    files = sorted(directory.rglob("*") if recursive else directory.iterdir(), key=lambda p: str(p).lower())
    items: list[dict[str, Any]] = []
    seen_targets: dict[str, int] = {}
    matched_rule_ids: set[str] = set()

    skip_exts = ignore_exts or {".log"}
    for f in files:
        try:
            if not f.is_file():
                continue
        except OSError:
            continue
        if f.name.startswith(".") or f.suffix.lower() in skip_exts:
            continue
        new_name, hits = transform_filename_with_hits(f.name, rules)
        matched_rule_ids.update(hits)
        target_path = f.parent / new_name
        key = str(target_path).lower()
        seen_targets[key] = seen_targets.get(key, 0) + 1
        rel_folder = "" if f.parent == directory else str(f.parent.relative_to(directory))
        items.append({
            "rel_folder": rel_folder,
            "full_path": str(f),
            "old_name": f.name,
            "new_name": new_name,
            "changed": f.name != new_name,
            "target_key": key,
        })

    for item in items:
        collision = seen_targets.get(item["target_key"], 0) > 1
        if not collision and item["changed"]:
            dest = Path(item["full_path"]).parent / item["new_name"]
            if dest.exists() and dest.name != item["old_name"]:
                collision = True
        item["collision"] = collision

    return items, matched_rule_ids


def _culprits(files: list[Path], rules: list[RenameRule]) -> set[str]:
    cur = {str(f): f.name for f in files}
    bad, prev = set(), set()
    for r in rules:
        if not r.enabled:
            continue
        seen: dict[str, int] = {}
        for f in files:
            cur[str(f)], _ = transform_filename_with_hits(cur[str(f)], [r])
            k = str(f.parent / cur[str(f)]).lower()
            seen[k] = seen.get(k, 0) + 1
        dups = {k for k, c in seen.items() if c > 1}
        if dups - prev:
            bad.add(r.id)
        prev = dups
    return bad


def _short_rule_label(r: RenameRule) -> str:
    lbl = r.name.strip()
    if lbl:
        return lbl
    if r.action == "replace":
        return f"Rpl '{r.find_text}' -> '{r.replace_text}'"
    if r.action == "add":
        where = f"@{r.add_position}" if r.add_mode == "position" else f"{'<' if r.add_mode == 'before' else '>'} '{r.anchor_text}'"
        return f"Add '{r.add_text}' {where}"
    if r.remove_mode == "brackets":
        return "Rmv [Tags]"
    if r.remove_mode == "parens":
        return "Rmv (Parens) & Tail"
    if r.remove_mode == "version":
        return "Rmv v2/v3 Tags"
    if r.remove_mode == "trim":
        return "Trim Trailing Spaces"
    if r.remove_mode == "position":
        return f"Rmv @{r.remove_start} ({r.remove_count})"
    return f"Rmv '{r.remove_text}'"


JF_SUBS = {
    "Rmv [Tags]": "Removes [bracketed] tags",
    "Rmv (Parens) & Tail": "Strips (...) & trailing junk after S01E",
    "Rpl '.' -> ' '": "Replaces '.' with spaces",
    "Rpl '_' -> ' '": "Replaces '_' with spaces",
    "Rmv 1080p": "Removes '1080p' tag",
    "Rmv 2160p": "Removes '2160p' tag",
    "Rmv REPACK": "Removes 'REPACK' tag",
    "Rmv v2/v3 Tags": "Removes v2, v3, etc.",
    "Add ' - ' < S01E": "Formats 'Show - S01E01'",
    "Trim Trailing Spaces": "Ensures no space before .ext",
}


def _rule_badge(r: RenameRule) -> tuple[str, str]:
    if r.action == "replace":
        return "⇄", f"Replace '{r.find_text}' with '{r.replace_text}' ({r.occurrence})"
    if r.action == "add":
        where = f"at index {r.add_position}" if r.add_mode == "position" else f"{r.add_mode} '{r.anchor_text}' ({r.occurrence})"
        return "＋", f"Insert '{r.add_text}' {where}"
    if r.remove_mode == "brackets":
        return "✂", "Remove all [bracketed] text"
    if r.remove_mode == "parens":
        return "✂", "Remove parenthetical tags (...) and trailing release text after episode code"
    if r.remove_mode == "version":
        return "✂", "Remove episode version tags like v2, v3 (case-insensitive)"
    if r.remove_mode == "trim":
        return "✂", "Collapse double spaces and remove trailing spaces before extension"
    if r.remove_mode == "position":
        return "✂", f"Remove {r.remove_count} chars starting at index {r.remove_start}"
    return "✂", f"Remove '{r.remove_text}' ({r.occurrence})"


def _breadcrumbs(path: Path) -> list[dict[str, str]]:
    crumbs: list[dict[str, str]] = [{"label": "/", "path": "/"}]
    acc = Path("/")
    for part in path.parts[1:]:
        acc = acc / part
        crumbs.append({"label": part, "path": str(acc)})
    return crumbs

@app.get("/api/dirs")
def api_dirs(path: str = "", show_all: int = 0):
    p = _resolve_dir(path)
    cfg = _load_settings()
    user_hidden = set() if show_all else _parse_hidden_dirs(cfg.get("hidden_dirs", ""))
    subs: list[str] = []
    if p.exists():
        for d in sorted(p.iterdir(), key=lambda x: x.name.lower()):
            try:
                if not d.is_dir() or d.name.startswith("."):
                    continue
            except OSError:
                continue
            low = d.name.lower()
            if low in SYSTEM_SKIP_DIRS:
                continue
            if not show_all and low in user_hidden:
                continue
            subs.append(d.name)
    return {"path": str(p), "dirs": subs}


@app.post("/api/browse/hidden")
def save_hidden_dirs(hidden_dirs: str = Form(""), dir: str = Form(""), recursive: int = Form(0)) -> RedirectResponse:
    _save_settings(hidden_dirs=hidden_dirs)
    q = urllib.parse.urlencode({"dir": dir, "recursive": recursive, "msg": "Updated hidden folder filter"})
    return RedirectResponse(url=f"../../?{q}", status_code=303)


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request, err: str = ""):
    return templates.TemplateResponse(request, "login.html", {"request": request, "err": err})


@app.post("/login")
def login_submit(request: Request, username: str = Form(""), password: str = Form("")):
    if auth_mgr.verify(username, password):
        request.session["abr_auth"] = True
        return RedirectResponse(url="./", status_code=303)
    return RedirectResponse(url="login?err=Invalid+credentials", status_code=303)


@app.post("/logout")
def logout_submit(request: Request):
    request.session.clear()
    return RedirectResponse(url="login", status_code=303)


@app.post("/api/auth/update")
def api_auth_update(
    request: Request,
    current_pw: str = Form(""),
    new_user: str = Form("abr"),
    new_pw: str = Form(""),
    dir: str = Form(""),
    recursive: int = Form(0),
):
    ok, msg = auth_mgr.update_credentials(current_pw, new_user, new_pw)
    if ok and auth_mgr.is_enabled():
        request.session["abr_auth"] = True
    q = urllib.parse.urlencode({"dir": dir, "recursive": recursive, "msg": msg})
    return RedirectResponse(url=f"../../?{q}", status_code=303)


@app.get("/api/check-updates")
def api_check_updates():
    local_sha = BUILD_INFO_FILE.read_text(encoding="utf-8").strip() if BUILD_INFO_FILE.is_file() else ""
    can_1click = (DATA_DIR / ".systemd_upgrade_ready").is_file()
    try:
        api_url = "/".join(["https:/", "api." + "github.com", "repos", "deadlinkuser", "abr", "commits", "main"])
        req = urllib.request.Request(api_url, headers={"Accept": "application/vnd.github+json", "User-Agent": "ABR-UpdateCheck"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        remote_sha = str(data.get("sha", ""))[:7]
        lines = str((data.get("commit") or {}).get("message", "")).splitlines()
        msg = (lines[0] if lines else "")[:65]
        if not local_sha or local_sha == "unknown":
            return JSONResponse({"ok": True, "update_available": True, "can_1click": can_1click, "message": f"Latest GitHub commit: {remote_sha} ({msg})."})
        if local_sha.startswith(remote_sha) or remote_sha.startswith(local_sha):
            return JSONResponse({"ok": True, "update_available": False, "can_1click": can_1click, "message": f"You are up to date ({local_sha})."})
        return JSONResponse({"ok": True, "update_available": True, "can_1click": can_1click, "message": f"Update available: {local_sha} -> {remote_sha} ({msg})."})
    except Exception as exc:
        return JSONResponse({"ok": False, "message": f"Check failed: {exc}"})


@app.post("/api/upgrade")
def api_trigger_upgrade():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    (DATA_DIR / ".upgrade_requested").write_text("upgrade\n", encoding="utf-8")
    return JSONResponse({"ok": True, "message": "Upgrade triggered! ABR will back up config and restart in ~15 seconds."})

@app.get("/", response_class=HTMLResponse)
def index(request: Request, dir: str = "", recursive: int = 0, ignore_exts: str | None = None, msg: str = "") -> HTMLResponse:
    current_dir = _resolve_dir(dir)
    if ignore_exts is not None:
        _save_settings(ignore_exts=ignore_exts)
    cfg = _load_settings()
    active_ignore = cfg["ignore_exts"]

    rules = store.load_rules()
    for r in rules:
        if r.name in JF_SUBS and not r.group:
            r.group = "JF"

    gnames = sorted({r.group for r in rules if r.group})
    groups = [{"name": g, "active": all(r.enabled for r in rules if r.group == g)} for g in gnames]

    sk = _parse_ext_set(active_ignore)
    preview, matched_ids = _build_preview(current_dir, rules, recursive=bool(recursive), ignore_exts=sk)
    fs = [Path(x["full_path"]) for x in preview]
    bad_ids = _culprits(fs, rules)
    undo_available = len(store.load_undo()) > 0
    has_files = len(preview) > 0

    changed_count = sum(1 for item in preview if item["changed"])
    collision_count = sum(1 for item in preview if item["collision"])

    rule_views = []
    for r in rules:
        icon, tip = _rule_badge(r)
        is_unused = bool(r.enabled and has_files and r.id not in matched_ids)
        if is_unused:
            tip = f"0 matches in current folder (check spelling/spaces) — {tip}"
        rule_views.append({
            "obj": r,
            "label": _short_rule_label(r),
            "group": r.group,
            "sub": JF_SUBS.get(r.name, ""),
            "icon": icon,
            "tip": tip,
            "collision": r.id in bad_ids,
            "unused": is_unused,
        })

    grouped_sections: list[dict[str, Any]] = []
    for g in gnames:
        grouped_sections.append({"name": g, "items": [rv for rv in rule_views if rv["group"] == g]})
    ungrouped = [rv for rv in rule_views if not rv["group"]]
    if ungrouped:
        grouped_sections.append({"name": "General", "items": ungrouped})

    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "groups": groups,
            "grouped_sections": grouped_sections,
            "rules": rule_views,
            "breadcrumbs": _breadcrumbs(current_dir),
            "preview": preview,
            "cur_dir": str(current_dir),
            "home_dir": str(DEFAULT_ROOT),
            "recursive": bool(recursive),
            "ignore_exts": active_ignore,
            "hidden_dirs": cfg["hidden_dirs"],
            "changed_count": changed_count,
            "collision_count": collision_count,
            "undo_available": undo_available,
            "auth_enabled": auth_mgr.is_enabled(),
            "auth_user": auth_mgr.current_username(),
            "msg": msg,
        },
    )


@app.post("/rules/add")
def add_rule(
    name: str = Form(""),
    group: str = Form(""),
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
    new_rule = RenameRule(
        name=name.strip(),
        action=action,  # type: ignore[arg-type]
        enabled=True,
        group=group.strip(),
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
    if not new_rule.name:
        new_rule.name = _short_rule_label(new_rule)
    rules.append(new_rule)
    store.save_rules(rules)
    q = urllib.parse.urlencode({"dir": dir, "recursive": recursive, "msg": "Saved rule"})
    return RedirectResponse(url=f"../?{q}", status_code=303)

@app.post("/rules/toggle")
def toggle_rules(enabled_ids: list[str] = Form([]), dir: str = Form(""), recursive: int = Form(0)) -> RedirectResponse:
    rules = store.load_rules()
    enabled_set = set(enabled_ids)
    for r in rules:
        r.enabled = r.id in enabled_set
    store.save_rules(rules)
    q = urllib.parse.urlencode({"dir": dir, "recursive": recursive, "msg": "Updated active rules"})
    return RedirectResponse(url=f"../?{q}", status_code=303)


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
    q = urllib.parse.urlencode({"dir": dir, "recursive": recursive})
    return RedirectResponse(url=f"../../../?{q}", status_code=303)


@app.post("/rules/{rule_id}/edit")
async def edit_rule(rule_id: str, request: Request) -> RedirectResponse:
    f = dict(await request.form())
    rules = store.load_rules()
    for i, r in enumerate(rules):
        if r.id == rule_id:
            updated = RenameRule(
                id=r.id,
                name=str(f.get("name", "")).strip(),
                action=str(f.get("action", r.action)),  # type: ignore[arg-type]
                enabled=r.enabled,
                group=str(f.get("group", "")).strip(),
                find_text=str(f.get("find_text", "")),
                replace_text=str(f.get("replace_text", "")),
                add_mode=str(f.get("add_mode", "position")),  # type: ignore[arg-type]
                add_text=str(f.get("add_text", "")),
                add_position=int(f.get("add_position") or 0),
                anchor_text=str(f.get("anchor_text", "")),
                remove_mode=str(f.get("remove_mode", "text")),  # type: ignore[arg-type]
                remove_text=str(f.get("remove_text", "")),
                remove_start=int(f.get("remove_start") or 0),
                remove_count=int(f.get("remove_count") or 1),
                occurrence=str(f.get("occurrence", "all")),  # type: ignore[arg-type]
                case_sensitive=bool(f.get("case_sensitive")),
            )
            if not updated.name:
                updated.name = _short_rule_label(updated)
            rules[i] = updated
            break
    store.save_rules(rules)
    q = urllib.parse.urlencode({"dir": str(f.get("dir", "")), "recursive": int(f.get("recursive") or 0), "msg": "Updated rule"})
    return RedirectResponse(url=f"../../?{q}", status_code=303)


@app.post("/rules/{rule_id}/delete")
def delete_rule(rule_id: str, dir: str = Form(""), recursive: int = Form(0)) -> RedirectResponse:
    rules = [r for r in store.load_rules() if r.id != rule_id]
    store.save_rules(rules)
    q = urllib.parse.urlencode({"dir": dir, "recursive": recursive, "msg": "Deleted rule"})
    return RedirectResponse(url=f"../../?{q}", status_code=303)


@app.post("/rules/group/toggle")
def toggle_group(group: str = Form(""), dir: str = Form(""), recursive: int = Form(0)) -> RedirectResponse:
    rules = store.load_rules()
    for r in rules:
        if r.name in JF_SUBS and not r.group:
            r.group = "JF"
    grp = [r for r in rules if r.group == group]
    turn_on = not all(r.enabled for r in grp) if grp else False
    for r in rules:
        if r.group == group:
            r.enabled = turn_on
    store.save_rules(rules)
    q = urllib.parse.urlencode({"dir": dir, "recursive": recursive})
    return RedirectResponse(url=f"../../?{q}", status_code=303)


@app.post("/rules/seed-jf")
def seed_jellyfin_rules(dir: str = Form(""), recursive: int = Form(0)) -> RedirectResponse:
    rules = store.load_rules()
    starters = [
        RenameRule(name="Rmv [Tags]", action="remove", enabled=True, group="JF", remove_mode="brackets", occurrence="all"),
        RenameRule(name="Rmv (Parens) & Tail", action="remove", enabled=True, group="JF", remove_mode="parens", occurrence="all"),
        RenameRule(name="Rpl '.' -> ' '", action="replace", enabled=True, group="JF", find_text=".", replace_text=" ", occurrence="all"),
        RenameRule(name="Rpl '_' -> ' '", action="replace", enabled=True, group="JF", find_text="_", replace_text=" ", occurrence="all"),
        RenameRule(name="Rmv 1080p", action="remove", enabled=True, group="JF", remove_mode="text", remove_text="1080p", occurrence="all", case_sensitive=False),
        RenameRule(name="Rmv 2160p", action="remove", enabled=True, group="JF", remove_mode="text", remove_text="2160p", occurrence="all", case_sensitive=False),
        RenameRule(name="Rmv REPACK", action="remove", enabled=True, group="JF", remove_mode="text", remove_text="REPACK", occurrence="all", case_sensitive=False),
        RenameRule(name="Rmv v2/v3 Tags", action="remove", enabled=True, group="JF", remove_mode="version", occurrence="all", case_sensitive=False),
        RenameRule(name="Add ' - ' < S01E", action="add", enabled=True, group="JF", add_mode="before", anchor_text="S01E", add_text=" - ", occurrence="first", case_sensitive=False),
        RenameRule(name="Trim Trailing Spaces", action="remove", enabled=True, group="JF", remove_mode="trim", occurrence="all"),
    ]
    jf_names = {s.name for s in starters}
    legacy_jf = {
        "Strip [Bracketed Tags]", "Dots -> Spaces", "Underscores -> Spaces",
        "Strip 1080p", "Strip 2160p", "Insert ' - ' before S01E",
        "[Bracketed Tags] (all)", "'.' -> ' ' (all)", "'_' -> ' ' (all)",
        "'1080p' (all)", "'2160p' (all)", "' - ' before 'S01E' (first)",
    }
    all_jf = jf_names | legacy_jf

    if any(r.name in all_jf for r in rules):
        rules = [r for r in rules if r.name not in all_jf]
        store.save_rules(rules)
        q = urllib.parse.urlencode({"dir": dir, "recursive": recursive, "msg": "Removed Jellyfin starter rules"})
        return RedirectResponse(url=f"../?{q}", status_code=303)

    rules.extend(starters)
    store.save_rules(rules)
    q = urllib.parse.urlencode({"dir": dir, "recursive": recursive, "msg": "Added Jellyfin starter rules"})
    return RedirectResponse(url=f"../?{q}", status_code=303)


@app.post("/apply")
def apply_rename(dir: str = Form(""), recursive: int = Form(0), selected_files: list[str] = Form([])) -> RedirectResponse:
    current_dir = _resolve_dir(dir)
    rules = store.load_rules()
    preview, _ = _build_preview(current_dir, rules, recursive=bool(recursive), ignore_exts=_parse_ext_set(_load_settings()["ignore_exts"]))
    selected_set = set(selected_files)

    active_items = [item for item in preview if item["full_path"] in selected_set]
    if any(item["collision"] for item in active_items):
        q = urllib.parse.urlencode({"dir": dir, "recursive": recursive, "msg": "Aborted: filename collision"})
        return RedirectResponse(url=f"./?{q}", status_code=303)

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
    q = urllib.parse.urlencode({"dir": dir, "recursive": recursive, "msg": f"Renamed {renamed} file(s)"})
    return RedirectResponse(url=f"./?{q}", status_code=303)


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
    q = urllib.parse.urlencode({"dir": dir, "recursive": recursive, "msg": f"Reverted {reverted} file(s)"})
    return RedirectResponse(url=f"./?{q}", status_code=303)
