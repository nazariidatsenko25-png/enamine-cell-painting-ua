from pathlib import Path

import pytest

from enamine.pack.manifest import read_manifest, write_manifest


def test_manifest(tmp_path):
    out = tmp_path / "synthetic/main"
    out.mkdir(parents=True)
    (tmp_path / "outside").write_text("private")
    table = out / "tiny.csv"
    table.write_text('id,value\n1,"a\nb"\n')
    path = write_manifest(out, {"synthetic": True, "run_id": "synthetic"})
    manifest = read_manifest(path)
    assert manifest["stage"] == "main"
    assert manifest["synthetic"] is True
    (item,) = manifest["artifacts"]
    assert item["path"] == "tiny.csv"
    assert item["rows"] == 1
    assert item["size_bytes"] == table.stat().st_size
    with pytest.raises(FileExistsError):
        write_manifest(out, {})
    table.write_bytes(table.read_bytes().replace(b"a\n", b"z\n"))
    with pytest.raises(ValueError, match="tiny.csv"):
        read_manifest(path)


def test_symlink(tmp_path):
    out = tmp_path / "run/bonus"
    out.mkdir(parents=True)
    (out / "link").symlink_to(Path("README.md").resolve())
    with pytest.raises(ValueError):
        write_manifest(out, {})
