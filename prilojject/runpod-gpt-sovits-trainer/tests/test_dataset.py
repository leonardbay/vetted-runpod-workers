import io
import os
import wave
import zipfile
from pathlib import Path

import pytest

from src.config import resolve_config
from src.dataset import DatasetError, _parse_list_line, _safe_member, prepare_dataset


def _write_wav(path: Path, seconds=3.0, rate=32000):
    n = int(seconds * rate)
    with wave.open(str(path), "w") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * n)


def _cfg(**kw):
    base = {"dataset_url": "https://example.com/d.zip", "speaker_name": "zxowl", "language": "en"}
    base.update(kw)
    return resolve_config(base, env={})


def test_parse_list_line():
    assert _parse_list_line("wavs/001.wav|zxowl|en|Hello there.") == (
        "wavs/001.wav", "zxowl", "en", "Hello there."
    )
    # Text may contain extra pipes; we keep them and the trainer sanitizes later.
    parsed = _parse_list_line("a.wav|spk|en|hello|world")
    assert parsed[3] == "hello|world"
    assert _parse_list_line("not-enough") is None


def test_zip_slip_is_rejected(tmp_path):
    dest = tmp_path / "out"
    dest.mkdir()
    assert _safe_member(str(dest), "../escape.wav") is None
    assert _safe_member(str(dest), "wavs/001.wav") is not None


def test_prepare_from_txt_and_list(tmp_path, monkeypatch):
    src = tmp_path / "src"
    wavs = src / "wavs"
    wavs.mkdir(parents=True)
    _write_wav(wavs / "001.wav")
    _write_wav(wavs / "002.wav")
    (wavs / "001.txt").write_text("Hello from a caption file.\n", encoding="utf-8")
    (wavs / "002.txt").write_text("A second short English sentence.\n", encoding="utf-8")
    archive = tmp_path / "data.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.write(wavs / "001.wav", "wavs/001.wav")
        z.write(wavs / "001.txt", "wavs/001.txt")
        z.write(wavs / "002.wav", "wavs/002.wav")
        z.write(wavs / "002.txt", "wavs/002.txt")
        # zip-slip member must be ignored, not written outside dest
        z.writestr("../escape.wav", b"nope")

    def fake_download(url, dest):
        dest = Path(dest)
        dest.write_bytes(archive.read_bytes())
        return str(dest)

    monkeypatch.setattr("src.dataset._download", fake_download)
    work = tmp_path / "work"
    work.mkdir()
    report = prepare_dataset(_cfg(), str(work))
    assert report.clips_used == 2
    assert report.captions_from_txt == 2
    list_text = Path(report.list_path).read_text(encoding="utf-8")
    assert "zxowl|en|" in list_text
    assert "Hello from a caption file." in list_text
    assert (work / "wavs" / "0001.wav").is_file()
    assert not (tmp_path / "escape.wav").exists()


def test_prepare_from_official_list(tmp_path, monkeypatch):
    src = tmp_path / "src"
    wavs = src / "wavs"
    wavs.mkdir(parents=True)
    _write_wav(wavs / "clip.wav", seconds=4)
    (src / "dataset.list").write_text("wavs/clip.wav|other|en|I like playing Genshin.\n", encoding="utf-8")
    archive = tmp_path / "data.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.write(wavs / "clip.wav", "wavs/clip.wav")
        z.write(src / "dataset.list", "dataset.list")

    monkeypatch.setattr("src.dataset._download", lambda url, dest: Path(dest).write_bytes(archive.read_bytes()) or dest)
    work = tmp_path / "work"
    work.mkdir()
    report = prepare_dataset(_cfg(), str(work))
    assert report.clips_used == 1
    assert report.captions_from_list == 1
    line = Path(report.list_path).read_text(encoding="utf-8").strip()
    assert line.endswith("|I like playing Genshin.")
    assert line.split("|")[1] == "zxowl"
    assert any("other" in w for w in report.warnings)


def test_missing_captions_error(tmp_path, monkeypatch):
    wavs = tmp_path / "wavs"
    wavs.mkdir()
    _write_wav(wavs / "001.wav")
    archive = tmp_path / "data.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.write(wavs / "001.wav", "001.wav")
    monkeypatch.setattr("src.dataset._download", lambda url, dest: Path(dest).write_bytes(archive.read_bytes()) or dest)
    work = tmp_path / "work"
    work.mkdir()
    with pytest.raises(DatasetError) as ei:
        prepare_dataset(_cfg(), str(work))
    assert "no usable clips" in str(ei.value)
