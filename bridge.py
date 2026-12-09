#!/usr/bin/env python3
"""bridge.py - run in Termux on the phone. Makes the Roomba's USB port reachable
over Wi-Fi as a TCP socket, so the PC can use --port socket://PHONE_IP:5000

  termux-usb -l                                   # shows e.g. /dev/bus/usb/001/002
  termux-usb -r -e "python bridge.py" /dev/bus/usb/001/002

SAFETY: if the PC goes quiet for 1 s (Wi-Fi drop, crash) or disconnects,
the bridge itself sends STOP (drive 0,0) to the Roomba.
"""
import os, socket, sys, threading, time, functools
_log = open(os.path.expanduser('~/bridge.log'), 'a')
_orig_print = print
def print(*a, **k):
    _orig_print(*a, flush=True)
    _log.write(time.strftime('%H:%M:%S ') + ' '.join(str(x) for x in a) + '\n'); _log.flush()
import usb1

PORT = int(os.environ.get("BRIDGE_PORT", "5000"))
WATCHDOG_S = 1.0
STOP = bytes([145, 0, 0, 0, 0])  # DRIVE_DIRECT 0 0

fd = int(sys.argv[-1])  # termux-usb appends the file descriptor
import inspect
_kw = {}
_params = inspect.signature(usb1.USBContext.__init__).parameters
for _name in ("with_device_discovery", "with_discovery"):
    if _name in _params:
        _kw[_name] = False
print("USBContext options:", _kw or "(none)", "| params:", list(_params))
ctx = usb1.USBContext(**_kw)
try:
    ctx.open()
except Exception as e:
    print("ctx.open:", e)
h = ctx.wrapSysDevice(fd)
dev = h.getDevice()
print(f"USB device {dev.getVendorID():04x}:{dev.getProductID():04x}")

# find the CDC data interface (bulk IN + bulk OUT)
ep_in = ep_out = data_if = comm_if = None
for cfg in dev:
    for iface in cfg:
        for s in iface:
            if s.getClass() == 2:
                comm_if = s.getNumber()
            eps = [e for e in s if e.getAttributes() & 3 == 2]  # bulk
            if len(eps) >= 2:
                data_if = s.getNumber()
                for e in eps:
                    if e.getAddress() & 0x80:
                        ep_in = e.getAddress()
                    else:
                        ep_out = e.getAddress()
if data_if is None:
    sys.exit("No bulk data interface found on this USB device")
try:
    h.setAutoDetachKernelDriver(True)
    print('auto-detach on')
except Exception as e:
    print('auto-detach not supported:', e)
for i in sorted({data_if, comm_if} - {None}):
    try:
        try:
            if h.kernelDriverActive(i):
                print('kernel driver active on', i, '-> detaching'); h.detachKernelDriver(i)
        except Exception as e:
            print('kernel check', i, e)
        h.claimInterface(i)
        print('claimed interface', i)
    except usb1.USBError as e:
        print("claim", i, e)
ci = comm_if if comm_if is not None else 0
try:  # 115200 8N1, then DTR+RTS on
    h.controlWrite(0x21, 0x20, 0, ci, (115200).to_bytes(4, "little") + bytes([0, 0, 8]))
    h.controlWrite(0x21, 0x22, 3, ci, b"")
except usb1.USBError as e:
    print("line setup skipped:", e)
print(f"bulk in {ep_in:#x} out {ep_out:#x}")

lock = threading.Lock()


def usb_write(b):
    with lock:
        h.bulkWrite(ep_out, b, timeout=500)


def serve(conn):
    conn.settimeout(WATCHDOG_S)
    alive = [True]
    last = [time.time()]

    def usb_to_tcp():
        while alive[0]:
            try:
                d = h.bulkRead(ep_in, 512, timeout=100)
                if d:
                    conn.sendall(d)
            except usb1.USBErrorTimeout:
                pass
            except Exception as e:
                print('USB read error:', repr(e))
                alive[0] = False

    threading.Thread(target=usb_to_tcp, daemon=True).start()
    try:
        while alive[0]:
            try:
                d = conn.recv(512)
            except socket.timeout:
                usb_write(STOP)  # PC silent too long
                print("watchdog: PC quiet, sent STOP")
                continue
            except OSError as e:
                print('PC connection dropped:', e)
                break
            if not d:
                break
            usb_write(d)
    finally:
        alive[0] = False
        try:
            usb_write(STOP)
        except Exception:
            pass
        conn.close()
        print("client gone, sent STOP")


srv = socket.socket()
srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
srv.bind(("0.0.0.0", PORT))
srv.listen(1)
print(f"Bridge ready on port {PORT}")
while True:
    c, addr = srv.accept()
    print("PC connected from", addr[0])
    try:
        serve(c)
    except Exception as e:
        print('serve error:', repr(e))
