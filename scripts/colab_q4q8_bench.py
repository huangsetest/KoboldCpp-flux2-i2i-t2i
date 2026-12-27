"""Colab T4 对比 FLUX.2 klein 4B Q4 vs Q8（编码器同步换 Q4_K_S -> Q8_0）。

相同 3 个 prompt + 相同 seed，1024²，4 步 cfg 1.0 Euler。
不加 --sdoffloadcpu / --sdvramlimit；一旦检测到 OOM 立即记录并停止全部后续测试。
"""
import base64
import json
import os
import re
import subprocess
import threading
import time
import urllib.request

W = "/content/flux"
OUT = "/content/q4q8"
os.makedirs(OUT, exist_ok=True)
EXE = f"{W}/koboldcpp"
PORT = 5001
LOG = f"{W}/server.log"
OP = urllib.request.build_opener(urllib.request.ProxyHandler({}))

Q4_MODEL = "flux-2-klein-4b-Q4_K_M.gguf"
Q8_MODEL = "flux-2-klein-4b-Q8_0.gguf"
Q4_CLIP = "Qwen3-4B-Instruct-2507-Q4_K_S.gguf"
Q8_CLIP = "Qwen3-4B-Instruct-2507-Q8_0.gguf"
VAE = "flux2vae.safetensors"

URLS = {
    Q8_MODEL: "https://huggingface.co/unsloth/FLUX.2-klein-4B-GGUF/resolve/main/flux-2-klein-4b-Q8_0.gguf",
    Q8_CLIP: "https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/resolve/main/Qwen3-4B-Instruct-2507-Q8_0.gguf",
}

PROMPTS = [
    "a red fox sitting on a mossy rock in a forest, morning light, photorealistic",
    "a vintage blue bicycle leaning against a brick wall, warm sunset, photorealistic",
    "an astronaut standing on a rocky desert planet, cinematic wide shot, dramatic light, photorealistic",
]
SEEDS = [101, 202, 303]
WARM = "a quiet library with tall wooden shelves and warm lamps, photorealistic"

OOM_PAT = re.compile(r"out of memory|oom|CUDA error|failed to allocate|not enough|insufficient|bus error|aborted|killed", re.I)


def sh(cmd, timeout=3600):
    print(f"$ {cmd}", flush=True)
    t = time.time()
    p = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
    print(p.stdout.strip()[-400:], flush=True)
    if p.returncode != 0:
        print("ERR:", p.stderr.strip()[-300:], flush=True)
    print(f"  -> {time.time()-t:.1f}s rc={p.returncode}", flush=True)
    return p.returncode


def gpu_used():
    p = subprocess.run(["nvidia-smi", "--query-gpu=memory.used",
                        "--format=csv,noheader,nounits"], capture_output=True, text=True)
    try:
        return int(p.stdout.strip().splitlines()[0])
    except Exception:
        return 0


def ready():
    try:
        with OP.open(f"http://127.0.0.1:{PORT}/sdapi/v1/sd-models", timeout=4) as r:
            return bool(json.load(r))
    except Exception:
        return False


def kill_all():
    subprocess.run(["pkill", "-9", "-f", "-i", "[k]oboldcpp"], capture_output=True)
    time.sleep(3)


def start(model, clip):
    cmd = [EXE,
           "--sdmodel", f"{W}/{model}",
           "--sdllm", f"{W}/{clip}",
           "--sdvae", f"{W}/{VAE}",
           "--sdflashattention", "--usecuda", "--sdclipdevice", "main",
           "--host", "127.0.0.1", "--port", str(PORT), "--threads", "4"]
    print("CMD:", " ".join(cmd), flush=True)
    open(f"{OUT}/cmd_{model.split('-')[-1].split('.')[0]}.txt", "w").write(" ".join(cmd))
    with open(LOG, "wb") as lf:
        p = subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT, start_new_session=True)
    t0 = time.time()
    while time.time() - t0 < 240:
        time.sleep(2)
        if ready():
            return True, round(time.time() - t0, 1), p.pid
        if p.poll() is not None:
            return False, round(time.time() - t0, 1), p.pid
    return False, round(time.time() - t0, 1), p.pid


def call(prompt, size, seed):
    body = {"prompt": prompt, "width": size, "height": size, "steps": 4,
            "cfg_scale": 1.0, "seed": seed, "sampler_name": "Euler"}
    req = urllib.request.Request(
        f"http://127.0.0.1:{PORT}/sdapi/v1/txt2img",
        data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    peaks = [gpu_used()]
    stop = threading.Event()

    def sample():
        while not stop.is_set():
            peaks.append(gpu_used())
            time.sleep(0.15)

    th = threading.Thread(target=sample, daemon=True)
    th.start()
    t = time.time()
    try:
        d = json.load(OP.open(req, timeout=600))
    finally:
        stop.set()
        th.join(timeout=2)
    imgs = d.get("images", [])
    return {"sec": round(time.time() - t, 2), "peak_mib": max(peaks),
            "imgs": len(imgs), "b64": imgs[0] if imgs else ""}


def log_tail(n=25):
    if not os.path.isfile(LOG):
        return []
    txt = open(LOG, "r", errors="ignore").read()
    return [ln.strip()[:220] for ln in txt.splitlines() if ln.strip()][-n:]


def oom_check(tag=""):
    lines = log_tail(120)
    hits = [ln for ln in lines if OOM_PAT.search(ln)]
    if hits:
        print(f"!!! OOM_DETECTED {tag}:", flush=True)
        for h in hits[-8:]:
            print("  LOG|", h, flush=True)
        return hits[-8:]
    return []


report = {"gpu": "Tesla T4", "size": 1024, "steps": 4, "cfg": 1.0,
          "seeds": SEEDS, "prompts": PROMPTS, "offloadcpu": False, "vramlimit": 0,
          "groups": {}}
oom = False

# 1) 下载 Q8 模型（如缺失）
print("=== 确认/下载 Q8 模型 ===", flush=True)
for name, url in URLS.items():
    p = f"{W}/{name}"
    if not os.path.isfile(p) or os.path.getsize(p) < 1_000_000:
        rc = sh(f"cd {W} && curl -sL --retry 3 -o '{name}' '{url}'")
        if rc != 0:
            print("DOWNLOAD_FAIL", name, flush=True)
            report["download_error"] = name
            oom = True
    print(f"{name} = {os.path.getsize(p) if os.path.isfile(p) else -1} B", flush=True)

for tag, model, clip in [("Q4", Q4_MODEL, Q4_CLIP), ("Q8", Q8_MODEL, Q8_CLIP)]:
    if oom:
        break
    print(f"\n=== GROUP {tag} ===", flush=True)
    kill_all()
    idle = gpu_used()
    ok, load_s, pid = start(model, clip)
    row = {"model": model, "clip": clip, "idle_vram_mib": idle,
           "load_s": load_s, "pid": pid, "ready": ok}
    if not ok:
        hits = oom_check(tag + "_start")
        row["error"] = "server_not_ready"
        row["oom_hits"] = hits
        row["log"] = log_tail()
        report["groups"][tag] = row
        with open(f"{OUT}/report.json", "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        if hits:
            oom = True
            report["stopped_reason"] = "OOM"
        break
    try:
        row["startup_vram_mib"] = gpu_used()
        # 预热（不计入）
        call(WARM, 512, seed=0)
        rows = []
        for i, (pr, sd) in enumerate(zip(PROMPTS, SEEDS)):
            r = call(pr, 1024, sd)
            b64 = r.pop("b64")
            if b64:
                path = f"{OUT}/{tag}_{i+1}.png"
                with open(path, "wb") as f:
                    f.write(base64.b64decode(b64))
                r["file"] = path
            rows.append(r)
            print(f"  {tag} p{i+1} seed={sd}: {r['sec']}s peak={r['peak_mib']}MiB imgs={r['imgs']}", flush=True)
            hits = oom_check(f"{tag}_p{i+1}")
            if hits:
                row["oom_hits"] = hits
                oom = True
                report["stopped_reason"] = "OOM"
                break
        row["runs"] = rows
        if rows:
            row["avg_sec"] = round(sum(x["sec"] for x in rows) / len(rows), 2)
            row["max_peak_mib"] = max(x["peak_mib"] for x in rows)
        row["log"] = log_tail(40)
    except Exception as e:
        row["error"] = f"{type(e).__name__}: {e}"
        row["oom_hits"] = oom_check(tag + "_exception")
        if row["oom_hits"]:
            oom = True
            report["stopped_reason"] = "OOM"
    report["groups"][tag] = row
    with open(f"{OUT}/report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

kill_all()
print("STOPPED_REASON:", report.get("stopped_reason", "NORMAL"), flush=True)
print("Q4Q8_DONE", flush=True)
