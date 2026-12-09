#!/usr/bin/env python3
"""
roomba_drive.py - drive a Roomba (500/600/700/800/900 series) from a Raspberry Pi
over the Open Interface (OI) serial port, log telemetry, and report stats.

SETUP (on the Pi)
  sudo apt install python3-serial python3-matplotlib
  sudo usermod -aG dialout $USER      # then log out/in
  ROOMBA 960 (900 series): no 7-pin mini-DIN. It has a micro-USB port on the
  motherboard under the top rear-right trim. Plug a USB-A to micro-USB DATA cable
  from the Pi to that port. It shows up on the Pi as /dev/ttyACM0 (check: ls /dev/ttyACM*).
  ROOMBA 500/600 (mini-DIN): use a 5 V-logic USB-serial adapter instead
      (adapter TX -> Roomba pin 3, RX -> pin 4, GND -> pin 6/7), --port /dev/ttyUSB0,
      and --baud 57600 for 500 series.

COMMANDS
  check     connect, print one sensor snapshot (robot does NOT move)
  run       drive a test pattern, log CSV + print summary + save PNG charts
  report    summary + charts from an old CSV
  compare   side-by-side stats of several CSVs (e.g. no payload vs payload)

ADD --sim TO TEST WITH A SOFTWARE ROOMBA (no hardware needed).

EXAMPLES
  python3 roomba_drive.py check --port /dev/ttyACM0
  python3 roomba_drive.py run --port /dev/ttyACM0 --pattern square --payload-kg 0 --label empty
  python3 roomba_drive.py run --port /dev/ttyACM0 --pattern square --payload-kg 4.5 --label weights
  python3 roomba_drive.py compare runs/*empty*.csv runs/*weights*.csv
  python3 roomba_drive.py run --sim --pattern wander --payload-kg 4.5 --duration 30

SAFETY
  - Speed is capped at 300 mm/s and acceleration is ramped (default 250 mm/s^2).
  - Any cliff, wheel-drop, or loss of Safe mode stops the robot immediately.
  - Ctrl-C = gentle stop, Ctrl-C again = hard stop.
  - Run in a clear area. Keep a hand on the robot for the first runs.
"""
import argparse
import csv
import json
import math
import os
import random
import struct
import sys
import time
from datetime import datetime

try:
    import serial
except ImportError:  # only needed for real hardware
    serial = None

# ---------------------------------------------------------------- constants
START, SAFE, DRIVE_DIRECT, QUERY_LIST = 128, 131, 145, 149
WHEEL_DIAM_MM = 72.0
WHEEL_BASE_MM = 235.0
COUNTS_PER_REV = 508.8
MM_PER_COUNT = math.pi * WHEEL_DIAM_MM / COUNTS_PER_REV
SAFE_MAX_SPEED = 300.0   # mm/s hard cap (OI max is 500)
LOOP_HZ = 20.0

# (packet id, name, bytes, struct format)
PACKETS = [
    (7,  "bump_wd",    1, "B"),    # bit0 R bump, bit1 L bump, bit2 R wheeldrop, bit3 L wheeldrop
    (9,  "cliff_l",    1, "B"),
    (10, "cliff_fl",   1, "B"),
    (11, "cliff_fr",   1, "B"),
    (12, "cliff_r",    1, "B"),
    (22, "volt_mv",    2, ">H"),
    (23, "cur_ma",     2, ">h"),   # negative = discharging
    (24, "temp_c",     1, "b"),
    (25, "charge_mah", 2, ">H"),
    (26, "cap_mah",    2, ">H"),
    (35, "oi_mode",    1, "B"),    # 1 passive, 2 safe, 3 full
    (43, "enc_l",      2, ">H"),
    (44, "enc_r",      2, ">H"),
    (54, "mot_l_ma",   2, ">h"),
    (55, "mot_r_ma",   2, ">h"),
]
PKT_LEN = sum(p[2] for p in PACKETS)

FIELDS = ["t", "phase", "cmd_l", "cmd_r", "v_l", "v_r", "x_mm", "y_mm", "th_deg",
          "dist_m", "volt_v", "cur_a", "temp_c", "charge_mah", "mot_l_ma", "mot_r_ma",
          "bump", "payload_kg"]

# Full sensor set: OI packet group 100 (packets 7-58, 80 bytes). Every field is
# logged as an extra CSV column prefixed "s_".
from sensor_check import GROUP100, SIZE as G100_SIZE
G100_ALIAS = {"bump_wheeldrop": "bump_wd", "cliff_left": "cliff_l", "cliff_front_left": "cliff_fl",
              "cliff_front_right": "cliff_fr", "cliff_right": "cliff_r", "voltage_mv": "volt_mv",
              "current_ma": "cur_ma", "capacity_mah": "cap_mah", "enc_left": "enc_l",
              "enc_right": "enc_r", "motor_left_ma": "mot_l_ma", "motor_right_ma": "mot_r_ma"}
ALL_SENSORS = [n for _, n, _ in GROUP100 if not n.startswith("unused")]
QL_PACKETS = [p for p in GROUP100 if not p[1].startswith("unused")]
QL_IDS = [p[0] for p in QL_PACKETS]
QL_SIZE = sum(struct.calcsize(p[2]) for p in QL_PACKETS)


def implausible(s):
    """Name the first physically impossible value (a sign of a shifted/garbled reply), or None.
    Only fields with hard limits are checked. NOTE: the 960 sets light_bumper bit 6 (value 64+)
    near walls, which the spec doesn't list, so light_bumper is not checked."""
    checks = [
        ("oi_mode", s["oi_mode"] in (0, 1, 2, 3)),
        ("charging_sources", s["charging_sources"] <= 3),
        ("charging_state", s["charging_state"] <= 5),
        ("bump_wheeldrop", s["bump_wheeldrop"] < 16),
        ("wall", s["wall"] in (0, 1)),
        ("virtual_wall", s["virtual_wall"] in (0, 1)),
        ("cliff bits", all(s[k] in (0, 1) for k in ("cliff_left", "cliff_front_left", "cliff_front_right", "cliff_right"))),
        ("voltage_mv", 10000 < s["voltage_mv"] < 18500),
        ("motor currents", all(abs(s[k]) < 5000 for k in ("motor_left_ma", "motor_right_ma", "main_brush_ma", "side_brush_ma"))),
        ("cliff signals", all(s[k] <= 4095 for k in ("cliff_left_signal", "cliff_fl_signal", "cliff_fr_signal", "cliff_right_signal"))),
    ]
    for name, ok in checks:
        if not ok:
            return f"{name}={s.get(name, '?')}"
    return None


def plausible(s):
    return implausible(s) is None


FIELDS += ["s_" + n for n in ALL_SENSORS]


def why_stopped(s):
    """Name every safety sensor that is currently triggered."""
    bw = s.get("bump_wd", 0)
    out = []
    if bw & 4: out.append("RIGHT wheel dropped")
    if bw & 8: out.append("LEFT wheel dropped")
    for k, n in (("cliff_l", "left"), ("cliff_fl", "front-left"), ("cliff_fr", "front-right"), ("cliff_r", "right")):
        if s.get(k): out.append(f"cliff {n}")
    if bw & 3: out.append("bumper pressed")
    if s.get("charging_sources"): out.append(f"charger detected ({s['charging_sources']})")
    if s.get("overcurrents"): out.append(f"motor overcurrent bits {s['overcurrents']:05b}")
    out.append(f"OI mode {s.get('oi_mode')}")
    return ", ".join(out)


# ------------------------------------------------------------ real Roomba
class Roomba:
    def __init__(self, port, baud, wake_pin=False):
        if serial is None:
            sys.exit("pyserial missing: sudo apt install python3-serial  (or pip install pyserial)")
        self.ser = serial.serial_for_url(port, baud, timeout=0.3)
        self.wake_pin = wake_pin
        self.bad_frames = 0
        self.last_reject = None

    def _pulse_brc(self):
        # needs BRC (pin 5) wired to the adapter's DTR pin
        for _ in range(3):
            self.ser.dtr = False
            time.sleep(0.1)
            self.ser.dtr = True
            time.sleep(0.1)
        time.sleep(0.3)

    def start(self, safe=True):
        for attempt in range(3):
            self.ser.reset_input_buffer()
            self.ser.write(bytes([START]))
            time.sleep(0.2)
            if safe:
                self.ser.write(bytes([SAFE]))
                time.sleep(0.2)
            s = self.read_sensors()
            if s is not None and (s["oi_mode"] == 2 or (not safe and s["oi_mode"] >= 1)):
                return
            if attempt == 0 and self.wake_pin:
                self._pulse_brc()
            time.sleep(0.5)
        raise RuntimeError(
            "No answer from the Roomba. Check: (1) cable is a DATA micro-USB cable and "
            "`ls /dev/ttyACM* /dev/ttyUSB*` shows a port (use --port), (2) press the Clean "
            "button once to wake the Roomba, (3) it is OFF the dock, (4) for mini-DIN models "
            "TX/RX are not swapped and the baud is right, then rerun.")

    def read_sensors(self):
        # Ask for every real sensor packet (7-58) by number, in a fixed order.
        self.ser.reset_input_buffer()
        self.ser.write(bytes([QUERY_LIST, len(QL_IDS)] + QL_IDS))
        data = self.ser.read(QL_SIZE)
        if len(data) != QL_SIZE:
            self._resync()
            return None
        out, i = {}, 0
        for _, name, fmt in QL_PACKETS:
            n = struct.calcsize(fmt)
            out[name] = struct.unpack(fmt, data[i:i + n])[0]
            i += n
        for full, short in G100_ALIAS.items():
            out[short] = out[full]
        why = implausible(out)
        if why:
            self.bad_frames += 1
            self.last_reject = why
            self._resync()
            return None
        return out

    def _resync(self):
        # a late reply over Wi-Fi would shift every later frame: wait for stragglers, drop them
        time.sleep(0.15)
        self.ser.reset_input_buffer()

    def drive(self, left, right):
        l = int(max(-SAFE_MAX_SPEED, min(SAFE_MAX_SPEED, left)))
        r = int(max(-SAFE_MAX_SPEED, min(SAFE_MAX_SPEED, right)))
        self.ser.write(struct.pack(">Bhh", DRIVE_DIRECT, r, l))

    def close(self):
        try:
            self.drive(0, 0)
            time.sleep(0.1)
            self.ser.write(bytes([START]))  # back to passive
            self.ser.close()
        except Exception:
            pass


# ----------------------------------------------------------- software Roomba
class SimRoomba:
    """Fake Roomba with the same interface. Payload = slower wheel response,
    more motor current, and a small right-wheel gain error (so drift shows up)."""
    ROBOT_KG = 3.6
    ARENA_MM = 1500.0

    def __init__(self, payload_kg=0.0):
        self.m = self.ROBOT_KG + payload_kg
        self.cmd = [0.0, 0.0]
        self.v = [0.0, 0.0]
        self.enc = [0.0, 0.0]
        self.x = self.y = self.th = 0.0
        self.charge, self.cap = 1900.0, 2600.0
        self.temp = 24.0
        self.t_last = time.time()
        self.tau = 0.10 + 0.025 * self.m
        self.gain_r = 1.0 - 0.004 * payload_kg

    def start(self, safe=True):
        pass

    def close(self):
        pass

    def drive(self, left, right):
        self.cmd = [max(-SAFE_MAX_SPEED, min(SAFE_MAX_SPEED, left)),
                    max(-SAFE_MAX_SPEED, min(SAFE_MAX_SPEED, right))]

    def read_sensors(self):
        now = time.time()
        dt = max(now - self.t_last, 1e-3)
        self.t_last = now
        a = dt / (self.tau + dt)
        prev = list(self.v)
        tgt = [self.cmd[0], self.cmd[1] * self.gain_r]
        self.v = [p + a * (t - p) for p, t in zip(prev, tgt)]
        accel = [abs(v - p) / dt for v, p in zip(self.v, prev)]
        sl, sr = self.v[0] * dt, self.v[1] * dt
        ds, dth = (sl + sr) / 2.0, (sr - sl) / WHEEL_BASE_MM
        self.x += ds * math.cos(self.th + dth / 2)
        self.y += ds * math.sin(self.th + dth / 2)
        self.th += dth
        bump = 0
        if (abs(self.x) > self.ARENA_MM or abs(self.y) > self.ARENA_MM) and ds > 0:
            bump = 3
        self.x = max(-self.ARENA_MM, min(self.ARENA_MM, self.x))
        self.y = max(-self.ARENA_MM, min(self.ARENA_MM, self.y))
        px = self.x + 200 * math.cos(self.th)  # light bumpers: wall within ~20 cm ahead
        py = self.y + 200 * math.sin(self.th)
        lb = 12 if (abs(px) > self.ARENA_MM or abs(py) > self.ARENA_MM) else 0
        self.enc[0] += sl / MM_PER_COUNT
        self.enc[1] += sr / MM_PER_COUNT
        scale = (self.m / self.ROBOT_KG) ** 0.8
        mots = []
        for v, ac in zip(self.v, accel):
            ma = (60.0 + 0.9 * abs(v)) * scale + 0.4 * self.m * ac + random.gauss(0, 8)
            mots.append(int(math.copysign(max(ma, 0), v if abs(v) > 1 else 1)))
        total = abs(mots[0]) + abs(mots[1]) + 260.0
        voc = 13.8 + 2.6 * self.charge / self.cap
        volt = voc - 0.30 * total / 1000.0
        self.charge -= total * dt / 3600.0
        self.temp += total / 1000.0 * dt * 0.002
        return {
            "bump_wd": bump, "cliff_l": 0, "cliff_fl": 0, "cliff_fr": 0, "cliff_r": 0,
            "volt_mv": int(volt * 1000), "cur_ma": int(-total),
            "temp_c": int(self.temp), "charge_mah": int(self.charge), "cap_mah": int(self.cap),
            "oi_mode": 2, "light_bumper": lb,
            "enc_l": int(self.enc[0]) % 65536, "enc_r": int(self.enc[1]) % 65536,
            "mot_l_ma": mots[0], "mot_r_ma": mots[1],
        }


# ------------------------------------------------------------------ helpers
def wrap16(d):
    return (d + 32768) % 65536 - 32768


class Odom:
    def __init__(self):
        self.x = self.y = self.th = self.dist = 0.0
        self.prev = None

    def update(self, el, er):
        """returns (left_mm, right_mm) moved since last call"""
        if self.prev is None:
            self.prev = (el, er)
            return 0.0, 0.0
        sl = wrap16(el - self.prev[0]) * MM_PER_COUNT
        sr = wrap16(er - self.prev[1]) * MM_PER_COUNT
        self.prev = (el, er)
        ds, dth = (sl + sr) / 2.0, (sr - sl) / WHEEL_BASE_MM
        self.x += ds * math.cos(self.th + dth / 2)
        self.y += ds * math.sin(self.th + dth / 2)
        self.th += dth
        self.dist += abs(ds)
        return sl, sr


def ramp(cur, target, max_step):
    return cur + max(-max_step, min(max_step, target - cur))


def ramp2(cur, target, up, down):
    """speed up at most `up` per step, slow down (toward 0) at most `down` per step.
    A sign change brakes to 0 first, then speeds up the other way."""
    braking = (cur != 0 and (cur > 0) != (target > 0)) or abs(target) < abs(cur)
    if braking:
        goal = target if (target == 0 or (cur > 0) == (target > 0)) else 0.0
        return ramp(cur, goal, down)
    return ramp(cur, target, up)


# ----------------------------------------------------------------- patterns
class Schedule:
    """fixed list of (phase, seconds, left_mm_s, right_mm_s)"""
    def __init__(self, items):
        self.items = items
        self.total = sum(i[1] for i in items)

    def step(self, t, s):
        acc = 0.0
        for phase, dur, tl, tr in self.items:
            if t < acc + dur:
                return phase, tl, tr
            acc += dur
        return None


def square_schedule(side_m, v, vt, loops):
    t_fwd = side_m * 1000.0 / v
    t_turn = (math.pi / 2) / (2.0 * vt / WHEEL_BASE_MM)   # open-loop 90 deg
    items = []
    for _ in range(loops * 4):
        items += [("fwd", t_fwd, v, v), ("pause", 0.6, 0, 0),
                  ("turn", t_turn, -vt, vt), ("pause", 0.8, 0, 0)]
    return items


class Wander:
    def __init__(self, v, duration):
        self.v, self.vt, self.dur = v, 0.7 * v, duration
        self.state, self.until, self.dir = "fwd", 0.0, 1

    def step(self, t, s):
        if t > self.dur:
            return None
        bumped = s["bump_wd"] & 3
        if self.state == "fwd" and bumped:
            self.state, self.until = "back", t + 0.8
        elif self.state == "back" and t >= self.until:
            self.state, self.until = "spin", t + random.uniform(1.0, 2.5)
            self.dir = random.choice((-1, 1))
        elif self.state == "spin" and t >= self.until:
            self.state = "fwd"
        if self.state == "fwd":
            return "fwd", self.v, self.v
        if self.state == "back":
            return "back", -0.6 * self.v, -0.6 * self.v
        return "spin", -self.dir * self.vt, self.dir * self.vt


# -------------------------------------------------------------------- stats
def _mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else 0.0


def summarize(rows):
    n = len(rows)
    if n < 5:
        return {"error": "too few rows to summarize"}
    S = {}
    t = [r["t"] for r in rows]
    S["duration_s"] = t[-1] - t[0]
    S["distance_m"] = rows[-1]["dist_m"]
    moving = [r for r in rows if (abs(r["v_l"]) + abs(r["v_r"])) / 2 > 30]
    def steady(r):  # straight forward row where wheels have reached the commanded speed
        c = r["cmd_l"]
        return (r["phase"] == "fwd" and c > 20 and abs(r["cmd_l"] - r["cmd_r"]) < 2
                and abs(r["v_l"] - c) < 0.2 * c and abs(r["v_r"] - c) < 0.2 * c)
    fwd = [r for r in rows if steady(r)]
    S["avg_fwd_speed_mm_s"] = _mean((r["v_l"] + r["v_r"]) / 2 for r in fwd)
    idle = [r for r in rows if r["phase"] == "idle"] or rows[:5]
    v_idle = _mean(r["volt_v"] for r in idle)
    v_move = _mean(r["volt_v"] for r in moving) if moving else v_idle
    S["volt_start_v"] = v_idle
    S["volt_min_v"] = min(r["volt_v"] for r in rows)
    S["volt_end_v"] = rows[-1]["volt_v"]
    S["volt_sag_v"] = v_idle - v_move
    S["batt_a_moving_avg"] = _mean(max(r["cur_a"], 0) for r in moving)
    S["batt_a_peak"] = max(max(r["cur_a"], 0) for r in rows)
    wh = 0.0
    for i in range(1, n):
        wh += rows[i]["volt_v"] * max(rows[i]["cur_a"], 0) * (rows[i]["t"] - rows[i - 1]["t"])
    S["energy_wh"] = wh / 3600.0
    S["wh_per_m"] = S["energy_wh"] / S["distance_m"] if S["distance_m"] > 0.05 else 0.0
    S["mot_l_avg_ma"] = _mean(abs(r["mot_l_ma"]) for r in moving)
    S["mot_r_avg_ma"] = _mean(abs(r["mot_r_ma"]) for r in moving)
    S["mot_l_peak_ma"] = max(abs(r["mot_l_ma"]) for r in rows)
    S["mot_r_peak_ma"] = max(abs(r["mot_r_ma"]) for r in rows)
    act = [r for r in rows if abs(r["cmd_l"]) + abs(r["cmd_r"]) > 1 or r in moving]
    S["tracking_rms_mm_s"] = math.sqrt(_mean(
        ((r["cmd_l"] - r["v_l"]) ** 2 + (r["cmd_r"] - r["v_r"]) ** 2) / 2 for r in act)) if act else 0.0
    # heading drift on straight forward rows
    dth = ds = 0.0
    for i in range(1, n):
        r = rows[i]
        if steady(r) and steady(rows[i - 1]):
            dth += r["th_deg"] - rows[i - 1]["th_deg"]
            ds += r["dist_m"] - rows[i - 1]["dist_m"]
    S["drift_deg_per_m"] = dth / ds if ds > 0.1 else 0.0
    # turns (square pattern): angle from first 'turn' row until next non-turn/pause row
    turns, start = [], None
    for i, r in enumerate(rows):
        if r["phase"] == "turn" and start is None:
            start = max(i - 1, 0)
        elif start is not None and r["phase"] not in ("turn", "pause"):
            turns.append(r["th_deg"] - rows[start]["th_deg"])
            start = None
    if start is not None:
        turns.append(rows[-1]["th_deg"] - rows[start]["th_deg"])
    S["turns_n"] = len(turns)
    S["turn_mean_deg"] = _mean(abs(x) for x in turns)
    S["turn_std_deg"] = math.sqrt(_mean((abs(x) - S["turn_mean_deg"]) ** 2 for x in turns)) if turns else 0.0
    bumps, prev = 0, 0
    for r in rows:
        if r["bump"] and not prev:
            bumps += 1
        prev = r["bump"]
    S["bumps"] = bumps
    S["charge_used_mah"] = rows[0]["charge_mah"] - rows[-1]["charge_mah"]
    S["temp_rise_c"] = rows[-1]["temp_c"] - rows[0]["temp_c"]
    S["payload_kg"] = rows[0]["payload_kg"]
    return S


def print_summary(S, title):
    if "error" in S:
        print(S["error"])
        return
    print(f"\n=== RUN SUMMARY: {title} ===")
    print(f"Payload          : {S['payload_kg']:g} kg")
    print(f"Duration/distance: {S['duration_s']:.1f} s, {S['distance_m']:.2f} m, "
          f"fwd speed {S['avg_fwd_speed_mm_s']:.0f} mm/s")
    print(f"Battery          : {S['volt_start_v']:.2f} V -> {S['volt_end_v']:.2f} V "
          f"(min {S['volt_min_v']:.2f}), sag under load {S['volt_sag_v']:.2f} V")
    print(f"Discharge        : avg {S['batt_a_moving_avg']:.2f} A moving, peak {S['batt_a_peak']:.2f} A")
    print(f"Energy           : {S['energy_wh']:.3f} Wh total, {S['wh_per_m']:.3f} Wh/m, "
          f"{S['charge_used_mah']} mAh used")
    print(f"Wheel motors     : L avg {S['mot_l_avg_ma']:.0f} / peak {S['mot_l_peak_ma']:.0f} mA, "
          f"R avg {S['mot_r_avg_ma']:.0f} / peak {S['mot_r_peak_ma']:.0f} mA")
    print(f"Speed tracking   : {S['tracking_rms_mm_s']:.1f} mm/s RMS error vs command")
    print(f"Straight drift   : {S['drift_deg_per_m']:+.2f} deg per metre")
    if S["turns_n"]:
        print(f"90-deg turns     : {S['turn_mean_deg']:.1f} +/- {S['turn_std_deg']:.1f} deg over {S['turns_n']} turns "
              f"(compare runs; not calibrated to 90)")
    print(f"Bumps            : {S['bumps']}")
    print(f"Temperature rise : {S['temp_rise_c']} C")


def load_csv(path):
    rows = []
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            row = {}
            for k, v in r.items():
                try:
                    row[k] = v if k == "phase" else float(v)
                except (TypeError, ValueError):
                    row[k] = v
            rows.append(row)
    return rows


def make_png(rows, path):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("(no charts: sudo apt install python3-matplotlib)")
        return None
    t = [r["t"] for r in rows]
    fig, ax = plt.subplots(2, 2, figsize=(11, 8))
    ax[0][0].plot(t, [(r["cmd_l"] + r["cmd_r"]) / 2 for r in rows], label="commanded")
    ax[0][0].plot(t, [(r["v_l"] + r["v_r"]) / 2 for r in rows], label="measured")
    ax[0][0].set_title("Forward speed (mm/s)")
    ax[0][0].legend()
    ax[0][1].plot(t, [abs(r["mot_l_ma"]) for r in rows], label="left")
    ax[0][1].plot(t, [abs(r["mot_r_ma"]) for r in rows], label="right")
    ax[0][1].set_title("Wheel motor current (mA)")
    ax[0][1].legend()
    ax[1][0].plot(t, [r["volt_v"] for r in rows], color="tab:green")
    ax[1][0].set_title("Battery voltage (V) / discharge (A, orange)")
    ax2 = ax[1][0].twinx()
    ax2.plot(t, [max(r["cur_a"], 0) for r in rows], color="tab:orange", alpha=0.6)
    ax[1][1].plot([r["x_mm"] / 1000 for r in rows], [r["y_mm"] / 1000 for r in rows])
    ax[1][1].set_aspect("equal", "datalim")
    ax[1][1].set_title("Path from encoders (m)")
    for a in (ax[0][0], ax[0][1], ax[1][0]):
        a.set_xlabel("seconds")
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)
    return path


# ----------------------------------------------------------------- commands
def cmd_check(a):
    dev = SimRoomba(0) if a.sim else Roomba(a.port, a.baud, a.wake_pin)
    dev.start(safe=False)
    s = dev.read_sensors()
    dev.close()
    if s is None:
        sys.exit("No sensor data.")
    print("Connected OK. Snapshot:")
    print(f"  OI mode      : {s['oi_mode']} (1=passive)")
    print(f"  battery      : {s['volt_mv'] / 1000:.2f} V, {s['charge_mah']}/{s['cap_mah']} mAh, "
          f"{s['cur_ma']} mA, {s['temp_c']} C")
    print(f"  wheel enc    : L {s['enc_l']}  R {s['enc_r']}")
    print(f"  bump/wd bits : {s['bump_wd']:04b}   cliffs L/FL/FR/R: "
          f"{s['cliff_l']}{s['cliff_fl']}{s['cliff_fr']}{s['cliff_r']}")


def cmd_run(a):
    v = a.speed
    if v > SAFE_MAX_SPEED:
        print(f"Speed capped to {SAFE_MAX_SPEED:.0f} mm/s")
        v = SAFE_MAX_SPEED
    dev = SimRoomba(a.payload_kg) if a.sim else Roomba(a.port, a.baud, a.wake_pin)
    dev.start()
    os.makedirs(a.out, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    name = f"{stamp}_{a.pattern}_{a.label}_{a.payload_kg:g}kg{'_SIM' if a.sim else ''}"
    path = os.path.join(a.out, name + ".csv")

    if a.pattern == "square":
        pat = Schedule(square_schedule(a.side, v, a.turn_speed, a.loops))
    else:
        pat = Wander(v, a.duration)

    odom = Odom()
    rows = []
    fh = open(path, "w", newline="")
    wr = csv.DictWriter(fh, FIELDS, restval="")
    wr.writeheader()
    cur = [0.0, 0.0]
    phase = "idle"
    stopping = False
    abort = None
    t0 = last = time.time()
    last_print = 0.0
    fails = 0
    from collections import deque
    hist = deque(maxlen=5)  # (dt, left_mm, right_mm) for smoothed wheel speed
    last_s = None
    strikes = 0
    SETTLE = 1.0
    period = 1.0 / LOOP_HZ
    print(f"Logging to {path}\nCtrl-C = gentle stop.\n")
    try:
        while True:
            try:
                tick = time.time()
                s = dev.read_sensors()
                if s is None:
                    fails += 1
                    if fails > 5:
                        abort = "lost contact with the Roomba"
                        break
                    continue
                fails = 0
                dt = max(tick - last, 1e-3)
                last = tick
                t = tick - t0
                danger = s["oi_mode"] != 2 or (s["bump_wd"] & 0x0C) or s["cliff_l"] or s["cliff_fl"] \
                    or s["cliff_fr"] or s["cliff_r"]
                if danger:
                    strikes += 1
                    dev.drive(0, 0)  # stop now; abort if the next valid frame agrees
                    if strikes >= 2:
                        abort = ("Roomba left Safe mode -> " if s["oi_mode"] != 2 else "safety sensor -> ") \
                            + why_stopped(s) + (" | before: " + why_stopped(last_s) if last_s else "")
                        break
                    continue
                strikes = 0
                sl, sr = odom.update(s["enc_l"], s["enc_r"])
                hist.append((dt, sl, sr))
                span = sum(h[0] for h in hist)
                v_l, v_r = sum(h[1] for h in hist) / span, sum(h[2] for h in hist) / span
                last_s = s
                row = {
                    "t": round(t, 3), "phase": phase,
                    "cmd_l": round(cur[0], 1), "cmd_r": round(cur[1], 1),
                    "v_l": round(v_l, 1), "v_r": round(v_r, 1),
                    "x_mm": round(odom.x, 1), "y_mm": round(odom.y, 1),
                    "th_deg": round(math.degrees(odom.th), 2), "dist_m": round(odom.dist / 1000, 4),
                    "volt_v": round(s["volt_mv"] / 1000, 3), "cur_a": round(-s["cur_ma"] / 1000, 3),
                    "temp_c": s["temp_c"], "charge_mah": s["charge_mah"],
                    "mot_l_ma": s["mot_l_ma"], "mot_r_ma": s["mot_r_ma"],
                    "bump": s["bump_wd"] & 3, "payload_kg": a.payload_kg,
                }
                for n in ALL_SENSORS:
                    row["s_" + n] = s.get(n, "")
                wr.writerow(row)
                rows.append(row)

                # decide next command
                if stopping:
                    res = ("stop", 0.0, 0.0)
                elif t < SETTLE:
                    res = ("idle", 0.0, 0.0)
                else:
                    res = pat.step(t - SETTLE, s)
                    if res is None:
                        stopping = True
                        res = ("stop", 0.0, 0.0)
                phase, tl, tr = res
                # FAST STOP ON BUMP: never keep pushing forward into something
                if (s["bump_wd"] & 3) and (cur[0] > 0 or cur[1] > 0):
                    cur = [min(cur[0], 0.0), min(cur[1], 0.0)]
                    if a.pattern == "square" and not stopping:
                        stopping = True
                        abort = "bumper hit (square pattern stops on contact)"
                        res = ("stop", 0.0, 0.0)
                        phase, tl, tr = res
                # LIGHT BUMPER: something close ahead -> cap forward speed
                if s.get("light_bumper", 0) and tl > 0 and tr > 0:
                    k = min(1.0, a.slow_speed / max(tl, tr))
                    tl, tr = tl * k, tr * k
                cur = [ramp2(cur[0], tl, a.accel * dt, a.decel * dt),
                       ramp2(cur[1], tr, a.accel * dt, a.decel * dt)]
                dev.drive(cur[0], cur[1])

                if t - last_print > 0.5:
                    last_print = t
                    print(f"\r[{phase:5}] t={t:5.1f}s v={(v_l + v_r) / 2:5.0f}mm/s "
                          f"L={s['mot_l_ma']:5d}mA R={s['mot_r_ma']:5d}mA "
                          f"batt={s['volt_mv'] / 1000:5.2f}V {-s['cur_ma'] / 1000:4.2f}A "
                          f"dist={odom.dist / 1000:4.2f}m  ", end="", flush=True)
                if stopping and abs(cur[0]) < 1 and abs(cur[1]) < 1 and abs(v_l) < 5 and abs(v_r) < 5:
                    break
                time.sleep(max(0.0, period - (time.time() - tick)))
            except KeyboardInterrupt:
                if stopping:
                    abort = "hard stop (Ctrl-C twice)"
                    break
                stopping = True
                print("\nStopping gently... (Ctrl-C again = hard stop)")
    finally:
        try:
            dev.drive(0, 0)
        except Exception:
            pass
        dev.close()
        fh.close()
    print()
    if abort:
        print(f"!! STOPPED: {abort}")
    S = summarize(rows)
    print_summary(S, name)
    with open(os.path.join(a.out, name + ".json"), "w") as jf:
        json.dump(S, jf, indent=2)
    png = make_png(rows, os.path.join(a.out, name + ".png"))
    print(f"\nFiles: {path}" + (f"\n       {png}" if png else ""))


def cmd_report(a):
    for p in a.csv:
        rows = load_csv(p)
        S = summarize(rows)
        print_summary(S, os.path.basename(p))
        png = make_png(rows, os.path.splitext(p)[0] + ".png")
        if png:
            print(f"Charts: {png}")


COMPARE_ROWS = [
    ("payload_kg", "Payload (kg)", "{:g}"),
    ("distance_m", "Distance (m)", "{:.2f}"),
    ("avg_fwd_speed_mm_s", "Fwd speed (mm/s)", "{:.0f}"),
    ("volt_sag_v", "Voltage sag (V)", "{:.2f}"),
    ("batt_a_moving_avg", "Avg discharge (A)", "{:.2f}"),
    ("batt_a_peak", "Peak discharge (A)", "{:.2f}"),
    ("wh_per_m", "Energy (Wh/m)", "{:.3f}"),
    ("mot_l_avg_ma", "Left motor avg (mA)", "{:.0f}"),
    ("mot_r_avg_ma", "Right motor avg (mA)", "{:.0f}"),
    ("mot_l_peak_ma", "Left motor peak (mA)", "{:.0f}"),
    ("mot_r_peak_ma", "Right motor peak (mA)", "{:.0f}"),
    ("tracking_rms_mm_s", "Tracking err (mm/s)", "{:.1f}"),
    ("drift_deg_per_m", "Drift (deg/m)", "{:+.2f}"),
    ("turn_mean_deg", "Turn angle (deg)", "{:.1f}"),
    ("turn_std_deg", "Turn spread (deg)", "{:.1f}"),
    ("bumps", "Bumps", "{:d}"),
]


def cmd_compare(a):
    def short(p):  # drop the date/time stamp so columns are distinguishable
        parts = os.path.splitext(os.path.basename(p))[0].split("_")
        return "_".join(parts[2:])[:22] if len(parts) > 3 else "_".join(parts)[:22]
    sums = [(short(p), summarize(load_csv(p))) for p in a.csv]
    w = 24
    print(f"{'':{w}}" + "".join(f"{n:>24}" for n, _ in sums))
    for key, label, fmt in COMPARE_ROWS:
        cells = []
        for _, S in sums:
            val = S.get(key, 0)
            cells.append(fmt.format(int(val) if fmt.endswith("d}") else val))
        print(f"{label:{w}}" + "".join(f"{c:>24}" for c in cells))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp):
        sp.add_argument("--port", default="/dev/ttyACM0", help="960 micro-USB = /dev/ttyACM0; mini-DIN adapter = /dev/ttyUSB0")
        sp.add_argument("--baud", type=int, default=115200)
        sp.add_argument("--wake-pin", action="store_true", help="pulse DTR (wired to Roomba BRC) to wake")
        sp.add_argument("--sim", action="store_true", help="use the software Roomba")

    c = sub.add_parser("check")
    common(c)
    c.set_defaults(fn=cmd_check)

    r = sub.add_parser("run")
    common(r)
    r.add_argument("--pattern", choices=["square", "wander"], default="square")
    r.add_argument("--speed", type=float, default=150, help="mm/s (cap 300)")
    r.add_argument("--accel", type=float, default=250, help="mm/s^2 ramp limit")
    r.add_argument("--decel", type=float, default=500, help="mm/s^2 braking limit (toward 0)")
    r.add_argument("--slow-speed", type=float, default=100,
                   help="mm/s forward cap while the light bumpers see something close")
    r.add_argument("--turn-speed", type=float, default=100, help="mm/s per wheel while turning")
    r.add_argument("--side", type=float, default=1.0, help="square side, metres")
    r.add_argument("--loops", type=int, default=1, help="squares to drive")
    r.add_argument("--duration", type=float, default=60, help="wander length, seconds")
    r.add_argument("--payload-kg", type=float, default=0.0, help="weight you strapped on (also tags the log)")
    r.add_argument("--label", default="test")
    r.add_argument("--out", default="runs")
    r.set_defaults(fn=cmd_run)

    rp = sub.add_parser("report")
    rp.add_argument("csv", nargs="+")
    rp.set_defaults(fn=cmd_report)

    cp = sub.add_parser("compare")
    cp.add_argument("csv", nargs="+")
    cp.set_defaults(fn=cmd_compare)

    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
