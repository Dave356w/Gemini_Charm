#!/bin/bash
set -e
cd "$(dirname "$0")"
exec .venv/bin/python - <<'PY'
import getpass, os, secrets, socket, subprocess, time
import relay, uvicorn
from fastapi.responses import HTMLResponse

env = {"PATH":os.environ["PATH"], "HOME":os.environ["HOME"]}
sock = socket.socket()
sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
sock.bind(("127.0.0.1", 8000))

subprocess.run(["adb","reverse","tcp:8000","tcp:8000"],
               env=env,check=True)

try:
    _acc = os.getenv("CHARM_DRIVE_ACCOUNT", "personal")
    _tok = os.path.expanduser(f"~/charm/secrets/drive_token_{_acc}.json")
    if os.path.exists(_tok):
        print(f"[sync] Syncing Google Drive ({_acc})...")
        subprocess.run(
            [__import__("sys").executable, os.path.expanduser("~/charm/drive_sync.py"), "--account", _acc, "--sync"],
            timeout=15,
            check=False,
        )
except Exception as _sync_err:
    print("[sync] Skipped Drive startup sync:", _sync_err)

_key_file = os.path.expanduser("~/charm/secrets/gemini_api_key")
if not relay.KEY and os.path.exists(_key_file):
    relay.KEY = open(_key_file, encoding="utf-8").read().strip()
relay.KEY = relay.KEY or getpass.getpass("Gemini API key: ").strip()
if not relay.KEY:
    raise SystemExit("Missing Gemini key")

relay.TOKEN = secrets.token_urlsafe(24)
ticket = secrets.token_urlsafe(24)
expires = time.monotonic()+90

@relay.app.get("/pair/{code}", include_in_schema=False)
async def pair(code: str):
    global ticket
    if not ticket or time.monotonic()>expires or code!=ticket:
        return HTMLResponse("Restart start.sh to pair again",403)
    ticket = None
    page = (relay.ROOT/"gemini_charm_simulator.html").read_text()
    page = page.replace("$('input').value.trim()", repr(relay.TOKEN))
    page = page.replace("required>", "hidden>")
    page = page.replace("<script>", """<style>
    main{padding:4px 0}header,#wave{display:none}
    section{padding:12px}p{max-height:65px;overflow:auto}
    h1,form,footer{margin:6px 0}form button{width:100%}
    </style><script>history.replaceState(null,'','/');""")
    page = page.replace("Enter the relay token printed in your terminal. Keep your Gemini API key on the relay.","Tap Connect to start.")
    return HTMLResponse(page,headers={"Cache-Control":"no-store","Referrer-Policy":"no-referrer"})

sock.listen()
subprocess.run(["adb","shell","am","start","-a",
 "android.intent.action.VIEW","-d",
 "http://localhost:8000/pair/"+ticket,"org.mozilla.firefox"],
 env=env,check=True,stdout=subprocess.DEVNULL)

uvicorn.run(relay.app,fd=sock.fileno(),
            access_log=False,ws_max_size=1500000)
PY
