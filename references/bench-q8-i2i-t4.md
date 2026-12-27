# T4 实测：Q4 vs Q8、步数、图生图参考图（2026-12-27）

环境：Tesla T4 15GB，KoboldCpp 1.127.1 Linux，端口 5001，1024²，cfg_scale 1.0，Euler，`--sdflashattention --usecuda --sdclipdevice main`，**不加** `--sdoffloadcpu` / `--sdvramlimit`。

启动命令：

```bash
/content/flux/koboldcpp \
  --sdmodel /content/flux/flux-2-klein-4b-Q8_0.gguf \
  --sdllm   /content/flux/Qwen3-4B-Instruct-2507-Q8_0.gguf \
  --sdvae   /content/flux/flux2vae.safetensors \
  --sdflashattention --usecuda --sdclipdevice main \
  --host 127.0.0.1 --port 5001 --threads 4
```

日志核实：`sdclipdevice=-1`、`sdoffloadcpu=False`、`sdvramlimit=0`、`koboldcpp_cublas.so`、`Device 0: Tesla T4 ... VRAM 14912 MiB`、`Load Image Model OK: True`。

## 1. Q4 vs Q8（无参考图，1024² 4 步，3 个新 prompt）

| 组 | 模型 + 编码器 | 启动显存 | 峰值显存 | 3 次耗时 | 平均 |
|---|---|---|---|---|---|
| Q4 | klein-4b-Q4_K_M + Qwen3-Q4_K_S | 5023 MiB | 6231 MiB | 19.05 / 19.42 / 19.68 | **19.38 s** |
| Q8 | klein-4b-Q8_0 + Qwen3-Q8_0 | 8455 MiB | 9663 MiB | 19.53 / 19.75 / 19.96 | **19.75 s** |

- Q8 只慢 **1.9%**，多占约 3.4GB 显存，T4 上不会 OOM（峰值 9.7 / 15GB）→ T4 直接上 Q8。
- 采样速度两者均 `49/49 ≈ 7.5 it/s`。

## 2. 步数（双参考图，1024²，3 固定 prompt/seed）

| 步数 | seed101 | seed202 | seed303 | 峰值显存 |
|---|---|---|---|---|
| 4 | 64.26 s | 66.24 s | 68.27 s | 11573 MiB |
| 6 | 98.71 s | 98.16 s | 98.32 s | 11573 MiB |
| 8 | 126.39 s | 126.13 s | 126.23 s | 11573 MiB |

**关键坑**：带 `extra_images` 参考图时每步 ≈ **15 s**（无参考图仅 3.2 s/步）；参考图 token 拉长序列使 attention 成本大增。峰值显存只随参考图数量变，不随步数变。

## 3. 图生图参考图参数（从 `/docs` 内嵌 OpenAPI 核实）

- `GET /openapi.json` → **404**；spec 内嵌在 `GET /docs` 的 HTML 里。
- `/sdapi/v1/txt2img` 与 `/sdapi/v1/img2img` 字段：
  - `init_images`: array[string]（b64）
  - `extra_images`: array[string]（b64）— 文档原话 *"KCPP only. Used for photomaker and Flux Kontext, to add extra b64 reference images."*
  - `denoising_strength`: number（example 0.6）
- 参考图必须是 PNG（PIL 转 PNG 再 base64）；progressive JPEG 会解码失败返回空图。

## 4. 图生图实测（1024²，4 步，seed=101）

| 项 | 耗时 | 峰值显存 |
|---|---|---|
| i2i `init_images` denoise 0.4 | 16.65 s | 9663 MiB |
| i2i `init_images` denoise 0.7 | 19.44 s | 9663 MiB |
| 单图 + 换花园场景 | 20.13 s | 9663 MiB |
| 双图 `init=[ref1]` + `extra=[ref2]` | 36.80 s | 10599 MiB |
| 双图换序 `init=[ref2]` + `extra=[ref1]` | 37.97 s | 10607 MiB |
| 单图 `init=[ref2]` | 21.78 s | 9663 MiB |

- 换序后 SHA256 全不同（`367b6fb2…` vs `44cec1f4…` vs `f7a9250b…`），人脸/发型/礼服颜色明显变化 → 参考图确实生效。
- **提示词要指向参考图内容**：若 prompt 与参考图主题无关（如「一只狐狸 / 自行车 / 宇航员」），`extra_images` 会被 prompt 完全压过，输出不体现参考人物（A 组实测）。要换脸换衣，prompt 必须明确描述参考图主体（如 "the same woman from the reference, wearing the gown from the second reference"）。

## 5. 结果与产物位置

- A（步数测试）：`/content/results_a/`；本地 `results/agent_a/`（`comparison_seed_x_steps.png`、`report.json`、`table.md`、9 张 1024² 原图）
- B（图生图测试）：`/content/results_b/`；本地 `results/agent_b/`（`contact_sheet.png`、`report.json`、6 张结果图）
- Colab `drive.mount()` 在无头浏览器里需交互授权会失败，结果需另用 `files.download()` 或手动挂载上传 Drive。
