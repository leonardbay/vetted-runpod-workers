import os
import zipfile
from pathlib import Path

import pytest
from PIL import Image

from src.media import (
    MAX_IMAGE_PIXELS,
    MediaError,
    _extract,
    _safe_member,
    collect_media,
    decode_data_url,
    materialize_single_urls,
    prepare_batch,
    to_data_url,
    validate_image,
)


def _rgb(path: Path, size=(32, 32), color=(10, 20, 30)):
    Image.new("RGB", size, color).save(path)


def test_zip_slip_is_rejected(tmp_path):
    zpath = tmp_path / "evil.zip"
    with zipfile.ZipFile(zpath, "w") as z:
        z.writestr("ok/hello.txt", "safe")
        z.writestr("../escape.txt", "nope")
        z.writestr("/abs/escape2.txt", "nope")
        info = zipfile.ZipInfo("nested/../../outside.txt")
        z.writestr(info, "nope")
    dest = tmp_path / "out"
    slipped = _extract(str(zpath), str(dest))
    assert slipped >= 1
    root = dest.resolve()
    for p in dest.rglob("*"):
        assert str(p.resolve()).startswith(str(root))
    assert not (tmp_path / "escape.txt").exists()
    assert not (tmp_path / "outside.txt").exists()
    assert (dest / "ok" / "hello.txt").is_file()


def test_safe_member_blocks_dotdot(tmp_path):
    base = str(tmp_path / "root")
    os.makedirs(base)
    assert _safe_member(base, "../x") is None
    assert _safe_member(base, "/etc/passwd") is None
    assert _safe_member(base, "ok/img.jpg") is not None


def test_pixel_limit_rejects_huge_image(tmp_path, monkeypatch):
    path = tmp_path / "huge.png"
    _rgb(path, size=(64, 64))
    monkeypatch.setattr("src.media.MAX_IMAGE_PIXELS", 10)
    ok, err = validate_image(str(path))
    assert ok is False
    assert err and "exceeds" in err


def test_pixel_limit_accepts_small_image(tmp_path):
    path = tmp_path / "ok.png"
    _rgb(path, size=(32, 32))
    ok, err = validate_image(str(path))
    assert ok is True
    assert err is None


def test_byte_limit_rejects_large_file(tmp_path, monkeypatch):
    path = tmp_path / "big.png"
    _rgb(path, size=(32, 32))
    monkeypatch.setattr("src.media.MAX_IMAGE_BYTES", 10)
    ok, err = validate_image(str(path))
    assert ok is False
    assert err and "byte" in err


def test_collect_media_ignores_junk_and_keeps_nested(tmp_path):
    (tmp_path / "ok").mkdir()
    _rgb(tmp_path / "ok" / "a.png")
    (tmp_path / ".hidden.png").write_bytes(b"nope")
    (tmp_path / "__MACOSX").mkdir()
    _rgb(tmp_path / "__MACOSX" / "b.png")
    found = collect_media(str(tmp_path))
    assert any(p.endswith("ok/a.png") or p.endswith("ok\\a.png") for p in found)
    assert all("__MACOSX" not in p and not os.path.basename(p).startswith(".") for p in found)


def test_default_pixel_cap_is_a_sane_decode_guard():
    assert 1_000_000 < MAX_IMAGE_PIXELS < 100_000_000


def test_data_url_roundtrip(tmp_path):
    path = tmp_path / "src.png"
    _rgb(path, size=(16, 16), color=(1, 2, 3))
    url = to_data_url(str(path))
    assert url.startswith("data:image/png;base64,")
    out = decode_data_url(url, str(tmp_path / "dest"), name="round")
    ok, err = validate_image(out)
    assert ok, err
    with Image.open(out) as im:
        assert im.size == (16, 16)


def test_prepare_batch_from_zip(tmp_path):
    zpath = tmp_path / "docs.zip"
    img_a = tmp_path / "a.png"
    img_b = tmp_path / "b.jpg"
    _rgb(img_a, color=(255, 0, 0))
    Image.new("RGB", (24, 24), (0, 255, 0)).save(img_b)
    with zipfile.ZipFile(zpath, "w") as z:
        z.write(img_a, "pages/a.png")
        z.write(img_b, "pages/b.jpg")
        z.writestr("../escape.png", "nope")
    work = tmp_path / "work"
    # Use a file:// packaged-style path by copying into examples? We'll call _extract
    # through prepare_batch with a mocked download by pointing at a local http isn't needed:
    # monkeypatch resolve + copy — easier to write a tiny http isn't available.
    # prepare_batch accepts packaged paths; drop the zip under a fake examples dir.
    from src import media as media_mod
    monkey_root = tmp_path / "examples"
    (monkey_root / "datasets").mkdir(parents=True)
    packaged = monkey_root / "datasets" / "tiny_docs.zip"
    packaged.write_bytes(zpath.read_bytes())
    orig = media_mod.packaged_examples_dir
    media_mod.packaged_examples_dir = lambda: str(monkey_root)
    try:
        report = prepare_batch("examples/datasets/tiny_docs.zip", str(work))
    finally:
        media_mod.packaged_examples_dir = orig
    assert report.images_used == 2
    assert {os.path.basename(p) for p in report.image_paths} == {"a.png", "b.jpg"}
    # zip-slip did not escape
    assert not (tmp_path / "escape.png").exists()


def test_materialize_data_url_list(tmp_path):
    path = tmp_path / "s.png"
    _rgb(path)
    url = to_data_url(str(path))
    report = materialize_single_urls([url], str(tmp_path / "work"))
    assert report.images_used == 1


def test_malformed_data_url_raises(tmp_path):
    with pytest.raises(MediaError):
        decode_data_url("data:image/png;base64,@@@notbase64???", str(tmp_path))
