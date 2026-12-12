import os
import zipfile
from pathlib import Path

from PIL import Image

from src.image_input import (
    ImageInputError,
    _extract,
    _safe_member,
    load_rgb_numpy,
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
    import src.image_input as im

    monkeypatch.setattr(im, "MAX_IMAGE_PIXELS", 1000)
    path = tmp_path / "big.jpg"
    Image.new("RGB", (40, 40), (1, 2, 3)).save(path)
    ok, err = im.validate_image(str(path))
    assert ok is False
    assert err and ("exceeds" in err or "pixel" in err.lower())


def test_pixel_limit_accepts_small_image(tmp_path):
    path = tmp_path / "ok.png"
    _rgb(path, (64, 48))
    ok, err = validate_image(str(path))
    assert ok is True and err is None
    arr = load_rgb_numpy(str(path))
    assert arr.shape == (48, 64, 3)


def test_byte_limit_rejects_large_file(tmp_path, monkeypatch):
    import src.image_input as im

    monkeypatch.setattr(im, "MAX_IMAGE_BYTES", 200)
    path = tmp_path / "fat.jpg"
    Image.new("RGB", (200, 200), (9, 9, 9)).save(path, quality=95)
    ok, err = im.validate_image(str(path))
    assert ok is False
    assert "byte limit" in (err or "")
