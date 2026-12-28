#!/usr/bin/env python3
"""Expose a microphone shared by another computer as a PipeWire source here.

The remote mic is opened only while an app here records from it. Nothing is stored.
"""
import argparse, fcntl, os, re, signal, subprocess, sys, threading, time
def parse_args():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--host", required=True, help="user@address of the computer sharing its mic")
    p.add_argument("--identity", required=True, help="dedicated SSH private key")
    p.add_argument("--known-hosts", default="~/.ssh/known_hosts")
    p.add_argument("--name", default="shared_mic", help="PipeWire source name")
    p.add_argument("--description", default="Shared-Mic", help="device label, no spaces")
    a = p.parse_args()
    if not re.match(r"^[A-Za-z0-9_-]+$", a.name): p.error("--name: letters, digits, _ and - only")
    if not re.match(r"^[A-Za-z0-9_.-]+$", a.description): p.error("--description: letters, digits, _ . - only")
    if a.host.startswith("-"): p.error("--host is invalid")
    return a
def ssh_argv(a, ctl):
    return ["ssh", "-T", "-oBatchMode=yes", "-oStrictHostKeyChecking=yes", "-oConnectTimeout=5",
            "-oServerAliveInterval=4", "-oServerAliveCountMax=2", "-oIdentitiesOnly=yes",
            "-oUserKnownHostsFile=" + os.path.expanduser(a.known_hosts),
            "-i", os.path.expanduser(a.identity), "-S", ctl]
CHUNK = 480  # 5 ms of mono s16 at 48 kHz
def out(*a): return subprocess.run(a, capture_output=True, text=True, timeout=10).stdout
def unload():
    for l in out("pactl", "list", "short", "modules").splitlines():
        if "sink_name=" + SRC in l.split(): subprocess.run(["pactl", "unload-module", l.split()[0]])
def in_use():
    idx = [l.split()[0] for l in out("pactl", "list", "short", "sources").splitlines() if l.split()[1] == SRC]
    if not idx: sys.exit("virtual source disappeared")
    return any(l.split()[1] == idx[0] for l in out("pactl", "list", "short", "source-outputs").splitlines())
class Worker:
    def __init__(self):
        self.ssh = subprocess.Popen(SSH + ["-oControlMaster=no", HOST], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, bufsize=0)
        self.play = subprocess.Popen(["pw-cat", "-p", "-a", "--rate", "48000", "--channels", "1", "--format", "s16",
            "--latency", "10ms", "--target", "0", "-P", "{ node.name=" + SRC + "_feed node.autoconnect=false }", "-"], stdin=subprocess.PIPE, bufsize=0)
        threading.Thread(target=self.pump, daemon=True).start()
        for _ in range(60):
            if subprocess.run(["pw-link", SRC + "_feed:output_MONO", SRC + ":input_MONO"], capture_output=True).returncode == 0: break
            time.sleep(0.05)
        else: print("could not link feed", flush=True)
    def pump(self):
        fd = self.play.stdin.fileno()
        fcntl.fcntl(fd, 1031, 4096)  # F_SETPIPE_SZ: small pipe keeps delay bounded
        os.set_blocking(fd, False); buf = b""
        while True:
            d = self.ssh.stdout.read(4096)
            if not d: break
            buf += d
            while len(buf) >= CHUNK:
                try: os.write(fd, buf[:CHUNK])
                except BlockingIOError: pass  # behind: drop instead of adding delay
                except OSError: return
                buf = buf[CHUNK:]
    def alive(self): return self.ssh.poll() is None and self.play.poll() is None
    def stop(self):
        for p in (self.ssh, self.play):
            p.terminate()
            try: p.wait(3)
            except subprocess.TimeoutExpired: p.kill(); p.wait()
def main():
    global SRC, DESC, CTL, SSH, HOST
    args = parse_args()
    SRC, DESC, HOST = args.name, args.description, args.host
    CTL = os.environ["XDG_RUNTIME_DIR"] + "/mic-share-" + SRC + ".ctl"
    SSH = ssh_argv(args, CTL)
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(0))
    unload(); master = worker = None; master_at = worker_at = 0
    try:
        subprocess.run(["pactl", "load-module", "module-null-sink", "media.class=Audio/Source/Virtual", "sink_name=" + SRC,
            "channels=1", "channel_map=mono", "rate=48000", "sink_properties=device.description=" + DESC], check=True, stdout=subprocess.DEVNULL)
        while True:
            now = time.monotonic()
            if (master is None or master.poll() is not None) and now - master_at > 5:
                if os.path.exists(CTL): os.unlink(CTL)
                master_at = now  # idle connection only; opens no mic
                master = subprocess.Popen(SSH + ["-M", "-N", HOST], stdin=subprocess.DEVNULL)
            want = in_use()
            if worker and (not want or not worker.alive()): worker.stop(); worker = None
            if want and not worker and now - worker_at > 1: worker_at = now; worker = Worker()
            time.sleep(0.25)
    finally:
        if worker: worker.stop()
        if master: master.terminate()
        unload()
if __name__ == "__main__":
    main()
