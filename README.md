# Gemini Charm · Chromebook build 01

Extract the folder under Linux files. Open Terminal there. No Android SDK or device changes are needed for this build.

## 1. Check the R1
Connect the R1 and share it with Linux in ChromeOS. Run `bash check.sh`. Roll up, roll down, press and release the side button, then press Ctrl+C. Note the input nodes, codes and values. The script only checks whether a key is set. Keep credentials and device identifiers private.

Separately check camera rotation, then put the R1 to sleep, unplug USB and wait three minutes. Wake it and tap an icon in KISS. Record whether touch works before choosing a launcher sleep strategy.

## 2. Test locally with headphones
Use Python 3.11 or newer. If the venv module is missing on Debian, install python3-venv first.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest -v
env -u GEMINI_API_KEY python relay.py
```

Open http://localhost:8000 in Chrome. Paste the printed relay token into the page and connect. Allow microphone access, then hold Space, say a short phrase and release. In Loopback you should hear yourself. The first permission dialog may require a second press. Try two turns and Sleep. Ctrl+C stops the server.

## 3. Try Gemini Live
In the same activated Bash terminal, enter the API key privately at the hidden prompt.

```bash
read -rsp 'Gemini API key: ' GEMINI_API_KEY
echo
export GEMINI_API_KEY
python relay.py
```

Reconnect with the new relay token. Voice goes to Google in this mode. Ask a short question and verify a spoken answer and a follow-up. The model names are configurable suggestions from guide v4. Availability depends on your account and SDK. If needed, stop the server and use `LIVE_MODEL=gemini-3.8-live python relay.py` or substitute an available Live audio model. Run `unset GEMINI_API_KEY` after stopping. Never enter this key in the simulator or on the R1.

## Protocol and limits
Use loopback localhost only. Native clients use Authorization Bearer with the relay token. Browser WebSockets offer subprotocols charm and bearer.TOKEN. Avoid logging handshake headers. No external hosting is configured.

* /ws sends ready with mode. Send JSON {"type":"activityStart"}, binary mono PCM16 LE 16 kHz (60 seconds max), then {"type":"activityEnd"}. Optional vision_jpeg with base64 data during a live turn. Receive binary PCM16 LE 24 kHz, optional you/charm text, empty_turn on no audio, then done. Send sleep to close. GoAway renewal is between turns within the same open socket.
* POST /capture takes the same raw PCM body and returns text with a configured key. Override CAPTURE_MODEL if needed. Transcripts are not persisted.
* GET /inbox reads local inbox.md cards separated by a line of three hyphens.

No APK, automatic Drive sync, persistent memory, search or Workspace tools yet. Camera input and capture are API-only. This is a single-user development build.
