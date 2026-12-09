#!/usr/bin/env python3
"""teleop.py - drive the Roomba by hand from a phone browser (iPhone Safari works).

  python teleop.py --port socket://192.168.1.54:5000 --payload-kg 3.6
  then on the phone (same Wi-Fi) open  http://<this PC's IP>:8080

Tabs: DRIVE (joystick, speed, stop, re-arm, spin buttons, horn), SENSORS (every OI sensor,
live), MAP (path from the wheel encoders), EXTRAS (lights, sounds, dock, session stats).

ONE DRIVER AT A TIME: each open page has an id. Only the page that is touching the stick
controls the wheels; idle pages (an old tab) can't send "stop" over the top of it.
SAFETY (software here + the Roomba's own Safe mode):
  - driving page silent for 0.4 s (let go, app switched, Wi-Fi drop) -> wheels to 0
  - bumper hit -> forward cut at once (reverse and turning still allowed)
  - light bumpers see something close -> forward speed capped (slow zone)
  - cliff or wheel drop -> Roomba stops and leaves Safe mode; tap RE-ARM
  - sensor data older than 0.5 s -> wheels to 0
  - this program dies -> the phone bridge sends STOP after 1 s
  - hard cap 300 mm/s. Full mode (no cliff safety) is never used.
Logs every sensor cycle to runs/<time>_teleop_*.csv (roomba_drive.py report works on it).
"""
import argparse, csv, json, math, os, threading, time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

from roomba_drive import (Roomba, SimRoomba, Odom, ramp2, why_stopped, FIELDS,
                          ALL_SENSORS, SAFE_MAX_SPEED, G100_ALIAS)

DEADMAN_S = 0.4
LOOP_HZ = 20.0
DRIVE_HZ = 50.0
STALE_S = 0.5

state = {"l": 0.0, "r": 0.0, "t_cmd": 0.0, "owner": None, "rearm": False, "quit": False,
         "turn": None, "acts": []}
tele = {"ok": False, "msg": "starting"}
latest = {"s": None, "t": 0.0}
drv = {"cur": [0.0, 0.0], "note": ""}
clients = {}   # page id -> last seen
rx, rtt_rep = [], []
odom = Odom()
stats = {"t0": time.time(), "top_mm_s": 0, "peak_motor_ma": 0, "peak_batt_a": 0.0,
         "bumps": 0, "cliff_stops": 0, "charge0": None, "drive_s": 0.0}

# songs (OI 140): note numbers 31-127 (60 = middle C), duration in 1/64 s
SONGS = {
    0: [(67, 10), (60, 20)],                                   # horn
    1: [(84, 6), (88, 6), (91, 6), (96, 12)],                  # happy chirp
    2: [(60, 8), (64, 8), (67, 8), (72, 16), (67, 8), (72, 24)],  # charge!
    3: [(72, 12), (67, 12), (64, 12), (55, 30)],               # sad trombone
}


def raw(dev, b):
    if hasattr(dev, "ser"):
        dev.ser.write(bytes(b))


def load_songs(dev):
    for n, notes in SONGS.items():
        raw(dev, [140, n, len(notes)] + [x for nd in notes for x in nd])
        time.sleep(0.02)


def do_action(dev, q):
    what = q.get("do", [""])[0]
    if what == "song":
        n = int(q.get("n", ["0"])[0])
        if n in SONGS:
            raw(dev, [141, n])
            return f"playing sound {n}"
    elif what == "led":
        bits = int(q.get("bits", ["0"])[0]) & 0x0F       # 1 debris, 2 spot, 4 dock, 8 check robot
        color = max(0, min(255, int(q.get("color", ["0"])[0])))   # 0 green .. 255 red
        inten = max(0, min(255, int(q.get("i", ["255"])[0])))
        raw(dev, [139, bits, color, inten])
        return "lights set"
    elif what == "turn":
        deg = float(q.get("deg", ["90"])[0])
        state["turn"] = {"target": odom.th + math.radians(deg)}
        return f"turning {deg:+.0f} deg"
    elif what == "resetmap":
        odom.x = odom.y = odom.th = 0.0
        return "map reset"
    elif what == "dock":
        state["turn"] = None
        raw(dev, [143])     # seek dock: Roomba takes over, drops to Passive
        return "seeking dock (Roomba in control; tap RE-ARM to take back)"
    return "unknown action"


def driver(dev, a):
    """Fast path: wheel commands at 50 Hz, independent of the slow sensor round trip."""
    cur, last = [0.0, 0.0], time.time()
    while not state["quit"]:
        tick = time.time()
        dt = max(tick - last, 1e-3)
        last = tick
        s, age = latest["s"], tick - latest["t"]
        fresh = tick - state["t_cmd"] < DEADMAN_S and state["owner"] is not None
        tl, tr = (state["l"], state["r"]) if fresh else (0.0, 0.0)
        note = "" if fresh else "hold the stick to drive"
        # auto turn (spin buttons); any stick input cancels it
        tn = state["turn"]
        if tn is not None:
            if fresh and (abs(tl) + abs(tr) > 1):
                state["turn"] = None
            else:
                err = tn["target"] - odom.th
                if abs(err) < math.radians(2):
                    state["turn"] = None
                else:
                    sp = 120.0 if abs(err) > math.radians(20) else 50.0
                    sgn = 1 if err > 0 else -1
                    tl, tr = -sgn * sp, sgn * sp
                    note = f"turning... {math.degrees(err):+.0f} deg to go"
        if s is None or age > STALE_S:
            tl = tr = 0.0
            cur = [0.0, 0.0]
            note = "waiting for robot data"
        else:
            danger = (s["bump_wd"] & 0x0C) or s["cliff_l"] or s["cliff_fl"] or s["cliff_fr"] or s["cliff_r"]
            if s["oi_mode"] != 2 or danger:
                tl = tr = 0.0
                cur = [0.0, 0.0]
                state["turn"] = None
                note = ("Roomba not in Safe mode (docking/charger?)" if not danger else
                        "STOPPED: " + why_stopped(s)) + " -> tap RE-ARM"
            if s["bump_wd"] & 3:
                if cur[0] > 0 or cur[1] > 0:
                    cur = [min(cur[0], 0.0), min(cur[1], 0.0)]
                if tl > 0 and tr > 0:
                    tl, tr = 0.0, 0.0
                note = note or "BUMP - back up or turn"
            if s.get("light_bumper", 0) and tl > 0 and tr > 0:
                k = min(1.0, a.slow_speed / max(tl, tr))
                tl, tr = tl * k, tr * k
                note = note or "slow zone (something close ahead)"
        cur = [ramp2(cur[0], tl, a.accel * dt, a.decel * dt),
               ramp2(cur[1], tr, a.accel * dt, a.decel * dt)]
        try:
            dev.drive(cur[0], cur[1])
        except Exception as e:
            note = f"drive write failed: {e}"
        if abs(cur[0]) + abs(cur[1]) > 5:
            stats["drive_s"] += dt
        drv["cur"], drv["note"] = cur, note
        # queued one-shot actions (sounds, lights, dock) go out from this thread too
        while state["acts"]:
            q = state["acts"].pop(0)
            try:
                tele["act"] = do_action(dev, q)
            except Exception as e:
                tele["act"] = f"action failed: {e}"
        time.sleep(max(0.0, 1.0 / DRIVE_HZ - (time.time() - tick)))


def control(dev, a):
    """Slow path: read every sensor, log, publish telemetry. Never blocks the wheels."""
    os.makedirs("runs", exist_ok=True)
    name = f"{datetime.now():%Y%m%d_%H%M%S}_teleop_{a.label}_{a.payload_kg:g}kg"
    fh = open(os.path.join("runs", name + ".csv"), "w", newline="")
    wr = csv.DictWriter(fh, FIELDS, restval="")
    wr.writeheader()
    t0 = last = last_rep = time.time()
    fails, hist, prev_bump, prev_safe = 0, [], 0, True
    print(f"logging runs/{name}.csv", flush=True)
    threading.Thread(target=driver, args=(dev, a), daemon=True).start()
    try:
        while not state["quit"]:
            tick = time.time()
            if state["rearm"]:
                state["rearm"] = False
                try:
                    dev.start(safe=True)
                    load_songs(dev)
                    tele["act"] = "re-armed"
                except Exception as e:
                    tele["act"] = f"re-arm failed: {e}"
            s = dev.read_sensors()
            if s is None:
                fails += 1
                tele["ok"] = fails < 3
                why = getattr(dev, "last_reject", None)
                tele["msg"] = f"no data from robot ({fails})" + (f" - rejected frame: {why}" if why else "")
                if fails % 20 == 1:
                    print(f"read failed x{fails}; last reject: {why}", flush=True)
                continue
            fails = 0
            for long_, short in G100_ALIAS.items():   # simulator only gives the short names
                if long_ not in s and short in s:
                    s[long_] = s[short]
            for k in ALL_SENSORS:
                s.setdefault(k, 0)
            latest["s"], latest["t"] = s, time.time()
            dt = max(tick - last, 1e-3)
            last = tick
            sl, sr = odom.update(s["enc_l"], s["enc_r"])
            hist = (hist + [(dt, sl, sr)])[-3:]
            span = sum(h[0] for h in hist)
            v_l, v_r = sum(h[1] for h in hist) / span, sum(h[2] for h in hist) / span
            v = (v_l + v_r) / 2
            # session stats
            if stats["charge0"] is None:
                stats["charge0"] = s["charge_mah"]
            stats["top_mm_s"] = max(stats["top_mm_s"], round(abs(v)))
            stats["peak_motor_ma"] = max(stats["peak_motor_ma"], abs(s["mot_l_ma"]), abs(s["mot_r_ma"]))
            stats["peak_batt_a"] = max(stats["peak_batt_a"], round(-s["cur_ma"] / 1000, 2))
            b = s["bump_wd"] & 3
            if b and not prev_bump:
                stats["bumps"] += 1
            prev_bump = b
            safe_now = s["oi_mode"] == 2
            if prev_safe and not safe_now:
                stats["cliff_stops"] += 1
            prev_safe = safe_now
            cur = drv["cur"]
            row = {"t": round(tick - t0, 3),
                   "phase": "fwd" if (cur[0] > 0 and abs(cur[0] - cur[1]) < 2) else "drive",
                   "cmd_l": round(cur[0], 1), "cmd_r": round(cur[1], 1),
                   "v_l": round(v_l, 1), "v_r": round(v_r, 1),
                   "x_mm": round(odom.x, 1), "y_mm": round(odom.y, 1),
                   "th_deg": round(math.degrees(odom.th), 2), "dist_m": round(odom.dist / 1000, 4),
                   "volt_v": round(s["volt_mv"] / 1000, 3), "cur_a": round(-s["cur_ma"] / 1000, 3),
                   "temp_c": s["temp_c"], "charge_mah": s["charge_mah"],
                   "mot_l_ma": s["mot_l_ma"], "mot_r_ma": s["mot_r_ma"],
                   "bump": b, "payload_kg": a.payload_kg}
            for n in ALL_SENSORS:
                row["s_" + n] = s.get(n, "")
            wr.writerow(row)
            now = time.time()
            for k in [k for k, ts in clients.items() if now - ts > 3]:
                clients.pop(k, None)
            used = stats["charge0"] - s["charge_mah"]
            tele.update(ok=True, msg=drv["note"], v=round(v), vl=round(v_l), vr=round(v_r),
                        cmd=[round(cur[0]), round(cur[1])],
                        x=round(odom.x), y=round(odom.y), th=round(math.degrees(odom.th) % 360),
                        dist=round(odom.dist / 1000, 2), pages=len(clients),
                        s={k: s.get(k) for k in ALL_SENSORS},
                        st={"time_s": round(now - stats["t0"]), "drive_s": round(stats["drive_s"]),
                            "top_mm_s": stats["top_mm_s"], "peak_motor_ma": stats["peak_motor_ma"],
                            "peak_batt_a": stats["peak_batt_a"], "bumps": stats["bumps"],
                            "safety_stops": stats["cliff_stops"], "mah_used": used,
                            "runtime_left_min": round(60 * s["charge_mah"] / max(-s["cur_ma"], 150))})
            if tick - last_rep > 10:
                last_rep = tick
                g = sorted(b2 - a2 for a2, b2 in zip(rx, rx[1:]) if b2 - a2 < 2)
                if g:
                    print(f"phone cmds: {len(g)/10:.0f}/s, gap median {1000*g[len(g)//2]:.0f} ms, "
                          f"pages open {len(clients)}", flush=True)
                if rtt_rep:
                    r2 = sorted(rtt_rep)
                    print(f"phone round trip: median {r2[len(r2)//2]:.0f} ms, max {r2[-1]:.0f} ms", flush=True)
                rtt_rep.clear()
                rx.clear()
            time.sleep(max(0.0, 1.0 / LOOP_HZ - (time.time() - tick)))
    finally:
        state["quit"] = True
        time.sleep(0.1)
        try:
            dev.drive(0, 0)
        except Exception:
            pass
        dev.close()
        fh.close()
        print(f"stopped. log: runs/{name}.csv", flush=True)


PAGE = r"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no">
<meta name="apple-mobile-web-app-capable" content="yes"><title>Roomba drive</title>
<style>
html,body{margin:0;background:#111;color:#eee;font:14px -apple-system,system-ui,sans-serif;
 -webkit-user-select:none;user-select:none;-webkit-touch-callout:none}
#tabs{display:flex;position:sticky;top:0;background:#111;z-index:5}
#tabs button{flex:1;padding:10px 0;border:0;background:#222;color:#aaa;font-size:15px}
#tabs button.sel{background:#345;color:#fff}
.tab{display:none;padding:8px 10px}.tab.sel{display:block}
#msg{min-height:20px;font-weight:600;color:#fc6;padding:6px 10px 0}
#act{min-height:16px;color:#8cf;font-size:12px;padding:0 10px}
.g{display:grid;grid-template-columns:repeat(3,1fr);gap:4px;margin:6px 0}
.g div{background:#222;border-radius:6px;padding:4px 6px;font-size:12px}.g b{display:block;font-size:16px}
.on{background:#7a2a00!important}
#pad{position:relative;margin:6px auto;width:72vw;height:72vw;max-width:320px;max-height:320px;
 border-radius:50%;background:#1d2633;border:2px solid #345;touch-action:none}
#knob{position:absolute;width:30%;height:30%;border-radius:50%;background:#4a8cff;left:35%;top:35%;pointer-events:none}
.row{display:flex;gap:6px;margin:6px 0}.row button{flex:1;font-size:15px;padding:11px 4px;border:0;border-radius:8px;background:#333;color:#eee}
#stop{background:#c22;color:#fff;font-weight:700}#arm{background:#284;color:#fff}
input[type=range]{width:100%}
table{width:100%;border-collapse:collapse;font-size:13px}td{padding:3px 4px;border-bottom:1px solid #222}
td:last-child{text-align:right;font-variant-numeric:tabular-nums}
.bar{height:10px;background:#333;border-radius:3px;overflow:hidden}.bar i{display:block;height:100%;background:#4a8cff}
h3{margin:10px 0 4px;font-size:14px;color:#9bd}
canvas{width:100%;background:#0b0f14;border-radius:8px;touch-action:none}
</style></head><body>
<div id="tabs"><button class="sel" data-t="drive">Drive</button><button data-t="sens">Sensors</button>
<button data-t="map">Map</button><button data-t="extra">Extras</button></div>
<div id="msg">connecting...</div><div id="act"></div>

<div class="tab sel" id="drive">
<div class="g">
<div>speed<b id="v">-</b></div><div>battery<b id="b">-</b></div><div>draw<b id="a">-</b></div>
<div>motor L<b id="ml">-</b></div><div>motor R<b id="mr">-</b></div><div>link<b id="rt">-</b></div>
<div id="bp">bumper<b id="bu">-</b></div><div id="cp">cliffs<b id="cl">-</b></div><div id="lp">near<b id="lb">-</b></div>
</div>
<label>max speed <span id="spv">200</span> mm/s<input id="sp" type="range" min="50" max="300" step="10" value="200"></label>
<div id="pad"><div id="knob"></div></div>
<div class="row"><button id="stop">STOP</button><button id="arm">RE-ARM</button><button id="horn">HORN</button></div>
<div class="row"><button data-turn="90">&#8634; 90</button><button data-turn="180">&#8634; 180</button>
<button data-turn="-180">180 &#8635;</button><button data-turn="-90">90 &#8635;</button></div>
</div>

<div class="tab" id="sens">
<h3>Front obstacle sensors (light bumpers)</h3><div id="lbars"></div>
<h3>Floor / cliff sensors</h3><div id="cbars"></div>
<h3>Everything the Roomba reports</h3><table id="all"></table>
</div>

<div class="tab" id="map">
<canvas id="cv" width="600" height="600"></canvas>
<div class="g"><div>x<b id="mx">-</b></div><div>y<b id="my">-</b></div><div>heading<b id="mh">-</b></div></div>
<div class="row"><button id="mreset">Reset map</button><button id="mzoom">Zoom</button></div>
<div style="font-size:12px;color:#888">Drawn from wheel encoders (dead reckoning). Drifts a little over time; red dots = bumps.</div>
</div>

<div class="tab" id="extra">
<h3>Sounds</h3>
<div class="row"><button data-song="0">Horn</button><button data-song="1">Chirp</button>
<button data-song="2">Charge!</button><button data-song="3">Sad</button></div>
<h3>Lights</h3>
<label>power light colour (green &rarr; red)<input id="lc" type="range" min="0" max="255" value="0"></label>
<label>brightness<input id="li" type="range" min="0" max="255" value="255"></label>
<div class="row"><button class="ledb" data-b="1">Debris</button><button class="ledb" data-b="2">Spot</button>
<button class="ledb" data-b="4">Dock</button><button class="ledb" data-b="8">Check</button></div>
<h3>Go home</h3>
<div class="row"><button id="dock">Seek dock</button></div>
<h3>This session</h3><table id="st"></table>
</div>

<script>
const $=id=>document.getElementById(id),pad=$('pad'),knob=$('knob');
const ID=Math.random().toString(36).slice(2,10);
let x=0,y=0,active=false,maxs=200,busy=false,rtts=[],path=[],bumps=[],zoom=1,ledbits=0,last={};
document.querySelectorAll('#tabs button').forEach(b=>b.onclick=()=>{
 document.querySelectorAll('#tabs button,.tab').forEach(e=>e.classList.remove('sel'));
 b.classList.add('sel');$(b.dataset.t).classList.add('sel')});
$('sp').oninput=e=>{maxs=+e.target.value;$('spv').textContent=maxs};
function setFrom(e){const r=pad.getBoundingClientRect(),cx=r.left+r.width/2,cy=r.top+r.height/2,R=r.width/2;
 let dx=(e.clientX-cx)/R,dy=(cy-e.clientY)/R;const m=Math.hypot(dx,dy);if(m>1){dx/=m;dy/=m}x=dx;y=dy;
 knob.style.left=(35+dx*35)+'%';knob.style.top=(35-dy*35)+'%'}
pad.addEventListener('pointerdown',e=>{e.preventDefault();active=true;pad.setPointerCapture(e.pointerId);setFrom(e);send(true)});
pad.addEventListener('pointermove',e=>{if(active){setFrom(e);send()}});
function release(){if(!active)return;active=false;x=y=0;knob.style.left=knob.style.top='35%';send(true)}
pad.addEventListener('pointerup',release);pad.addEventListener('pointercancel',release);
$('stop').onclick=()=>{active=true;release();act('do=turn&deg=0')};
$('arm').onclick=()=>fetch('/rearm?id='+ID);
const act=q=>fetch('/act?id='+ID+'&'+q);
$('horn').onclick=()=>act('do=song&n=0');
document.querySelectorAll('[data-song]').forEach(b=>b.onclick=()=>act('do=song&n='+b.dataset.song));
document.querySelectorAll('[data-turn]').forEach(b=>b.onclick=()=>act('do=turn&deg='+b.dataset.turn));
function leds(){act('do=led&bits='+ledbits+'&color='+$('lc').value+'&i='+$('li').value)}
$('lc').onchange=leds;$('li').onchange=leds;
document.querySelectorAll('.ledb').forEach(b=>b.onclick=()=>{ledbits^=+b.dataset.b;b.classList.toggle('on');leds()});
$('dock').onclick=()=>{if(confirm('Let the Roomba drive itself back to its dock?'))act('do=dock')};
$('mreset').onclick=()=>{path=[];bumps=[];act('do=resetmap')};
$('mzoom').onclick=()=>{zoom=zoom>=4?1:zoom*2};
function wheels(){const fwd=y*maxs,turn=x*maxs*0.6;let l=fwd+turn,r=fwd-turn;
 const k=Math.max(1,Math.abs(l)/maxs,Math.abs(r)/maxs);return[l/k,r/k]}
const NAMES={bump_wheeldrop:'bumper / wheel drop bits',wall:'wall seen',cliff_left:'cliff L',cliff_front_left:'cliff FL',
 cliff_front_right:'cliff FR',cliff_right:'cliff R',virtual_wall:'virtual wall',overcurrents:'overcurrent bits',
 dirt_detect:'dirt detect',ir_omni:'IR omni',buttons:'buttons',distance_mm:'distance (mm)',angle_deg:'angle (deg)',
 charging_state:'charging state',voltage_mv:'voltage (mV)',current_ma:'current (mA)',temp_c:'battery temp (C)',
 charge_mah:'charge (mAh)',capacity_mah:'capacity (mAh)',wall_signal:'wall signal',cliff_left_signal:'cliff L signal',
 cliff_fl_signal:'cliff FL signal',cliff_fr_signal:'cliff FR signal',cliff_right_signal:'cliff R signal',
 charging_sources:'charging source',oi_mode:'OI mode (2 = safe)',song_number:'song',song_playing:'song playing',
 stream_packets:'stream packets',req_velocity:'req velocity',req_radius:'req radius',req_right_vel:'req right (mm/s)',
 req_left_vel:'req left (mm/s)',enc_left:'encoder L',enc_right:'encoder R',light_bumper:'light bumper bits',
 lb_left:'LB left',lb_front_left:'LB front-left',lb_center_left:'LB centre-left',lb_center_right:'LB centre-right',
 lb_front_right:'LB front-right',lb_right:'LB right',ir_left:'IR left',ir_right:'IR right',motor_left_ma:'wheel motor L (mA)',
 motor_right_ma:'wheel motor R (mA)',main_brush_ma:'main brush (mA)',side_brush_ma:'side brush (mA)',stasis:'stasis'};
function bars(el,items,max){el.innerHTML=items.map(([n,v])=>`<div style="display:flex;gap:6px;align-items:center;margin:2px 0">
 <span style="width:92px;font-size:12px">${n}</span><div class="bar" style="flex:1"><i style="width:${Math.min(100,100*v/max)}%"></i></div>
 <span style="width:44px;text-align:right;font-size:12px">${v}</span></div>`).join('')}
function draw(t){const c=$('cv'),g=c.getContext('2d'),W=c.width,H=c.height,sc=0.1*zoom;
 g.clearRect(0,0,W,H);g.strokeStyle='#223';g.lineWidth=1;
 for(let i=-10;i<=10;i++){const p=W/2+i*1000*sc;g.beginPath();g.moveTo(p,0);g.lineTo(p,H);g.stroke();g.beginPath();g.moveTo(0,H/2+i*1000*sc);g.lineTo(W,H/2+i*1000*sc);g.stroke()}
 const P=(px,py)=>[W/2+(px-t.x)*sc,H/2-(py-t.y)*sc];
 g.strokeStyle='#4a8cff';g.lineWidth=3;g.beginPath();path.forEach((p,i)=>{const[a,b]=P(p[0],p[1]);i?g.lineTo(a,b):g.moveTo(a,b)});g.stroke();
 g.fillStyle='#f44';bumps.forEach(p=>{const[a,b]=P(p[0],p[1]);g.beginPath();g.arc(a,b,6,0,7);g.fill()});
 const r=170*sc,th=t.th*Math.PI/180;g.fillStyle='#ddd';g.beginPath();g.arc(W/2,H/2,Math.max(r,8),0,7);g.fill();
 g.strokeStyle='#f80';g.lineWidth=4;g.beginPath();g.moveTo(W/2,H/2);g.lineTo(W/2+Math.cos(th)*Math.max(r,8)*1.6,H/2-Math.sin(th)*Math.max(r,8)*1.6);g.stroke()}
function show(t){$('msg').textContent=t.ok?(t.msg||'ready')+(t.pages>1?'  ('+t.pages+' pages open - close extras)':''):('NO ROBOT: '+t.msg);
 if(t.act)$('act').textContent=t.act;if(!t.ok||!t.s)return;const s=t.s;
 $('v').textContent=t.v+' mm/s';$('b').textContent=(s.voltage_mv/1000).toFixed(2)+'V '+Math.round(100*s.charge_mah/s.capacity_mah)+'%';
 $('a').textContent=(-s.current_ma/1000).toFixed(2)+' A';$('ml').textContent=s.motor_left_ma+' mA';$('mr').textContent=s.motor_right_ma+' mA';
 const bump=s.bump_wheeldrop&3,cl=[s.cliff_left,s.cliff_front_left,s.cliff_front_right,s.cliff_right],wd=s.bump_wheeldrop&12;
 $('bu').textContent=wd?'WHEEL UP':['ok','RIGHT','LEFT','BOTH'][bump];
 $('cl').textContent=cl.some(c=>c)?'CLIFF':Math.min(s.cliff_left_signal,s.cliff_fl_signal,s.cliff_fr_signal,s.cliff_right_signal);
 $('lb').textContent=s.light_bumper?'YES':'-';$('bp').className=(bump||wd)?'on':'';$('cp').className=cl.some(c=>c)?'on':'';$('lp').className=s.light_bumper?'on':'';
 if($('sens').classList.contains('sel')){
  bars($('lbars'),[['left',s.lb_left],['front-left',s.lb_front_left],['centre-L',s.lb_center_left],['centre-R',s.lb_center_right],['front-right',s.lb_front_right],['right',s.lb_right]],1500);
  bars($('cbars'),[['left',s.cliff_left_signal],['front-left',s.cliff_fl_signal],['front-right',s.cliff_fr_signal],['right',s.cliff_right_signal],['wall',s.wall_signal]],3000);
  $('all').innerHTML=Object.keys(s).map(k=>`<tr${last[k]!==undefined&&last[k]!==s[k]&&!/signal|_ma|mv|enc|lb_|charge|req|distance|angle/.test(k)?' class=on':''}><td>${NAMES[k]||k}</td><td>${s[k]}</td></tr>`).join('')}
 last=s;
 const lp=path[path.length-1];if(!lp||Math.hypot(lp[0]-t.x,lp[1]-t.y)>15){path.push([t.x,t.y]);if(path.length>4000)path.shift()}
 if(bump&&!(window._pb)){bumps.push([t.x,t.y])}window._pb=bump;
 if($('map').classList.contains('sel')){draw(t);$('mx').textContent=(t.x/1000).toFixed(2)+' m';$('my').textContent=(t.y/1000).toFixed(2)+' m';$('mh').textContent=t.th+'°'}
 if($('extra').classList.contains('sel')){const st=t.st;$('st').innerHTML=[
  ['time connected',Math.floor(st.time_s/60)+'m '+st.time_s%60+'s'],['time driving',st.drive_s+' s'],['distance',t.dist+' m'],
  ['top speed',st.top_mm_s+' mm/s'],['peak motor current',st.peak_motor_ma+' mA'],['peak battery draw',st.peak_batt_a+' A'],
  ['bumps',st.bumps],['safety stops (cliff/lift)',st.safety_stops],['battery used',st.mah_used+' mAh'],
  ['runtime left at this draw','~'+st.runtime_left_min+' min'],['battery temp',s.temp_c+' C'],
  ['charging',['not charging','reconditioning','full charging','trickle','waiting','fault'][s.charging_state]||s.charging_state]
 ].map(r=>`<tr><td>${r[0]}</td><td>${r[1]}</td></tr>`).join('')}}
function send(force){if(busy&&!force)return;busy=true;const[l,r]=active?wheels():[0,0];const t0=performance.now();
 const med=rtts.length?rtts.slice().sort((a,b)=>a-b)[rtts.length>>1]:0;
 fetch('/cmd?id='+ID+'&l='+l.toFixed(0)+'&r='+r.toFixed(0)+'&a='+(active?1:0)+'&rtt='+med.toFixed(0),{cache:'no-store'})
 .then(r=>r.json()).then(t=>{rtts.push(performance.now()-t0);if(rtts.length>20)rtts.shift();$('rt').textContent=med.toFixed(0)+' ms';show(t)})
 .catch(()=>{$('msg').textContent='LOST LINK TO PC'}).finally(()=>busy=false)}
setInterval(()=>send(),50);
document.addEventListener('visibilitychange',()=>{if(document.hidden)release()});
</script></body></html>"""


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"  # keep the phone's connection open

    def log_message(self, *a):
        pass

    def _send(self, body, ctype):
        b = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        cid = q.get("id", [None])[0]
        now = time.time()
        if cid:
            clients[cid] = now
        if u.path == "/cmd":
            try:
                l, r, act = float(q["l"][0]), float(q["r"][0]), q.get("a", ["0"])[0] == "1"
            except (KeyError, ValueError):
                l = r = 0.0
                act = False
            cap = SAFE_MAX_SPEED
            rx.append(now)
            try:
                rtt_rep.append(float(q.get("rtt", ["0"])[0]))
            except ValueError:
                pass
            owner = state["owner"]
            owner_live = owner is not None and now - state["t_cmd"] < DEADMAN_S
            if act:
                if not owner_live or owner == cid:   # take or keep control
                    state["owner"] = cid
                    state["l"], state["r"] = max(-cap, min(cap, l)), max(-cap, min(cap, r))
                    state["t_cmd"] = now
            elif cid == owner or owner is None:      # only the driving page can release
                state["l"] = state["r"] = 0.0
                state["owner"] = None
            self._send(json.dumps(tele), "application/json")
        elif u.path == "/rearm":
            state["rearm"] = True
            self._send("{}", "application/json")
        elif u.path == "/act":
            if q.get("do", [""])[0] == "turn" and float(q.get("deg", ["0"])[0]) == 0:
                state["turn"] = None
            else:
                state["acts"].append(q)
            self._send("{}", "application/json")
        else:
            self._send(PAGE, "text/html; charset=utf-8")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", default="socket://192.168.1.54:5000")
    p.add_argument("--baud", type=int, default=115200)
    p.add_argument("--sim", action="store_true")
    p.add_argument("--http-host", default="0.0.0.0")
    p.add_argument("--http-port", type=int, default=8080)
    p.add_argument("--accel", type=float, default=1000, help="mm/s^2 speed-up limit")
    p.add_argument("--decel", type=float, default=1500, help="mm/s^2 braking limit")
    p.add_argument("--slow-speed", type=float, default=100, help="forward cap near obstacles")
    p.add_argument("--payload-kg", type=float, default=0.0)
    p.add_argument("--label", default="drive")
    a = p.parse_args()
    dev = SimRoomba(a.payload_kg) if a.sim else Roomba(a.port, a.baud)
    if not a.sim:
        _lk, _w = threading.Lock(), dev.ser.write

        def _locked_write(b):
            with _lk:
                return _w(b)
        dev.ser.write = _locked_write
    dev.start(safe=True)
    load_songs(dev)
    th = threading.Thread(target=control, args=(dev, a), daemon=True)
    th.start()
    srv = ThreadingHTTPServer((a.http_host, a.http_port), H)
    srv.daemon_threads = True
    print(f"open http://<PC IP>:{a.http_port} on the phone. Ctrl-C here to quit.", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        state["quit"] = True
        th.join(timeout=2)


if __name__ == "__main__":
    main()
