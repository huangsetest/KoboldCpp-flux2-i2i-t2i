#!/usr/bin/env python
"""FLUX.2 klein 参考图生成 / 文生图。

用法:
    python gen.py                            # 自动取输入目录里最新的一张图
    python gen.py <图片路径> [<图片2> ...]     # 指定一张或多张参考图
    python gen.py --no-image                 # 纯文生图
    python gen.py --prompt-file D:\\private\\prompt.json --out-dir D:\\output

参考图通过 KoboldCpp 的 A1111 兼容端点 /sdapi/v1/txt2img 的 extra_images 字段传入。
只在 stdout 打印出图路径，失败时只打印错误类型（不泄露提示词内容）。
"""
import argparse
import base64
import io
import json
import struct
import sys
import time
import urllib.request
from pathlib import Path

DEFAULT_PROMPT_FILE = Path(r"D:\private\prompt.json")
DEFAULT_INPUT_DIR = Path(r"D:\private")
DEFAULT_OUT_DIR = Path(r"D:\output")
DEFAULT_SERVER = "http://127.0.0.1:5001"
IMG_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
DEFAULT_STEPS = 4
DEFAULT_CFG = 1.0
MAX_SIDE = 1024
MIN_SIDE = 256
ALIGN = 16


def strip_text(png: bytes) -> bytes:
    """删掉 PNG 里的文字信息块，避免提示词留在图片里。"""
    out, i = png[:8], 8
    while i < len(png):
        size = struct.unpack(">I", png[i:i + 4])[0]
        end = i + 12 + size
        if png[i + 4:i + 8] not in (b"tEXt", b"iTXt", b"zTXt", b"eXIf"):
            out += png[i:end]
        i = end
    return out


def load_prompt(text: str) -> dict:
    """提示词文件既可以是 JSON，也可以是纯文本（整份当 prompt 用）。"""
    text = text.strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        data = None
    if isinstance(data, dict):
        return data
    if isinstance(data, str):
        return {"prompt": data}
    if not text:
        raise ValueError("prompt file is empty")
    return {"prompt": text}


def find_input(input_dir: Path) -> Path | None:
    """取输入目录里最新的一张图。"""
    if not input_dir.is_dir():
        return None
    pics = [p for p in input_dir.iterdir()
            if p.is_file() and p.suffix.lower() in IMG_EXT]
    if not pics:
        return None
    return max(pics, key=lambda p: p.stat().st_mtime)


def encode_image(path: Path) -> tuple[str, tuple[int, int]]:
    """把图片转成 PNG 并 base64。

    KoboldCpp 的解码器不支持 progressive JPEG，直接喂原始 jpg 会返回空图，
    所以统一用 PIL 转成 PNG 再提交。
    """
    from PIL import Image

    with Image.open(path) as im:
        im = im.convert("RGB")
        size = im.size
        buf = io.BytesIO()
        im.save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode(), size


def fit_size(size: tuple[int, int]) -> tuple[int, int]:
    """按输入图比例算出输出尺寸，并对齐到 16 的倍数。"""
    w, h = size
    scale = min(1.0, MAX_SIDE / max(w, h))
    nw = max(MIN_SIDE, min(MAX_SIDE, int(w * scale)))
    nh = max(MIN_SIDE, min(MAX_SIDE, int(h * scale)))
    return (nw // ALIGN) * ALIGN, (nh // ALIGN) * ALIGN


def server_model(server: str) -> str:
    """取当前服务器载入的 SD 模型名。"""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(server.rstrip("/") + "/sdapi/v1/sd-models", timeout=10) as resp:
        models = json.load(resp)
    return models[0].get("model_name", "") if models else ""


def check_model(server: str) -> None:
    """只允许 FLUX.2 系列模型。"""
    name = server_model(server).lower()
    if not name:
        raise RuntimeError("no sd model loaded on server")
    if "flux-2" not in name and "klein" not in name:
        raise RuntimeError("loaded model is not flux-2 klein: " + name)


def parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="FLUX.2 klein 参考图生成 / 文生图")
    p.add_argument("images", nargs="*", help="参考图路径（可多张）")
    p.add_argument("--prompt-file", default=str(DEFAULT_PROMPT_FILE))
    p.add_argument("--input-dir", default=str(DEFAULT_INPUT_DIR))
    p.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    p.add_argument("--server", default=DEFAULT_SERVER)
    p.add_argument("--steps", type=int, default=None)
    p.add_argument("--size", default=None, help="宽x高，如 768x1024")
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--no-image", action="store_true", help="纯文生图，不用参考图")
    return p.parse_args(argv)


def main(argv: list[str]) -> None:
    args = parse_args(argv)

    data = load_prompt(Path(args.prompt_file).read_text(encoding="utf-8-sig"))
    prompt = data.get("prompt", "")
    if not prompt:
        raise ValueError("no prompt in prompt file")

    sources = [Path(x) for x in args.images]
    if not sources and not args.no_image:
        auto = find_input(Path(args.input_dir))
        if auto:
            sources = [auto]

    extra_images = []
    width = height = None
    if sources:
        check_model(args.server)
        for src in sources:
            if not src.is_file():
                raise FileNotFoundError("input image not found")
            b64, size = encode_image(src)
            extra_images.append(b64)
            if width is None:
                width, height = fit_size(size)
    if width is None:
        width, height = 768, 768

    if args.size:
        try:
            width, height = (int(x) for x in args.size.lower().split("x"))
        except ValueError:
            raise ValueError("bad --size format")
    width = int(data.get("width") or width)
    height = int(data.get("height") or height)

    steps = args.steps or int(data.get("steps") or DEFAULT_STEPS)
    seed = args.seed if args.seed is not None else data.get("seed")
    if seed is None:
        seed = int(time.time()) % (2 ** 31)

    body = {
        "prompt": prompt,
        "negative_prompt": data.get("negative_prompt", ""),
        "steps": steps,
        "cfg_scale": float(data.get("cfg_scale") or DEFAULT_CFG),
        "width": width,
        "height": height,
        "seed": int(seed),
        "sampler_name": "Euler",
    }
    if extra_images:
        body["extra_images"] = extra_images

    req = urllib.request.Request(
        args.server.rstrip("/") + "/sdapi/v1/txt2img",
        json.dumps(body).encode(),
        {"Content-Type": "application/json"},
    )
    # 本机请求，不走系统代理
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=900) as resp:
        payload = json.load(resp)
    images = payload.get("images") or []
    if not images or not images[0]:
        raise RuntimeError("server returned empty image")
    image = base64.b64decode(images[0])

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{int(time.time())}.png"
    path.write_bytes(strip_text(image))
    print(path)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except Exception as e:
        # 只报错误类型，不输出任何内容，防止带出提示词
        print("ERROR:", type(e).__name__)
        sys.exit(1)