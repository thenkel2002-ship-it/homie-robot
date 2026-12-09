"""shuttle_test.py - 3x (5 in back, 5 in fwd), then spin 180 left + 180 right. Logs everything."""
import csv, math, os, struct, sys, time
from datetime import datetime
import serial

PORT = sys.argv[1] if len(sys.argv) > 1 else "COM5"
V, DIST_MM, SPIN_V = 100, 127, 100
MMC = math.pi * 72.0 / 508.8
BASE = 235.0
PK = [7, 9, 10, 11, 12, 35, 43, 44, 22, 23, 24, 25, 54, 55]
FMT = ">BBBBBBHHHhbHhh"
N = struct.calcsize(FMT)

s = serial.serial_for_url(PORT, 115200, timeout=0.3)
w = lambda a, b: (a - b + 32768) % 65536 - 32768


def q():
    s.reset_input_buffer()
    s.write(bytes([149, len(PK)] + PK))
    d = s.read(N)
    if len(d) != N:
        return None
    k = ["bw", "c1", "c2", "c3", "c4", "mode", "el", "er", "mv", "ma", "tc", "mah", "ml", "mr"]
    return dict(zip(k, struct.unpack(FMT, d)))


def drive(l, r):
    s.write(struct.pack(">Bhh", 145, int(r), int(l)))


for _ in range(3):
    s.write(bytes([128])); time.sleep(0.2); s.write(bytes([131])); time.sleep(0.3)
    st = q()
    if st and st["mode"] == 2:
        break
else:
    sys.exit("No answer / not in Safe mode. Press Clean and retry.")

os.makedirs("runs", exist_ok=True)
name = datetime.now().strftime("%Y%m%d_%H%M%S") + "_shuttle_spin"
rows, T0 = [], time.time()
prev = {"t": 0, "el": st["el"], "er": st["er"]}
abort = None


def sample(phase, cl, cr):
    global prev
    x = q()
    if x is None:
        return None
    t = time.time() - T0
    dt = max(t - prev["t"], 1e-3)
    dl, dr = w(x["el"], prev["el"]) * MMC, w(x["er"], prev["er"]) * MMC
    prev = {"t": t, "el": x["el"], "er": x["er"]}
    rows.append({"t": round(t, 3), "phase": phase, "cmd_l": cl, "cmd_r": cr,
                 "dl_mm": round(dl, 2), "dr_mm": round(dr, 2),
                 "v_l": round(dl / dt, 1), "v_r": round(dr / dt, 1),
                 "mot_l_ma": x["ml"], "mot_r_ma": x["mr"], "volt_v": x["mv"] / 1000,
                 "batt_a": round(-x["ma"] / 1000, 3), "temp_c": x["tc"], "charge_mah": x["mah"],
                 "bump": x["bw"] & 3, "wheeldrop": x["bw"] >> 2 & 3,
                 "cliff": x["c1"] | x["c2"] | x["c3"] | x["c4"], "mode": x["mode"]})
    return x


def segment(phase, l, r, done):
    """drive until done(sum_l, sum_r) or abort"""
    global abort
    sl = sr = 0.0
    t0 = time.time()
    drive(l, r)
    while True:
        x = sample(phase, l, r)
        if x is None:
            continue
        sl += rows[-1]["dl_mm"]; sr += rows[-1]["dr_mm"]
        if x["bw"] & 12 or rows[-1]["cliff"] or x["mode"] != 2:
            abort = "cliff/wheel drop/left safe mode"
        elif l > 0 and r > 0 and x["bw"] & 3:
            abort = "bump"
        elif time.time() - t0 > 6:
            abort = "timeout"
        if abort or done(sl, sr):
            break
        time.sleep(0.02)
    drive(0, 0)
    for _ in range(10):  # log the stop
        sample(phase + "_stop", 0, 0); time.sleep(0.03)
    return sl, sr


res = []
for _ in range(5):
    sample("idle", 0, 0); time.sleep(0.05)
try:
    for i in range(3):
        for ph, v in (("back", -V), ("fwd", V)):
            sl, sr = segment(f"{ph}{i+1}", v, v, lambda a, b: abs(a + b) / 2 >= DIST_MM)
            res.append((f"{ph} {i+1}", sl, sr))
            if abort: raise RuntimeError
    for ph, sgn in (("spinL", 1), ("spinR", -1)):
        sl, sr = segment(ph, -sgn * SPIN_V, sgn * SPIN_V,
                         lambda a, b: abs(b - a) / BASE >= math.pi)
        res.append((ph, sl, sr))
        if abort: raise RuntimeError
except RuntimeError:
    pass
finally:
    drive(0, 0); time.sleep(0.2); s.write(bytes([128])); s.close()

with open(f"runs/{name}.csv", "w", newline="") as f:
    wr = csv.DictWriter(f, rows[0].keys()); wr.writeheader(); wr.writerows(rows)

print("=== SEGMENTS ===")
for n, sl, sr in res:
    if n.startswith("spin"):
        print(f"{n:8} turned {math.degrees((sr - sl) / BASE):+7.1f} deg  (L {sl/25.4:+.1f} in, R {sr/25.4:+.1f} in)")
    else:
        print(f"{n:8} moved {(sl + sr) / 2 / 25.4:+5.2f} in  L {sl/25.4:+.2f} R {sr/25.4:+.2f}  "
              f"heading change {math.degrees((sr - sl) / BASE):+.1f} deg")
if abort:
    print("!! ABORTED:", abort)


def stats(sel):
    r = [x for x in rows if sel(x)]
    if not r: return None
    m = lambda k: sum(abs(x[k]) for x in r) / len(r)
    return {"n": len(r), "v_l": m("v_l"), "v_r": m("v_r"), "ml": m("mot_l_ma"), "mr": m("mot_r_ma"),
            "pk_l": max(abs(x["mot_l_ma"]) for x in r), "pk_r": max(abs(x["mot_r_ma"]) for x in r),
            "batt": sum(x["batt_a"] for x in r) / len(r), "volt": sum(x["volt_v"] for x in r) / len(r)}


idle = stats(lambda x: x["phase"] == "idle")
print("\n=== DRIVE STATS (moving rows only) ===")
for lab, sel in (("straight", lambda x: x["phase"][:3] in ("bac", "fwd") and "_stop" not in x["phase"] and abs(x["v_l"]) > 50),
                 ("spin", lambda x: x["phase"].startswith("spin") and "_stop" not in x["phase"] and abs(x["v_l"]) > 50)):
    S = stats(sel)
    if S:
        print(f"{lab:8} speed L {S['v_l']:.0f} / R {S['v_r']:.0f} mm/s (cmd {V})  motors avg L {S['ml']:.0f} / R {S['mr']:.0f} mA, "
              f"peak L {S['pk_l']} / R {S['pk_r']} mA  battery {S['batt']:.2f} A at {S['volt']:.2f} V")
print(f"idle     battery {idle['batt']:.2f} A at {idle['volt']:.2f} V")
print(f"sag under load: {idle['volt'] - min(x['volt_v'] for x in rows):.2f} V   charge {rows[0]['charge_mah']} -> {rows[-1]['charge_mah']} mAh   "
      f"temp {rows[0]['temp_c']} -> {rows[-1]['temp_c']} C   bumps {sum(1 for x in rows if x['bump'])}")
print(f"samples {len(rows)} over {rows[-1]['t']:.1f} s ({len(rows)/rows[-1]['t']:.0f} Hz)")

try:
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    t = [x["t"] for x in rows]
    fig, ax = plt.subplots(3, 1, figsize=(11, 9), sharex=True)
    ax[0].plot(t, [x["cmd_l"] for x in rows], "k--", lw=0.8, label="commanded L")
    ax[0].plot(t, [x["v_l"] for x in rows], label="left wheel"); ax[0].plot(t, [x["v_r"] for x in rows], label="right wheel")
    ax[0].set_ylabel("mm/s"); ax[0].legend(fontsize=8); ax[0].set_title("Wheel speed")
    ax[1].plot(t, [abs(x["mot_l_ma"]) for x in rows], label="left"); ax[1].plot(t, [abs(x["mot_r_ma"]) for x in rows], label="right")
    ax[1].set_ylabel("mA"); ax[1].legend(fontsize=8); ax[1].set_title("Wheel motor current")
    ax[2].plot(t, [x["volt_v"] for x in rows], color="tab:green"); ax[2].set_ylabel("V", color="tab:green")
    a2 = ax[2].twinx(); a2.plot(t, [x["batt_a"] for x in rows], color="tab:orange"); a2.set_ylabel("A", color="tab:orange")
    ax[2].set_title("Battery voltage / discharge"); ax[2].set_xlabel("seconds")
    fig.tight_layout(); fig.savefig(f"runs/{name}.png", dpi=100)
    print(f"chart: runs/{name}.png")
except Exception as e:
    print("no chart:", e)
print(f"log:   runs/{name}.csv")
