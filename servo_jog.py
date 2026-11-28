"""Move the arm-rest servo by hand from the keyboard, to find how far it can safely go.

    .venv/bin/python servo_jog.py --serial /dev/cu.usbserial-XXXX

Type an angle (e.g. 90), or +N / -N to nudge (e.g. +5), then Enter.
'off' makes the servo go limp, 'q' quits (and also lets it go limp).
The firmware moves slowly (60 deg/s) after the first command and clamps to ARM_MIN-ARM_MAX (65-180 on our rig).
"""
import argparse
import time

import serial


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--serial", required=True)
    args = ap.parse_args()
    s = serial.Serial(args.serial, 115200, timeout=0.2)
    time.sleep(2.0)            # opening the port resets the board; let it boot
    s.reset_input_buffer()
    angle = None
    print("Servo is limp. Hold the base, then type a first angle (132 is our centre).")
    try:
        while True:
            cmd = input(f"[{angle if angle is not None else '-'}] > ").strip().lower()
            if cmd in ("q", "quit", "exit"):
                break
            if cmd == "off":
                s.write(b"SERVO OFF\n")
                angle = None
                print("limp")
                continue
            try:
                if cmd[:1] in "+-" and len(cmd) > 1:
                    if angle is None:
                        print("give an absolute angle first")
                        continue
                    new = angle + int(cmd)
                else:
                    new = int(cmd)
            except ValueError:
                print("type an angle like 90, a nudge like +5 / -5, 'off' or 'q'")
                continue
            new = max(65, min(180, new))  # same limits as ARM_MIN..ARM_MAX in the firmware
            s.write(f"ARM {new}\n".encode())
            angle = new
    except (KeyboardInterrupt, EOFError):
        pass
    finally:
        s.write(b"SERVO OFF\n")
        s.close()
        print("\nservo limp, bye. Write down your safe min / max / centre.")


if __name__ == "__main__":
    main()
