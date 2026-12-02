#!/usr/bin/env python3
"""
vod_markers.py - Build/update an Obsidian checklist of the chapter markers in your VODs.

Reads the chapter markers (OBS "Add Chapter Marker" in Hybrid MP4/MOV) from every
video in a folder and writes one markdown checklist. Re-running it:
  * only ADDS new VODs / new markers; existing lines, ticks and your own notes are kept verbatim,
  * markers you delete from the note do not come back,
  * caches ffprobe results, so only new/changed VODs are probed.

Requires: Python 3.8+ and ffprobe (part of ffmpeg) on PATH, or pass --ffprobe.

Example (Windows):
  python vod_markers.py "E:\\Stream backup" "C:\\Vaults\\Main\\Streaming\\VOD markers.md"
"""
import argparse
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

VIDEO_EXT = {".mp4", ".mov", ".mkv"}
CACHE_NAME = ".vod_markers_cache.json"
ITEM_RE = re.compile(r"^- \[(?P<mark>[ xX])\] `(?P<ts>\d+:\d\d:\d\d)`")
HEAD_RE = re.compile(r"^## (?P<name>.+?)(?:\s+\[|\s*$)")


def fmt(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def probe(ffprobe: str, path: Path):
    """Return (duration_seconds, [(start_seconds, title), ...]) or None on failure."""
    cmd = [ffprobe, "-v", "error", "-show_chapters", "-show_entries",
           "format=duration", "-of", "json", str(path)]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
        data = json.loads(out)
    except (subprocess.CalledProcessError, json.JSONDecodeError, FileNotFoundError) as e:
        print(f"  ! could not read {path.name}: {e}", file=sys.stderr)
        return None
    dur = float(data.get("format", {}).get("duration") or 0)
    chapters = []
    for c in data.get("chapters", []):
        title = (c.get("tags") or {}).get("title", "").strip()
        chapters.append((float(c["start_time"]), title))
    chapters.sort()
    return dur, chapters


def read_sections(md_path: Path):
    """Parse the existing note into {vod_stem: [body lines]} (verbatim, so your edits survive)."""
    sections = {}
    if not md_path.exists():
        return sections
    current = None
    for line in md_path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            h = HEAD_RE.match(line)
            current = h.group("name").strip() if h else None
            if current:
                sections[current] = {"head": line, "body": []}
            continue
        if current is not None:
            sections[current]["body"].append(line)
    return sections


def item_ts(line):
    m = ITEM_RE.match(line)
    return m.group("ts") if m else None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("vod_dir", type=Path, help="Folder with the VOD files")
    ap.add_argument("output", type=Path, help="Markdown file to create/update (in your vault)")
    ap.add_argument("--ffprobe", default="ffprobe", help="Path to ffprobe (default: from PATH)")
    ap.add_argument("--min-minutes", type=float, default=5,
                    help="Ignore videos shorter than this (test recordings etc.). Default 5")
    ap.add_argument("--include-replays", action="store_true",
                    help="Also include 'Replay ...' replay-buffer clips (skipped by default)")
    ap.add_argument("--newest-first", action="store_true", help="Newest VODs at the top")
    args = ap.parse_args()

    # Accept a folder as output: write "VOD markers.md" inside it.
    if args.output.is_dir() or args.output.suffix.lower() != ".md":
        args.output = args.output / "VOD markers.md"

    files = sorted(p for p in args.vod_dir.iterdir()
                   if p.is_file() and p.suffix.lower() in VIDEO_EXT
                   and (args.include_replays or not p.name.lower().startswith("replay")))
    if args.newest_first:
        files.reverse()

    cache_path = args.vod_dir / CACHE_NAME
    try:
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        cache = {}

    old = read_sections(args.output)
    seen = set(cache.get("__seen__", []))  # markers ever written; deleted lines stay deleted
    for stem, sec in old.items():
        for line in sec["body"]:
            ts = item_ts(line)
            if ts:
                seen.add(f"{stem}|{ts}")

    out = dict(old)          # existing sections are kept exactly as they are
    added = 0

    for i, f in enumerate(files, 1):
        st = f.stat()
        key = f"{st.st_size}:{int(st.st_mtime)}"
        entry = cache.get(f.name)
        if not entry or entry.get("key") != key:
            print(f"[{i}/{len(files)}] probing {f.name}")
            res = probe(args.ffprobe, f)
            if res is None:
                continue
            entry = {"key": key, "duration": res[0], "chapters": res[1]}
            cache[f.name] = entry
        dur = entry["duration"]
        # OBS adds a "Start" chapter at 00:00:00 to every VOD with markers.
        chapters = [(start, title) for start, title in entry["chapters"]
                    if not (start < 1 and title.lower() == "start")]
        if dur < args.min_minutes * 60 or not chapters:
            continue

        new_lines = []
        for start, title in chapters:
            ts = fmt(start)
            if f"{f.stem}|{ts}" in seen:
                continue
            seen.add(f"{f.stem}|{ts}")
            label = f" {title}" if title else ""
            new_lines.append(f"- [ ] `{ts}`{label}")
        if not new_lines:
            continue
        added += len(new_lines)
        if f.stem in out:
            body = out[f.stem]["body"]
            while body and not body[-1].strip():
                body.pop()
            body.extend(new_lines)
            body.append("")
        else:
            out[f.stem] = {"head": f"## {f.stem}  [{fmt(dur)}]", "body": new_lines + [""]}

    cache["__seen__"] = sorted(seen)
    try:
        cache_path.write_text(json.dumps(cache), encoding="utf-8")
    except OSError:
        print("  ! could not write cache (read-only drive?) - continuing", file=sys.stderr)

    total = done = 0
    for sec in out.values():
        for line in sec["body"]:
            m = ITEM_RE.match(line)
            if m:
                total += 1
                done += m.group("mark") in "xX"

    order = sorted(out, reverse=args.newest_first)
    head = [
        "# VOD markers checklist",
        "",
        f"*Updated by `vod_markers.py` on {datetime.now():%Y-%m-%d %H:%M}. "
        "Tick boxes and add notes freely - existing entries are never overwritten.*",
        "",
        f"**Progress:** {done}/{total} markers used - {len(out)} VODs",
        "",
    ]
    parts = []
    for stem in order:
        parts.append(out[stem]["head"] + "\n" + "\n".join(out[stem]["body"]).rstrip("\n"))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(head) + "\n" + "\n\n".join(parts) + "\n", encoding="utf-8")
    print(f"Done: {added} new markers added. {done}/{total} ticked across {len(out)} VODs. Wrote {args.output}")


if __name__ == "__main__":
    main()
