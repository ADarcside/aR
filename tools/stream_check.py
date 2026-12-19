#!/usr/bin/env python3
"""Check that a publish folder's stream/ sidecar is complete (EXPERIMENTAL viewer ?stream=1).

Usage: python tools/stream_check.py <publish_dir>
Exit 0 when stream/full-lod.rad exists and every chunk file it names exists with the stated size;
exit 1 otherwise (a half-copied folder). A folder without stream/ is also reported as a failure.
The .rad header is: magic 'RAD0' (u32 LE), meta length (u32 LE), then that many bytes of JSON.
"""
import json, struct, sys
from pathlib import Path

def check(publish_dir: Path) -> list[str]:
    stream = publish_dir / "stream"
    head = stream / "full-lod.rad"
    if not head.is_file():
        return [f"missing {head}"]
    raw = head.read_bytes()
    if len(raw) < 8 or raw[:4] != b"RAD0":
        return [f"{head.name}: not a RAD file"]
    n = struct.unpack("<I", raw[4:8])[0]
    try:
        meta = json.loads(raw[8:8 + n])
    except ValueError as e:
        return [f"{head.name}: bad header JSON ({e})"]
    chunks = meta.get("chunks") or []
    if not chunks:
        return [f"{head.name}: names no chunks"]
    errs = []
    for c in chunks:
        name = c.get("filename")
        if not name:
            continue  # chunk stored inside the header file
        p = stream / name
        if not p.is_file():
            errs.append(f"missing chunk {name}")
        elif "bytes" in c and p.stat().st_size < c["bytes"]:
            errs.append(f"short chunk {name} ({p.stat().st_size} < {c['bytes']} bytes)")
    return errs

if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: stream_check.py <publish_dir>")
    problems = check(Path(sys.argv[1]))
    if problems:
        print("stream check FAILED:\n  " + "\n  ".join(problems))
        sys.exit(1)
    print("stream check OK")
