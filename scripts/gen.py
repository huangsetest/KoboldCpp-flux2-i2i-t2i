#!/usr/bin/env python
"""KoboldCpp flux2 i2i t2i — 参考图生成(i2i) / 文生图(t2i)。

用法:
    python gen.py                            # 用「脚本所在目录」的零配置布局
    python gen.py <图片路径> [<图片2> ...]     # 指定一张或多张参考图
    python gen.py --no-image                 # 纯文生图
    python gen.py --prompt-file <路径>        # 手动指定提示词文件
    python gen.py --input-dir <目录>          # 手动指定输入图目录
    python gen.py --out-dir <目录>            # 手动指定出图目录

零配置布局（把本脚本放在任意目录即可，整套都跟着走）：
    <脚本所在目录>/
    ├── gen.py            本脚本
    ├── config.json       可选，自定义路径（见 config.example.json）
    ├── prompt.json       提示词（JSON 或纯文本）
    ├── input/            输入图（也可把图片直接放在本目录）
    └── output/           产物

默认路径是唯一的：提示词 = gen.py 同级的 prompt.json，输入 = 同级 input/，产物 = 同级 output/。
只有显式指定才会改路径——命令行 > 环境变量(FLUX2_*) > config.json。
用 --show-paths 可打印当前实际使用的路径。

参考图通过 KoboldCpp 的 A1111 兼容端点 /sdapi/v1/txt2img 的 extra_images 字段传入。
只在 stdout 打印出图路径，失败时只打印错误类型（不泄露提示词内容）。
"""
import argparse
import base64
import io
import json
import os
import struct
import sys
import time
import urllib.request
from pathlib import Path

_HERE = Path(__file__).resolve().parent
# 基准目录：脚本在 skill 的 scripts/ 下时用 skill 根目录，否则用脚本所在目录
BASE_DIR = _HERE.parent if (_HERE.parent / "SKILL.md").is_file() else _HERE

# 默认提示词文件 = gen.py 同级的 prompt.json（相对路径，永远唯一确定）
PROMPT_FILE = BASE_DIR / "prompt.json"
INPUT_DIR = BASE_DIR / "input"
OUT_DIR = BASE_DIR / "output"
DEFAULT_SERVER = "http://127.0.0.1:5001"
IMG_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
DEFAULT_STEPS = 4
DEFAULT_CFG = 1.0
MAX_SIDE = 1024
MIN_SIDE = 256
ALIGN = 16


class PathError(Exception):
    """路径/配置类错误。消息只含路径与用法，不含提示词内容，可安全打印。"""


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


def load_config() -> dict:
    """读取脚本同级的 config.json（不存在或格式错误都忽略）。"""
    p = BASE_DIR / "config.json"
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8-sig"))
    except (json.JSONDecodeError, OSError):
        return {}
    return data if isinstance(data, dict) else {}


def as_path(value, base: Path) -> Path:
    """配置里的相对路径按脚本所在目录解析。"""
    p = Path(str(value)).expanduser()
    return p if p.is_absolute() else (base / p)


def resolve_prompt_file(args) -> Path:
    """解析提示词文件。

    默认唯一：gen.py 同级的 prompt.json（相对路径）。
    只有显式指定才会改用别的位置——命令行 > 环境变量 > config.json。
    """
    cfg = load_config()
    if args.prompt_file:
        p = Path(args.prompt_file)
        return p
    if os.environ.get("FLUX2_PROMPT_FILE"):
        return Path(os.environ["FLUX2_PROMPT_FILE"])
    if cfg.get("prompt_file"):
        return as_path(cfg["prompt_file"], BASE_DIR)
    return PROMPT_FILE


def resolve_input_dir(args) -> Path:
    """解析输入图目录。默认 gen.py 同级的 input/（没有则用同级目录本身）。"""
    cfg = load_config()
    if args.input_dir:
        return Path(args.input_dir)
    if os.environ.get("FLUX2_INPUT_DIR"):
        return Path(os.environ["FLUX2_INPUT_DIR"])
    if cfg.get("input_dir"):
        return as_path(cfg["input_dir"], BASE_DIR)
    if INPUT_DIR.is_dir():
        return INPUT_DIR
    return BASE_DIR


def resolve_out_dir(args) -> Path:
    """解析出图目录。默认 gen.py 同级的 output/。"""
    cfg = load_config()
    if args.out_dir:
        return Path(args.out_dir)
    if os.environ.get("FLUX2_OUT_DIR"):
        return Path(os.environ["FLUX2_OUT_DIR"])
    if cfg.get("out_dir"):
        return as_path(cfg["out_dir"], BASE_DIR)
    return OUT_DIR


def find_input(input_dir: Path | None) -> Path | None:
    """取目录里最新的一张图。"""
    if not input_dir or not input_dir.is_dir():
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
    p = argparse.ArgumentParser(description="KoboldCpp flux2 i2i t2i")
    p.add_argument("images", nargs="*", help="参考图路径（可多张）")
    p.add_argument("--prompt-file", default=None, help="提示词文件路径")
    p.add_argument("--input-dir", default=None, help="输入图目录")
    p.add_argument("--out-dir", default=None, help="出图目录")
    p.add_argument("--server", default=DEFAULT_SERVER)
    p.add_argument("--steps", type=int, default=None)
    p.add_argument("--size", default=None, help="宽x高，如 768x1024")
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--no-image", action="store_true", help="纯文生图，不用参考图")
    p.add_argument("--show-paths", action="store_true", help="打印实际使用的路径后退出")
    return p.parse_args(argv)


def main(argv: list[str]) -> None:
    args = parse_args(argv)

    prompt_file = resolve_prompt_file(args)
    input_dir = resolve_input_dir(args)
    out_dir = resolve_out_dir(args)

    if args.show_paths:
        print(f"基准目录 : {BASE_DIR}")
        print(f"提示词   : {prompt_file} {'(存在)' if prompt_file.is_file() else '(缺失!)'}")
        print(f"输入目录 : {input_dir}")
        print(f"出图目录 : {out_dir}")
        print(f"服务器   : {args.server}")
        return

    if not prompt_file.is_file():
        raise PathError(
            f"提示词文件不存在: {prompt_file}\n"
            f"  做法一：把提示词存成 {BASE_DIR / 'prompt.json'}（与 gen.py 同级的相对路径，最省事）\n"
            f"  做法二：在 {BASE_DIR / 'config.json'} 里写 prompt_file 指向它\n"
            f"  做法三：命令行加 --prompt-file <路径>\n"
            f"  查当前解析到的路径：加 --show-paths"
        )

    data = load_prompt(prompt_file.read_text(encoding="utf-8-sig"))
    prompt = data.get("prompt", "")
    if not prompt:
        raise ValueError("no prompt in prompt file")

    sources = [Path(x) for x in args.images]
    if not sources and not args.no_image:
        auto = find_input(input_dir)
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

    out_dir = resolve_out_dir(args)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{int(time.time())}.png"
    path.write_bytes(strip_text(image))
    print(path)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except PathError as e:
        # 路径/用法类错误：只含路径与做法，不含提示词内容，可安全打印
        print("ERROR:", e)
        sys.exit(1)
    except Exception as e:
        # 其他错误只报类型，不输出任何内容，防止带出提示词
        print("ERROR:", type(e).__name__)
        sys.exit(1)
