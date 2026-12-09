# Homie: a 4-foot home robot on a Roomba 960

A TARS-style home robot: a Roomba 960 with the vacuum parts removed as the drive base, a tablet for a face, a local AI brain with a sarcastic personality, and a wake word. Work in progress, built by an electrician learning robotics.

## What works today
- `roomba_drive.py` – drives the Roomba over its USB serial port (Open Interface), logs 49 sensors per cycle, and reports stats: speed, battery sag, energy per metre, drift, turn accuracy. Has a software Roomba (`--sim`) so it runs with no hardware.
- `sensor_check.py` – live read-out of every sensor (found a 960 quirk: packet 52 returns 2 bytes, not 1)
- `teleop.py` – phone joystick web app with sensor, map and extras tabs; wheel commands on their own 50 Hz loop
- `bridge.py` / `phone/` – a phone on the robot exposes the Roomba's USB port over Wi-Fi and stops the wheels if the link goes quiet for 1 second
- `bot_sim/brain.py` – the brain server: Whisper speech-to-text, a local Ollama model for personality, web look-ups through Claude, camera vision, memory of people, text-to-speech, gesture and mood tags
- `bot_sim/face.html` – the tablet face: animated eyes and mouth, always-listening wake word ("Homie"), hold-to-talk
- `bot_sim/sim.html` – 3D test page for gestures
- `design/` – Blender scripts and renders of the body and arm mechanics

## Safety rules it follows
Speed capped at 300 mm/s, ramped acceleration, stop on cliff / wheel drop / lost contact, two-stage Ctrl-C stop, and the Roomba's own Safe mode is never bypassed.

## Plans
`PHYSICAL_DESIGN.md`, `FLOOR_SENSOR_PLAN.md`, `VOICE_BRAIN_PLAN.md`.

Network addresses and people's names in this copy are made up. No keys are included.

Built by Thomas Henkel with Claude Code.
