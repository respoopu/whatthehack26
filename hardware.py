"""ESP32 serial link and spoken feedback. Both degrade gracefully: with no
ESP32 plugged in, commands are just printed; with no speech engine, text is printed."""
import shutil
import subprocess
import sys
import time


class SerialLink:
    """Line-based protocol at 115200 baud.

    Laptop -> ESP32:  READY | RESULT HIT | RESULT NEAR | RESULT MISS | GUIDE IN | GUIDE OUT
    ESP32 -> laptop:  HELLO DROPCOACH | BTN NEXT | KNOB <0-4095>
    """

    def __init__(self, port=None, baud=115200):
        self.ser = None
        self._buf = b""
        if port:
            import serial  # pyserial
            self.ser = serial.Serial(port, baud, timeout=0)
            # Opening the port resets most ESP32 DevKits. Wait for it to boot, then
            # drop the boot-ROM text so it isn't mistaken for commands.
            time.sleep(2.0)
            self.ser.reset_input_buffer()
            print(f"[serial] connected to {port}")
        else:
            print("[serial] no --serial port given; hardware commands will be printed only")

    def send(self, line):
        if self.ser:
            try:
                self.ser.write((line + "\n").encode())
            except Exception as e:  # unplugged mid-demo shouldn't crash the app
                print(f"[serial] write failed: {e}")
        print(f"[->esp32] {line}")

    def poll(self):
        if not self.ser:
            return []
        try:
            self._buf += self.ser.read(256)
        except Exception as e:
            print(f"[serial] read failed: {e}")
            return []
        lines = []
        while b"\n" in self._buf:
            raw, self._buf = self._buf.split(b"\n", 1)
            s = raw.decode(errors="ignore").strip()
            if s:
                lines.append(s)
        return lines

    def close(self):
        if self.ser:
            self.ser.close()


class Speaker:
    """Non-blocking text-to-speech: macOS `say`, Windows' built-in voice (via
    PowerShell), Linux espeak, otherwise just prints.
    A new line interrupts the previous one so feedback never lags behind."""

    def __init__(self, enabled=True):
        self.enabled = enabled
        self.proc = None
        self.cmd = None
        if enabled:
            if sys.platform == "darwin" and shutil.which("say"):
                self.cmd = ["say", "-r", "185"]
            elif sys.platform == "win32" and shutil.which("powershell"):
                self.cmd = "windows"
            elif shutil.which("espeak"):
                self.cmd = ["espeak"]

    def say(self, text):
        print(f"[voice] {text}")
        if not (self.enabled and self.cmd):
            return
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
        self.proc = subprocess.Popen(self.command(text), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def command(self, text):
        if self.cmd == "windows":
            quoted = text.replace("'", "''")  # PowerShell single-quote escaping
            return ["powershell", "-NoProfile", "-NonInteractive", "-Command",
                    "Add-Type -AssemblyName System.Speech; "
                    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                    f"$s.Rate = 1; $s.Speak('{quoted}')"]
        return self.cmd + [text]
