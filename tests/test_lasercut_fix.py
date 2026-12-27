"""LasreCut-Fix.py against a fake win32gui desktop: launch, find the window, fix its buttons."""
import runpy
import sys
import types
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "LasreCut-Fix.py"
LABELS = ["DownLoad", "Datum", "Z Datum", "X+", "X-", "Y+", "Y-", "Z+", "Z-", "Stop", "Start"]


class Desktop(types.ModuleType):
    """Top-level windows that appear after a few polls, and LaserCut's buttons."""

    def __init__(self, windows, buttons, appear_after=2):
        super().__init__("win32gui")
        self.windows = windows
        self.buttons = dict(buttons)
        self.appear_after = appear_after
        self.polls = 0
        self.hidden = []
        self.invalidated = []
        self.broken = set()

    def EnumWindows(self, callback, wildcard):
        self.polls += 1
        if self.polls > self.appear_after:
            for hwnd in self.windows:
                callback(hwnd, wildcard)

    def EnumChildWindows(self, parent, callback, lparam):
        assert parent == 1
        for hwnd in list(self.buttons):
            callback(hwnd, lparam)

    def GetWindowText(self, hwnd):
        if hwnd in self.broken:
            self.broken.discard(hwnd)
            raise RuntimeError("window went away")
        return self.windows.get(hwnd) or self.buttons[hwnd]

    def SetWindowText(self, hwnd, text):
        self.buttons[hwnd] = text

    def InvalidateRect(self, hwnd, rect, erase):
        self.invalidated.append((hwnd, rect, erase))

    def ShowWindow(self, hwnd, command):
        self.hidden.append((hwnd, command))


@pytest.fixture
def desktop(monkeypatch):
    windows = {1: "Lasercut 5.3 - Rabbit Laser USA", 2: "Untitled - Notepad"}
    buttons = {100 + i: label for i, label in enumerate(LABELS)}
    fake = Desktop(windows, buttons)
    monkeypatch.setitem(sys.modules, "win32gui", fake)
    launched = []
    monkeypatch.setattr("subprocess.Popen", lambda args: launched.append(args))
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    fake.launched = launched
    return fake


def run_script():
    return runpy.run_path(str(SCRIPT), run_name="__main__")


def test_launches_lasercut_and_relabels_its_buttons(desktop, capsys):
    result = run_script()
    assert desktop.launched == [["C:\\LaserCut53\\Lasercut53.exe"]]
    assert result["mainWindowHWND"] == 1
    assert desktop.polls == 3
    assert [desktop.buttons[100 + i] for i in range(len(LABELS))] == [
        "Download", "Home", "Focus", ">", "<", "Λ", "V", "Bed ▲", "Bed ▼", "Stop", "Start",
    ]
    assert desktop.hidden == [(109, 0)]
    assert len(desktop.invalidated) == 9
    assert all(rect is None and erase is False for _hwnd, rect, erase in desktop.invalidated)
    assert capsys.readouterr().out == "Launching...\nFinding main window...\nProcessing items...\nDone!\n"


def test_keeps_scanning_until_every_button_has_appeared(desktop, monkeypatch):
    stop = 109
    del desktop.buttons[stop]
    scans = []
    real_enum = desktop.EnumChildWindows

    def enum_children(parent, callback, lparam):
        scans.append(True)
        if len(scans) == 2:
            desktop.buttons[stop] = "Stop"
        real_enum(parent, callback, lparam)

    monkeypatch.setattr(desktop, "EnumChildWindows", enum_children)
    run_script()
    assert len(scans) == 2
    assert desktop.hidden == [(stop, 0)]


def test_a_failing_control_is_reported_and_retried(desktop, capsys):
    desktop.broken.add(100)
    run_script()
    assert desktop.buttons[100] == "Download"
    assert "window went away" in capsys.readouterr().out


def test_set_text_redraws_the_control(desktop):
    script = run_script()
    script["setText"](105, "up")
    assert desktop.buttons[105] == "up"
    assert desktop.invalidated[-1] == (105, None, False)
