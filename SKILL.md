---
name: koboldcpp-flux2-i2i-t2i
description: KoboldCpp flux2 i2i t2i — 用本地 KoboldCpp + FLUX.2 klein 4B 做参考图编辑(i2i：换衣、换脸、换背景、改风格)与文生图(t2i)。一张输入图 + 一个提示词文件即可生成新图，全程离线不出本机。This skill should be used when the user asks to generate an image from a reference picture, swap clothing or faces, restyle a photo, or run FLUX.2 / klein / KoboldCpp image generation on the local machine.
agent_created: true
---

# KoboldCpp flux2 i2i t2i（FLUX.2 参考图生成 / 文生图）

用 **FLUX.2 klein 4B（GGUF Q3_K_M）** 在本地跑文生图(t2i)与「参考图编辑」(i2i)。核心是「一张输入图 + 一个提示词文件 → 一张新图」，脚本一键完成。

## 何时使用

- 用户给出图片路径，要求按提示词重新生成 / 换衣服 / 换脸 / 换背景 / 改风格
- 用户要求用 FLUX.2、klein、KoboldCpp 出图
- 需要批量出图并统一提示词与尺寸

## 安装与路径（首次使用务必先跟用户确认这三点）

**脚本放哪都行，不绑定任何盘符。** 脚本以「自己所在目录」为基准找提示词、输入图和输出目录。

推荐布局（零配置，拷过去就能跑）：

```
<任意目录>/koboldcpp-flux2-i2i-t2i/
├── gen.py            ← 出图脚本（scripts/gen.py 拷到这里，或直接跑 scripts/gen.py）
├── config.json       ← 可选：自定义路径（模板见 config.example.json）
├── prompt.json       ← 提示词（JSON 或纯文本都行）
├── input/            ← 输入图（也可以把图片直接放在本目录）
└── output/           ← 产物
```

**需要主动提醒用户的三件事**：

1. **提示词文件放哪**：最省事是放在**与 gen.py 同级的目录**，文件名 `prompt.json`（相对路径 `prompt.json` 即可，不用写绝对路径）。纯文本内容也支持。
2. **输入图放哪**：`input/` 目录，或直接放在脚本同级目录（脚本会自动取最新的一张）。也可以运行时直接传图片路径：`python gen.py "C:\path\to\img.png"`。
3. **产物去哪**：默认落在脚本同级的 `output/`（不存在会自动创建）。

**默认路径是唯一的**，不存在"到处找"的问题：

| 东西 | 默认位置（相对 gen.py） |
| --- | --- |
| 提示词 | `prompt.json` |
| 输入图 | `input/`（没有这个目录就用同级目录） |
| 产物 | `output/` |

**只有显式指定才会改路径**，优先级：命令行参数 > 环境变量(`FLUX2_*`) > `config.json`。
随时用 `python gen.py --show-paths` 打印当前实际生效的路径（含提示词文件是否存在）。

`config.json`（与脚本同级）可覆盖以上全部，键名：

```json
{
  "prompt_file": "prompt.json",
  "input_dir": "input",
  "out_dir": "output",
  "server": "http://127.0.0.1:5001"
}
```

相对路径按**脚本所在目录**解析；也可以写绝对路径指向任意位置。环境变量 `FLUX2_PROMPT_FILE` / `FLUX2_INPUT_DIR` / `FLUX2_OUT_DIR` 优先级介于命令行与 config.json 之间。

## 硬约束

1. **只支持 FLUX.2 系列模型**（klein）。服务器载入的模型名不含 `flux-2` 或 `klein` 时，脚本报错退出，不要强行调用。
2. **参考图走 `extra_images` 字段**（KoboldCpp 的 A1111 兼容端点），不是 `img2img`——KoboldCpp 没有 img2img 端点。
3. **输入图必须先转 PNG**。KoboldCpp 的图像解码器不支持 progressive JPEG，遇到会返回空图。
4. **失败时只输出错误类型**，不要把提示词内容打到终端或日志。

## 标准流程

### 第 1 步：确认环境（首次使用或换机器时）

```bash
python scripts/check_env.py
```

输出会列出：Python 依赖（pillow）、koboldcpp.exe、三个模型文件（主模型 / 文本编码器 / VAE）、服务器状态与当前载入模型。缺哪一项按 `references/setup.md` 补。

### 第 2 步：起服务器（如果没在跑）

```bash
python scripts/start_server.py
```

脚本会复用已在运行的实例，没有就拉起一个新的控制台窗口加载 klein，然后轮询到 `/sdapi/v1/sd-models` 出现 flux-2 才返回。**模型首次加载约 15–25 秒。**

### 第 3 步：准备输入

- 输入图：放到 `input/` 目录（或脚本同级目录），任意 jpg/png 名字均可
- 提示词：写进脚本同级的 `prompt.json`

提示词文件两种写法都支持：

```json
{"prompt": "把人换成夜晚霓虹街头的赛博风格", "negative_prompt": "", "steps": 4, "seed": 42}
```

或者直接写纯文本（整份内容当 prompt，见 `examples/prompt.example.txt`）。`width` / `height` / `steps` / `seed` / `cfg_scale` / `negative_prompt` 均可省略——省略尺寸时按输入图比例自动推算，`seed` 省略则每次随机。

### 第 4 步：出图

```bash
python scripts/gen.py                      # 自动取输入目录里最新的图
python scripts/gen.py <图片路径>            # 指定输入图（可多张）
python scripts/gen.py --no-image            # 纯文生图（无参考图）
```

脚本在 stdout 打印生成文件的绝对路径，只打路径不打提示词。

## 常用参数（gen.py）

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `--prompt-file` | 同级 `prompt.json` | 提示词文件路径 |
| `--input-dir` | 同级 `input/` | 自动查找输入图的目录 |
| `--out-dir` | 同级 `output/` | 出图目录 |
| `--server` | `http://127.0.0.1:5001` | KoboldCpp 地址 |
| `--steps` | 4 | 采样步数（klein 用 4） |
| `--size` | 跟随输入图 | `宽x高`，如 `768x1024` |
| `--seed` | 随机 | 固定种子可复现同一结果 |
| `--no-image` | 关 | 纯文生图 |
| `--show-paths` | 关 | 打印实际生效的路径后退出（排查路径用） |

## 行为要点

- **尺寸**：默认按输入图比例算，最长边压到 1024，并对齐到 16 的倍数（模型要求）；`--size` 可覆盖。
- **耗时**：同一提示词首次约 40 秒（含 CPU 侧文本编码），之后命中缓存可降到 15 秒左右。
- **出图质量**：klein 为 4 步蒸馏模型，`cfg_scale` 固定 1.0，不要调高。
- **提示词写法**：写「保持原图的 X，只把 Y 改成 Z」，明确指出哪些要保留、哪些要改，比只写风格词有效得多。

## 参考资料

- `references/setup.md` — 首次安装：koboldcpp、三个模型文件、多线程下载、目录约定
- `references/troubleshooting.md` — 排障：空图、慢、显存、服务器自己退出、progressive JPEG、缓存
- `references/colab.md` — 在 Google Colab T4 上跑同一套（云端部署全流程 + 实测速度对比）
- `config.example.json` — 路径配置模板（拷成 `config.json` 生效）
- `examples/prompt.example.json` / `examples/prompt.example.txt` — 提示词文件模板（已脱敏）

## 目录约定

脚本、提示词、输入图、产物都**跟着脚本所在目录走**：

```
<脚本所在目录>/
├── gen.py            出图脚本
├── config.json       可选，路径配置
├── prompt.json       提示词
├── input/            输入图
└── output/           产物
```

模型与运行时在别处（默认 `C:\AI\koboldcpp-models\`：`koboldcpp.exe` + `zimage\` 模型目录），改路径用 `scripts/start_server.py` 的 `--root` / `--model-dir` 参数。
