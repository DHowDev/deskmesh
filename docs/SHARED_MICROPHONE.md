# Shared microphone

One audio interface stays plugged into one Linux computer. That computer can share a single input over SSH, and other computers see it as a microphone. Local input and playback on the sharing computer are not changed.

These are opt-in scripts. The installers and the UI do not set them up yet.

| Piece | Runs on | Needs |
|---|---|---|
| `scripts/mic-share-send.py` | Linux computer with the interface | PipeWire tools, `pactl`, OpenSSH server |
| `scripts/mic-share-receive-linux.py` | Linux receiver | PipeWire tools, `pactl`, OpenSSH client |
| `scripts/mic-share-receive-macos.py` | macOS receiver | a loopback driver such as BlackHole 16ch, Python with `sounddevice` |

## Set up the sharing computer

1. Copy `mic-share-send.py` to `~/.local/bin/`. Find the exact input name with `pactl list short sources`.
2. On each receiver, create a dedicated key: `ssh-keygen -t ed25519 -f ~/.ssh/id_ed25519_mic_share`. The service cannot type a passphrase, so the key has none; the restriction below limits what it can do.
3. Add each public key to `~/.ssh/authorized_keys` on the sharing computer, on one line:

   ```text
   restrict,from="RECEIVER_ADDRESS",command="/usr/bin/python3 /ABS/mic-share-send.py --source EXACT_SOURCE_NAME" ssh-ed25519 REDACTED_PUBLIC_KEY
   ```

The receivers require a known host key and never accept one automatically. Verify the sharing computer's host key and add it to `known_hosts` first.

## Linux receiver

Copy `mic-share-receive-linux.py` to `~/.local/bin/`, fill in `templates/systemd/mic-share-receive.service`, save it under `~/.config/systemd/user/`, then run `systemctl --user enable --now mic-share-receive`. Choose **Shared-Mic** in the app. The default input is not changed.

## macOS receiver

Install the loopback driver, copy `mic-share-receive-macos.py` to `~/.local/bin/`, fill in `templates/launchd/io.nous.lanmouse-suite.mic-share.plist` and load it with `launchctl bootstrap`. Choose the loopback device as the microphone. Use a loopback device that nothing else plays into, or that audio will be mixed into the mic.

## Behaviour

- The shared input is opened only while an app on a receiver is recording from it, and closes shortly after.
- Audio is raw 48 kHz mono over SSH, about 770 kbit/s. When a receiver falls behind, audio is dropped so delay does not build up.
- Audio is not written to disk.
- Every receiver allowed to use the same input hears the same thing. Use one input per receiver for separate microphones.
- If the named input is missing, sharing fails. It never falls back to another microphone.
