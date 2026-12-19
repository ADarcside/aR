"""tools/stream_check.py: a complete stream/ sidecar passes, a half-copied one fails."""
import json
import struct

from tools import stream_check as sc


def _make(tmp_path, chunks=("full-lod-0.radc", "full-lod-1.radc"), write=("full-lod-0.radc", "full-lod-1.radc")):
    s = tmp_path / "stream"
    s.mkdir()
    meta = json.dumps({"version": 1, "chunks": [{"filename": c, "bytes": 4} for c in chunks]}).encode()
    (s / "full-lod.rad").write_bytes(b"RAD0" + struct.pack("<I", len(meta)) + meta)
    for c in write:
        (s / c).write_bytes(b"1234")
    return tmp_path


def test_complete_folder_passes(tmp_path):
    assert sc.check(_make(tmp_path)) == []


def test_missing_chunk_fails(tmp_path):
    assert any("full-lod-1" in e for e in sc.check(_make(tmp_path, write=("full-lod-0.radc",))))


def test_short_chunk_fails(tmp_path):
    d = _make(tmp_path)
    (d / "stream" / "full-lod-0.radc").write_bytes(b"12")
    assert any("short" in e for e in sc.check(d))


def test_no_stream_folder_fails(tmp_path):
    assert sc.check(tmp_path)
