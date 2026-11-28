"""Windows-specific paths, simulated (these run on any OS)."""
import cv2

import camera
import hardware


def test_windows_voice_command_escapes_quotes(monkeypatch):
    monkeypatch.setattr(hardware.sys, "platform", "win32")
    monkeypatch.setattr(hardware.shutil, "which", lambda name: "C:\\x\\" + name + ".exe")
    sp = hardware.Speaker(enabled=True)
    cmd = sp.command("Close. Don't squeeze twice.")
    assert cmd[0] == "powershell"
    assert "$s.Speak('Close. Don''t squeeze twice.')" in cmd[-1]


def test_windows_camera_prefers_directshow(monkeypatch):
    calls = []

    class Cap:
        def __init__(self, *a):
            calls.append(a)

        def isOpened(self):
            return True

        def set(self, *a):
            pass

    monkeypatch.setattr(camera.sys, "platform", "win32")
    monkeypatch.setattr(camera.cv2, "VideoCapture", Cap)
    camera.open_capture("1", 1280, 720)
    assert calls == [(1, cv2.CAP_DSHOW)]
    calls.clear()
    camera.open_capture("http://192.168.1.5:4747/video")
    assert calls == [("http://192.168.1.5:4747/video",)]
