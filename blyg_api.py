#!/usr/bin/env python3
"""Tiny Blygger Studio REST client. Usage: blyg_api.py GET /path [json-body]
Base URL = config "site" + "/api". Token: $BLYG_TOKEN, else BLYG_TOKEN= in config "env_file".
A Studio manual token with draft read/write (+ publish if you want /publish) is enough; never the owner password."""
import json, os, sys, urllib.request, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
_CANDIDATES = [os.environ.get("BLYG_CONFIG"), os.path.join(HERE, "config.json"),
               os.path.expanduser("~/.config/logseq-blyg/config.json")]
CFG = json.load(open(next(p for p in _CANDIDATES if p and os.path.exists(p))))
BASE = CFG["site"].rstrip("/") + "/api"
UA = CFG.get("user_agent", "logseq-blyg/0.1 (+https://github.com/Haml3t/logseq-blyg)")  # Cloudflare 403s urllib's default UA


def _token():
    t = os.environ.get("BLYG_TOKEN")
    if t:
        return t
    envf = os.path.expanduser(CFG.get("env_file", "~/.env"))
    return [l.split("=", 1)[1].strip() for l in open(envf) if l.startswith("BLYG_TOKEN=")][0]


def call(method, path, body=None):
    url = path if path.startswith("http") else BASE + path
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": "Bearer " + _token(), "Accept": "application/json", "User-Agent": UA,
        **({"Content-Type": "application/json"} if data else {})})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read(); ct = r.headers.get("content-type", "")
            return r.status, (json.loads(raw) if "json" in ct else raw.decode(errors="replace"))
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")[:500]


if __name__ == "__main__":
    m, p = sys.argv[1], sys.argv[2]
    b = json.loads(sys.argv[3]) if len(sys.argv) > 3 else None
    st, out = call(m, p, b)
    print(st); print(json.dumps(out, indent=1)[:6000] if not isinstance(out, str) else out[:6000])
