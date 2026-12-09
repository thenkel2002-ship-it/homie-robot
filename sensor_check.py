#!/usr/bin/env python3
"""sensor_check.py - read every Roomba OI sensor (packet group 100, packets 7-58).
Read-only: never sends a drive or motor command.

  python sensor_check.py --port COM5            one snapshot of everything
  python sensor_check.py --port COM5 --watch 60 print every change for 60 s
                                               (press bumper, lift wheels, cover cliffs...)
"""
import argparse, struct, sys, time
import serial

# (packet, name, struct fmt)
GROUP100 = [
    (7, "bump_wheeldrop", "B"), (8, "wall", "B"), (9, "cliff_left", "B"),
    (10, "cliff_front_left", "B"), (11, "cliff_front_right", "B"), (12, "cliff_right", "B"),
    (13, "virtual_wall", "B"), (14, "overcurrents", "B"), (15, "dirt_detect", "B"),
    (16, "unused16", "B"), (17, "ir_omni", "B"), (18, "buttons", "B"),
    (19, "distance_mm", ">h"), (20, "angle_deg", ">h"), (21, "charging_state", "B"),
    (22, "voltage_mv", ">H"), (23, "current_ma", ">h"), (24, "temp_c", "b"),
    (25, "charge_mah", ">H"), (26, "capacity_mah", ">H"), (27, "wall_signal", ">H"),
    (28, "cliff_left_signal", ">H"), (29, "cliff_fl_signal", ">H"),
    (30, "cliff_fr_signal", ">H"), (31, "cliff_right_signal", ">H"),
    (32, "unused32", "B"), (33, "unused33", ">H"), (34, "charging_sources", "B"),
    (35, "oi_mode", "B"), (36, "song_number", "B"), (37, "song_playing", "B"),
    (38, "stream_packets", "B"), (39, "req_velocity", ">h"), (40, "req_radius", ">h"),
    (41, "req_right_vel", ">h"), (42, "req_left_vel", ">h"),
    (43, "enc_left", ">H"), (44, "enc_right", ">H"), (45, "light_bumper", "B"),
    (46, "lb_left", ">H"), (47, "lb_front_left", ">H"), (48, "lb_center_left", ">H"),
    (49, "lb_center_right", ">H"), (50, "lb_front_right", ">H"), (51, "lb_right", ">H"),
    (52, "ir_left", ">H"), (53, "ir_right", "B"),  # 52 is 2 bytes on the 960 (spec says 1; measured)
    (54, "motor_left_ma", ">h"), (55, "motor_right_ma", ">h"),
    (56, "main_brush_ma", ">h"), (57, "side_brush_ma", ">h"), (58, "stasis", "B"),
]
SIZE = sum(struct.calcsize(f) for _, _, f in GROUP100)  # 80
BUTTONS = ["clean", "spot", "dock", "minute", "hour", "day", "schedule", "clock"]
LB = ["left", "front_left", "center_left", "center_right", "front_right", "right"]


def read(ser):
    ser.reset_input_buffer()
    ser.write(bytes([142, 100]))  # SENSORS, group 100
    d = ser.read(SIZE)
    if len(d) != SIZE:
        return None, len(d)
    out, i = {}, 0
    for _, name, f in GROUP100:
        n = struct.calcsize(f)
        out[name] = struct.unpack(f, d[i:i + n])[0]
        i += n
    return out, SIZE


def explain(s):
    bw = s["bump_wheeldrop"]
    lines = [
        f"bumper            : right={'HIT' if bw & 1 else 'ok'} left={'HIT' if bw & 2 else 'ok'}",
        f"wheel drop        : right={'DROPPED' if bw & 4 else 'ok'} left={'DROPPED' if bw & 8 else 'ok'}",
        f"cliff (L/FL/FR/R) : {s['cliff_left']}{s['cliff_front_left']}{s['cliff_front_right']}{s['cliff_right']}"
        f"   signals {s['cliff_left_signal']}/{s['cliff_fl_signal']}/{s['cliff_fr_signal']}/{s['cliff_right_signal']}",
        f"wall sensor       : {s['wall']}  signal {s['wall_signal']}",
        f"light bumper bits : {s['light_bumper']:06b}  signals "
        + " ".join(f"{n}={s['lb_' + n]}" for n in LB),
        f"virtual wall      : {s['virtual_wall']}   IR omni/left/right: {s['ir_omni']}/{s['ir_left']}/{s['ir_right']}",
        f"buttons pressed   : {[b for k, b in enumerate(BUTTONS) if s['buttons'] >> k & 1] or 'none'}",
        f"dirt detect       : {s['dirt_detect']}   overcurrent bits: {s['overcurrents']:05b}   stasis: {s['stasis']}",
        f"wheel encoders    : L {s['enc_left']}  R {s['enc_right']}",
        f"motor currents mA : wheel L {s['motor_left_ma']} R {s['motor_right_ma']}  "
        f"main brush {s['main_brush_ma']}  side brush {s['side_brush_ma']}",
        f"battery           : {s['voltage_mv']/1000:.2f} V  {s['current_ma']} mA  {s['temp_c']} C  "
        f"{s['charge_mah']}/{s['capacity_mah']} mAh ({100*s['charge_mah']/max(s['capacity_mah'],1):.0f}%)",
        f"charging          : state {s['charging_state']}  sources {s['charging_sources']} (1=wall jack, 2=dock)",
        f"OI mode           : {s['oi_mode']} (0 off, 1 passive, 2 safe, 3 full)",
    ]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="COM5")
    ap.add_argument("--watch", type=float, default=0)
    a = ap.parse_args()
    ser = serial.serial_for_url(a.port, 115200, timeout=0.5)
    ser.write(bytes([128]))  # START -> passive (no motion possible)
    time.sleep(0.2)
    s, n = read(ser)
    if s is None:
        sys.exit(f"Got {n} of {SIZE} bytes for group 100. Some packets may be unsupported.")
    print(explain(s))
    if a.watch:
        print(f"\nWatching for {a.watch:.0f} s. Press the bumper, lift a wheel, cover a cliff sensor, press buttons...")
        skip = {"voltage_mv", "current_ma", "charge_mah", "temp_c", "cliff_left_signal", "cliff_fl_signal",
                "cliff_fr_signal", "cliff_right_signal", "wall_signal", "motor_left_ma", "motor_right_ma",
                "main_brush_ma", "side_brush_ma"} | {"lb_" + x for x in LB}
        prev, end = s, time.time() + a.watch
        while time.time() < end:
            s, _ = read(ser)
            if s:
                ch = {k: (prev[k], v) for k, v in s.items() if k not in skip and v != prev[k]}
                for k, (o, v) in ch.items():
                    print(f"  {time.strftime('%H:%M:%S')}  {k}: {o} -> {v}")
                big = [n for n in LB if abs(s['lb_' + n] - prev['lb_' + n]) > 100]
                if big:
                    print(f"  {time.strftime('%H:%M:%S')}  light bumper signal jump: {big}")
                prev = s
            time.sleep(0.1)
    ser.close()


if __name__ == "__main__":
    main()
