"""Updates the Windows program from the GitHub releases.

The new version is unpacked into a folder inside the program's own folder and started
from there. It waits until the old program has closed, takes its place, and starts
again as the installed program. Elsewhere, updates come from the package manager or git.
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from importlib import metadata
from pathlib import Path
from typing import NamedTuple

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QProgressDialog, QPushButton

from .settings import settings

PROJECT = "fboldog/FreeFormLabel"
LATEST = f"https://api.github.com/repos/{PROJECT}/releases/latest"
PAGE = f"https://github.com/{PROJECT}/releases/latest"
DOWNLOADS = f"https://github.com/{PROJECT}/releases/download/"
ASSET = "FreeformLabel-windows.zip"
FOLDER = "FreeformLabel"  # the folder inside the zip
LIBRARIES = "_internal"  # next to the program; everything else there belongs to the user
STAGING = "update-"
MAX_BYTES = 500_000_000
DAY = 24 * 60 * 60

FINISH, UPDATED = "--finish-update", "--updated"


class Release(NamedTuple):
    version: str
    url: str
    size: int
    sha256: str


def supported() -> bool:
    return sys.platform == "win32" and getattr(sys, "frozen", False)


def current_version() -> str:
    try:
        return metadata.version("freeformlabel")
    except metadata.PackageNotFoundError:
        return ""


def _numbers(version: str) -> tuple[int, ...] | None:
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", version)
    return tuple(map(int, match.groups())) if match else None


def is_newer(version: str, than: str) -> bool:
    new, old = _numbers(version), _numbers(than)
    return bool(new and old and new > old)


def read_release(data: bytes) -> Release:
    """GitHub's answer; ValueError unless it has a zip that can be checked."""
    try:
        release = json.loads(data)
        version = release["tag_name"]
        asset = next(item for item in release["assets"] if item["name"] == ASSET)
        url, size, digest = asset["browser_download_url"], asset["size"], asset["digest"]
        good = (_numbers(version) and url.startswith(DOWNLOADS) and 0 < size <= MAX_BYTES
                and re.fullmatch(r"sha256:[0-9a-f]{64}", digest))
    except (ValueError, KeyError, TypeError, AttributeError, StopIteration):
        good = False
    if not good:
        raise ValueError("The latest release has no usable Windows package.")
    return Release(version.removeprefix("v"), url, size, digest.removeprefix("sha256:"))


def unpack(archive: Path, folder: Path, program: str) -> Path:
    """Returns the folder of the new program."""
    try:
        with zipfile.ZipFile(archive) as file:
            if sum(item.file_size for item in file.infolist()) > 4 * MAX_BYTES:
                raise ValueError("The downloaded file is not valid.")
            file.extractall(folder)
    except zipfile.BadZipFile:
        raise ValueError("The downloaded file is not valid.") from None
    new = folder / FOLDER
    if not (new / program).is_file() or not (new / LIBRARIES).is_dir():
        raise ValueError("The downloaded file is not valid.")
    return new


def replace(new: Path, installed: Path, program: str, patience: float = 60) -> None:
    """Put the new program in place of the installed one, or leave that as it was.

    Waits until no window of the installed program is open any more.
    """
    names = (LIBRARIES, program)
    _remove_leftovers(installed, names)
    shutil.copytree(new / LIBRARIES, installed / f"{LIBRARIES}.new")
    shutil.copy2(new / program, installed / f"{program}.new")
    deadline = time.monotonic() + patience
    while True:
        try:
            # Files of a running program can be renamed, even on Windows, but it would
            # then load the wrong ones. Its program file cannot be opened for writing.
            with open(installed / program, "r+b"):
                pass
            _swap(installed, names)
            return
        except OSError:
            if time.monotonic() > deadline:
                _remove_leftovers(installed, names)
                raise
            time.sleep(0.5)


def _swap(installed: Path, names) -> None:
    done = []
    try:
        for name in names:
            for source, target in ((name, f"{name}.old"), (f"{name}.new", name)):
                (installed / source).rename(installed / target)
                done.append((source, target))
    except OSError:
        for source, target in reversed(done):
            (installed / target).rename(installed / source)
        raise


def _remove_leftovers(installed: Path, names) -> bool:
    """True if nothing is left."""
    paths = [installed / f"{name}{end}" for name in names for end in (".old", ".new")]
    for path in paths:
        _remove(path)
    return not any(path.exists() for path in paths)


def _remove(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(path, ignore_errors=True)
    else:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass  # still in use


def clean_up(installed: Path, program: str) -> bool:
    """Remove what an update left behind; True if nothing is left."""
    folders = [path for path in installed.glob(f"{STAGING}*") if path.is_dir()]
    for folder in folders:
        _remove(folder)
    done = _remove_leftovers(installed, (LIBRARIES, program))
    return done and not any(folder.exists() for folder in folders)


def clean_up_soon(parent: QObject) -> None:
    """After an update. Its helper may need a moment to close."""
    program, tries = Path(sys.executable), iter(range(20))
    timer = QTimer(parent, interval=1000)

    def work():
        if clean_up(program.parent, program.name) or next(tries, None) is None:
            timer.stop()

    timer.timeout.connect(work)
    timer.start()


def _start(program: Path, *arguments: str) -> None:
    environment = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    # A working directory inside the unpacked folder would keep it from being removed.
    folder = program.parent if not arguments or arguments[0] != FINISH else arguments[1]
    subprocess.Popen([str(program), *arguments], env=environment, cwd=str(folder))


def finish(arguments: list[str]) -> None:
    """Runs in the new, unpacked program: arguments are the installed folder and a label."""
    installed, label = Path(arguments[0]), arguments[1:2]
    program = Path(sys.executable)
    notice = QLabel("Updating FreeformLabel…", alignment=Qt.AlignmentFlag.AlignCenter)
    notice.setWindowTitle("FreeformLabel")
    notice.resize(320, 90)
    notice.show()
    for _ in range(5):
        QApplication.processEvents()
        time.sleep(0.02)
    try:
        replace(program.parent, installed, program.name)
    except OSError as error:
        notice.close()
        QMessageBox.critical(None, "Update failed",
                             "FreeformLabel was not updated. Close all its windows and try again."
                             f"\n\n{error}")
    try:
        _start(installed / program.name, UPDATED, *label)
    except OSError as error:
        QMessageBox.critical(None, "Cannot start FreeformLabel", str(error))


class Updater(QObject):
    """Looks for a new release and installs it when the user agrees."""

    unpacked = Signal(object, str)  # folder of the new program or None, error

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.network = QNetworkAccessManager(self)
        self.reply = self.staging = self.progress = None
        self.button = QPushButton()
        self.button.hide()
        self.button.clicked.connect(lambda: self.offer(self.release))
        window.statusBar().addPermanentWidget(self.button)
        self.release: Release | None = None
        self.unpacked.connect(self._unpacked)

    # --- looking for a release ----------------------------------------------

    def automatic(self) -> bool:
        return settings().value("update/automatic", True, type=bool)

    def set_automatic(self, on: bool) -> None:
        settings().setValue("update/automatic", on)

    def check_daily(self) -> None:
        last = settings().value("update/checked", 0.0, type=float)
        if self.automatic() and not 0 <= time.time() - last < DAY:
            self.check(quiet=True)

    def check(self, quiet: bool = False) -> None:
        if self.reply:
            return
        self.reply = reply = self.network.get(self._request(LATEST))
        reply.finished.connect(lambda: self._checked(reply, quiet))

    def _request(self, url: str) -> QNetworkRequest:
        request = QNetworkRequest(QUrl(url))
        request.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, "FreeformLabel")
        request.setTransferTimeout(20_000)  # without any data
        return request

    def _checked(self, reply, quiet):
        self.reply = None
        reply.deleteLater()
        try:
            if reply.error() != QNetworkReply.NetworkError.NoError:
                raise ValueError(reply.errorString())
            release = read_release(bytes(reply.readAll()))
        except ValueError as error:
            if not quiet:
                QMessageBox.warning(self.window, "Cannot check for updates", str(error))
            return
        if is_newer(release.version, current_version()):
            # Not marked as checked, so that the next start shows it again.
            self.release = release
            self.button.setText(f"Update to version {release.version}…")
            self.button.show()
            if not quiet:
                self.offer(release)
            return
        settings().setValue("update/checked", time.time())
        if not quiet:
            QMessageBox.information(self.window, "No update",
                                    f"FreeformLabel {current_version()} is the newest version.")

    # --- installing it ------------------------------------------------------

    def offer(self, release: Release) -> None:
        if self.reply or self.staging:
            return
        buttons = QMessageBox.StandardButton
        answer = QMessageBox.question(
            self.window, "Update FreeformLabel",
            f"Version {release.version} is available. You have {current_version()}.\n\n"
            f"Download it ({release.size / 1e6:.0f} MB), install it and restart?",
            buttons.Yes | buttons.No, buttons.Yes)
        if answer == buttons.Yes:
            self._download(release)

    def _download(self, release):
        program = Path(sys.executable)
        try:
            self.staging = Path(tempfile.mkdtemp(prefix=STAGING, dir=program.parent))
            self.file = open(self.staging / ASSET, "wb")
        except OSError as error:
            self._fail(f"The program's folder cannot be changed.\n\n{error}")
            return
        self.hash, self.received = hashlib.sha256(), 0
        self.progress = QProgressDialog("Downloading…", "Cancel", 0, release.size, self.window)
        self.progress.setWindowTitle("Update FreeformLabel")
        self.progress.setWindowModality(Qt.WindowModality.WindowModal)
        self.progress.setMinimumDuration(0)
        self.progress.setAutoClose(False)
        self.progress.setAutoReset(False)
        self.progress.setValue(0)
        self.write_error = ""
        self.reply = reply = self.network.get(self._request(release.url))
        self.progress.canceled.connect(reply.abort)
        reply.readyRead.connect(lambda: self._receive(reply, release))
        reply.finished.connect(lambda: self._downloaded(reply, release))

    def _receive(self, reply, release):
        data = bytes(reply.readAll())
        self.received += len(data)
        if self.write_error:
            return
        try:
            if self.received > release.size:
                raise OSError("The downloaded file is not valid.")
            self.file.write(data)
        except OSError as error:
            self.write_error = str(error)
            reply.abort()
            return
        self.hash.update(data)
        self.progress.setValue(self.received)

    def _downloaded(self, reply, release):
        if reply.error() == QNetworkReply.NetworkError.NoError:
            self._receive(reply, release)
        self.reply = None
        reply.deleteLater()
        try:
            self.file.close()
        except OSError as error:
            self.write_error = self.write_error or str(error)
        if self.progress.wasCanceled() and not self.write_error:
            self._stop()
        elif self.write_error or reply.error() != QNetworkReply.NetworkError.NoError:
            self._fail(self.write_error or reply.errorString())
        elif self.hash.hexdigest() != release.sha256:
            self._fail("The downloaded file is damaged. Please try again.")
        else:
            self.progress.setLabelText("Unpacking…")
            self.progress.setCancelButton(None)
            self.progress.setRange(0, 0)
            threading.Thread(target=self._unpack, args=(self.staging,), daemon=True).start()

    def _unpack(self, staging):
        try:
            self.unpacked.emit(unpack(staging / ASSET, staging, Path(sys.executable).name), "")
        except (OSError, ValueError, RuntimeError) as error:
            self.unpacked.emit(None, str(error))

    def _unpacked(self, new, error):
        if not new:
            self._fail(error)
            return
        self._close_progress()
        if not self.window.may_close():
            self._stop()
            return
        program = Path(sys.executable)
        label = [str(self.window.path)] if self.window.path else []
        try:
            _start(new / program.name, FINISH, str(program.parent), *label)
        except OSError as problem:
            self._fail(str(problem))
            return
        self.window.doc.setModified(False)  # already asked
        QApplication.closeAllWindows()

    def _close_progress(self):
        if self.progress:
            self.progress.canceled.disconnect()
            self.progress.close()
            self.progress.deleteLater()
            self.progress = None

    def _stop(self):
        self._close_progress()
        if self.staging:
            _remove(self.staging)
            self.staging = None

    def _fail(self, error):
        self._stop()
        buttons = QMessageBox.StandardButton
        answer = QMessageBox.warning(
            self.window, "Update failed",
            f"{error}\n\nOpen the download page to update by hand?", buttons.Yes | buttons.No)
        if answer == buttons.Yes:
            QDesktopServices.openUrl(QUrl(PAGE))
