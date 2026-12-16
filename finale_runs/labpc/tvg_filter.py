"""Drop lookalike links (workstation recipe): keep a verified pair only at >=20 inliers within 4 s, >=60 within 25 s, >=150 beyond.
Frame time from frames.json source_candidate (cand_N at candidate_fps). usage: python tvg_filter.py <run_dir> <fps>"""
import sqlite3, json, sys
rd, fps = sys.argv[1], float(sys.argv[2])
fr = json.load(open(f"{rd}/frames.json"))["frames"]
t = {f["frame_id"]: (int(f["source_candidate"].split("_")[1].split(".")[0]) - 1) / fps for f in fr}
c = sqlite3.connect(f"{rd}/colmap.db")
name = dict(c.execute("select image_id, name from images"))
M = 2147483647
rows = c.execute("select pair_id, rows from two_view_geometries where rows > 0").fetchall()
drop = []
for pid, n in rows:
    i2 = pid % M; i1 = (pid - i2) // M
    dt = abs(t[name[i1]] - t[name[i2]])
    need = 20 if dt <= 4 else 60 if dt <= 25 else 150
    if n < need: drop.append((pid, n, round(dt, 1)))
json.dump(drop, open(f"{rd}/tvg_dropped.json", "w"))
c.executemany("delete from two_view_geometries where pair_id=?", [(d[0],) for d in drop])
c.commit()
print(f"verified pairs {len(rows)}, dropped {len(drop)} ({100*len(drop)/max(1,len(rows)):.1f}%), kept {len(rows)-len(drop)}")
