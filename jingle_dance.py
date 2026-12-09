"""jingle_dance.py - Jingle Bells chorus with a small in-place dance. Stops on cliff/wheel drop."""
import serial, struct, sys, time

s = serial.serial_for_url(sys.argv[1] if len(sys.argv) > 1 else "COM5", 115200, timeout=0.3)


def mode():
    s.reset_input_buffer(); s.write(bytes([149, 6, 7, 9, 10, 11, 12, 35])); return s.read(6)


for _ in range(3):
    s.write(bytes([128])); time.sleep(0.2); s.write(bytes([131])); time.sleep(0.3)
    d = mode()
    if len(d) == 6 and d[5] == 2:
        break
else:
    sys.exit("no answer - press Clean")

E, G, C, D, F = 76, 79, 72, 74, 77
a = [(E,16),(E,16),(E,32),(E,16),(E,16),(E,32),(E,16),(G,16),(C,24),(D,8),(E,64)]
b = [(F,16),(F,16),(F,24),(F,8),(F,16),(E,16),(E,16),(E,8),(E,8),(E,16),(D,16),(D,16),(E,16),(D,32),(G,32)]
for n, sg in ((0, a), (1, b)):
    s.write(bytes([140, n, len(sg)] + [x for p in sg for x in p])); time.sleep(0.05)
stop = False


def mv(l, r, t):
    global stop
    if stop:
        return
    s.write(struct.pack(">Bhh", 145, r, l)); end = time.time() + t
    while time.time() < end:
        d = mode()
        if len(d) == 6 and (d[0] & 12 or any(d[1:5]) or d[5] != 2):
            s.write(struct.pack(">Bhh", 145, 0, 0)); stop = True; print("safety stop"); return
        time.sleep(0.03)


W = 0.25
try:
    s.write(bytes([141, 0]))
    for _ in range(2):
        mv(-150, 150, W); mv(150, -150, W); mv(-150, 150, W); mv(150, -150, W)
    mv(120, 120, W); mv(-120, -120, W); mv(200, -200, 0.9); mv(-200, 200, 0.9)
    mv(0, 0, 0.1)
    s.write(bytes([141, 1]))
    for _ in range(3):
        mv(-200, 200, 0.15); mv(200, -200, 0.15)
    mv(120, 120, W); mv(-120, -120, W); mv(120, 120, W); mv(-120, -120, W)
    mv(-250, 250, 0.75); mv(250, -250, 0.75)
finally:
    s.write(struct.pack(">Bhh", 145, 0, 0)); time.sleep(0.3); s.write(bytes([128])); s.close()
print("done" if not stop else "stopped early")
