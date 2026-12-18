import json
import os
import urllib.error
import urllib.request


def call_bridge(action: str, timeout: float = 15.0, **params) -> dict:
    url = (os.getenv("WORKSPACE_BRIDGE_URL") or "").strip()
    secret = (os.getenv("WORKSPACE_BRIDGE_SECRET") or "").strip()
    if not url or not secret:
        return {"error": "Workspace bridge not configured (missing WORKSPACE_BRIDGE_URL or WORKSPACE_BRIDGE_SECRET)."}

    payload = {"secret": secret, "action": action, **params}
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace").strip()
            return json.loads(raw) if raw else {"error": "Empty response from Workspace bridge"}
    except urllib.error.HTTPError as e:
        return {"error": f"HTTP {e.code}: {e.reason}"}
    except Exception as e:
        return {"error": str(e)}
