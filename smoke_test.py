"""Smoke test run by GitHub Actions against the built exe: makes real Khmer voices."""
import json, sys, time, urllib.request
from pathlib import Path

TEXT = "\u179f\u17bd\u179f\u17d2\u178f\u17b8\u1794\u1784\u1794\u17d2\u17a2\u17bc\u1793\u17d4 \u17a0\u17b6\u1784 TK Shop \u1798\u17b6\u1793\u179b\u1780\u17cb\u17a2\u17c6\u1796\u17bc\u179b LED \u1793\u17b7\u1784\u1798\u17c9\u17c2\u178f\u17d2\u179a UNI-T\u17d4 \u1791\u17c6\u1793\u17b6\u1780\u17cb\u1791\u17c6\u1793\u1784 012 345 678\u17d4"
for _ in range(30):
    try:
        urllib.request.urlopen("http://127.0.0.1:5050/", timeout=2); break
    except Exception:
        time.sleep(1)
else:
    sys.exit("server did not start")
Path("samples").mkdir(exist_ok=True)
for v in ("female", "male"):
    req = urllib.request.Request("http://127.0.0.1:5050/api/tts",
        data=json.dumps({"text": TEXT, "voice": v}).encode(),
        headers={"Content-Type": "application/json"})
    d = json.load(urllib.request.urlopen(req, timeout=60))
    mp3 = urllib.request.urlopen("http://127.0.0.1:5050" + d["audio"]).read()
    srt = urllib.request.urlopen("http://127.0.0.1:5050" + d["srt"]).read()
    print(v, len(mp3), "bytes mp3,", len(srt), "bytes srt")
    assert len(mp3) > 5000, "audio too small"
    Path(f"samples/sample_{v}.mp3").write_bytes(mp3)
    Path(f"samples/sample_{v}.srt").write_bytes(srt)
print("OK")
