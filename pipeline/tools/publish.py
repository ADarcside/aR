"""
Namma Space: publish one scene into the live site clone (namma-space, folder round2/). No manual copying.

    python -m pipeline.tools.publish <run>/publish/<scene_id> --site ~/namma-space [--name "LHC 101"] [--kind "Lecture hall"]
                                     [--dry-run] [--replace-tags] [--commit] [--push]

What it does, and the rules it keeps (project rules):
  - copies manifest.json, full.spz, lite.spz, grid.json, pois.json into <site>/round2/<scene_id>/
  - adds or updates this scene's entry in <site>/round2/rooms.json; every other entry stays (K-720, Room 3 ...)
  - refuses to continue unless the other published scenes and rooms.json are still there afterwards
  - tags already saved on the live copy (pois.json) are never overwritten, unless --replace-tags; the manifest's
    pois asset (sha256/bytes, which the viewer checks) is rewritten to match the pois.json that stays
  - the site clone is pulled first (tag saves from the viewer commit straight to GitHub, so a local clone is stale)
  - replaced files move to trash/publish-<date>/<scene_id>/ (kept, not deleted)
  - refuses a scene id that is a live room (scn_hostelroom3f, scn_hostelroomac) unless --overwrite-live-room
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
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

SCENE_FILES = ("manifest.json", "full.spz", "lite.spz", "grid.json", "pois.json")
KEEP_SCENES = ("scn_hostelroom3f", "scn_hostelroomac")   # live rooms that must survive every publish


def plan(scene_dir: Path, site: Path, name: Optional[str], kind: str, replace_tags: bool,
         overwrite_live_room: bool = False) -> Dict[str, Any]:
    manifest = json.loads((scene_dir / "manifest.json").read_text())
    scene_id = manifest.get("scene_id") or scene_dir.name
    if scene_id != scene_dir.name:
        raise SystemExit(f"manifest scene_id {scene_id} does not match folder name {scene_dir.name}")
    if scene_id in KEEP_SCENES and not overwrite_live_room:
        raise SystemExit(f"{scene_id} is a live room: publishing would replace its files. Use a new capture_id "
                         f"(or --overwrite-live-room if that is really meant)")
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


def sha256_file(path: Path) -> str:
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sync_pois_asset(dest: Path) -> None:
    """The viewer checks every asset against the manifest. The live Save button rewrites the pois asset's
    sha256/bytes; a new pipeline manifest knows nothing of the live tags, so match it to the pois.json that stays
    (same rule as viewer/src/nav/publish.ts updateManifestText)."""
    mpath, pois = dest / "manifest.json", dest / "pois.json"
    if not pois.is_file():
        return
    m = json.loads(mpath.read_text())
    assets = m.setdefault("assets", {})
    table = m.setdefault("asset_table", {})
    aid = assets.get("pois")
    if not aid or aid not in table:
        aid = aid or f"ast_{str(m.get('scene_id', ''))[4:14]}ps"
        assets["pois"] = aid
        table[aid] = {"schema_version": 1, "asset_id": aid, "kind": "pois", "format": "json", "uri": "pois.json"}
    table[aid] = {**table[aid], "sha256": sha256_file(pois), "bytes": pois.stat().st_size}
    mpath.write_text(json.dumps(m, indent=2) + "\n")


def to_trash(site: Path, scene_id: str, files: List[Path]) -> Optional[Path]:
    """Old copies go to trash/ in the site clone (project rule: keep, don't delete). A git rename costs no upload."""
    files = [f for f in files if f.exists()]
    if not files:
        return None
    base = site / "trash" / f"publish-{time.strftime('%Y-%m-%d')}" / scene_id
    t = base if not base.exists() else base.with_name(f"{scene_id}-{time.strftime('%H%M%S')}")
    t.mkdir(parents=True, exist_ok=True)
    for f in files:
        shutil.move(str(f), str(t / f.name))
    return t


def apply(p: Dict[str, Any], scene_dir: Path, site: Optional[Path] = None) -> None:
    dest: Path = p["dest"]
    dest.mkdir(parents=True, exist_ok=True)
    replaced = [dest / c["file"] for c in p["copies"] if c["action"] == "replace"]
    if replaced and site is not None:
        # the manifest goes too: it is rewritten below and the old one belongs with the old splats
        t = to_trash(site, p["scene_id"], replaced + ([dest / "manifest.json"] if dest / "manifest.json" not in replaced else []))
        if t:
            print(f"[publish] old files moved to {t}")
    for c in p["copies"]:
        if c["action"] == "keep live tags":
            continue
        shutil.copy2(scene_dir / c["file"], dest / c["file"])
    sync_pois_asset(dest)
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
    dest = site / "round2" / scene_id
    if (dest / "pois.json").is_file():
        m = json.loads((dest / "manifest.json").read_text())
        a = m.get("asset_table", {}).get(m.get("assets", {}).get("pois", ""), {})
        if a.get("sha256") != sha256_file(dest / "pois.json"):
            problems.append(f"{scene_id}/manifest.json pois sha256 does not match pois.json (viewer would reject the tags)")
    return problems


def git(site: Path, *a: str) -> None:
    subprocess.run(["git", "-C", str(site), *a], check=True)


def pull(site: Path, dry_run: bool) -> None:
    """Live tag saves commit straight to GitHub: bring the clone up to date before reading pois.json/rooms.json."""
    if not (site / ".git").exists():
        print(f"[publish] {site} is not a git clone: not pulled")
        return
    if dry_run:
        subprocess.run(["git", "-C", str(site), "fetch", "-q"], check=False)
        r = subprocess.run(["git", "-C", str(site), "rev-list", "--count", "HEAD..@{u}"], capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip() not in ("", "0"):
            print(f"[publish] WARNING: site clone is {r.stdout.strip()} commit(s) behind GitHub (live tag saves?); "
                  f"the real run pulls first")
        return
    r = subprocess.run(["git", "-C", str(site), "pull", "--ff-only", "-q"], capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"[publish] could not fast-forward {site} to GitHub ({r.stderr.strip()}). Commit or stash "
                         f"local changes there and re-run, or pass --no-pull when offline")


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
    ap.add_argument("--no-pull", action="store_true", help="do not update the site clone from GitHub first (offline)")
    ap.add_argument("--overwrite-live-room", action="store_true", help="allow replacing a live room's files")
    a = ap.parse_args(argv)
    scene_dir, site = a.scene_dir.resolve(), a.site.resolve()
    if not a.no_pull:
        pull(site, a.dry_run)
    p = plan(scene_dir, site, a.name, a.kind, a.replace_tags, a.overwrite_live_room)
    before_ids = [r["scene_id"] for r in p["rooms"]["rooms"]]
    print(f"[publish] scene {p['scene_id']} -> {p['dest']}")
    for c in p["copies"]:
        print(f"  {c['action']:<15} {c['file']} ({c['bytes'] / 1e6:.1f} MB)")
    print(f"  rooms.json: {p['entry_action']} {p['entry']}; kept: {', '.join(i for i in before_ids if i != p['scene_id']) or '-'}")
    if a.dry_run:
        print("[publish] dry run: nothing written")
        return 0
    apply(p, scene_dir, site)
    problems = check_after(site, before_ids, p["scene_id"])
    if problems:
        print("[publish] PROBLEMS: " + "; ".join(problems), file=sys.stderr)
        return 1
    print("[publish] files copied, rooms.json updated, live rooms intact")
    if a.commit or a.push:
        git(site, "add", "-A", "round2", "trash")
        if subprocess.run(["git", "-C", str(site), "diff", "--cached", "--quiet"]).returncode == 0:
            print("[publish] nothing changed: no commit")
            return 0
        verb = "updated" if p["entry_action"] == "update" else "added"
        git(site, "commit", "-m", f"round2: {p['entry']['name']} ({p['scene_id']}) {verb}; old files kept in trash")
        if a.push:
            git(site, "push", "origin", "HEAD")
            print("[publish] pushed. GitHub Pages updates in about a minute.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
