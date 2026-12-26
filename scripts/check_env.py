#!/usr/bin/env python
"""环境自检：依赖、koboldcpp、三个模型文件、服务器状态。

    python check_env.py
    python check_env.py --server http://127.0.0.1:5001 --root C:\\AI\\koboldcpp-models

只打印文件路径与大小，不读取模型内容。
"""
import argparse
import json
import sys
import urllib.request
from pathlib import Path

DEFAULT_ROOT = Path(r"C:\AI\koboldcpp-models")
DEFAULT_MODEL_DIR = DEFAULT_ROOT / "zimage"
NEEDED = [
    ("FLUX.2 klein 主模型", "flux-2-klein-4b-Q3_K_M.gguf", 2124489280),
    ("文本编码器 Qwen3-4B", "Qwen3-4B-Instruct-2507-Q4_K_S.gguf", 2383309920),
    ("klein VAE", "flux2vae.safetensors", 336211292),
]


def line(ok: bool, label: str, detail: str = "") -> bool:
    print(f"[{'OK ' if ok else '!! '}] {label:<24} {detail}")
    return ok


def main() -> None:
    p = argparse.ArgumentParser(description="FLUX.2 klein 环境自检")
    p.add_argument("--root", default=str(DEFAULT_ROOT))
    p.add_argument("--model-dir", default=str(DEFAULT_MODEL_DIR))
    p.add_argument("--server", default="http://127.0.0.1:5001")
    args = p.parse_args()

    all_ok = True

    try:
        import PIL  # noqa: F401
        line(True, "pillow", getattr(PIL, "__version__", ""))
    except ImportError:
        all_ok = line(False, "pillow", "缺失 → pip install pillow") and all_ok

    exe = Path(args.root) / "koboldcpp.exe"
    all_ok = line(exe.is_file(), "koboldcpp.exe", str(exe)) and all_ok

    model_dir = Path(args.model_dir)
    for label, name, expect in NEEDED:
        f = model_dir / name
        if not f.is_file():
            all_ok = line(False, label, f"缺失 → {f}") and all_ok
            continue
        size = f.stat().st_size
        ok = size == expect
        note = f"{size:,} 字节" + ("" if ok else f" (预期 {expect:,})")
        all_ok = line(ok, label, note) and all_ok

    server = args.server.rstrip("/")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(server + "/sdapi/v1/sd-models", timeout=8) as resp:
            models = json.load(resp)
        name = models[0].get("model_name", "") if models else ""
        good = "flux-2" in name.lower() or "klein" in name.lower()
        all_ok = line(good, "服务器模型", name or "(空)") and all_ok
    except Exception as e:
        all_ok = line(False, "服务器", f"未响应 ({type(e).__name__}) → 跑 start_server.py") and all_ok

    print()
    print("环境就绪" if all_ok else "存在缺失项，按上面提示补齐后重跑")
    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
