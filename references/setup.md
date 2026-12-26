# 首次安装（Windows / NVIDIA 显卡）

## 1. 目录结构

脚本侧（**放在任意目录都行，路径跟着脚本走**）：

```
<任意目录>/koboldcpp-flux2-i2i-t2i/
├── gen.py            出图脚本
├── config.json       可选，自定义路径
├── prompt.json       提示词（JSON 或纯文本）
├── input/            输入图
└── output/           产物
```

模型侧（独立于脚本目录，默认在 C 盘，可改）：

```
C:\AI\koboldcpp-models\
├── koboldcpp.exe                 运行程序（约 660MB，自带 CUDA 运行库）
└── zimage\                       模型文件放这里
    ├── flux-2-klein-4b-Q3_K_M.gguf            1.98GB  主模型
    ├── Qwen3-4B-Instruct-2507-Q4_K_S.gguf     2.22GB  文本编码器
    └── flux2vae.safetensors                   321MB   VAE
```

模型路径不同就用 `scripts/start_server.py --root <目录> --model-dir <模型目录>` 指定，脚本侧的提示词/输入图/产物则始终跟着 `gen.py` 所在目录走。

## 2. Python 依赖

```bash
python -m pip install pillow
```

只依赖 pillow（用于把输入图转 PNG）。其余全部走标准库。

## 3. 下载 koboldcpp.exe

从 Releases 拿 Windows x64 包（含 CUDA 版本），解压出 `koboldcpp.exe` 放到 `C:\AI\koboldcpp-models\`。

GitHub 下载慢时可走镜像：`https://ghfast.top/<原始url>`。

## 4. 下载三个模型文件

HuggingFace 直链（放在 `C:\AI\koboldcpp-models\zimage\`）：

| 文件 | 直链 |
| --- | --- |
| flux-2-klein-4b-Q3_K_M.gguf | `https://huggingface.co/unsloth/FLUX.2-klein-4B-GGUF/resolve/main/flux-2-klein-4b-Q3_K_M.gguf` |
| Qwen3-4B-Instruct-2507-Q4_K_S.gguf | `https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/resolve/main/Qwen3-4B-Instruct-2507-Q4_K_S.gguf` |
| flux2vae.safetensors | `https://huggingface.co/koboldcpp/GGUFDumps/resolve/main/flux2vae.safetensors` |

### 用 aria2c 多线程下载（推荐）

单线程只有 ~1.3MB/s，**多文件并行**才能叠加带宽（实测 4 路约 2.8MB/s）。aria2c 便携版：
`https://github.com/aria2/aria2/releases` → `aria2c.exe`。

```bash
A="C:\AI\tools\aria2\aria2-1.37.0-win-64bit-build1\aria2c.exe"
D="C:\AI\koboldcpp-models\zimage"

"$A" --all-proxy=http://127.0.0.1:10808 -x 16 -s 16 -k 1M -c --summary-interval=5 \
  --auto-file-renaming=false -d "$D" --out="flux-2-klein-4b-Q3_K_M.gguf" \
  "https://huggingface.co/unsloth/FLUX.2-klein-4B-GGUF/resolve/main/flux-2-klein-4b-Q3_K_M.gguf"
```

其余两个文件同理，**每个文件单独开一条命令**（同一条命令里堆多个 `-o` 会导致文件名错位，把一个文件写进另一个文件名）。

### 注意事项

- 需要代理时加 `--all-proxy=http://127.0.0.1:10808`；`hf-mirror.com` 镜像多数情况下不通。
- aria2c 默认 `--file-allocation=prealloc` 会**预先占满文件大小**，`dir` 看到的大小 ≠ 已下载完成。看 aria2c 输出的进度行，或确认 `.aria2` 控制文件已消失。
- 下载完核对字节数：
  - flux-2-klein-4b-Q3_K_M.gguf = 2124489280
  - Qwen3-4B-Instruct-2507-Q4_K_S.gguf = 2383309920
  - flux2vae.safetensors = 336211292

## 5. 校验 GGUF

```bash
cd C:\AI\koboldcpp-models
koboldcpp.exe --analyze zimage\flux-2-klein-4b-Q3_K_M.gguf
```

正常会打印 `arch: flux` 与张量数量。

## 6. 启动

```bash
python scripts/start_server.py
```

或手动：

```bash
cd C:\AI\koboldcpp-models
koboldcpp.exe --sdmodel zimage\flux-2-klein-4b-Q3_K_M.gguf \
  --sdllm zimage\Qwen3-4B-Instruct-2507-Q4_K_S.gguf \
  --sdvae zimage\flux2vae.safetensors \
  --sdoffloadcpu --sdflashattention --usecuda --host 127.0.0.1 --port 5001
```

浏览器打开 `http://127.0.0.1:5001/sdui` 就能手动出图。

## 7. 自检 + 首次出图

```bash
python scripts/check_env.py
python scripts/gen.py --no-image          # 先纯文生图验证链路
```

## 显存参考（6GB 卡）

| 量化版 | 显存 | 备注 |
| --- | --- | --- |
| klein Q3_K_M（1.98GB） | ~4.5GB | 6GB 卡的稳妥选择，本 skill 默认 |
| klein Q4_K_M（3.59GB） | ~5.5GB | 12GB 卡画质更好 |

配合 `--sdoffloadcpu` 把权重放内存，6GB 卡的显存峰值可压到 4.5–5.4GB。
