from __future__ import annotations

import json
import re
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal

ActionType = Literal["add", "replace", "remove"]
AddMode = Literal["position", "before", "after"]
RemoveMode = Literal["text", "position", "brackets", "parens", "version", "trim"]
OccurrenceMode = Literal["first", "last", "all"]

_VERSION_TAG_RE = re.compile(r"(?:^|(?<=[\s._\-\(\[]))v\d{1,2}(?=$|[\s._\-\)\]])", re.IGNORECASE)
_EPISODE_PARENS_TAIL_RE = re.compile(r"(\bS\d{1,2}E\d{1,3}\b.*?)\s*\([^)]*\).*$", re.IGNORECASE)
_ANY_PARENS_RE = re.compile(r"\([^)]*\)")


@dataclass
class RenameRule:
    id: str = field(default_factory=lambda: f"rule_{uuid.uuid4().hex[:8]}")
    name: str = ""
    action: ActionType = "replace"
    enabled: bool = True
    group: str = ""
    occurrence: OccurrenceMode = "all"
    case_sensitive: bool = True
    add_mode: AddMode = "position"
    add_text: str = ""
    add_position: int = 0
    anchor_text: str = ""
    find_text: str = ""
    replace_text: str = ""
    remove_mode: RemoveMode = "text"
    remove_text: str = ""
    remove_start: int = 0
    remove_count: int = 1


def _find_all_indices(haystack: str, needle: str, case_sensitive: bool) -> list[int]:
    if not needle:
        return []
    h = haystack if case_sensitive else haystack.lower()
    n = needle if case_sensitive else needle.lower()
    indices: list[int] = []
    start = 0
    while True:
        idx = h.find(n, start)
        if idx == -1:
            break
        indices.append(idx)
        start = idx + len(n)
    return indices


def _select_indices(indices: list[int], occurrence: OccurrenceMode) -> list[int]:
    if not indices:
        return []
    if occurrence == "first":
        return [indices[0]]
    if occurrence == "last":
        return [indices[-1]]
    return indices


def apply_single_rule_to_stem(stem: str, rule: RenameRule) -> str:
    if not rule.enabled:
        return stem

    if rule.action == "add":
        if not rule.add_text:
            return stem
        if rule.add_mode == "position":
            pos = rule.add_position
            insert_at = max(0, len(stem) + pos + 1) if pos < 0 else min(len(stem), pos)
            return stem[:insert_at] + rule.add_text + stem[insert_at:]

        matches = _select_indices(
            _find_all_indices(stem, rule.anchor_text, rule.case_sensitive),
            rule.occurrence,
        )
        if not matches:
            return stem
        anchor_len = len(rule.anchor_text)
        out = stem
        for idx in reversed(matches):
            insert_at = idx if rule.add_mode == "before" else idx + anchor_len
            if rule.add_mode == "before" and out[:insert_at].endswith(rule.add_text):
                continue
            if rule.add_mode == "after" and out[insert_at:].startswith(rule.add_text):
                continue
            out = out[:insert_at] + rule.add_text + out[insert_at:]
        return out

    if rule.action == "replace":
        matches = _select_indices(
            _find_all_indices(stem, rule.find_text, rule.case_sensitive),
            rule.occurrence,
        )
        if not matches:
            return stem
        find_len = len(rule.find_text)
        out = stem
        for idx in reversed(matches):
            out = out[:idx] + rule.replace_text + out[idx + find_len :]
        return out

    if rule.action == "remove":
        if rule.remove_mode == "brackets":
            spans: list[tuple[int, int]] = []
            start = 0
            while True:
                open_i = stem.find("[", start)
                if open_i == -1:
                    break
                close_i = stem.find("]", open_i + 1)
                if close_i == -1:
                    break
                spans.append((open_i, close_i + 1))
                start = close_i + 1
            if not spans:
                return stem
            chosen = spans[:1] if rule.occurrence == "first" else (spans[-1:] if rule.occurrence == "last" else spans)
            out = stem
            for s, e in reversed(chosen):
                out = out[:s] + out[e:]
            return " ".join(out.split())

        if rule.remove_mode == "parens":
            # Strip parenthetical tags after S01E01 (and trailing release metadata) or general (...) tags
            if _EPISODE_PARENS_TAIL_RE.search(stem):
                out = _EPISODE_PARENS_TAIL_RE.sub(r"\1", stem)
            else:
                count = 1 if rule.occurrence in {"first", "last"} else 0
                out = _ANY_PARENS_RE.sub("", stem, count=count)
            return " ".join(out.split()).rstrip(" -._")

        if rule.remove_mode == "version":
            count = 1 if rule.occurrence in {"first", "last"} else 0
            out = _VERSION_TAG_RE.sub("", stem, count=count)
            return " ".join(out.split()).rstrip(" -._")

        if rule.remove_mode == "trim":
            return " ".join(stem.split()).strip()

        if rule.remove_mode == "position":
            start = max(0, rule.remove_start)
            count = max(0, rule.remove_count)
            if start >= len(stem) or count == 0:
                return stem
            return stem[:start] + stem[start + count :]

        matches = _select_indices(
            _find_all_indices(stem, rule.remove_text, rule.case_sensitive),
            rule.occurrence,
        )
        if not matches:
            return stem
        rem_len = len(rule.remove_text)
        out = stem
        for idx in reversed(matches):
            out = out[:idx] + out[idx + rem_len :]
        return out

    return stem


def transform_filename_with_hits(filename: str, rules: list[RenameRule]) -> tuple[str, set[str]]:
    p = Path(filename)
    stem = p.stem
    suffix = p.suffix  # Always preserved untouched
    matched_ids: set[str] = set()
    for rule in rules:
        if rule.enabled:
            updated = apply_single_rule_to_stem(stem, rule)
            if updated != stem:
                matched_ids.add(rule.id)
                stem = updated
    safe_stem = stem.strip() or p.stem
    return f"{safe_stem}{suffix}", matched_ids


def transform_filename(filename: str, rules: list[RenameRule]) -> str:
    new_name, _ = transform_filename_with_hits(filename, rules)
    return new_name


class RuleStore:
    def __init__(self, data_dir: Path) -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.rules_file = self.data_dir / "rules.json"
        self.undo_file = self.data_dir / "undo.json"

    def load_rules(self) -> list[RenameRule]:
        if not self.rules_file.exists():
            return []
        raw = json.loads(self.rules_file.read_text(encoding="utf-8"))
        return [RenameRule(**item) for item in raw]

    def save_rules(self, rules: list[RenameRule]) -> None:
        self.rules_file.write_text(
            json.dumps([asdict(r) for r in rules], indent=2),
            encoding="utf-8",
        )

    def save_undo(self, records: list[dict[str, str]]) -> None:
        self.undo_file.write_text(json.dumps(records, indent=2), encoding="utf-8")

    def load_undo(self) -> list[dict[str, str]]:
        if not self.undo_file.exists():
            return []
        return json.loads(self.undo_file.read_text(encoding="utf-8"))
