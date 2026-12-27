"""Colab 单 T4 基准：文本编码器上 GPU（--sdclipdevice main）。

- 启动参数：--sdclipdevice main；不加 --sdoffloadcpu / --sdvramlimit（T4 16GB 装得下）
- 测试：512² 与 1024² 各 2 次请求（4 步、cfg 1.0），每次换新 prompt（避免缓存）
- 记录：server.log 里编码器设备/backend、每次耗时、请求期间显存峰值
"""
import json
import os
import re
import subprocess
import threading
import time
import urllib.request

W = "/content/flux"
os.makedirs(W, exist_ok=True)

KC_URL = ("https://github.com/LostRuins/koboldcpp/releases/download/"
          "v1.127.1/koboldcpp-linux-x64")
MODELS = [
    ("flux2vae.safetensors",
     "https://huggingface.co/koboldcpp/GGUFDumps/resolve/main/flux2vae.safetensors"),
    ("Qwen3-4B-Instruct-2507-Q4_K_S.gguf",
     "https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/resolve/main/"
     "Qwen3-4B-Instruct-2507-Q4_K_S.gguf"),
    ("flux-2-klein-4b-Q4_K_M.gguf",
     "https://huggingface.co/unsloth/FLUX.2-klein-4B-GGUF/resolve/main/"
     "flux-2-klein-4b-Q4_K_M.gguf"),
]
PORT = 5001
CLIP_DEVICE = "main"

PROMPTS = {
    512: [
        "a red fox sitting on a mossy rock in a forest, morning light, photorealistic",
        "a vintage blue bicycle leaning against a brick wall, warm sunset, photorealistic",
    ],
    1024: [
        "an astronaut standing on a rocky desert planet, cinematic wide shot, "
        "dramatic light, photorealistic",
        "a wooden sailboat on a calm lake at dawn, mist, mountains in the background, "
        "photorealistic",
    ],
}


def sh(cmd, timeout=3600):
    print(f"$ {cmd}", flush=True)
    t = time.time()
    p = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
    if p.stdout.strip():
        print(p.stdout.strip()[-500:], flush=True)
    if p.returncode != 0:
        print("ERR:", p.stderr.strip()[-300:], flush=True)
    print(f"  -> {time.time()-t:.1f}s rc={p.returncode}", flush=True)
    return p.returncode


def gpu_mem():
    p = subprocess.run(["nvidia-smi", "--query-gpu=index,memory.used",
                        "--format=csv,noheader,nounits"],
                       capture_output=True, text=True)
    out = {}
    for line in p.stdout.strip().splitlines():
        try:
            i, m = line.split(",")
            out[int(i.strip())] = int(m.strip())
        except Exception:
            pass
    return out


def gpu_snapshot():
    p = subprocess.run(["nvidia-smi", "--query-gpu=index,name,memory.used,memory.total",
                        "--format=csv,noheader"], capture_output=True, text=True)
    return p.stdout.strip()


def ready():
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"http://127.0.0.1:{PORT}/sdapi/v1/sd-models", timeout=8) as r:
            m = json.load(r)
        return m[0].get("model_name", "") if m else ""
    except Exception:
        return ""


def sample_peak(stop_evt, peaks):
    while not stop_evt.is_set():
        for i, m in gpu_mem().items():
            peaks[i] = max(peaks.get(i, 0), m)
        time.sleep(0.25)


def api(body, timeout=1800):
    req = urllib.request.Request(
        f"http://127.0.0.1:{PORT}/sdapi/v1/txt2img",
        data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    peaks = {}
    stop = threading.Event()
    th = threading.Thread(target=sample_peak, args=(stop, peaks), daemon=True)
    th.start()
    t = time.time()
    try:
        with opener.open(req, timeout=timeout) as r:
            d = json.load(r)
    finally:
        stop.set()
        th.join(timeout=3)
    dt = time.time() - t
    imgs = d.get("images", [])
    return dt, (len(imgs[0]) if imgs else 0), peaks


print("=== GPU 概览 ===", flush=True)
print(gpu_snapshot(), flush=True)
gpu_count = len(gpu_mem())
print(f"gpu_count = {gpu_count}", flush=True)

# ---------- 1) 下载运行时与模型 ----------
print("=== 下载 KoboldCpp 与 FLUX.2 klein ===", flush=True)
if not os.path.exists(f"{W}/koboldcpp"):
    sh(f"cd {W} && curl -sL --retry 3 -o koboldcpp '{KC_URL}'")
    sh(f"chmod +x {W}/koboldcpp")
for name, url in MODELS:
    p = f"{W}/{name}"
    if not os.path.exists(p) or os.path.getsize(p) < 1000:
        sh(f"cd {W} && curl -sL --retry 3 -o '{name}' '{url}'")
    print(f"{name} = {os.path.getsize(p)} B", flush=True)

# ---------- 2) 起服务（--sdclipdevice main，不加 offload/vramlimit） ----------
print("=== 启动 KoboldCpp（--sdclipdevice main）===", flush=True)
cmd = [f"{W}/koboldcpp",
       "--sdmodel", f"{W}/flux-2-klein-4b-Q4_K_M.gguf",
       "--sdllm", f"{W}/Qwen3-4B-Instruct-2507-Q4_K_S.gguf",
       "--sdvae", f"{W}/flux2vae.safetensors",
       "--sdflashattention", "--usecuda",
       "--sdclipdevice", CLIP_DEVICE,
       "--host", "0.0.0.0", "--port", str(PORT), "--threads", "4"]
with open(f"{W}/server.log", "wb") as lf:
    subprocess.Popen(cmd, cwd=W, stdout=lf, stderr=subprocess.STDOUT,
                     start_new_session=True)
t = time.time()
while time.time() - t < 900:
    time.sleep(10)
    if ready():
        break
load_s = time.time() - t
name = ready()
print(f"server = {name} (加载 {load_s:.0f}s)", flush=True)
if not name:
    print("SERVER_FAIL", flush=True)
    raise SystemExit(1)
print("启动后显存：", gpu_snapshot(), flush=True)

# ---------- 3) 从 server.log 抓编码器 backend ----------
log = open(f"{W}/server.log", "r", errors="ignore").read()
pat = re.compile(r"(sdclip|clip_?gpu|CUDA|backend|offload|vram|device|stable-diffusion)",
                 re.I)
hits = []
seen = set()
for ln in log.splitlines():
    s = ln.strip()
    if s and pat.search(s) and s not in seen:
        seen.add(s)
        hits.append(s[:300])
m = re.search(r"sdclipdevice\s*=\s*(-?\d+)", log)
clip_parsed = m.group(1) if m else None
print("=== server.log 关键行 ===", flush=True)
for h in hits[:60]:
    print("LOG|", h, flush=True)
print(f"clip_parsed_sdclipdevice={clip_parsed}", flush=True)

# ---------- 4) 基准：512² / 1024²，每次换新 prompt ----------
results = []
for size in (512, 1024):
    for k, pr in enumerate(PROMPTS[size]):
        dt, nbytes, peaks = api({"prompt": pr, "width": size, "height": size,
                                 "steps": 4, "cfg_scale": 1.0,
                                 "seed": 100 + k, "sampler_name": "Euler"})
        row = {"size": size, "run": k + 1, "sec": round(dt, 2),
               "img_b64_bytes": nbytes, "peak_vram_mib": peaks}
        results.append(row)
        print(f"BENCH {size}x{size} run{k+1}: {dt:.2f}s "
              f"peak_vram={peaks} img_b64={nbytes}B", flush=True)

summary = {
    "clip_device_arg": CLIP_DEVICE,
    "gpu_count": gpu_count,
    "load_s": round(load_s, 1),
    "clip_parsed_sdclipdevice": clip_parsed,
    "results": results,
    "server_log_hits": hits[:60],
}
with open(f"{W}/bench_colab.json", "w", encoding="utf-8") as f:
    json.dump(summary, f, ensure_ascii=False, indent=2)
print("BENCH_JSON " + json.dumps(summary, ensure_ascii=False), flush=True)
print("BENCH_DONE", flush=True)
