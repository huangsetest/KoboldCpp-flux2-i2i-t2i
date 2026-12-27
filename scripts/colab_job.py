"""Colab 端一键任务：下载运行时与模型 → 起 KoboldCpp(FLUX.2 klein) → 跑 skill 的 gen.py 出图。

在 Colab 上：cd /content && nohup python colab_job.py > /content/job.log 2>&1 &
"""
import json
import os
import subprocess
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


def sh(cmd, timeout=3600):
    print(f"$ {cmd}", flush=True)
    t0 = time.time()
    try:
        p = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
        rc, out, err = p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired:
        rc, out, err = 124, "", "timeout"
    if out and out.strip():
        print(out.strip()[-600:], flush=True)
    if rc != 0 and err:
        print("ERR:", err.strip()[-300:], flush=True)
    print(f"  -> {time.time() - t0:.1f}s rc={rc}", flush=True)
    return rc


# 1) KoboldCpp 二进制（本身就是 ELF 可执行文件，不是压缩包）
if not os.path.exists(f"{W}/koboldcpp"):
    sh(f"cd {W} && curl -sL --retry 3 -o koboldcpp '{KC_URL}'")
    sh(f"chmod +x {W}/koboldcpp")
print("koboldcpp:", os.path.getsize(f"{W}/koboldcpp"), "B", flush=True)

# 2) 模型
for name, url in MODELS:
    p = f"{W}/{name}"
    if not os.path.exists(p) or os.path.getsize(p) < 1000:
        sh(f"cd {W} && curl -sL --retry 3 -o '{name}' '{url}'")
    print(f"{name} = {os.path.getsize(p)} B", flush=True)


# 3) 起服务
def ready():
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open("http://127.0.0.1:5001/sdapi/v1/sd-models", timeout=5) as r:
            m = json.load(r)
        return m[0].get("model_name", "") if m else ""
    except Exception:
        return ""


if not ready():
    cmd = [f"{W}/koboldcpp",
           "--sdmodel", f"{W}/flux-2-klein-4b-Q4_K_M.gguf",
           "--sdllm", f"{W}/Qwen3-4B-Instruct-2507-Q4_K_S.gguf",
           "--sdvae", f"{W}/flux2vae.safetensors",
           "--sdflashattention", "--usecuda",
           "--sdclipdevice", "main",   # 文本编码器上 GPU（默认 CPU 时每次请求多 ~120s）
           "--host", "0.0.0.0", "--port", "5001", "--threads", "4"]
    with open(f"{W}/server.log", "wb") as lf:
        subprocess.Popen(cmd, cwd=W, stdout=lf, stderr=subprocess.STDOUT,
                         start_new_session=True)
    t0 = time.time()
    while time.time() - t0 < 600:
        time.sleep(10)
        if ready():
            break
name = ready()
print(f"server = {name} (加载 {time.time() - t0:.0f}s)", flush=True)
if not name:
    print("SERVER_FAIL", flush=True)
    raise SystemExit(1)

sh("nvidia-smi --query-gpu=name,memory.used,memory.total --format=csv,noheader")

# 4) 跑 skill 的 gen.py（零配置：/content/prompt.json + /content/input/ → /content/output/）
t0 = time.time()
p = subprocess.run(["python", "/content/gen.py"], capture_output=True, text=True,
                   timeout=900, cwd="/content")
print("gen stdout:", p.stdout.strip(), flush=True)
if p.returncode != 0:
    print("gen stderr:", p.stderr.strip()[-500:], flush=True)
print(f"GEN_TIME {time.time() - t0:.1f}s", flush=True)
sh("ls -la /content/output")
print("JOB_DONE", flush=True)
