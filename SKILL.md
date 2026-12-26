---
name: flux2-image-gen
description: 用本地 KoboldCpp + FLUX.2 klein 4B 做文生图与参考图编辑（换衣、换脸、风格迁移、换背景）。一张输入图 + 一个提示词文件即可生成新图，全程离线不出本机。This skill should be used when the user asks to generate an image from a reference picture, swap clothing or faces, restyle a photo, or run FLUX.2 / klein / KoboldCpp image generation on the local machine.
agent_created: true
---

# FLUX.2 参考图生成（本地 KoboldCpp）

用 **FLUX.2 klein 4B（GGUF Q3_K_M）** 在本地跑文生图与「参考图编辑」。核心是「一张输入图 + 一个提示词文件 → 一张新图」，脚本一键完成。

## 何时使用

- 用户给出图片路径，要求按提示词重新生成 / 换衣服 / 换脸 / 换背景 / 改风格
- 用户要求用 FLUX.2、klein、KoboldCpp 出图
- 需要批量出图并统一提示词与尺寸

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

- 输入图：放到输入目录（默认 `D:\private`），任意 jpg/png 名字均可
- 提示词：写进提示词文件（默认 `D:\private\prompt.json`）

提示词文件两种写法都支持：

```json
{"prompt": "把人换成夜晚霓虹街头的赛博风格", "negative_prompt": "", "steps": 4, "seed": 42}
```

或者直接写纯文本（整份内容当 prompt）。`width` / `height` / `steps` / `seed` / `cfg_scale` / `negative_prompt` 均可省略——省略尺寸时按输入图比例自动推算，`seed` 省略则每次随机。

### 第 4 步：出图

```bash
python scripts/gen.py                      # 自动取输入目录里最新的图
python scripts/gen.py <图片路径>            # 指定输入图
python scripts/gen.py --no-image            # 纯文生图（无参考图）
```

脚本在 stdout 打印生成文件的绝对路径，只打路径不打提示词。

## 常用参数（gen.py）

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `--prompt-file` | `D:\private\prompt.json` | 提示词文件路径 |
| `--input-dir` | `D:\private` | 自动查找输入图的目录 |
| `--out-dir` | `D:\output` | 出图目录 |
| `--server` | `http://127.0.0.1:5001` | KoboldCpp 地址 |
| `--steps` | 4 | 采样步数（klein 用 4） |
| `--size` | 跟随输入图 | `宽x高`，如 `768x1024` |
| `--seed` | 随机 | 固定种子可复现同一结果 |
| `--no-image` | 关 | 纯文生图 |

## 行为要点

- **尺寸**：默认按输入图比例算，最长边压到 1024，并对齐到 16 的倍数（模型要求）；`--size` 可覆盖。
- **耗时**：同一提示词首次约 40 秒（含 CPU 侧文本编码），之后命中缓存可降到 15 秒左右。
- **出图质量**：klein 为 4 步蒸馏模型，`cfg_scale` 固定 1.0，不要调高。
- **提示词写法**：写「保持原图的 X，只把 Y 改成 Z」，明确指出哪些要保留、哪些要改，比只写风格词有效得多。

## 参考资料

- `references/setup.md` — 首次安装：koboldcpp、三个模型文件、多线程下载、目录约定
- `references/troubleshooting.md` — 排障：空图、慢、显存、服务器自己退出、progressive JPEG、缓存
- `assets/prompt.example.json` — 提示词文件模板

## 目录约定（默认，可改）

```
D:\tools\gen.py          出图脚本
D:\private\prompt.json   提示词
D:\private\*.jpg|png     输入图
D:\output\*.png          产物
C:\AI\koboldcpp-models\  koboldcpp.exe + zimage\ 模型文件
```