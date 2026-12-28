import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from freeformlabel import update
from freeformlabel.app import MainWindow
from test_app import app  # noqa: F401  (fixture)

PROGRAM = "FreeformLabel.exe"


def make_program(folder: Path, text: str) -> Path:
    (folder / "_internal").mkdir(parents=True)
    (folder / PROGRAM).write_text(text)
    (folder / "_internal" / "library").write_text(text)
    return folder


def contents(folder: Path) -> dict:
    return {path.relative_to(folder).as_posix(): path.read_text()
            for path in folder.rglob("*") if path.is_file()}


def is_version(folder: Path, text: str) -> bool:
    return contents(folder) == {PROGRAM: text, "_internal/library": text, "my.label": "mine"}


@pytest.fixture
def installed(tmp_path):
    folder = make_program(tmp_path / "installed", "old")
    (folder / "my.label").write_text("mine")
    return folder


def test_versions():
    assert update.is_newer("v0.10.0", "0.9.9") and update.is_newer("1.0.0", "0.10.0")
    for new, old in (("0.4.0", "0.4.0"), ("0.3.9", "0.4.0"), ("nonsense", "0.4.0"), ("1.0.0", "")):
        assert not update.is_newer(new, old)


def test_replace(tmp_path, installed):
    update.replace(make_program(tmp_path / "new", "new"), installed, PROGRAM)
    assert (installed / PROGRAM).read_text() == "new"
    assert update.clean_up(installed, PROGRAM)
    assert is_version(installed, "new")


@pytest.mark.parametrize("failing", range(1, 5))
def test_failed_replace_keeps_the_old_program(tmp_path, installed, monkeypatch, failing):
    rename, calls = Path.rename, []

    def fail(self, target):
        calls.append(target)
        if len(calls) == failing:
            raise PermissionError("in use")
        return rename(self, target)

    monkeypatch.setattr(Path, "rename", fail)
    with pytest.raises(PermissionError):
        update.replace(make_program(tmp_path / "new", "new"), installed, PROGRAM, patience=-1)
    assert is_version(installed, "old")


def test_replace_waits_for_the_old_program(tmp_path, installed, monkeypatch):
    rename, calls = Path.rename, []

    def busy(self, target):
        calls.append(target)
        if len(calls) <= 2:
            raise PermissionError("in use")
        return rename(self, target)

    monkeypatch.setattr(Path, "rename", busy)
    update.replace(make_program(tmp_path / "new", "new"), installed, PROGRAM)
    assert (installed / PROGRAM).read_text() == "new"


# --- the whole way, with a pretend GitHub -------------------------------------


@pytest.fixture
def github(tmp_path, monkeypatch, installed):
    folder = make_program(tmp_path / "zip" / "FreeformLabel", "new")
    archive = Path(shutil.make_archive(str(tmp_path / "release"), "zip", folder.parent))

    class Handler(BaseHTTPRequestHandler):
        zip = archive.read_bytes()
        digest = "sha256:" + hashlib.sha256(zip).hexdigest()
        tag = "v99.0.0"
        requests = []

        def do_GET(self):
            self.requests.append(self.path)
            if self.path == "/latest":
                data = json.dumps({"tag_name": self.tag, "assets": [
                    {"name": update.ASSET, "size": len(self.zip), "digest": self.digest,
                     "browser_download_url": update.DOWNLOADS + "a.zip"}]}).encode()
            else:
                data = self.zip
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    Handler.requests = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{server.server_port}/"
    monkeypatch.setattr(update, "LATEST", address + "latest")
    monkeypatch.setattr(update, "DOWNLOADS", address)
    monkeypatch.setattr(update, "supported", lambda: True)
    monkeypatch.setattr(update, "current_version", lambda: "0.4.0")
    monkeypatch.setattr(sys, "executable", str(installed / PROGRAM))
    yield Handler
    server.shutdown()
    server.server_close()


@pytest.fixture
def started(monkeypatch):
    calls = []
    monkeypatch.setattr(update, "_start", lambda *arguments: calls.append(arguments))
    return calls


@pytest.fixture
def messages(monkeypatch):
    """Answers Yes to every question, but does not open the download page."""
    shown = []

    def answer(kind, reply):
        monkeypatch.setattr(QMessageBox, kind,
                            lambda parent, title, text, *rest: shown.append(title) or reply)

    answer("question", QMessageBox.StandardButton.Yes)
    answer("warning", QMessageBox.StandardButton.No)
    answer("information", QMessageBox.StandardButton.Ok)
    return shown


@pytest.fixture
def window(app, github):  # noqa: F811
    window = MainWindow()
    window.show()
    yield window
    window.doc.setModified(False)
    window.close()


def wait(condition):
    deadline = time.monotonic() + 10
    while not condition():
        assert time.monotonic() < deadline
        QTest.qWait(10)


def test_update(window, github, started, messages, installed):
    window.path = installed / "my.label"
    window.updater.check_daily()
    wait(window.updater.button.isVisible)
    assert not messages and "99.0.0" in window.updater.button.text()
    window.updater.button.click()
    wait(lambda: started)
    program, *arguments = started[0]
    assert arguments == [update.FINISH, str(installed), str(installed / "my.label")]
    assert program.read_text() == "new" and program.parent.parent.parent == installed
    assert not window.isVisible()

    update.replace(program.parent, installed, PROGRAM)  # what the new program does then
    assert update.clean_up(installed, PROGRAM)
    assert is_version(installed, "new")


def test_unsaved_label_can_stop_the_update(window, started, messages, installed, monkeypatch):
    monkeypatch.setattr(window, "may_close", lambda: False)
    window.updater.check()
    wait(lambda: "Update FreeformLabel" in messages and not window.updater.staging)
    assert not started and window.isVisible() and is_version(installed, "old")
    monkeypatch.undo()


@pytest.mark.parametrize("problem", ["changed", "not a zip", "other zip"])
def test_bad_download_is_refused(window, github, started, messages, installed, problem, tmp_path):
    if problem == "changed":
        github.zip = github.zip[:-1] + b"x"
    else:
        github.zip = b"no zip"
        if problem == "other zip":
            with zipfile.ZipFile(tmp_path / "other.zip", "w") as file:
                file.writestr("../../evil.txt", "x")
            github.zip = (tmp_path / "other.zip").read_bytes()
        github.digest = "sha256:" + hashlib.sha256(github.zip).hexdigest()
    window.updater.check()
    wait(lambda: "Update failed" in messages)
    assert not started and is_version(installed, "old")
    assert not list(tmp_path.rglob("evil.txt"))


def test_release_from_another_place_is_refused(window, github, messages, monkeypatch):
    monkeypatch.setattr(update, "DOWNLOADS", "https://github.com/fboldog/FreeFormLabel/")
    data = {"tag_name": "v99.0.0", "assets": [{
        "name": update.ASSET, "size": 5, "digest": "sha256:" + "0" * 64,
        "browser_download_url": "https://example.com/FreeformLabel-windows.zip"}]}
    for change in ({}, {"assets": []}, {"tag_name": "latest"}):
        with pytest.raises(ValueError):
            update.read_release(json.dumps(data | change).encode())
    with pytest.raises(ValueError):
        update.read_release(b"[]")


def test_checks_once_a_day_and_can_be_turned_off(window, github, messages):
    github.tag = "v0.0.1"
    updater = window.updater
    updater.set_automatic(False)
    updater.check_daily()
    assert not updater.reply
    updater.set_automatic(True)
    updater.check_daily()
    wait(lambda: not updater.reply)
    updater.check_daily()
    assert not updater.reply and github.requests == ["/latest"]
    assert not messages and not updater.button.isVisible()
    updater.check()  # asked for by the user: always answers
    wait(lambda: messages == ["No update"])


def test_only_the_windows_program_updates_itself(app):  # noqa: F811
    assert not update.supported() and MainWindow().updater is None


# --- with the program that PyInstaller built ------------------------------------


@pytest.mark.skipif("FREEFORMLABEL_PROGRAM" not in os.environ, reason="needs the built program")
def test_real_program_replaces_itself(tmp_path):
    built = Path(os.environ["FREEFORMLABEL_PROGRAM"]).resolve()
    # Without this the program does not know its own version and never updates.
    assert list(built.glob("_internal/freeformlabel-*.dist-info/METADATA"))
    installed = tmp_path / "with space" / "Program"
    new = installed / "update-test" / "FreeformLabel"
    shutil.copytree(built, installed, symlinks=True)
    shutil.copytree(built, new, symlinks=True)
    old_library = installed / "_internal" / "only-in-the-old-version"
    old_library.write_text("old")
    program = next(name for name in ("FreeformLabel.exe", "FreeformLabel")
                   if (installed / name).exists())
    windows = sys.platform == "win32"
    old = subprocess.Popen([str(installed / program)])
    helper = None
    try:
        time.sleep(5)
        assert old.poll() is None
        helper = subprocess.Popen([str(new / program), update.FINISH, str(installed)],
                                  cwd=installed, start_new_session=True)
        time.sleep(8)  # it must wait for the running program
        state = (helper.poll(), old_library.exists(), sorted(p.name for p in installed.iterdir()))
        assert state[:2] == (None, True), state
        old.kill()
        old.wait()
        assert helper.wait(60) == 0
        assert not old_library.exists() and (installed / program).exists()
        # The new program has started and removes what is left.
        deadline = time.monotonic() + 40
        while {path.name for path in installed.iterdir()} != {program, "_internal"}:
            assert time.monotonic() < deadline, list(installed.iterdir())
            time.sleep(0.5)
    finally:
        old.kill()
        if windows:
            subprocess.run(["powershell", "-Command", "Get-Process FreeformLabel -ErrorAction "
                            f"SilentlyContinue | Where-Object Path -like '{installed}*' "
                            "| Stop-Process -Force"])
        elif helper:
            try:
                os.killpg(helper.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
