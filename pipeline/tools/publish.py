"""
Namma Space: publish one scene into the live site clone (namma-space, folder round2/). No manual copying.

    python -m pipeline.tools.publish <run>/publish/<scene_id> --site ~/namma-space [--name "LHC 101"] [--kind "Lecture hall"]
                                     [--dry-run] [--replace-tags] [--commit] [--push]

What it does, and the rules it keeps (project rules):
  - copies manifest.json, full.spz, lite.spz, grid.json, pois.json into <site>/round2/<scene_id>/
  - adds or updates this scene's entry in <site>/round2/rooms.json; every other entry stays (K-720, Room 3 ...)
  - refuses to continue unless the other published scenes and rooms.json are still there afterwards
  - tags already saved on the live copy (pois.json) are never overwritten, unless --replace-tags
  - --dry-run prints exactly what would change and writes nothing
  - --commit makes one git commit in the site clone; --push also pushes it (outward action: only when you pass it)
The viewer itself is rebuilt only with scripts/publish_scene.sh --rebuild (VITE_AR=1), since a new scene needs no new viewer.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

SCENE_FILES = ("manifest.json", "full.spz", "lite.spz", "grid.json", "pois.json")
KEEP_SCENES = ("scn_hostelroom3f", "scn_hostelroomac")   # live rooms that must survive every publish


def plan(scene_dir: Path, site: Path, name: Optional[str], kind: str, replace_tags: bool) -> Dict[str, Any]:
    manifest = json.loads((scene_dir / "manifest.json").read_text())
    scene_id = manifest.get("scene_id") or scene_dir.name
    if scene_id != scene_dir.name:
        raise SystemExit(f"manifest scene_id {scene_id} does not match folder name {scene_dir.name}")
    round2 = site / "round2"
    if not round2.is_dir():
        raise SystemExit(f"{round2} not found: --site must be the namma-space clone")
    for need in ("manifest.json", "full.spz", "lite.spz"):
        if not (scene_dir / need).is_file():
            raise SystemExit(f"{scene_dir / need} missing")
    dest = round2 / scene_id
    copies: List[Dict[str, Any]] = []
    for f in SCENE_FILES:
        src = scene_dir / f
        if not src.is_file():
            continue
        action = "add" if not (dest / f).exists() else "replace"
        if f == "pois.json" and (dest / f).exists() and not replace_tags:
            action = "keep live tags"
        copies.append({"file": f, "bytes": src.stat().st_size, "action": action})
    rooms_path = round2 / "rooms.json"
    rooms = json.loads(rooms_path.read_text()) if rooms_path.is_file() else {"schema_version": 1, "rooms": []}
    entry = next((r for r in rooms["rooms"] if r["scene_id"] == scene_id), None)
    new_entry = {"scene_id": scene_id, "name": name or (entry or {}).get("name") or scene_id, "kind": kind or (entry or {}).get("kind", "")}
    return {"scene_id": scene_id, "dest": dest, "copies": copies, "rooms_path": rooms_path, "rooms": rooms,
            "entry": new_entry, "entry_action": "update" if entry else "add"}


def apply(p: Dict[str, Any], scene_dir: Path) -> None:
    dest: Path = p["dest"]
    dest.mkdir(parents=True, exist_ok=True)
    for c in p["copies"]:
        if c["action"] == "keep live tags":
            continue
        shutil.copy2(scene_dir / c["file"], dest / c["file"])
    rooms = p["rooms"]
    for i, r in enumerate(rooms["rooms"]):
        if r["scene_id"] == p["scene_id"]:
            rooms["rooms"][i] = p["entry"]   # update in place: the dropdown order stays
            break
    else:
        rooms["rooms"].append(p["entry"])    # new rooms go last
    p["rooms_path"].write_text(json.dumps(rooms, indent=2) + "\n")


def check_after(site: Path, before_ids: List[str], scene_id: str) -> List[str]:
    problems: List[str] = []
    rooms = json.loads((site / "round2" / "rooms.json").read_text())
    ids = [r["scene_id"] for r in rooms["rooms"]]
    for s in before_ids:
        if s not in ids:
            problems.append(f"rooms.json lost {s}")
    for s in KEEP_SCENES:
        if (site / "round2" / s).is_dir() and s not in ids:
            problems.append(f"rooms.json has no entry for live scene {s}")
        if s in ids and not (site / "round2" / s / "manifest.json").is_file():
            problems.append(f"live scene folder {s} lost its manifest")
    if scene_id not in ids:
        problems.append(f"rooms.json has no entry for {scene_id}")
    return problems


def git(site: Path, *a: str) -> None:
    subprocess.run(["git", "-C", str(site), *a], check=True)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene_dir", type=Path)
    ap.add_argument("--site", required=True, type=Path, help="namma-space clone")
    ap.add_argument("--name", help="room name shown in the Room dropdown (default: keep or scene id)")
    ap.add_argument("--kind", default="", help="short label, e.g. 'Lecture hall'")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--replace-tags", action="store_true", help="overwrite live pois.json with the local one")
    ap.add_argument("--commit", action="store_true")
    ap.add_argument("--push", action="store_true", help="push the commit (implies --commit); this makes the scene public")
    a = ap.parse_args(argv)
    scene_dir, site = a.scene_dir.resolve(), a.site.resolve()
    p = plan(scene_dir, site, a.name, a.kind, a.replace_tags)
    before_ids = [r["scene_id"] for r in p["rooms"]["rooms"]]
    print(f"[publish] scene {p['scene_id']} -> {p['dest']}")
    for c in p["copies"]:
        print(f"  {c['action']:<15} {c['file']} ({c['bytes'] / 1e6:.1f} MB)")
    print(f"  rooms.json: {p['entry_action']} {p['entry']}; kept: {', '.join(i for i in before_ids if i != p['scene_id']) or '-'}")
    if a.dry_run:
        print("[publish] dry run: nothing written")
        return 0
    apply(p, scene_dir)
    problems = check_after(site, before_ids, p["scene_id"])
    if problems:
        print("[publish] PROBLEMS: " + "; ".join(problems), file=sys.stderr)
        return 1
    print("[publish] files copied, rooms.json updated, live rooms intact")
    if a.commit or a.push:
        git(site, "add", "round2")
        git(site, "commit", "-m", f"round2: {p['entry']['name']} ({p['scene_id']}) added")
        if a.push:
            git(site, "push", "origin", "HEAD")
            print("[publish] pushed. GitHub Pages updates in about a minute.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
