"""Feed a microphone shared by another computer into a loopback device on this Mac.

The remote mic is opened only while an app here records from that device. Nothing is stored.
Needs a loopback driver (for example BlackHole 16ch) and the sounddevice package.
"""
import argparse, ctypes, os, signal, struct, subprocess, sys, threading, time
def parse_args():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--host", required=True, help="user@address of the computer sharing its mic")
    p.add_argument("--identity", required=True, help="dedicated SSH private key")
    p.add_argument("--known-hosts", default="~/.ssh/known_hosts")
    p.add_argument("--device", default="BlackHole 16ch", help="loopback device not used for anything else")
    p.add_argument("mode", nargs="?", choices=("play", "check"))
    a = p.parse_args()
    if a.host.startswith("-"): p.error("--host is invalid")
    return a
def ssh_argv(a):
    return ["/usr/bin/ssh", "-F", "/dev/null", "-T", "-oBatchMode=yes", "-oStrictHostKeyChecking=yes", "-oConnectTimeout=5",
            "-oServerAliveInterval=4", "-oServerAliveCountMax=2", "-oIdentitiesOnly=yes",
            "-oUserKnownHostsFile=" + os.path.expanduser(a.known_hosts),
            "-i", os.path.expanduser(a.identity), a.host]
def load_frameworks():
    global CA, CF
    CA = ctypes.CDLL("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")
    CF = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    CF.CFStringGetCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32]
    CF.CFRelease.argtypes = [ctypes.c_void_p]
def fc(s): return struct.unpack(">I", s.encode())[0]
def prop(obj, sel, scope="glob"):
    a = (ctypes.c_uint32 * 3)(fc(sel), fc(scope), 0); n = ctypes.c_uint32(0)
    if CA.AudioObjectGetPropertyDataSize(ctypes.c_uint32(obj), a, 0, None, ctypes.byref(n)) or not n.value: return b""
    b = ctypes.create_string_buffer(n.value)
    if CA.AudioObjectGetPropertyData(ctypes.c_uint32(obj), a, 0, None, ctypes.byref(n), b): return b""
    return b.raw[:n.value]
def ints(b): return struct.unpack("=%dI" % (len(b) // 4), b)
def name(d):
    b = prop(d, "lnam")
    if len(b) != 8: return ""
    p = struct.unpack("=Q", b)[0]; s = ctypes.create_string_buffer(512)
    CF.CFStringGetCString(p, s, 512, 0x08000100); CF.CFRelease(p); return s.value.decode()
def device(): return next((d for d in ints(prop(1, "dev#")) if name(d) == DEV), None)
def in_use(d):
    return any(any(ints(prop(p, "piri"))) and d in ints(prop(p, "pdv#", "inpt")) for p in ints(prop(1, "prs#")))
def play():
    import sounddevice as sd
    idx, = [i for i, d in enumerate(sd.query_devices()) if d["name"] == DEV]
    ssh = subprocess.Popen(SSH, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, bufsize=0)
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(0))
    buf = bytearray(); lock = threading.Lock(); st = {"bytes": 0, "peak": 0, "primed": False}
    def cb(out, n, t, s):
        with lock:
            if not st["primed"] and len(buf) >= 2880: st["primed"] = True  # 30 ms cushion
            d = bytes(buf[:n * 2]) if st["primed"] else b""
            del buf[:len(d)]
            if len(d) < n * 2: st["primed"] = False
        d = d.ljust(n * 2, b"\0")
        out[:] = b"".join(d[i:i + 2] * 2 for i in range(0, n * 2, 2))
    try:
        with sd.RawOutputStream(device=idx, channels=2, samplerate=48000, dtype="int16", blocksize=480, latency="low", callback=cb):
            rest = b""
            while True:
                d = ssh.stdout.read(4096)
                if not d: break
                d = rest + d; k = len(d) // 2 * 2; rest = d[k:]; d = d[:k]
                st["bytes"] += k; st["peak"] = max(st["peak"], max(map(abs, struct.unpack("<%dh" % (k // 2), d)), default=0))
                with lock:
                    buf.extend(d)
                    if len(buf) > 9600: del buf[:len(buf) - 2880]  # bound delay to 100 ms
    finally:
        ssh.terminate(); print("stream ended", st["bytes"], "bytes, peak", st["peak"], flush=True)
def main():
    w = None; at = 0
    def quit_(*a):
        if w: w.terminate()
        sys.exit(0)
    signal.signal(signal.SIGTERM, quit_)
    while True:
        d = device(); want = d is not None and in_use(d)
        if w and (not want or w.poll() is not None):
            if w.poll() is None: w.terminate()
            w.wait(); w = None
        if want and not w and time.monotonic() - at > 1:
            at = time.monotonic(); w = subprocess.Popen([sys.executable, os.path.abspath(__file__)] + sys.argv[1:] + ["play"])
        time.sleep(0.25 if d is not None else 3)
if __name__ == "__main__":
    # The supervisor appends "play" to its own arguments, so it takes no explicit mode.
    args = parse_args()
    DEV, SSH = args.device, ssh_argv(args)
    load_frameworks()
    if args.mode == "play": play()
    elif args.mode == "check": d = device(); print(DEV, "present", d is not None, "in_use", d is not None and in_use(d))
    else: main()
