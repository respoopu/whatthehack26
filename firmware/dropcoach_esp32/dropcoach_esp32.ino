// DropCoach ESP32 firmware
// Board: "ESP32S3 Dev Module" (our board is an ESP32-S3; plug into its UART port).
// Library: ESP32Servo (Library Manager). Serial: 115200.
// Upload: arduino-cli compile --upload -p <port> --fqbn esp32:esp32:esp32s3 firmware/dropcoach_esp32
//   (esp32 core 3.3.x; core 4.0.0 breaks ESP32Servo 3.2.1)
//
// Pin map (matches hardware-inventory.md):
//   Servo (arm rest / guide ring) GPIO 13   orange=signal, red=VIN (5V), brown=GND
//   Green LED  (hit)    GPIO 18   via 220 ohm
//   Yellow LED (near/miss) GPIO 19 via 220 ohm
//   Blue LED (guide in) GPIO 21   via 220 ohm
//   Button (next trial) GPIO 4    other leg to GND (INPUT_PULLUP)
//   Knob                GPIO 34   outer legs 3V3 / GND
//
// Laptop -> ESP32 (one command per line):
//   READY | RESULT HIT | RESULT NEAR | RESULT MISS | GUIDE IN | GUIDE OUT | PING
//   ARM <65-180>   face mode: move the arm-rest servo to this angle (clamped; 132 = centre on our rig)
//   SERVO OFF      let the servo go limp (until the next ARM / GUIDE command)
//
// The servo is NOT driven at power-up. The first ARM/GUIDE command jumps straight to
// its angle (a hobby servo has no position feedback); after that it moves at
// SLEW_DEG_PER_S so a glued-on arm rest never gets slammed.
// ESP32 -> laptop:
//   HELLO DROPCOACH | BTN NEXT | KNOB <0-4095> | PONG
//
// Test without the laptop app: open Serial Monitor (115200, "Newline"), type GUIDE IN
// or ARM 30 / ARM 150 / ARM 90.

#include <ESP32Servo.h>

const int PIN_SERVO = 13;
const int PIN_GREEN = 18;
const int PIN_YELLOW = 19;
const int PIN_BLUE = 21;
const int PIN_BUTTON = 4;
const int PIN_KNOB = 34;

// Adjust these two after mounting the guide ring.
const int GUIDE_OUT_ANGLE = 10;   // ring swung away
const int GUIDE_IN_ANGLE = 100;   // ring over the eye

// Face mode arm limits (keep in sync with arm_min / arm_max / arm_center in settings.py).
const int ARM_MIN = 65;
const int ARM_MAX = 180;
const int ARM_CENTER = 132;
const float SLEW_DEG_PER_S = 60.0;

Servo guide;
bool servoOn = false;
float servoPos = ARM_CENTER;   // where we last told the servo to be
int servoTarget = ARM_CENTER;
unsigned long lastSlew = 0;
String rx;

// Yellow blinks for a MISS, solid for a NEAR.
bool yellowBlink = false;
unsigned long lastBlink = 0;
bool yellowState = false;

// Button debounce
int lastBtn = HIGH;
unsigned long lastBtnChange = 0;
bool btnHandled = false;

// Knob reporting
int lastKnob = -1000;
unsigned long lastKnobRead = 0;

void resultLeds(bool green, bool yellow, bool blink) {
  digitalWrite(PIN_GREEN, green ? HIGH : LOW);
  yellowBlink = blink;
  yellowState = yellow;
  digitalWrite(PIN_YELLOW, yellow ? HIGH : LOW);
}

void moveServo(int angle) {
  if (!servoOn) {
    guide.attach(PIN_SERVO, 500, 2400);
    servoOn = true;
    servoPos = angle;          // first move: unavoidable jump
    guide.write(angle);
  }
  servoTarget = angle;         // later moves: slewed in loop()
}

void servoOff() {
  if (servoOn) guide.detach();
  servoOn = false;
}

void setGuide(bool in) {
  moveServo(in ? GUIDE_IN_ANGLE : GUIDE_OUT_ANGLE);
  digitalWrite(PIN_BLUE, in ? HIGH : LOW);
}

// "ARM <n>": only digits accepted, so "ARM x" is ignored instead of moving to 0.
void setArm(String arg) {
  arg.trim();
  if (arg.length() == 0 || arg.length() > 4) return;
  for (unsigned int i = 0; i < arg.length(); i++) {
    if (!isDigit(arg[i])) return;
  }
  moveServo(constrain(arg.toInt(), ARM_MIN, ARM_MAX));
}

void handle(String cmd) {
  cmd.trim();
  cmd.toUpperCase();
  if (cmd.startsWith("ARM "))    setArm(cmd.substring(4));
  else if (cmd == "READY")            resultLeds(false, false, false);
  else if (cmd == "RESULT HIT")  resultLeds(true, false, false);
  else if (cmd == "RESULT NEAR") resultLeds(false, true, false);
  else if (cmd == "RESULT MISS") resultLeds(false, true, true);
  else if (cmd == "GUIDE IN")    setGuide(true);
  else if (cmd == "GUIDE OUT")   setGuide(false);
  else if (cmd == "SERVO OFF")   servoOff();
  else if (cmd == "PING")        Serial.println("PONG");
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_GREEN, OUTPUT);
  pinMode(PIN_YELLOW, OUTPUT);
  pinMode(PIN_BLUE, OUTPUT);
  pinMode(PIN_BUTTON, INPUT_PULLUP);
  analogReadResolution(12);

  ESP32PWM::allocateTimer(0);
  guide.setPeriodHertz(50);
  // Servo stays unpowered (no signal) until the laptop sends a command.

  // Startup self-test: each LED in turn, so you can see the wiring is right.
  int leds[] = {PIN_GREEN, PIN_YELLOW, PIN_BLUE};
  for (int i = 0; i < 3; i++) {
    digitalWrite(leds[i], HIGH); delay(200); digitalWrite(leds[i], LOW);
  }
  Serial.println("HELLO DROPCOACH");
}

void loop() {
  // Serial commands
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') {
      if (rx.length()) handle(rx);
      rx = "";
    } else if (rx.length() < 64) {
      rx += c;
    }
  }

  unsigned long now = millis();

  // Servo slew: step towards the target every 20 ms.
  if (servoOn && now - lastSlew >= 20) {
    float step = SLEW_DEG_PER_S * (now - lastSlew) / 1000.0;
    lastSlew = now;
    float d = servoTarget - servoPos;
    if (d != 0) {
      servoPos += (fabs(d) <= step) ? d : (d > 0 ? step : -step);
      guide.write((int)round(servoPos));
    }
  }

  // Miss = blinking yellow
  if (yellowBlink && now - lastBlink > 200) {
    lastBlink = now;
    yellowState = !yellowState;
    digitalWrite(PIN_YELLOW, yellowState ? HIGH : LOW);
  }

  // Button: report once per press
  int b = digitalRead(PIN_BUTTON);
  if (b != lastBtn) { lastBtnChange = now; lastBtn = b; }
  if (now - lastBtnChange > 30) {
    if (b == LOW && !btnHandled) { Serial.println("BTN NEXT"); btnHandled = true; }
    if (b == HIGH) btnHandled = false;
  }

  // Knob: report when it moves noticeably
  if (now - lastKnobRead > 100) {
    lastKnobRead = now;
    int k = analogRead(PIN_KNOB);
    if (abs(k - lastKnob) > 60) { lastKnob = k; Serial.print("KNOB "); Serial.println(k); }
  }
}
