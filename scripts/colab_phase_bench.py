"""Colab T4 分阶段基准：区分提示词编码 / 采样 / VAE 解码耗时。

方法（KoboldCpp 不直接打印阶段计时，采用差分 + 日志交叉验证）：
  - 新 prompt vs 同 prompt 重复请求：差值 ≈ 文本编码耗时（缓存命中时跳过编码）
  - 同 prompt steps=4 vs steps=1：差值 / 3 ≈ 单步采样耗时
  - steps=1 缓存请求 − 单步采样 ≈ VAE 解码 + 固定开销
  - 同时抓 server.log 的 "Generating Image (N steps)" 与 it/s 行作独立证据
"""
import json
import re
import subprocess
import threading
import time
import urllib.request

PORT = 5001
LOG = "/content/flux/server.log"
OP = urllib.request.build_opener(urllib.request.ProxyHandler({}))

A = "a red fox sitting on a mossy rock in a forest, morning light, photorealistic"
B = "a vintage blue bicycle leaning against a brick wall, warm sunset, photorealistic"
C = "an astronaut standing on a rocky desert planet, cinematic wide shot, dramatic light, photorealistic"


def gpu_used():
    p = subprocess.run(["nvidia-smi", "--query-gpu=memory.used",
                        "--format=csv,noheader,nounits"], capture_output=True, text=True)
    try:
        return int(p.stdout.strip().splitlines()[0])
    except Exception:
        return 0


def call(prompt, size, steps, seed=100):
    body = {"prompt": prompt, "width": size, "height": size, "steps": steps,
            "cfg_scale": 1.0, "seed": seed, "sampler_name": "Euler"}
    req = urllib.request.Request(
        f"http://127.0.0.1:{PORT}/sdapi/v1/txt2img",
        data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    peaks = [gpu_used()]
    stop = threading.Event()

    def sample():
        while not stop.is_set():
            peaks.append(gpu_used())
            time.sleep(0.2)

    th = threading.Thread(target=sample, daemon=True)
    th.start()
    t = time.time()
    try:
        d = json.load(OP.open(req, timeout=900))
    finally:
        stop.set()
        th.join(timeout=2)
    return {"sec": round(time.time() - t, 2), "peak_mib": max(peaks),
            "imgs": len(d.get("images", [])), "b64_len": len(d.get("images", [""])[0])}


cases = [
    ("A_512_s4_first", A, 512, 4),
    ("A_512_s4_cache", A, 512, 4),
    ("A_512_s1_cache", A, 512, 1),
    ("B_512_s4_new", B, 512, 4),
    ("B_512_s4_cache", B, 512, 4),
    ("B_512_s1_cache", B, 512, 1),
    ("C_1024_s4_new", C, 1024, 4),
    ("C_1024_s4_cache", C, 1024, 4),
    ("C_1024_s1_cache", C, 1024, 1),
]
res = {}
for name, prompt, size, steps in cases:
    r = call(prompt, size, steps)
    res[name] = r
    print(f"{name}: {r['sec']}s peak={r['peak_mib']}MiB imgs={r['imgs']}", flush=True)

# 差分拆解
analysis = {}
for prefix in ("A_512", "B_512", "C_1024"):
    k4 = res.get(prefix + "_s4_cache", {}).get("sec")
    k1 = res.get(prefix + "_s1_cache", {}).get("sec")
    new = res.get(prefix + "_s4_new", res.get(prefix + "_s4_first", {})).get("sec")
    if k4 is not None and k1 is not None:
        step = (k4 - k1) / 3.0
        analysis[prefix] = {
            "new_prompt_total_s": new,
            "cached_prompt_total_s": k4,
            "encode_est_s": round((new - k4), 2) if new is not None else None,
            "per_step_sample_est_s": round(step, 2),
            "vae_plus_overhead_est_s": round(k1 - step, 2),
        }

log = open(LOG, "r", errors="ignore").read()
log_lines = [ln.strip() for ln in log.splitlines()
             if re.search(r"Generating Image|it/s|sdclipdevice|koboldcpp_cublas|ggml_cuda_init|Device 0|Load Image Model OK", ln, re.I)]
out = {"startup_command": open("/content/start_cmd.txt").read().strip(),
       "results": res, "phase_analysis": analysis, "log_evidence": log_lines[-40:]}
with open("/content/phase_bench.json", "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=2)
print("PHASE_ANALYSIS " + json.dumps(analysis, ensure_ascii=False), flush=True)
print("PHASE_DONE", flush=True)
