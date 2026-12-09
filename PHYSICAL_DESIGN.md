# Homie physical design, draft 1

Written 2026-12-07. First draft for Thomas to mark up. Nothing is bought or built.
Shape and sizes match the 3D sim (bot_sim/sim.html), so the sim and the real robot stay the same robot.

## 1. The shape (bottom to top, heights from the floor)

| Zone | Height | Size | What's inside |
|---|---|---|---|
| Roomba 960 base | 0 - 9 cm | 35 cm round | wheels, bumper, cliff sensors, Roomba battery |
| Base plate | 9 - 10 cm | 30 cm round, 6 mm plywood or ABS | bolted to the Roomba's top-cover screw holes on standoffs |
| Lower body ("skirt") | 10 - 42 cm | tapers 29 cm to 23 cm wide | **all the heavy stuff**: small Pi, power board, buck converters, fuses, kill switch, (extra battery if we add one) |
| Waist (coil spring look) | 42 - 59 cm | 9 cm wide | just the mast and the cable bundle. The spring is decoration around the mast |
| Torso | 59 - 95 cm | 30 wide x 36 tall x 22 deep | big Pi, servo board, servo power, speaker behind the chest grille, 2 shoulder servos |
| Neck + head | 95 - 122 cm | head 27 x 19 x 20 | 7" screen (face), camera, mic, head-turn servo underneath |

Total about **122 cm (4 ft)**. Arms hang from the top corners of the torso, about 39 cm long.

## 2a. Thomas's answers (2026-12-07)
- **Has a 3D printer.** Shells, arms, head and brackets get printed.
- **No pole.** Thomas thinks a pole is too wobbly. He wants the cone to run all the way up to the torso.
  → Section 2b replaces section 2.
- **Face: undecided.** It could be the 7" Pi screen, or an old Android phone. The phone could also run
  the bot commands, the way the Fold 7 bridge did. The head gets a front opening that fits either.
- **Sim look is the baseline.** The open question is how to mount the body to the Roomba (section 2c).

## 2b. Cone body instead of a pole (current plan)
- The skirt becomes one **tall cone from the base plate to the torso**, about 10-59 cm. It's 29 cm wide at the
  bottom and about 18 cm at the top. The coil-spring waist is dropped, or printed on as a decorative band.
- **Why it's steadier:** stiffness grows with width cubed. Even in plastic, a 20 cm cone with 2.5 mm walls is
  roughly 50 times stiffer than a steel 1/2" EMT pipe, so it won't sway like a pole would. Tipping depends on where the weight sits, not the shape. Keep the cone thin
  (2-3 mm walls) and the heavy parts low.
- **How it's printed:** most printer beds are too small for one 29 cm piece. Print it as 3-4 stacked rings,
  each about 12 cm tall, with lips that overlap and screw together. Each ring can split into halves if
  your bed is small.
- **Inside:** 3 vertical **threaded rods (1/4-20)** or thin aluminium tubes run from the base plate to
  the torso floor. They form a tripod that carries the load, so the plastic is only the skin. A printed shelf
  ring every ~12 cm holds the small Pi, the power board and the bucks. Wires run up the middle.
- A **rear hatch** in the bottom ring gives access to the Clean button, the USB port and the electronics.

## 2c. Mounting to the Roomba (needs photos and measurements first)
Options, best first:
1. **Bin-bay insert + top screws.** The dust bin is gone, so its bay at the back is an empty socket that
   already latches. A printed block slides in where the bin went and latches like the bin did. That's
   a strong rear anchor with no drilling. The front of the base plate screws into the holes the silver
   top cover used.
2. **Top-cover screw holes only,** with standoffs. Simple, but it puts all the load on a few small screws.
3. **Clamp ring:** a printed ring that hooks under the Roomba's body edge (not the bumper) all around.
   No screws, but harder to get tight.
All options: nothing pressed on the camera board/ribbon, bumper free to move, Clean button reachable,
battery door underneath still opens. Nothing gets drilled into the Roomba until we both agree.

**Needed from Thomas:** top-down photo with the cover off and a tape measure in the shot; photo of the
empty bin bay; underside photo; your printer's bed size.

## 2d. From Thomas's top photos (2026-12-07)
- About **13.5-14 in across** (35 cm). Front is toward the dock.
- **Front edge:** the raised round IR receiver ("puck") sits on top, then the iRobot plate, then the LED row and
  the 3 buttons (Clean in the middle). The square recess with the cone is in the middle of the deck.
  Micro-USB cable comes out at the rear right.
- **Front half of the outer rim is the bumper** (it ends at the split lines on each side, about level with the
  middle of the robot). It moves. Nothing may be screwed to it or rest on it.
- **Screw bosses:** a ring of about 18 near the outer rim and about 8 more on the inner deck. These held the top cover.
- No printer until Christmas. Mockup base plate is **1/4" plywood** for now.

**Mount plan (mockup):** a 12 in plywood disc that **floats** about 3/4 in above the Roomba on
4-6 spacers, screwed into fixed bosses only (rear outer rim + inner deck). It needs a cut-out over the buttons/LEDs,
must stay behind the IR puck, and must leave room around the USB plug. The disc can overhang the bumper
as long as it never touches it and doesn't stick out past it.
Hardware: the screw size the top cover used (bring one to the store), longer versions of it, and nylon spacers.
**Bumper test:** press the bumper in and watch which bosses move with it. Use only the ones that stay still.
**Still needed:** underside photo (where the wheels and caster sit, for balance) and the rear where the bin went.

## 2e. From the underside and bin photos (2026-12-07)
- **Wheels:** the drive-wheel axle sits at about the **center** of the robot (maybe a hair toward the back;
  photo estimate). The **front caster** is about **5.5 in in front of center**. The bin is at the back.
  → Nothing holds up the back half. **Rule: the robot's balance point must sit 1 in or more in front of
  center.** Mount the body plate's center about 1 in forward of the Roomba's center, and put heavy parts
  in the front half. With the balance point about 1 in forward at about 14 in high, it would take about
  3 times our maximum acceleration to rock it back. Measure the real balance point on the mockup.
- **Battery door** is underneath, in front of the brushes, so it isn't affected by anything on top.
- **Bin bay:** an empty pocket across the back, about 11 in wide. **The bin is the mount for electronics,
  not for the body.** Its latch is fine for a box but too weak to carry a 4 ft body. The body bolts to the top.
- **No-printer trick:** gut the real bin (filter, flap, fan seal) and use it as the **electronics box**
  for the small Pi + buck converter. It already latches in, sits low, has vent openings, and pops out
  for service. Light parts only, because it's behind the axle. Still to measure: the inside of the bin
  (a Pi 5 with its cooler is about 3.4 x 2.2 x 1.3 in).

## 2g. Decision (Thomas, 2026-12-07): EVERYTHING 3D PRINTED
No plywood, no aluminium, no acrylic. Replaces the plywood mockup in 2d and the threaded rods in 2b.
- **Base plate:** printed in 2-4 pie sections (a 12 in disc is bigger than most print beds), joined with
  overlapping lap joints + bolts, with **ribs underneath** for stiffness (a ribbed plate ~5 mm skin + 15 mm ribs
  is far stiffer than a flat one). Floats on printed standoffs into the fixed screw holes (2d/2f).
- **Cone:** printed rings with **internal vertical ribs** that carry the load, so no rods. Rods only come back if
  the finished body wobbles.
- **Material:** PETG or ASA for structural parts. PLA slowly sags under constant load and warms up in a sunny
  room. PLA is fine for the head shell and decorations.
- **Only non-printed bits:** screws, brass heat-set inserts (melted into the plastic so bolts don't strip it),
  and the electronics.
- **Before Christmas:** I design the parts as files (OpenSCAD/STL), ready to print the day the printer arrives.
  Needs: the paper rubbing (hole positions), the inside size of the bin, and **which printer** (bed size
  decides how the plate and rings get split).

## 2h. Cooling fan (Thomas has one)
- **Technidyne MD-92BMS-12R**: 92 mm square fan, 12 V DC, 0.16 A (about 2 W), 2-wire (no speed sensing).
  Mounting holes are 82.5 mm apart (standard for 92 mm fans). Thomas already spliced a toggle switch into it.
- **Mount:** in the bottom cone ring, pulling air in low. Vents near the top of the cone/torso let it out
  (chimney effect past the Pis and converters). A printed grille goes over it. It needs a 92 mm square seat
  with 4 screw bosses on the 82.5 mm pattern.
- **Power:** not straight off the Roomba battery (14.4 V nominal, up to ~16.8 V charged = too much).
  Use a small 12 V buck converter, and a MOSFET board the Pi switches on only when warm (e.g. Pi over 60 C).
  Keeping it off when it isn't needed keeps it quiet for the mic. The toggle can stay as a manual override.

## 2i. Mount idea (Thomas, 2026-12-07): bottom ring = a copy of the top cover. Replaces the posts + plate in 2g.
- The lowest printed piece copies the **shape of the silver top cover** Thomas popped off. Underneath, it has the cover's exact
  screw holes, clips and clearances. On top, it's flat, forming a deck. It screws down **from the top** while it's still open, using all
  the cover's screw holes (not just 6-8), so the load spreads over every one of them.
- The cone rings then **snap together (to line up) and screw together (for strength)**, built up ring by ring. Wires and
  electronics go in as each ring goes on. Disassembly is the same in reverse.
- **Why it's good:** copying the original cover automatically gets the bumper clearance, the Clean button/LED/IR puck openings
  and the USB gap right. And the **cover itself is the measuring template**: photograph its underside flat, with a tape
  measure in the shot. No tracing the Roomba.
- **To watch:** the cover is about 13.5 in across, wider than most print beds (about 8.5-10 in), so it prints in 2-4 pieces
  that lock together. Keep a hatch over the Clean button and USB. Place the cone about 1 in forward on the deck (balance rule).
  Snaps alone loosen over time; the screws carry the load.

## 2f. From the angled top photos (2026-12-07)
- The square recess in the middle holds the **Roomba's own navigation camera** (it looks up). We don't use
  iRobot's navigation, so covering it is fine. Just leave an air gap and don't press on it.
- The **bumper's top lip covers the front half of the outer rim**, so the outer-rim screw holes you can use
  are only on the **back half** (about 16 of them). On the front half, use the **inner-deck holes**
  (the ring of about 10 around the camera and buttons).
- The **micro-USB port is on the top rim, rear right**. Its cable plugs straight down from above. Use a
  **right-angle micro-USB cable** so it fits under the floating plate (3/4 in gap), or notch the plate there.
- The bin is back in. Its handle tab sticks out at the rear, so the plate must leave room to pull the bin.

## 2. The skeleton (first idea, replaced by 2b)
- **Mast:** one straight tube from the base plate to the neck, about 1 m long. Everything clamps to it.
  Suggestion: **1/2" EMT**. You have it, it's cheap and stiff, it's about 0.45 kg per metre, and set-screw
  couplings and 2-hole straps make solid, removable joints. 3/4" EMT is stiffer if the top wobbles.
  Wires run inside it. Ream the cut ends so they don't cut the insulation.
- **Mast foot:** an EMT connector or a floor flange through the middle of the base plate, braced with
  3-4 small corner brackets. Most of the bending load lands here, so make it the strongest joint on the robot.
- **Shells:** light skins over the skeleton, for looks only, never load-bearing. First version: foam board
  or thin PVC sheet, to check sizes cheaply. Later: 3D printed or vacuum-formed panels.
- **Base plate mounting:** standoffs into the screw holes the silver top cover used. Leave at least 1 cm
  of air over the **exposed camera board and ribbon cable** and don't press on them.

## 3. Rules the base sets (Roomba limits)
1. **Nothing sticks out past the bumper** below about 45 cm. The bumper must be the first thing that touches
   a wall, or bumps won't be detected. The skirt stays narrower than the Roomba (29 cm vs 35 cm).
2. **The bumper must move freely.** Leave 5 mm or more between the bumper and anything fixed.
3. **Keep these clear:** cliff sensors and wheel wells underneath, the light-bumper windows on the
   bumper front, the IR receiver on the front top (it sees the dock and the virtual walls).
4. **Keep the Clean button reachable** (it wakes the Roomba). Cut a hatch or a finger hole in the base
   plate over it.
5. **Keep the micro-USB port reachable** (rear right, under the trim), with a short cable to the small Pi.
6. **Keep the battery door underneath openable.**
7. **Center of gravity in front of the wheel axle.** A Roomba stands on 3 points: 2 drive wheels plus
   a front caster. Nothing holds up the back. If the robot's weight sits behind the wheel axle, it rocks
   back onto its rear edge when it speeds up or backs up. So the heavy parts go in the **front half** of
   the skirt. **Measure this first:** the distance from the wheel axle to the center of the Roomba.

## 4. Weight budget (keep the added total at or under 3.5 kg, about 8 lb, which is the payload already tested)

| Part | Where | Est. weight |
|---|---|---|
| Base plate + standoffs | 9 cm | 0.45 kg |
| Mast (1 m 1/2" EMT) + foot | center | 0.55 kg |
| Small Pi, power board, bucks, fuses, kill switch, wiring | skirt, low | 0.45 kg |
| Skirt shell | 10-42 cm | 0.35 kg |
| Torso shell + frame | 59-95 cm | 0.45 kg |
| Big Pi, servo board, speaker + amp | torso | 0.30 kg |
| 4 arm servos + 2 arms (printed/foam, hollow) | torso top | 0.55 kg |
| Head: 7" screen, camera, mic, shell, head servo | 95-122 cm | 0.55 kg |
| **Total added** | | **about 3.65 kg (8 lb)** |

A bigger replacement battery stays inside the Roomba and adds nothing up top. A separate battery
pack would add about 0.5-1 kg, and it would go in the front of the skirt.

**Rule of thumb:** each gram in the head counts about 4 times as much against tipping as a gram in the skirt.
Keep the head and arms as light as possible.

## 5. Arms (from the sim)
- 2 joints per arm: **shoulder** (swings forward and back, -45 to 170 degrees) and **elbow** (bends 0 to 135 degrees).
  Head turn is the 5th servo. Total: 5 servos, all on the PCA9685 board in the torso.
- Shoulder servos: metal gear, 20 kg-cm class (DS3218 or similar). MG996R barely covers it, so go stronger.
- Elbow servos: MG996R. Mount them **in the shoulder** and drive the elbow with a pushrod, so the
  heavy servo isn't hanging at the end of the arm.
- Arms: hollow and light. A printed shell, or a foam core with a thin skin. Hands are simple shapes, no fingers.
- Arms reach past the bumper when raised. **Gestures only while stopped.** The software already keeps
  gestures out of driving.

## 6. Head
- Raspberry Pi Touch Display 2 (7") as the face, set in the head front.
- Camera (Pi Camera Module 3) centered above the screen. Mic on top of the head, away from the speaker.
- Head turns ±80 degrees on a small lazy-susan bearing, so the servo turns the head but doesn't carry its weight.
  Leave a cable loop. No slip ring needed.

## 7. Problems to solve before building
1. **Emergency stop.** If the small Pi dies, the Roomba keeps doing its last drive command.
   Cutting power to the Pis does **not** stop the wheels.
   - Plan A: a big red mushroom button on the back of the torso, wired to the small Pi. It sends stop
     and drops the Roomba to Passive mode. Fast, but it only works while the Pi is alive.
   - The small Pi also gets a software watchdog: if its own drive loop stalls, it stops the wheels.
   - A true hardware stop that works even with the Pi dead means touching the Roomba's power side,
     which is your call (handoff rule). Decide this together with the battery tap.
2. **Things at torso height.** The bumper sits at 0-9 cm. A table edge or a counter at 75 cm would
   hit the torso while the bumper passes underneath, and shove or tip the robot.
   Fix: 1-2 forward-facing VL53L1X laser sensors on the chest (same parts as the floor sensors, $15 each),
   so it slows and stops before contact.
3. **Wobble.** A 1 m mast on a small base sways when the robot stops quickly. Stiff mast, solid foot,
   light head. The software already ramps speed. Measure the wobble with the IMU later if needed.

## 8. Build order
1. Measure the Roomba: wheel axle and caster positions, screw-hole pattern, Clean button and USB port spots.
2. Cardboard/foam-board mockup at full size on the Roomba, weighted to the budget above.
   Drive it on blocks first, then slowly on the floor, all with your yes.
3. Base plate + mast + skirt for real. Move the small Pi and power inside.
4. Torso frame + servo board + one arm. Gesture test.
5. Head with screen. Then the second arm, shells and paint.
