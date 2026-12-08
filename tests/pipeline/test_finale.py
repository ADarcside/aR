"""Finale pieces: loop detection command, config overlay, publish tool, S06x fixer stage (fixer mocked)."""
import json
from pathlib import Path

import numpy as np
import pytest
import yaml

from pipeline import finale
from pipeline.stages import s06x_autofix as s06x
from pipeline.stages.s03_poses import build_colmap_commands
from pipeline.tools import publish


def test_loop_detection_flags_only_with_vocab_file(tmp_path, capsys):
    vt = tmp_path / "vt.bin"
    vt.write_bytes(b"x")
    cmds = build_colmap_commands(tmp_path / "db", tmp_path, tmp_path / "o", matcher="sequential",
                                 loop_detection=True, vocab_tree_path=vt)
    m = cmds["matcher"]
    assert m[1] == "sequential_matcher" and "--SequentialMatching.loop_detection" in m
    assert m[m.index("--SequentialMatching.vocab_tree_path") + 1] == str(vt.resolve())
    cmds = build_colmap_commands(tmp_path / "db", tmp_path, tmp_path / "o", matcher="sequential",
                                 loop_detection=True, vocab_tree_path=tmp_path / "missing.bin")
    assert "--SequentialMatching.loop_detection" not in cmds["matcher"]
    assert "without loop detection" in capsys.readouterr().out
    # exhaustive and default calls are unchanged
    assert build_colmap_commands(tmp_path / "db", tmp_path, tmp_path / "o")["matcher"][1] == "exhaustive_matcher"


def test_finale_config_loads_and_overlay(tmp_path):
    base = Path(finale.DEFAULT_CONFIG)
    cfg = yaml.safe_load(base.read_text())
    assert cfg["colmap"]["matcher"] == "sequential" and cfg["colmap"]["loop_detection"] is True
    assert cfg["autofix"]["enabled"] is True and cfg["floor"]["enabled"] is False and cfg["floor_paint"]["enabled"] is False
    out = finale.write_overlay(base, tmp_path / "o.yaml", {"train": {"iterations": 7000}, "autofix": {"enabled": False},
                                                          "normalize": {"pin_transform": "/x/transform.json"}})
    o = yaml.safe_load(out.read_text())
    assert o["train"]["iterations"] == 7000 and o["autofix"]["enabled"] is False
    assert o["normalize"]["pin_transform"] == "/x/transform.json"
    assert o["colmap"] == cfg["colmap"]


def test_disk_stop(tmp_path):
    with pytest.raises(finale.DiskLow):
        finale.check_disk(tmp_path, "test", stop_gb=1e9)
    assert finale.check_disk(tmp_path, "test", stop_gb=0.0) > 0


def test_carry_tags(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(); b.mkdir()
    (a / "pois.json").write_text('{"pois": []}')
    assert finale.carry_tags(a, b) and (b / "pois.json").is_file()
    assert finale.carry_tags(a, b) is None   # never overwrite


def _site(tmp_path):
    site = tmp_path / "site"
    for s in ("scn_hostelroomac", "scn_hostelroom3f"):
        (site / "round2" / s).mkdir(parents=True)
        (site / "round2" / s / "manifest.json").write_text("{}")
    (site / "round2" / "scn_hostelroom3f" / "pois.json").write_text('{"saved":"tags"}')
    (site / "round2" / "rooms.json").write_text(json.dumps({"schema_version": 1, "rooms": [
        {"scene_id": "scn_hostelroomac", "name": "K-720", "kind": "Hostel room"},
        {"scene_id": "scn_hostelroom3f", "name": "Room 3", "kind": "Hostel room"}]}))
    return site


def _scene(tmp_path, sid="scn_testhall0001"):
    d = tmp_path / "pub" / sid
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps({"scene_id": sid}))
    for f in ("full.spz", "lite.spz", "grid.json", "pois.json"):
        (d / f).write_text("new")
    return d


def test_publish_adds_scene_keeps_rooms_and_live_tags(tmp_path):
    site, scene = _site(tmp_path), _scene(tmp_path)
    assert publish.main([str(scene), "--site", str(site), "--name", "Hall", "--kind", "Lecture hall", "--dry-run"]) == 0
    assert not (site / "round2" / "scn_testhall0001").exists()
    assert publish.main([str(scene), "--site", str(site), "--name", "Hall", "--kind", "Lecture hall"]) == 0
    ids = [r["scene_id"] for r in json.loads((site / "round2" / "rooms.json").read_text())["rooms"]]
    assert ids == ["scn_hostelroomac", "scn_hostelroom3f", "scn_testhall0001"]
    assert (site / "round2" / "scn_testhall0001" / "pois.json").read_text() == "new"
    # re-publish: live tags are kept, spz replaced, entry updated in place
    (site / "round2" / "scn_testhall0001" / "pois.json").write_text("saved on live")
    (scene / "full.spz").write_text("newer")
    assert publish.main([str(scene), "--site", str(site), "--name", "Hall 2"]) == 0
    assert (site / "round2" / "scn_testhall0001" / "pois.json").read_text() == "saved on live"
    assert (site / "round2" / "scn_testhall0001" / "full.spz").read_text() == "newer"
    rooms = json.loads((site / "round2" / "rooms.json").read_text())["rooms"]
    assert [r["name"] for r in rooms] == ["K-720", "Room 3", "Hall 2"]
    assert (site / "round2" / "scn_hostelroom3f" / "pois.json").read_text() == '{"saved":"tags"}'


def test_publish_refuses_bad_input(tmp_path):
    site, scene = _site(tmp_path), _scene(tmp_path)
    (scene / "lite.spz").unlink()
    with pytest.raises(SystemExit):
        publish.main([str(scene), "--site", str(site)])
    with pytest.raises(SystemExit):
        publish.main([str(_scene(tmp_path / "x")), "--site", str(tmp_path / "nowhere")])


def _run_dir(tmp_path):
    r = tmp_path / "run"
    r.mkdir()
    (r / "clean.ply").write_bytes(b"clean-original")
    (r / "navgrid.json").write_text('{"grid":"old"}')
    (r / "run_report.json").write_text(json.dumps({"stages": {}}))
    return r


def _cfg(tmp_path, enabled):
    p = tmp_path / "cfg.yaml"
    p.write_text(yaml.safe_dump({"autofix": {"enabled": enabled}}))
    return p


def test_s06x_disabled_changes_nothing(tmp_path):
    r = _run_dir(tmp_path)
    out = s06x.run_s06x_autofix(r, _cfg(tmp_path, False))
    assert out["status"] == "skipped" and (r / "clean.ply").read_bytes() == b"clean-original"
    assert not (r / "clean_prefix.ply").exists()


def _fake_autofix(monkeypatch, verify_ok=True):
    from pipeline import autofix

    def fake_main(argv):
        out = Path(argv[argv.index("--out") + 1])
        out.mkdir(parents=True, exist_ok=True)
        (out / "fixed.ply").write_bytes(b"clean-fixed" if verify_ok else b"clean-original")
        (out / "grid.json").write_text('{"grid":"new"}')
        np.save(out / "keep.npy", np.ones(4, bool))
        (out / "clusters.json").write_text(json.dumps({
            "clusters": [{"id": 1, "removed": True, "gaussians": 10}], "gaussians_removed": 10,
            "verify": {"passed": verify_ok}, "put_back": []}))
        return 0
    monkeypatch.setattr(autofix, "main", fake_main)


def test_s06x_applies_and_is_idempotent(tmp_path, monkeypatch):
    r = _run_dir(tmp_path)
    _fake_autofix(monkeypatch)
    out = s06x.run_s06x_autofix(r, _cfg(tmp_path, True))
    assert out["status"] == "applied" and out["clusters_removed"] == 1
    assert (r / "clean.ply").read_bytes() == b"clean-fixed"
    assert (r / "clean_prefix.ply").read_bytes() == b"clean-original"
    assert json.loads((r / "navgrid.json").read_text())["grid"] == "new"
    assert json.loads((r / "navgrid_prefix.json").read_text())["grid"] == "old"
    assert s06x.run_s06x_autofix(r, _cfg(tmp_path, True))["status"] == "already_applied"
    rep = json.loads((r / "run_report.json").read_text())["stages"]["s06x_autofix"]
    assert rep["status"] == "passed"


def test_s06x_failed_fixer_never_stops_the_run(tmp_path, monkeypatch):
    from pipeline import autofix
    r = _run_dir(tmp_path)
    monkeypatch.setattr(autofix, "main", lambda argv: (_ for _ in ()).throw(RuntimeError("boom")))
    out = s06x.run_s06x_autofix(r, _cfg(tmp_path, True))
    assert out["status"] == "error" and (r / "clean.ply").read_bytes() == b"clean-original"


def test_s06x_verify_failure_keeps_clean_ply(tmp_path, monkeypatch):
    r = _run_dir(tmp_path)
    _fake_autofix(monkeypatch, verify_ok=False)
    assert s06x.run_s06x_autofix(r, _cfg(tmp_path, True))["status"] == "nothing_removed"
    assert (r / "clean.ply").read_bytes() == b"clean-original" and not (r / "clean_prefix.ply").exists()
