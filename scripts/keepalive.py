"""Colab 实例保活：每 45 秒探测一次本地 KoboldCpp 服务，证明实例仍活跃。

nohup python /content/keepalive.py > /content/keepalive.log 2>&1 &
"""
import json
import time
import urllib.request

n = 0
while True:
    n += 1
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open("http://127.0.0.1:5001/sdapi/v1/sd-models", timeout=10) as r:
            d = json.load(r)
        print(f"{ts} alive#{n} model={d[0].get('model_name','?')}", flush=True)
    except Exception as e:
        print(f"{ts} alive#{n} (service probe: {type(e).__name__})", flush=True)
    time.sleep(45)
