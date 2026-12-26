#!/usr/bin/env python3
"""Scan an O Christmas Stream video folder, check browser-safe codecs with ffprobe,
and build christmas-stream.md + presentation.html in one step."""
import argparse, json, os, re, shutil, subprocess, sys
from pathlib import Path

SKIP_DIRS = {"backups", "skips", "wrongencording", "wrongencoding", ".git", "@eadir"}
VIDEO_EXTS = {".mp4", ".m4v", ".mov", ".webm"}

def probe(path: Path):
    if not shutil.which("ffprobe"):
        return None
    try:
        out = subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries",
             "stream=codec_type,codec_name,width,height:format=duration",
             "-of", "json", str(path)],
            stderr=subprocess.DEVNULL, text=True, timeout=15
        )
        data = json.loads(out)
        v = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), {})
        a = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), {})
        dur = float(data.get("format", {}).get("duration") or 0)
        return {
            "vcodec": v.get("codec_name", "?"),
            "acodec": a.get("codec_name", "none"),
            "w": v.get("width", 0),
            "h": v.get("height", 0),
            "dur": dur,
        }
    except Exception:
        return None

def nice_label(name: str) -> str:
    stem = Path(name).stem
    stem = re.sub(r"^(hcc|lhc)[-_]+", "", stem, flags=re.I)
    stem = re.sub(r"([a-z])([A-Z])", r"\1 \2", stem)
    stem = re.sub(r"[_-]+", " ", stem).strip()
    return stem[:1].upper() + stem[1:] if stem else Path(name).stem

def main():
    ap = argparse.ArgumentParser(description="Build O Christmas Stream markdown-presenter deck")
    ap.add_argument("folders", nargs="+", help="One or more folders containing video files")
    ap.add_argument("--out-md", default="christmas-stream.md", help="Output markdown file")
    ap.add_argument("--out-html", default="presentation.html", help="Output HTML deck")
    ap.add_argument("--subtitle", default="O Christmas Stream", help="Lower-third bottom line")
    ap.add_argument("--include-mov", action="store_true", help="Include .mov files (skipped by default unless H.264/AAC)")
    ap.add_argument("--no-loop", action="store_true", help="Do not add // loop")
    ap.add_argument("--keep-duplicates", action="store_true",
                    help="Keep clips whose filename repeats in another folder")
    args = ap.parse_args()

    files = []
    for folder in args.folders:
        root = Path(folder).expanduser().resolve()
        if not root.exists():
            print(f"WARN: folder not found: {root}", file=sys.stderr)
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if d.lower() not in SKIP_DIRS and not d.startswith("."))
            for fn in sorted(filenames):
                if fn.startswith("."):
                    continue
                p = Path(dirpath) / fn
                if p.suffix.lower() in VIDEO_EXTS:
                    files.append(p)

    if not files:
        print("No video files found.", file=sys.stderr)
        sys.exit(1)

    if not args.keep_duplicates:
        # Same filename in several folders (e.g. reencoded/ or reencoded-fixed/) is an alternate
        # encode of one clip. Keep one copy, preferring reencoded-fixed, then reencoded, then others.
        def rank(path):
            parent = path.parent.name.lower()
            return {"reencoded-fixed": 0, "reencoded": 1}.get(parent, 2)
        best = {}
        order = []
        pre_warnings = []
        for p in files:
            key = p.name.lower()
            if key not in best:
                best[key] = p
                order.append(key)
            elif rank(p) < rank(best[key]):
                pre_warnings.append(f"DUPLICATE {best[key]} (same filename as {p}; kept {p.parent.name}/)")
                best[key] = p
            else:
                pre_warnings.append(f"DUPLICATE {p} (same filename as {best[key]}; kept {best[key].parent.name}/)")
        files = [best[k] for k in order]
    else:
        pre_warnings = []

    kept, warnings = list(), list(pre_warnings)
    total_dur = 0.0
    for p in files:
        info = probe(p)
        ext = p.suffix.lower()
        if info:
            ok_v = info["vcodec"] in {"h264", "vp9", "av1"}
            ok_a = info["acodec"] in {"aac", "mp3", "opus", "none"}
            if ext == ".mov" and not args.include_mov and not (ok_v and ok_a):
                warnings.append(f"SKIPPED {p.name} ({info['vcodec']}/{info['acodec']} .mov)")
                continue
            if not (ok_v and ok_a):
                warnings.append(f"CODEC WARN {p.name}: video={info['vcodec']} audio={info['acodec']} (may fail in Chrome)")
            total_dur += info["dur"]
        elif ext == ".mov" and not args.include_mov:
            warnings.append(f"SKIPPED {p.name} (.mov; pass --include-mov or install ffprobe to inspect)")
            continue
        kept.append(p)

    lines = []
    if not args.no_loop:
        lines.append("// loop")
        lines.append("")
    for i, p in enumerate(kept):
        rel = os.path.relpath(p, Path.cwd())
        lines.append(f"// video: {rel}")
        lines.append(f"// name: {nice_label(p.name)}")
        lines.append(f"// title: {args.subtitle}")
        lines.append("")
        if i < len(kept) - 1:
            lines.append("---")
            lines.append("")

    Path(args.out_md).write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {args.out_md} with {len(kept)} videos ({total_dur/60:.1f} min total).")
    for w in warnings:
        print("  ", w)
    if Path("generate.pl").exists():
        subprocess.check_call(["perl", "generate.pl", args.out_md, args.out_html])
        print(f"Built {args.out_html} cleanly.")

if __name__ == "__main__":
    main()
