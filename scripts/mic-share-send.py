#!/usr/bin/env python3
"""SSH forced command: stream one named PipeWire source to stdout.

Output is raw s16le mono 48 kHz. Anything the client asked to run is ignored,
and a missing source is an error, never a fallback to another microphone.
"""
import argparse
import os
import subprocess
import sys


def source_names(listing):
    return [line.split("\t")[1] for line in listing.splitlines() if line.count("\t") >= 1]


def record_argv(source):
    return ["pw-record", "-a", "--rate", "48000", "--channels", "1", "--format", "s16",
            "--latency", "10ms", "--target", source, "-P",
            "{ node.name=mic-share-send node.dont-fallback=true node.dont-reconnect=true node.dont-move=true }", "-"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, help="exact name from: pactl list short sources")
    args = parser.parse_args()
    os.environ.setdefault("XDG_RUNTIME_DIR", "/run/user/%d" % os.getuid())
    listing = subprocess.run(["pactl", "list", "short", "sources"], stdout=subprocess.PIPE,
                             universal_newlines=True, timeout=10, check=True).stdout
    if args.source not in source_names(listing):
        print("shared microphone is not available", file=sys.stderr)
        return 1
    null = os.open(os.devnull, os.O_RDONLY)
    os.dup2(null, 0)
    argv = record_argv(args.source)
    os.execvp(argv[0], argv)


if __name__ == "__main__":
    raise SystemExit(main())
