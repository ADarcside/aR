"""
Namma Space: stage S06x, automatic room fixer (pipeline/autofix.py) inside the normal pipeline.

Runs after S06 and before S07. Removal only (no painting, nothing added). The held-out photos judge which
clusters of Gaussians are wrong; every removal is checked by the walk-through verify gate and put back if it fails.

Files (all under the run directory):
  clean_prefix.ply     S06's clean.ply before the fixer (kept so any removal can be undone)
  navgrid_prefix.json  the walkable grid before the fixer (only if the fixer rebuilt it)
  autofix/             fixer work dir: clusters.json, keep.npy, labels.npy, sheet.png (before/after), fixed.ply
  autofix/applied.json hashes that make a re-run a no-op

After the fixer clean.ply IS the fixed splat (S07 and S08 read it as usual). Switch off in config with
`autofix.enabled: false`, or undo single removals in ~5 minutes: `python -m pipeline.stages.s06x_autofix
--run-dir <run> --restore 3,7` then re-run S07 and S08.

The gate never fails the run: if the fixer errors or its walk-through check fails, clean.ply stays as S06 wrote it.
"""

from __future__ import annotations

import argparse
import json
import shutil
import time
import traceback
from pathlib import Path
from typing import Any, Dict, Optional, Union

from pipeline.common import load_config, record_stage_result, sha256_file

STAGE = "s06x_autofix"
PREFIX_PLY = "clean_prefix.ply"
PREFIX_GRID = "navgrid_prefix.json"


def _record(report_path: Path, status: str, started: float, config_hash: str, input_hash: str,
            metrics: Dict[str, Any], error: Optional[str] = None) -> None:
    record_stage_result(
        report_path=report_path, stage_name=STAGE, gate="G6x", status=status,
        duration_s=time.time() - started, input_hash=input_hash, config_hash=config_hash,
        metrics=metrics, gate_result={"passed": status != "failed", "measured": metrics.get("summary"), "threshold": None},
        error=error,
    )


def _summarise(work: Path) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    cl = work / "clusters.json"
    if cl.is_file():
        rep = json.loads(cl.read_text())
        clusters = rep.get("clusters", [])
        removed = [c for c in clusters if c.get("removed")]
        out.update({
            "clusters_found": len(clusters),
            "clusters_removed": len(removed),
            "gaussians_removed": int(rep.get("gaussians_removed", sum(c.get("gaussians", 0) for c in removed))),
            "put_back": rep.get("put_back", []),
            "verify": rep.get("verify"),
            "grid_rebuilt": rep.get("grid_rebuilt"),
        })
    if (work / "sheet.png").is_file():
        out["sheet"] = str(work / "sheet.png")
    return out


def _drone_candidates(r_dir: Path, config: Dict[str, Any], clean: Path, sparse: Path, started: float) -> Optional[Path]:
    """Branch `drone`: the drone's junk list for the fixer's photo test. Runs the drone when drone.enabled and the
    list is missing; any failure just means no extra suspects (the normal fixer still runs)."""
    d_cfg = config.get("drone", {}) or {}
    cand = r_dir / "drone" / "junk_candidates.npy"
    if not d_cfg.get("enabled", False):
        return None
    if not cand.is_file():
        try:
            from pipeline.drone import run as drone_run
            args = ["--ply", str(clean), "--transform", str(r_dir / "transform.json"), "--colmap", str(sparse),
                    "--frames", str(r_dir / "frames"), "--out", str(r_dir / "drone")]
            if d_cfg.get("capture"):
                args += ["--capture", str(d_cfg["capture"])]
            drone_run.main(args)
        except Exception as e:  # noqa: BLE001
            print(f"[s06x_autofix WARNING] drone failed, fixer runs without its suspects: {e}")
            return None
    return cand if cand.is_file() else None


def run_s06x_autofix(
    run_dir: Union[str, Path],
    config_path: Optional[Union[str, Path]] = None,
    workers: int = 0,
) -> Dict[str, Any]:
    started = time.time()
    r_dir = Path(run_dir)
    report_path = r_dir / "run_report.json"
    config, config_hash = load_config(config_path)
    a_cfg = config.get("autofix", {}) or {}
    clean = r_dir / "clean.ply"
    prefix = r_dir / PREFIX_PLY
    work = r_dir / "autofix"
    applied = work / "applied.json"

    if not a_cfg.get("enabled", False):
        print("[s06x_autofix] autofix.enabled is off: skipped (clean.ply unchanged)")
        _record(report_path, "skipped", started, config_hash, "", {"summary": "disabled"})
        return {"status": "skipped"}
    if not clean.is_file():
        raise FileNotFoundError(f"S06x needs {clean} from S06")
    if not (r_dir / "navgrid.json").is_file():
        # Without the walkable grid autofix.py cannot run its walk-through check (holes, changed pixels), and an
        # unchecked removal is not applied
        print("[s06x_autofix] no navgrid.json from S06: walk-through check impossible, fixer skipped (clean.ply unchanged)")
        _record(report_path, "skipped", started, config_hash, "", {"summary": "no walkable grid: skipped"})
        return {"status": "skipped"}

    if (r_dir / "grid_rescale_applied.json").is_file():
        # The splat was stretched to the taped room (drone ladder B2). The held-out photos no longer match renders of a
        # stretched splat, so the photo test would blame everything: no removal without a valid photo test.
        print("[s06x_autofix] splat was rescaled to the grid: photo test invalid, fixer skipped (clean.ply unchanged)")
        _record(report_path, "skipped", started, config_hash, "", {"summary": "grid rescale applied: photo test invalid"})
        return {"status": "skipped"}

    clean_hash = sha256_file(clean)
    if applied.is_file():
        done = json.loads(applied.read_text())
        if done.get("fixed_sha") == clean_hash and done.get("config_hash") == config_hash:
            print("[s06x_autofix] already applied to this clean.ply: skipped")
            return {"status": "already_applied"}

    # A re-run after S06 produced a new clean.ply starts from that file, not from an older fixed one.
    if prefix.is_file() and applied.is_file() and json.loads(applied.read_text()).get("fixed_sha") == clean_hash:
        shutil.copy2(prefix, clean)   # same clean.ply, different config: judge again from the unfixed splat
        clean_hash = sha256_file(clean)
    work.mkdir(parents=True, exist_ok=True)
    sparse = r_dir / "colmap" / "sparse" / "0"
    from pipeline.stages.s06_normalize import find_dataparser_transforms
    args = [
        "judge", "--ply", str(clean), "--transform", str(r_dir / "transform.json"), "--colmap", str(sparse),
        "--frames", str(r_dir / "frames"), "--out", str(work), "--workers", str(workers or int(a_cfg.get("workers", 0))),
    ]
    try:
        args += ["--dataparser", str(find_dataparser_transforms(r_dir))]
    except FileNotFoundError:
        pass
    navgrid = r_dir / "navgrid.json"
    args += ["--grid", str(navgrid)]
    extra = _drone_candidates(r_dir, config, clean, sparse, started)
    if extra is not None:
        args += ["--extra-suspects", str(extra)]
    from pipeline import autofix
    try:
        rc = autofix.main(args)
        if rc != 0 or not (work / "fixed.ply").is_file():
            raise RuntimeError(f"autofix exited with {rc}")
    except Exception as e:  # never stop a finale run because the optional fixer failed
        print(f"[s06x_autofix WARNING] fixer failed, clean.ply left as S06 wrote it: {e}")
        traceback.print_exc()
        _record(report_path, "skipped", started, config_hash, clean_hash,
                {"summary": f"fixer error: {e}"}, error=str(e))
        return {"status": "error", "error": str(e)}

    summary = _summarise(work)
    rep = json.loads((work / "clusters.json").read_text())
    verify = rep.get("verify")
    if verify is not None and not verify.get("passed", False):
        # autofix.py already returns the unchanged splat in this case; keep clean.ply as is
        print("[s06x_autofix] walk-through check failed: nothing removed, clean.ply unchanged")
        _record(report_path, "passed", started, config_hash, clean_hash, {**summary, "summary": "verify failed, nothing removed"})
        return {"status": "nothing_removed"}

    shutil.copy2(clean, prefix)
    shutil.copy2(work / "fixed.ply", clean)
    if (work / "grid.json").is_file() and navgrid.is_file():
        shutil.copy2(navgrid, r_dir / PREFIX_GRID)
        shutil.copy2(work / "grid.json", navgrid)
    applied.write_text(json.dumps({"fixed_sha": sha256_file(clean), "prefix_sha": clean_hash, "config_hash": config_hash}))
    summary["summary"] = f"{summary.get('clusters_removed', 0)} clusters, {summary.get('gaussians_removed', 0):,} Gaussians removed"
    print(f"[s06x_autofix] {summary['summary']}; sheet: {summary.get('sheet', '-')}")
    _record(report_path, "passed", started, config_hash, clean_hash, summary)
    return {"status": "applied", **summary}


def restore(run_dir: Union[str, Path], ids: str) -> Path:
    """Put removed clusters back (from clean_prefix.ply) and make that the new clean.ply. Re-run S07 and S08 after."""
    r_dir = Path(run_dir)
    work = r_dir / "autofix"
    prefix = r_dir / PREFIX_PLY
    if not (prefix.is_file() and (work / "keep.npy").is_file()):
        raise FileNotFoundError("nothing to restore: no clean_prefix.ply / autofix/keep.npy (fixer did not apply)")
    from pipeline import autofix
    out = work / "fixed_restored.ply"
    autofix.main(["restore", "--work", str(work), "--ply", str(prefix), "--ids", ids, "--out", str(out)])
    shutil.copy2(out, r_dir / "clean.ply")
    done = json.loads((work / "applied.json").read_text())
    done["fixed_sha"] = sha256_file(r_dir / "clean.ply")
    (work / "applied.json").write_text(json.dumps(done))
    # the rebuilt grid frees cells for removed clusters; putting clusters back means going back to the S06 grid
    if (r_dir / PREFIX_GRID).is_file():
        shutil.copy2(r_dir / PREFIX_GRID, r_dir / "navgrid.json")
        print("[s06x_autofix] walkable grid reset to the S06 grid (safe: only blocks more)")
    return r_dir / "clean.ply"


def main() -> int:
    ap = argparse.ArgumentParser(description="S06x: automatic room fixer inside the pipeline")
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--config", default=None)
    ap.add_argument("--restore", default=None, help="cluster ids to put back (comma separated), then re-run S07 and S08")
    a = ap.parse_args()
    if a.restore is not None:
        restore(a.run_dir, a.restore)
        return 0
    run_s06x_autofix(a.run_dir, a.config)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
