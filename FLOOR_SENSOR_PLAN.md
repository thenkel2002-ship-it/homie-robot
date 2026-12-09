# Floor sensor plan: let the robot drive on dark rugs without losing stair protection

Written 2026-12-06. Nothing is bought or built yet.

## 1. The problem, in one paragraph
The Roomba's four cliff sensors shine infrared light at the floor and measure how much bounces back.
Hardwood and vinyl read about **2000**. Your dark rug reads **13 to 450**, which is what a stair edge looks like,
so the Roomba's own Safe mode stops the wheels and drops out of Safe mode. In the 8 lb apartment test this
happened **12 times**. Software alone can't fix it: the infrared reading on a dark rug and over a real drop look the same.

## 2. The fix
Add two small **laser distance sensors** (time-of-flight) at the front, pointing down. Instead of measuring
brightness, they measure **how far away the floor is**:

| Floor | Infrared cliff sensor (Roomba) | Laser distance sensor (new) |
|---|---|---|
| Hardwood / vinyl | ~2000 (ok) | ~75 mm (ok) |
| Dark rug | 13-450 (**false cliff**) | ~65-70 mm (ok, rug pile is a bit higher) |
| Top of a stair | very low (cliff) | 250 mm or more (**real cliff**) |

The laser sensor reads dark surfaces fine at this short range, so it can tell a dark rug from a drop.

## 3. Parts (about $30-40 total)
| Qty | Part | Why | Approx. price |
|---|---|---|---|
| 2 | **VL53L1X** time-of-flight breakout board, with a STEMMA QT / Qwiic connector (Adafruit 3967 or Pololu 3415; generic GY-VL53L1X boards also work) | One under the front-left, one under the front-right, same coverage as the Roomba's front cliff sensors | $12-15 each |
| 2 | STEMMA QT / Qwiic cable, 20-30 cm (or JST-SH to female jumper wires) | Sensor to Pi, no soldering | $1-2 each |
| 2 | Female-to-female jumper wires (extra) | XSHUT lines (lets both sensors share one bus) | from a $5 pack |
| 1 | Small bracket material: 3D print, or a thin aluminium angle / ABS strip and 2 small bolts or 3M VHB tape | Holds each sensor above the bumper, looking down past its front edge | ~$5 |
| — | Raspberry Pi 5 (already planned) | Reads the sensors over I2C right on the robot, with no Wi-Fi delay | already on the list |

Alternative if the VL53L1X is out of stock: **VL6180X** (very accurate at 0-100 mm, reports "out of range"
over a drop, which also counts as a cliff). The VL53L1X is the better default.

## 4. Where to mount them
- **Position:** on top of the bumper, near the front-left and front-right corners (above where the Roomba's
  own front cliff sensors are), set back so **nothing sticks out past the bumper**. If the sensor stuck out,
  it would hit walls before the bumper did.
- **Angle:** tilted forward about 15-20 degrees from straight down, so the laser spot lands about
  **3-5 cm ahead of the bumper**. The robot sees a drop before the bumper, caster or wheels reach it.
- **Height:** the floor should be **6-10 cm** from the sensor (the VL53L1X is poor below about 4 cm).
  Bumper height on the 960 puts it right in that range.
- **Bumper movement:** the bumper moves a few mm when it hits something. That's fine; it changes
  the reading by a few mm, far below the cliff threshold.
- **Keep clear:** do not cover the Roomba's own cliff sensors, the bumper's travel, or the wheel wells.
  Do not touch the exposed camera board or ribbon cable.

## 5. Wiring (Pi 5, no soldering with STEMMA QT boards)
Both sensors share the Pi's I2C bus. They start at the same address (0x29), so at power-up the code holds one
in reset with its XSHUT pin, gives the other a new address (0x30), then wakes the first.

| Sensor pin | Pi 5 pin |
|---|---|
| VIN (both) | 3.3 V, pin 1 |
| GND (both) | GND, pin 6 |
| SDA (both) | GPIO 2 / SDA, pin 3 |
| SCL (both) | GPIO 3 / SCL, pin 5 |
| XSHUT, left sensor | GPIO 17, pin 11 |
| XSHUT, right sensor | GPIO 27, pin 13 |

- Keep the I2C cables under about 50 cm, and twist SDA/SCL with GND if you make your own.
- 3.3 V only. The breakouts take 3.3-5 V, but feeding 3.3 V keeps the I2C lines at the Pi's safe level.
- Enable I2C on the Pi: `sudo raspi-config` → Interface Options → I2C. Check with `i2cdetect -y 1`
  (should show 0x29 and 0x30 once the code has set the addresses).

## 6. Software (I write this; it runs on the Pi, on the robot)
1. **Sensor reader:** both sensors at about 50 readings a second (20 ms timing budget), short-distance mode,
   narrowed field of view so the spot is small. Library: `adafruit-circuitpython-vl53l1x` (pip).
2. **Floor calibration at start-up:** on flat floor, average a few seconds of readings to get the normal floor
   distance (about 75 mm).
3. **Cliff rule:** a reading more than **25 mm farther than normal**, or "no target / out of range",
   on **2 readings in a row** = real drop → **stop immediately** (no ramp), then allow reverse only.
   A dark rug reads *closer* (the pile is higher), so it never trips this.
4. **Health rule:** if either sensor stops answering, or its data is older than 60 ms, the robot drops
   back to the Roomba's normal Safe mode (rugs become fake cliffs again, but stairs are still safe).
5. **Rug mode (the part that needs your OK, see section 8):** the Roomba's own cliff stop only goes away in
   its **Full mode**, which also turns off its wheel-drop stop. So in rug mode the Pi software takes over
   **all** of these, checked every cycle on the robot itself (no Wi-Fi in the loop):
   - laser sensors say drop → stop
   - wheel-drop bits set (a wheel hanging) → stop
   - Roomba infrared cliff says cliff **and** laser says normal floor → treat as dark rug, keep going,
     but cap speed at **150 mm/s**
   - laser sensor unhealthy, or Pi program stops → back to Safe mode / bridge STOP
   - speed cap 300 mm/s stays; bump stop stays
6. **Reaction distance check:** at 200 mm/s, worst case about 60 ms to notice + about 15 mm to brake
   (1500 mm/s^2) = about **27 mm**. The laser spot is 3-5 cm ahead of the bumper, and the wheels are about
   10 cm further back, so there's roughly 10 cm of margin.

## 7. Test plan (in order, each one only after the last passes)
1. **Bench, robot off the floor:** read both sensors; check the readings on hardwood, vinyl, the dark rug,
   a transition strip, and held over a step edge.
2. **Calibration check:** confirm the normal floor value is steady (±5 mm) and the rug reads closer, not farther.
3. **Safe mode, approach a step slowly (100 mm/s), hand ready:** both systems are active. Confirm the
   laser sensors trip at least as early as the Roomba's own cliff sensors. No rug mode yet.
4. **Rug mode on the dark rug, 100 mm/s:** it should drive across without stopping.
5. **Rug mode, approach a real step at 100 mm/s, then 150, with you right there and a hand ready:**
   it must stop with the laser spot over the edge and the wheels still on the floor.
6. **Rug mode, lift a wheel by hand:** it must stop (wheel-drop check).
7. **Pull a sensor cable while driving slowly:** it must fall back to Safe mode.
8. Only then: normal driving around the apartment.

## 8. Decision needed from you (before step 4 of the test plan)
The build rules say **not to bypass the Roomba's own protections**. Rug mode replaces the Roomba's infrared
cliff stop and wheel-drop stop with the laser sensors + Pi software (section 6.5). That's safer for stairs
than infrared on dark floors, but it is a bypass, and if the Pi software or sensors fail in a way the health
checks miss, nothing else stops it at a stair. Until you say yes, the robot stays in Safe mode and the
laser sensors only *add* protection (they can stop it; they can't let it go past an infrared cliff alarm).

## 9. When
Order the sensors with the Pi 5 so they arrive together. Steps 1-3 of the test plan can be done the day the
Pi is running. Arms, screen and voice come after driving is solid.
