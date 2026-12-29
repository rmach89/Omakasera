import io
import tarfile

import core
import pytest
import update


def boom(*_):
    raise OSError()


def pack(*files):
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w:gz") as tar:
        for name, data in files:
            item = tarfile.TarInfo(name)
            item.size = len(data)
            tar.addfile(item, io.BytesIO(data))
    return raw.getvalue()


@pytest.fixture
def here(tmp_path, monkeypatch):
    (tmp_path / "version.txt").write_text("1.2.0\n")
    (tmp_path / "installed-from").write_text("github\n")
    monkeypatch.setattr(core, "HERE", tmp_path)
    return tmp_path


def test_newer(here, monkeypatch):
    latest = [b"1.10.0\n"]
    monkeypatch.setattr(update, "download", lambda *_: latest[0])
    assert update.newer_version() == "1.10.0"
    update.skip("1.10.0")
    assert update.newer_version() is None
    latest[0] = b"1.11.0"
    assert update.newer_version() == "1.11.0"
    for other in (b"1.2.0\n", b"1.1.9", b"<html>", b"", b"\xff"):
        latest[0] = other
        assert update.newer_version() is None
    latest[0] = b"9.0.0"
    (here / "installed-from").write_text("bua\n")              # their Updater's job
    assert update.newer_version() is None
    (here / "installed-from").write_text("github")
    monkeypatch.setattr(update, "download", boom)
    assert update.newer_version() is None


def test_install(here, monkeypatch):
    mark = here / "mark"
    script = f'[ -f app/x ] || cd "$(dirname "$0")"; [ -f app/x ] && [ -n "$OMAKASERA_UPDATING" ] && touch "{mark}"'.encode()
    monkeypatch.setattr(update, "download", lambda *_: pack(("omakasera/install.sh", script), ("omakasera/app/x", b"1"), ("../evil", b"no")))
    update.install()
    assert mark.exists()
    for bad in (b"junk", pack(("omakasera/app/x", b"1"))):
        monkeypatch.setattr(update, "download", lambda *_, bad=bad: bad)
        with pytest.raises(core.Problem, match="damaged"):
            update.install()
    monkeypatch.setattr(update, "download", lambda *_: pack(("omakasera/install.sh", b"exit 1")))
    with pytest.raises(core.Problem, match="couldn't be installed"):
        update.install()
