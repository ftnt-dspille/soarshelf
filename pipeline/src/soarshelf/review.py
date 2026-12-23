"""What an upload changes, file by file, for the maintainer's review page (site /review)."""
from __future__ import annotations

import difflib
from pathlib import Path
from typing import Any

MAX_FILE_LINES = 3000          # diff lines shown per file
MAX_TOTAL_CHARS = 3_000_000    # all diffs together
_RAW_EXPORTS = {"playbook.json"}   # reviewed through the readable .yaml view beside it


def _files(folder: Path | None) -> dict[str, bytes]:
    if folder is None or not folder.is_dir():
        return {}
    return {p.relative_to(folder).as_posix(): p.read_bytes()
            for p in sorted(folder.rglob("*")) if p.is_file() and not p.is_symlink()}


def _text(data: bytes | None) -> list[str] | None:
    if data is None:
        return []
    if b"\0" in data[:8000]:
        return None
    try:
        return data.decode("utf-8").splitlines()
    except UnicodeDecodeError:
        return None


def _same_package_folder(old: dict[str, bytes], new: dict[str, bytes]) -> dict[str, bytes]:
    """``old`` with its package folder named as in ``new``: a widget's folder carries the version (name-1.0.2), and
    without this every file would show as removed and added."""
    tops = [{p.split("/")[1] for p in files if p.startswith("package/") and p.count("/") > 1} for files in (old, new)]
    if len(tops[0]) != 1 or len(tops[1]) != 1 or tops[0] == tops[1]:
        return old
    was, now = f"package/{tops[0].pop()}/", f"package/{tops[1].pop()}/"
    return {now + p.removeprefix(was) if p.startswith(was) else p: data for p, data in old.items()}


def changes(old: Path | None, new: Path) -> dict[str, Any]:
    """{"files": [{path, status, size, added, removed, diff, note}]}: changed files only, code first."""
    b = _files(new)
    a = _same_package_folder(_files(old), b)
    out: list[dict[str, Any]] = []
    budget = MAX_TOTAL_CHARS
    for path in sorted(set(a) | set(b), key=lambda p: (not p.endswith((".py", ".js", ".html", ".yaml", ".yml")), p)):
        was, now = a.get(path), b.get(path)
        if was == now:
            continue
        row: dict[str, Any] = {"path": path, "size": len(now or b""), "added": 0, "removed": 0, "diff": None, "note": None,
                               "status": "added" if was is None else "removed" if now is None else "changed"}
        out.append(row)
        x, y = _text(was), _text(now)
        if path.rsplit("/", 1)[-1] in _RAW_EXPORTS:
            row["note"] = "Playbook export. Read its .yaml view instead."
            continue
        if x is None or y is None:
            row["note"] = "Not a text file."
            continue
        lines = list(difflib.unified_diff(x, y, lineterm="", n=3))[2:]
        row["added"] = sum(1 for line in lines if line.startswith("+"))
        row["removed"] = sum(1 for line in lines if line.startswith("-"))
        text = "\n".join(lines[:MAX_FILE_LINES])
        if len(text) > budget:
            row["note"] = "Too large to show here."
            continue
        budget -= len(text)
        row["diff"] = text
        if len(lines) > MAX_FILE_LINES:
            row["note"] = f"First {MAX_FILE_LINES} of {len(lines)} changed lines."
    return {"files": out}
