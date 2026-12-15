import json
import math

import pytest

from pipeline.tools.seatgrid import build, main, row_label_list
from pipeline.validator import validate_pois

SCN = "scn_abcdefghijkl"


def frame(deg):
    u = (math.cos(math.radians(deg)), math.sin(math.radians(deg)))
    left = (u[1], -u[0])  # y up, right-handed (three.js): left of u
    return u, left


def at(u, v, a, c):
    return a * u[0] + c * v[0], a * u[1] + c * v[1]


def cfg(deg=0.0, side="right", scale=1.0, **kw):
    """5 rows x 8 seats, seat 0.5, row 0.9; the model is `scale` times the tape."""
    u, left = frame(deg)
    v = left if side == "left" else (-left[0], -left[1])
    lx, lz = at(u, v, 3.5 * scale, 3.6 * scale)
    fx, fz = at(u, v, 3.5 * scale, 0)
    b = {"name": "Centre", "rows": 5, "seats_per_row": 8, "seat_pitch": 0.5, "row_pitch": 0.9,
         "first": {"x": 0, "y": 1.2, "z": 0}, "last": {"x": lx, "y": 1.2, "z": lz},
         "front_last": {"x": fx, "z": fz}, "risers": [0.25] * 4}
    b.update(kw)
    return {"scene_id": SCN, "blocks": [b]}, u, v


def pos(data, name):
    return next(p for p in data["pois"] if p["name"] == name)["position"]


def close(p, xz, tol=1e-2):
    return abs(p["x"] - xz[0]) < tol and abs(p["z"] - xz[1]) < tol


def test_counts_valid_corners_and_heights():
    c, u, v = cfg()
    d, w = build(c)
    validate_pois(d)
    assert len(d["pois"]) == 5 * 8 + 5 and not w
    assert pos(d, "Row A Seat 1") == {"x": 0.0, "y": 1.2, "z": 0.0}
    p = pos(d, "Row E Seat 8")
    assert close(p, at(u, v, 3.5, 3.6)) and abs(p["y"] - 2.2) < 1e-6  # tag-mode flat tags + risers
    assert abs(pos(d, "Row C")["y"] - 1.7) < 1e-6


def test_left_means_left_in_viewer_frame():
    # Facing +x with y up in three.js, +z is on the RIGHT: back rows at +z = rows_side right
    c, u, v = cfg(0, side="right")
    del c["blocks"][0]["front_last"]
    c["blocks"][0]["rows_side"] = "right"
    d, _ = build(c)
    assert close(pos(d, "Row C Seat 5"), (2.0, 1.8))
    c["blocks"][0]["rows_side"] = "left"
    d2, _ = build(c)
    assert not close(pos(d2, "Row A Seat 8"), (3.5, 0.0))  # mirror answer differs in the middle


@pytest.mark.parametrize("deg", [30, -70, 160])
@pytest.mark.parametrize("side", ["left", "right"])
def test_rotated_all_modes(deg, side):
    c, u, v = cfg(deg, side)
    want = at(u, v, 2.0, 1.8)  # Row C Seat 5
    d, w = build(c)  # three tags
    assert close(pos(d, "Row C Seat 5"), want) and not w
    b = dict(c["blocks"][0]); del b["front_last"]; b["rows_side"] = side
    d, _ = build({"scene_id": SCN, "blocks": [b]})  # first + last + side
    assert close(pos(d, "Row C Seat 5"), want)
    b = dict(c["blocks"][0]); del b["last"]; b["away_from"] = dict(zip("xz", at(u, v, 1.75, -3)))
    d, _ = build({"scene_id": SCN, "blocks": [b]})  # front row only + stage
    assert close(pos(d, "Row C Seat 5"), want)


def test_fit_to_tags_and_5pct_warning():
    c, u, v = cfg(20, scale=1.03)  # model 3% bigger than tape: fit silently
    d, w = build(c)
    assert close(pos(d, "Row E Seat 8"), at(u, v, 3.5 * 1.03, 3.6 * 1.03)) and not w
    c, u, v = cfg(20, scale=1.08)
    d, w = build(c)
    assert close(pos(d, "Row E Seat 8"), at(u, v, 3.5 * 1.08, 3.6 * 1.08))
    assert any("seat pitch" in x for x in w) and any("row pitch" in x for x in w)
    c["blocks"][0]["fit_to_tags"] = False
    d, w = build(c)
    assert close(pos(d, "Row E Seat 8"), at(u, v, 3.5, 3.6)) and w


def test_needs_a_side():
    c, _, _ = cfg()
    del c["blocks"][0]["last"]
    with pytest.raises(ValueError, match="which side"):
        build(c)


def test_heights_from_tags_reverse_labels():
    c, u, v = cfg(reverse_seats=True, row_labels=list("FGHJK"))
    c["blocks"][0]["last"]["y"] = 2.2
    del c["blocks"][0]["risers"]
    d, w = build(c)
    assert close(pos(d, "Row F Seat 8"), (0, 0)) and abs(pos(d, "Row K Seat 1")["y"] - 2.2) < 1e-6 and not w
    del c["blocks"][0]["last"]["y"]
    c["blocks"][0]["last"]["y"] = 1.2
    _, w = build(c)
    assert any("no risers" in x for x in w)
    assert row_label_list(3, "Y") == ["Y", "Z", "AA"]


def test_two_blocks_seat_start_and_shared_rows():
    c, u, v = cfg()
    b2 = json.loads(json.dumps(c["blocks"][0]))
    b2["name"] = "Right"
    for k in ("first", "last", "front_last"):
        b2[k]["x"] += 5
    with pytest.raises(ValueError, match="seat_start"):
        build({"scene_id": SCN, "blocks": [c["blocks"][0], b2]})
    b2["seat_start"] = 9
    d, _ = build({"scene_id": SCN, "blocks": [c["blocks"][0], b2]})
    validate_pois(d)
    assert len({p["poi_id"] for p in d["pois"]}) == len(d["pois"]) == 90
    assert pos(d, "Row A Seat 9")["x"] == 5.0 and pos(d, "Row A (Right)")


def test_merge_keeps_hand_tags_by_name_or_alias():
    c, _, _ = cfg()
    d, _ = build(c)
    hand = [{"schema_version": 1, "poi_id": "poi_aaaaaaaaaaaa", "scene_id": SCN, "name": "Row A Seat 1",
             "position": {"x": 9, "y": 1, "z": 9}},
            {"schema_version": 1, "poi_id": "poi_bbbbbbbbbbbb", "scene_id": SCN, "name": "E8",
             "position": {"x": 8, "y": 1, "z": 8}}]
    d2, w = build(c, {"scene_id": SCN, "pois": hand + d["pois"]})
    names = [p["name"] for p in d2["pois"]]
    assert pos(d2, "Row A Seat 1")["x"] == 9 and "Row E Seat 8" not in names and len(names) == 45 and w
    with pytest.raises(ValueError):
        build(c, {"scene_id": "scn_zzzzzzzzzzzz", "pois": []})


def test_cli_and_example(tmp_path):
    out = tmp_path / "pois.json"
    assert main(["sample/seatgrid/example-grid.json", "-o", str(out)]) == 0
    validate_pois(json.loads(out.read_text()))


def test_corners_by_tag_name_from_merge_file():
    c, u, v = cfg(25)
    b = c["blocks"][0]
    tags = [{"schema_version": 1, "poi_id": f"poi_{ch * 12}", "scene_id": SCN, "name": nm, "position": p}
            for ch, nm, p in (("c", "A1", b["first"]), ("d", "A8", {**b["front_last"], "y": 1.2}), ("e", "E8", b["last"]))]
    b.update(first="A1", front_last="A8", last="E8")
    d, w = build(c, {"scene_id": SCN, "pois": tags})
    validate_pois(d)
    assert close(pos(d, "Row C Seat 5"), at(u, v, 2.0, 1.8)) and len(d["pois"]) == 45
    b["last"] = "Z99"
    with pytest.raises(ValueError, match="not found"):
        build(c, {"scene_id": SCN, "pois": tags})


def fan_cfg(**kw):
    """Block that fans out: front row 3.5 m wide (8 seats x 0.5), back row 6.0 m wide, rows 0.9 apart."""
    b = {"name": "Wing", "rows": 5, "seats_per_row": 8, "seat_pitch": 0.5, "row_pitch": 0.9,
         "first": {"x": 0, "y": 1.2, "z": 0}, "front_last": {"x": 3.5, "z": 0},
         "back_first": {"x": -1.25, "y": 2.2, "z": 3.6}, "last": {"x": 4.75, "y": 2.2, "z": 3.6}}
    b.update(kw)
    return {"scene_id": SCN, "blocks": [b]}


def test_back_first_fan_out_hits_all_corners():
    d, w = build(fan_cfg())
    validate_pois(d)
    P = lambda n: next(p for p in d["pois"] if p["name"] == n)["position"]
    assert (P("Row A Seat 1")["x"], P("Row A Seat 8")["x"]) == (0.0, 3.5)
    assert abs(P("Row E Seat 1")["x"] + 1.25) < 1e-3 and abs(P("Row E Seat 8")["x"] - 4.75) < 1e-3
    assert abs(P("Row E Seat 1")["y"] - 2.2) < 1e-3 and abs(P("Row C Seat 1")["x"] + 0.625) < 1e-3
    assert len(d["pois"]) == 45 and not w


def test_back_first_without_last_is_parallelogram_and_back_last_still_works():
    c = fan_cfg(); del c["blocks"][0]["last"]; c["blocks"][0]["back_first"] = {"x": -1.0, "y": 2.2, "z": 3.6}
    d, w = build(c)
    P = next(p for p in d["pois"] if p["name"] == "Row E Seat 8")["position"]
    assert abs(P["x"] - 2.5) < 1e-3 and abs(P["z"] - 3.6) < 1e-3
    d2, _ = build(cfg()[0])  # old 3-tag form (back-row last) unchanged
    assert len(d2["pois"]) == 45


def test_back_first_pitch_warning_and_missing_corner():
    c = fan_cfg(seat_pitch=0.8)
    assert any("seat pitch" in x for x in build(c)[1])
    c = fan_cfg(); del c["blocks"][0]["last"]; del c["blocks"][0]["front_last"]
    with pytest.raises(ValueError):
        build(c)


def test_back_first_swapped_tags_and_stage_check():
    c = fan_cfg(); b = c["blocks"][0]
    b["last"], b["back_first"] = b["back_first"], b["last"]
    with pytest.raises(ValueError, match="cross"):
        build(c)
    c = fan_cfg(away_from={"x": 2, "z": 8})  # stage behind the "back" row
    c["away_from"] = c["blocks"][0].pop("away_from")
    assert any("nearer the stage" in x for x in build(c)[1])
