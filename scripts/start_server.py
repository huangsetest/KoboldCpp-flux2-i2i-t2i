#!/usr/bin/env python
"""启动 / 检查 KoboldCpp + FLUX.2 klein 4B 服务器。

    python start_server.py                  # 用默认路径与端口
    python start_server.py --port 5001

行为：
  - 端口上已有 koboldcpp 且载入的是 flux-2 模型 → 直接复用
  - 否则拉起一个新的控制台窗口加载 klein，并轮询到模型就绪才返回
  - KoboldCpp 在无终端环境（重定向到文件/管道）会静默无输出，
    所以这里用 CREATE_NEW_CONSOLE 开一个真实控制台窗口。
"""
import argparse
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

DEFAULT_ROOT = Path(r"C:\AI\koboldcpp-models")
DEFAULT_MODEL_DIR = DEFAULT_ROOT / "zimage"
DEFAULT_MODEL = "flux-2-klein-4b-Q3_K_M.gguf"
DEFAULT_LLM = "Qwen3-4B-Instruct-2507-Q4_K_S.gguf"
DEFAULT_VAE = "flux2vae.safetensors"


def fetch_models(server: str, timeout: int = 8):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(server.rstrip("/") + "/sdapi/v1/sd-models", timeout=timeout) as resp:
            return json.load(resp)
    except Exception:
        return None


def is_ready(server: str) -> bool:
    models = fetch_models(server)
    if not models:
        return False
    name = models[0].get("model_name", "").lower()
    return "flux-2" in name or "klein" in name


def clip_args(exe: Path, device: str) -> list:
    """把 SD 文本编码器放到 GPU 的参数（不传则默认 CPU，每次请求多 ~120s）。

    新版（>=1.126）: --sdclipdevice main|0|1|CPU
    旧版（仅 --sdclipgpu 开关）: --sdclipgpu --sdclipdevice <index>
    """
    if device.lower() == "cpu":
        return []
    try:
        out = subprocess.run([str(exe), "--help"], capture_output=True, text=True,
                             timeout=30).stdout or ""
    except Exception:
        out = ""
    if "for the main GPU" in out or "'main'" in out:
        return ["--sdclipdevice", device]
    dev = "0" if device.lower() in ("main", "-1") else device
    return ["--sdclipgpu", "--sdclipdevice", dev]


def main() -> None:
    p = argparse.ArgumentParser(description="启动 KoboldCpp FLUX.2 klein 服务器")
    p.add_argument("--root", default=str(DEFAULT_ROOT), help="koboldcpp.exe 所在目录")
    p.add_argument("--model-dir", default=str(DEFAULT_MODEL_DIR), help="模型文件目录")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=5001)
    p.add_argument("--vram-limit", type=int, default=0, help="显存上限 MB，0 表示不限制")
    p.add_argument("--timeout", type=int, default=180, help="等待模型就绪的秒数")
    p.add_argument("--clip-device", default="main",
                   help="文本编码器设备：main(默认GPU) / GPU编号 / CPU")
    p.add_argument("--vae-device", default="", help="VAE 设备，留空跟随默认；显存紧可填 CPU")
    args = p.parse_args()

    root = Path(args.root)
    exe = root / "koboldcpp.exe"
    server = f"http://{args.host}:{args.port}"

    if is_ready(server):
        print(f"READY 已在运行: {server}")
        return
    if not exe.is_file():
        print(f"ERROR: FileNotFoundError ({exe})")
        sys.exit(1)

    model_dir = Path(args.model_dir)
    for name in (DEFAULT_MODEL, DEFAULT_LLM, DEFAULT_VAE):
        if not (model_dir / name).is_file():
            print(f"ERROR: FileNotFoundError ({model_dir / name})")
            sys.exit(1)

    cmd = [
        str(exe),
        "--sdmodel", str(model_dir / DEFAULT_MODEL),
        "--sdllm", str(model_dir / DEFAULT_LLM),
        "--sdvae", str(model_dir / DEFAULT_VAE),
        "--sdoffloadcpu",           # 权重放内存，给 6GB 显存卡留空间
        "--sdflashattention",
        "--usecuda",
        *clip_args(exe, args.clip_device),
        "--host", args.host,
        "--port", str(args.port),
    ]
    if args.vae_device:
        cmd += ["--sdvaedevice", args.vae_device]
    if args.vram_limit:
        cmd += ["--sdvramlimit", str(args.vram_limit)]

    flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
    subprocess.Popen(cmd, cwd=str(root), creationflags=flags)

    deadline = time.time() + args.timeout
    while time.time() < deadline:
        time.sleep(5)
        if is_ready(server):
            print(f"READY {server} (flux-2 klein 已加载)")
            return
    print("ERROR: TimeoutError (模型未在超时内就绪)")
    sys.exit(1)


if __name__ == "__main__":
    main()
