import math
from pipeline.tools.seatgrid import build, row_label_list
from pipeline.validator import validate_pois

SCN = "scn_abcdefghijkl"


def cfg(**kw):
    b = {"name": "Centre", "rows": 5, "seats_per_row": 8, "seat_pitch": 0.5, "row_pitch": 0.9,
         "first": {"x": 0, "y": 1.0, "z": 0}, "last": {"x": 3.5, "y": 2.0, "z": 3.6}, "risers": [0.25] * 4}
    b.update(kw)
    return {"scene_id": SCN, "blocks": [b]}


def pos(data, name):
    return next(p for p in data["pois"] if p["name"] == name)["position"]


def test_counts_valid_and_corners():
    d, w = build(cfg())
    validate_pois(d)
    assert len(d["pois"]) == 5 * 8 + 5 and not w
    assert pos(d, "Row A Seat 1") == {"x": 0.0, "y": 1.0, "z": 0.0}
    p = pos(d, "Row E Seat 8")
    assert abs(p["x"] - 3.5) < 1e-3 and abs(p["z"] - 3.6) < 1e-3 and abs(p["y"] - 2.0) < 1e-3


def test_rotated_with_front_last():
    th = math.radians(30)
    u = (math.cos(th), math.sin(th)); v = (-u[1], u[0])
    last = {"x": 3.5 * u[0] + 3.6 * v[0], "y": 2.0, "z": 3.5 * u[1] + 3.6 * v[1]}
    d, w = build(cfg(last=last, front_last={"x": 3.5 * u[0], "z": 3.5 * u[1]}))
    assert not w
    p = pos(d, "Row C Seat 5")
    assert abs(p["x"] - (2.0 * u[0] + 1.8 * v[0])) < 1e-2 and abs(p["z"] - (2.0 * u[1] + 1.8 * v[1])) < 1e-2


def test_rotated_without_front_last_and_side():
    th = math.radians(-70)
    u = (math.cos(th), math.sin(th)); v = (-u[1], u[0])
    last = {"x": 3.5 * u[0] + 3.6 * v[0], "y": 2.0, "z": 3.5 * u[1] + 3.6 * v[1]}
    d, _ = build(cfg(last=last, rows_side="left"))
    p = pos(d, "Row E Seat 8")
    assert abs(p["x"] - last["x"]) < 1e-2 and abs(p["z"] - last["z"]) < 1e-2
    d2, _ = build(cfg(last=last, rows_side="right"))  # mirror answer differs in the middle
    q = pos(d2, "Row A Seat 8"); assert abs(q["x"] - 3.5 * u[0]) > 0.1


def test_heights_reverse_labels_and_warning():
    d, w = build(cfg(reverse_seats=True, row_labels=list("FGHJK")))
    assert pos(d, "Row F Seat 8")["x"] == 0.0 and pos(d, "Row K Seat 1")["y"] == 2.0
    d, w = build(cfg(seat_pitch=0.7))
    assert any("corner distance" in x for x in w)
    assert row_label_list(3, "Y") == ["Y", "Z", "AA"]


def test_merge_keeps_hand_tags():
    d, _ = build(cfg())
    hand = {"schema_version": 1, "poi_id": "poi_aaaaaaaaaaaa", "scene_id": SCN, "name": "Row A Seat 1",
            "position": {"x": 9, "y": 1, "z": 9}}
    d2, w = build(cfg(), {"pois": [hand] + d["pois"]})
    assert pos(d2, "Row A Seat 1")["x"] == 9 and len(d2["pois"]) == 45 and w
