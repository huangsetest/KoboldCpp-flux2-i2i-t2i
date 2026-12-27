# 在 Kaggle GPU 上跑 FLUX.2 klein（比 Colab 更稳）

Colab 的实例空闲 18–37 分钟就会被平台回收，Kaggle 没有这个问题：每次 kernel 跑在独立 VM，
GPU 配额 30 小时/周（每周日刷新），适合跑长任务。

## 前置

```bash
uv tool install kaggle            # pip 直接装可能被沙箱删文件保护拦截
kaggle quota                      # 看 GPU/TPU 配额
```

凭据放 `~/.kaggle/kaggle.json`（`{"username": "...", "key": "..."}`），
或用新版 `KAGGLE_API_TOKEN` 环境变量 / `~/.kaggle/access_token` / `kaggle auth login`（浏览器登录）。

## Kernel 结构

```
kaggle_sb/
├── kernel-metadata.json
└── main.py
```

`kernel-metadata.json`：

```json
{
  "id": "asd33csad/flux2-storyboard-4k",
  "title": "Flux2 Storyboard 4K",
  "code_file": "main.py",
  "language": "python",
  "kernel_type": "script",
  "is_private": true,
  "enable_gpu": true,
  "enable_internet": true,
  "machine_shape": "NvidiaTeslaT4"
}
```

> ⚠️ **`title` 必须与 `id` 的 slug 一致**，否则 push 直接 400：
> `Your kernel title does not resolve to the specified id`。

## 提交与取结果

```bash
kaggle kernels push -p .                                # 提交（目录里要有 kernel-metadata.json）
kaggle kernels status asd33csad/flux2-storyboard-4k     # 查状态
kaggle kernels output asd33csad/flux2-storyboard-4k -p out   # 取输出文件（含 .png 与日志）
```

状态机：`QUEUED → RUNNING → COMPLETE`（失败为 `ERROR`）。
**排队可能很久**（实测 >10 分钟仍在 QUEUED），别急着判失败。

## 关键：T4 的 token² 瓶颈（决定一切速度）

T4 是 Turing sm_75，**不支持 FlashAttention-2**，只能用 O(N²) 朴素 attention，
所以 FLUX.2 klein 的耗时 ∝ (latent token + 参考图 token)²：

| 任务 | token 数 | 耗时 |
| --- | --- | --- |
| t2i 768×768 | 48×48 = 2304 | 11.7 s |
| t2i 1024×1024 | 64×64 = 4096 | 145 s |
| i2i 768×432 + 参考图 768² | 1296 + 2304 = 3600 | 131 s |

**参考图本身也吃 token**（768² 就是 2304 token），所以锁脸版必须把参考图缩小：

| 参考图 | 输出 | token | 预计/格 | 16 格 |
| --- | --- | --- | --- | --- |
| 768² | 768×432 | 3600 | 131 s | 35 min |
| **512²** | **768×432** | **~2500** | **~20-30 s** | **~6-8 min** |
| 512² | 640×360 | ~1950 | ~15-20 s | ~5 min |

（实测参考：Colab 上同样参数 131 s/格；把参考图从 768² 降到 512² 是最有效的单项优化。）

## 主脚本要点

```python
# 1) 下载运行时与模型（Kaggle 需要 enable_internet=true）
curl -sL -o koboldcpp https://github.com/LostRuins/koboldcpp/releases/download/v1.127.1/koboldcpp-linux-x64
#    注意：这是 ELF 可执行文件，不是压缩包
# 2) 起服务（后台）
subprocess.Popen(["./koboldcpp", "--sdmodel", ..., "--sdllm", ..., "--sdvae", ...,
                  "--sdflashattention", "--usecuda", "--host", "0.0.0.0", "--port", "5001"],
                 stdout=log, stderr=STDOUT, start_new_session=True)
# 3) 轮询 http://127.0.0.1:5001/sdapi/v1/sd-models 直到返回模型名
# 4) 先出参考脸（512×512 t2i），再逐格用 extra_images=[参考脸] 做 i2i
# 5) PIL 拼成 4×4 接触印相表存到 /kaggle/working/（kernel output）
```

参考图（锁脸用的正脸）用 `t2i` 生成：`纯灰背景、均匀布光、清晰面部细节`，
各角色固定 seed（777/888），保证 16 格引用同一张脸。

## 坑

| 现象 | 原因 | 解法 |
| --- | --- | --- |
| push 报 400 title does not resolve | title 与 id slug 不一致 | title 改成 slug 化后等于 id 尾段 |
| kernel 一直 QUEUED | GPU 队列拥堵 | 耐心等；或换 `machine_shape` |
| 显存没爆但很慢 | T4 无 FA2，O(N²) | 缩小参考图与输出尺寸 |
| `pkill -f <name>` 杀掉了自己的 ssh | 命令行含同名字符串被匹配 | 用 `pgrep` 取 PID 再 kill，或干脆别 pkill |
