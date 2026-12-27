import json, sys, urllib.request, urllib.error
from pathlib import Path

CLI_DIR = Path.home() / "AppData" / "Roaming" / "com.vercel.cli" / "Data"
tok = json.loads((CLI_DIR / "auth.json").read_text(encoding="utf-8"))["token"]
team = json.loads((CLI_DIR / "config.json").read_text(encoding="utf-8")).get("currentTeam", "")
PROJECT_ID = "prj_GZp5ExcOlEs0Ph4maLII79CmqJ10"

def get(path):
    req = urllib.request.Request("https://api.vercel.com" + path,
                                 headers={"Authorization": f"Bearer {tok}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())

deps = get(f"/v6/deployments?teamId={team}&projectId={PROJECT_ID}&limit=3")["deployments"]
dep = deps[0]
did = dep["id"]

# 1) Événements bruts
try:
    ev = get(f"/v2/deployments/{did}/events?teamId={team}&direction=forward&follow=0&limit=200")
    print("events bruts:", json.dumps(ev, ensure_ascii=False)[:2000])
except urllib.error.HTTPError as e:
    print("events HTTP", e.code, e.read().decode()[:400])

# 2) Alias error (parfois stocke le message)
print("\n--- alias error ---")
print(json.dumps(dep.get("aliasError") or {}, ensure_ascii=False)[:500])
print("\n--- errorMessage / lambdas ---")
print("errorMessage:", dep.get("errorMessage"))
