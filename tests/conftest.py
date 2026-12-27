import pytest
from PySide6.QtCore import QSettings


@pytest.fixture(autouse=True)
def own_settings(tmp_path, monkeypatch):
    """Tests must neither see nor change what the app remembers for the user."""
    def settings():
        return QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)

    monkeypatch.setattr("freeformlabel.settings.settings", settings)
    monkeypatch.setattr("freeformlabel.printdialog.settings", settings)
    monkeypatch.setattr("freeformlabel.update.settings", settings)
