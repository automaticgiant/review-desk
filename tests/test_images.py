import os
import struct
import zlib

from conftest import make_packet
from review_desk import render
from review_desk.server import CSP

PNG = (b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
       + struct.pack(">I", 0) + b"IEND" + struct.pack(">I", 0))
CSP_CHECK = "img-src 'self' data:;"


def put(root, rel, data):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return p


def test_serves_png(desk):
    put(desk.packet, "images/x.png", PNG)
    st, h, body = desk.get(f"/p/{desk.pid}/asset/images/x.png")
    assert st == 200 and body == PNG
    assert h["Content-Type"] == "image/png"
    assert h["X-Content-Type-Options"] == "nosniff"
    assert "max-age" in h["Cache-Control"] and h["Content-Security-Policy"] == CSP


def test_csp_unchanged():
    assert CSP_CHECK in CSP and "http" not in CSP.split("img-src")[1].split(";")[0]


def test_traversal_and_absolute(desk):
    (desk.packet.parent / "secret.png").write_bytes(PNG)
    for rel in ("../secret.png", "%2e%2e/secret.png", "images/..%2f..%2fsecret.png", "%2Fetc/x.png", "a//b.png", "..%5csecret.png"):
        assert desk.get(f"/p/{desk.pid}/asset/{rel}")[0] == 404, rel


def test_extension_allowlist_and_magic(desk):
    put(desk.packet, "a.svg", b"<svg onload=alert(1)/>")
    put(desk.packet, "b.png", b"<script>alert(1)</script>")
    put(desk.packet, "c.jpg", PNG)  # extension/magic mismatch
    for n in ("a.svg", "b.png", "c.jpg", "review.toml", "first-draft.md"):
        assert desk.get(f"/p/{desk.pid}/asset/{n}")[0] == 404, n


def test_symlink_escape(desk, tmp_path):
    outside = put(tmp_path / "out", "o.png", PNG)
    os.symlink(outside, desk.packet / "link.png")
    os.symlink(outside.parent, desk.packet / "dirlink")
    assert desk.get(f"/p/{desk.pid}/asset/link.png")[0] == 404
    assert desk.get(f"/p/{desk.pid}/asset/dirlink/o.png")[0] == 404


def test_symlink_inside_ok(desk):
    put(desk.packet, "real.png", PNG)
    os.symlink(desk.packet / "real.png", desk.packet / "alias.png")
    assert desk.get(f"/p/{desk.pid}/asset/alias.png")[0] == 200


def test_unregistered_packet(desk):
    put(desk.packet, "x.png", PNG)
    assert desk.get("/p/nope/asset/x.png")[0] == 404


def test_size_cap(desk, monkeypatch):
    from review_desk import assets
    monkeypatch.setattr(assets, "MAX_ASSET_BYTES", 10)
    put(desk.packet, "big.png", PNG)
    assert desk.get(f"/p/{desk.pid}/asset/big.png")[0] == 413


def test_markdown_rewrite():
    h = render.md("![alt](images/x.png)", "pid1", "")
    assert 'src="/p/pid1/asset/images/x.png"' in h and 'loading="lazy"' in h
    h = render.md("![a](x%20y.png)", "pid1", "sub")
    assert "/p/pid1/asset/sub/x%20y.png" in h


def test_markdown_rejects_bad_images():
    for src in ("../x.png", "/etc/x.png", "javascript:alert(1)", "x.png?a=1", "data:image/svg+xml;base64,AAAA", "data:text/html;base64,AAAA"):
        assert "src=" not in render.md(f"![a]({src})", "pid1", ""), src
    assert "src=" not in render.md("![a](x.png)")  # no packet context
    assert 'src="data:image/png;base64,AAAA"' in render.md("![a](data:image/png;base64,AAAA)", "p", "")
    assert 'src="https://e.com/x.png"' in render.md("![a](https://e.com/x.png)", "p", "")  # CSP blocks loading


def test_draft_in_subdir_and_page(desk):
    put(desk.packet, "sub/pic.png", PNG)
    (desk.packet / "sub" / "second.md").write_text("![p](pic.png)")
    st, _, body = desk.get(f"/api/p/{desk.pid}/drafts/second-draft")
    assert f"/p/{desk.pid}/asset/sub/pic.png" in body.decode()
