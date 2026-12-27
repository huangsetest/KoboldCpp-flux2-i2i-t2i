# 在 Google Colab 上跑 FLUX.2 klein（云端 GPU）

与本地同一套技术栈：KoboldCpp + FLUX.2 klein + 同一份 `gen.py`，API 完全一致。

## 前置：colab CLI 授权

```bash
uv tool install google-colab-cli        # pip 直接装会被沙箱删文件保护拦截
colab --auth=adc whoami                 # 需要 gcloud ADC 凭据
```

若只有 OAuth2 模式，**必须自建 PKCE 授权**再写 ADC 文件，原因与做法见文末「坑」。

## 完整流程

> 💡 `scripts/colab_job.py` 是**一键脚本**：在 Colab 上跑一遍就完成「下载运行时与模型 → 起服务 → 跑 `gen.py` 出图 → 列出产物」，不用手动拼步骤。
>
> ```bash
> colab --auth=adc upload ./scripts/colab_job.py /content/colab_job.py -s flux
> colab --auth=adc ssh -s flux -- "cd /content && (nohup python colab_job.py > /content/job.log 2>&1 &)"
> # 轮询 /content/job.log 看到 JOB_DONE
> ```

### 1. 建 T4 会话

```bash
colab --auth=adc new -s flux --gpu T4
colab --auth=adc status -s flux         # 期望 Hardware: T4, Status: IDLE
```

### 2. 上传脚本与素材（远端目录要先建）

```bash
colab --auth=adc ssh -s flux -- mkdir -p /content/input
colab --auth=adc upload ./scripts/gen.py /content/gen.py -s flux
colab --auth=adc upload ./prompt.json  /content/prompt.json -s flux
colab --auth=adc upload ./input/ref.png /content/input/ref.png -s flux
```

**`gen.py` 原样上传即可零配置运行**：它的基准目录是脚本所在目录，于是
`/content/prompt.json` 是提示词、`/content/input/` 是输入图、`/content/output/` 是产物。

### 3. 下载运行时与模型（Colab 直连，极快）

```bash
colab --auth=adc ssh -s flux -- "
  mkdir -p /content/flux && cd /content/flux &&
  curl -sL -o koboldcpp https://github.com/LostRuins/koboldcpp/releases/download/v1.127.1/koboldcpp-linux-x64 &&
  chmod +x koboldcpp &&
  curl -sL -o flux2vae.safetensors https://huggingface.co/koboldcpp/GGUFDumps/resolve/main/flux2vae.safetensors &&
  curl -sL -o Qwen3-4B-Instruct-2507-Q4_K_S.gguf https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/resolve/main/Qwen3-4B-Instruct-2507-Q4_K_S.gguf &&
  curl -sL -o flux-2-klein-4b-Q4_K_M.gguf https://huggingface.co/unsloth/FLUX.2-klein-4B-GGUF/resolve/main/flux-2-klein-4b-Q4_K_M.gguf"
```

> ⚠️ `koboldcpp-linux-x64` 本身就是 **ELF 可执行文件**（702MB），不是压缩包，别再试 tar/unzip。

### 4. 起服务

T4 有 16GB，klein Q4_K_M + Qwen3-4B 全部装得进显存，**不要加 `--sdoffloadcpu`**：

```bash
colab --auth=adc ssh -s flux -- "
  cd /content/flux && (nohup ./koboldcpp \
    --sdmodel flux-2-klein-4b-Q4_K_M.gguf \
    --sdllm Qwen3-4B-Instruct-2507-Q4_K_S.gguf \
    --sdvae flux2vae.safetensors \
    --sdflashattention --usecuda --host 0.0.0.0 --port 5001 \
    > server.log 2>&1 &) ; sleep 20;
  curl -s http://127.0.0.1:5001/sdapi/v1/sd-models"
```

### 5. 出图（skill 的 gen.py 原样跑）

```bash
colab --auth=adc ssh -s flux -- "cd /content && python gen.py"                              # i2i
colab --auth=adc ssh -s flux -- "cd /content && python gen.py --no-image"                 # t2i
```

### 6. 取产物并释放实例

```bash
colab --auth=adc download /content/output/xxx.png ./results/xxx.png -s flux
colab --auth=adc stop -s flux        # 必须 stop，空闲实例照样烧计算配额
```

## 实测数据（FLUX.2 klein 4 步 / CFG 1.0）

| 场景 | Colab T4（Q4_K_M） | 本地 RTX 2060 6GB（Q3_K_M） |
| --- | --- | --- |
| t2i 768×768 热态 | **11.7 秒** | 26.5 秒 |
| i2i 768×768 热态 | **21.9 秒** | 33.6 秒 |
| 首张（含权重加载） | 145 秒 | 41 秒 |
| 显存峰值 | 3.5–4.0 GB | 4.3–4.9 GB |
| 模型下载（6GB） | **51 秒** | ~40 分钟（代理限速） |
| GPU 利用率 | 100% | 100% |

> i2i 提速比（1.5×）小于 t2i（2.3×）：参考图编码偏 CPU，GPU 再快也压不掉那部分。

## 坑

| 现象 | 原因 | 解法 |
| --- | --- | --- |
| `colab exec` 一直不返回 | exec 的 websocket 输出流在无 tty 环境不可靠 | 改用 `ssh` + `nohup … &` 后台跑，再轮询日志文件 |
| 上传报 500 | 远端目录不存在 | 先 `mkdir -p` 再上传 |
| 上传路径变成 `C:/Program Files/...` | Git Bash 的 MSYS 路径转换 | 加 `MSYS_NO_PATHCONV=1` 并用 Windows 绝对路径 |
| `colab --auth=adc` 报 401 | OAuth2 模式带 `token_usage=remote`，Google 只发基础 scope | 自建 PKCE（scope 含 `cloud-platform` + `colaboratory`），同意页必须点 **"Select all"**，否则仍只有基础 scope |
| 授权时反复要求手机确认 | Google 账号级 2FA | 该账号一旦在设备上确认过一次，之后就免验证 |
| `exec` 30 秒就超时 | 默认超时 | 加 `--timeout 900` |


## ⚡ 最重要的一条：文本编码器必须上 GPU（--sdclipdevice main）

KoboldCpp 的 SD 模式里，**文本编码器（sdllm = Qwen3 GGUF）默认跑在 CPU 上**，
每次请求都要花 **~120 秒**做提示词编码（除非 prompt 完全相同才命中缓存）。
这才是"每格 131 秒"的真凶——不是 token 数，不是显存，不是 attention。

**启动参数必须加**（KoboldCpp v1.127.1+）：

```bash
--sdclipdevice main     # 文本编码器上主 GPU；多卡可填编号（0/1…）；CPU 为默认
```

- 旧版本（只有 `--sdclipgpu` 开关）写 `--sdclipgpu --sdclipdevice 0`；
  拿不准就 `koboldcpp --help | grep sdclip`，或直接升级。
- 图形界面：Image Gen 页把 CLIP 的设备从 CPU 改成 GPU。
- `start_server.py` 已自动探测版本：新版传 `--sdclipdevice main`，旧版回退 `--sdclipgpu --sdclipdevice 0`。

实测（T4, FLUX.2 klein Q4_K_M）：

| 项目 | 文本编码器在 CPU | 在 GPU（--sdclipdevice main） |
| --- | --- | --- |
| 参考脸 512² | 269 s / 128 s | **4.5 s** |
| 16 格 i2i 每格 | 131 s | **10.4 s** |
| 全套 16 格 + 拼图 | ~35 min | **198 s（3.3 min）** |
| 显存占用 | 2.75 GB | 5.02 GB |

验证方法：看启动日志配置里 `sdclipdevice=main`（或 `nvidia-smi` 显存涨了 ~2.3GB）。

### 显存不够怎么办（6GB 卡）

Qwen3-4B Q4 量化约 2.5–3 GB，加上生图模型 6GB 卡可能装不下，按需加：

| 手段 | 参数 | 说明 |
| --- | --- | --- |
| 生图权重平时放内存 | `--sdoffloadcpu` | 用时才搬进显存（6GB 卡标配） |
| VAE 留在 CPU | `--sdvaedevice CPU` | 省 ~0.3GB 显存 |
| 换更小量化 | 编码器/生图模型都换 Q3/Q4_K_S | 显存最紧时的根本解 |
| 限显存上限 | `--sdvramlimit 4500` | 防 OOM，超出部分自动回退 CPU |

> 同理适用于本机 RTX 2060 6GB：加上 `--sdclipdevice main` 后每张图省掉 ~20 秒 CPU 编码。
