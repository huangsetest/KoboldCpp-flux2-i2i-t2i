# 排障手册

## 出图返回空图 / 0.1 秒就返回

**最常见原因：输入图是 progressive JPEG。** KoboldCpp 的图像解码器不支持这种 JPEG，服务端日志会出现 `failed to decode image`，接口返回空 images 字段。

修法（脚本已内置）：用 PIL 打开另存为 PNG 再提交。

```python
from PIL import Image
Image.open(src).convert("RGB").save(dst_png)
```

验证方式：另存 PNG 后重跑，能出图即确认。

## 第一次 40 秒、第二次 15 秒

不是卡住，是**文本编码器在 CPU 上跑**。`--sdoffloadcpu` 会把 Qwen3-4B 放在内存里算提示词编码，第一次约 20 秒；同一提示词后续命中缓存，直接跳过，所以明显变快。

想全程 GPU：去掉 `--sdoffloadcpu`——但 6GB 卡会因放不下而加载失败，不建议。

## 服务器进程自己退出

KoboldCpp 偶发崩溃（尤其刚切换模型或显存紧张时）。表现为端口 5001 不再监听，脚本报 `ERROR: URLError`。

处理：重新执行 `python scripts/start_server.py`。若反复崩溃，先确认没有残留 koboldcpp 进程占用显存：

```bash
tasklist | findstr koboldcpp
```

## 端口被占用

```bash
netstat -ano | findstr :5001
```

用 `--port 5002` 换端口，同时 `gen.py --server http://127.0.0.1:5002`。

## 启动时没有任何输出

KoboldCpp 在**输出被重定向到文件或管道**时会静默。用 `start_server.py` 启动（内部用 `CREATE_NEW_CONSOLE` 开真实控制台窗口）能正常看到加载日志。

另外：**不要用 Git Bash 的裸 `timeout`**——会撞上 Windows 自带的 `timeout.exe`。用 `/usr/bin/timeout`。

## 显存不足 / 加载失败

- 6GB 卡只能用 klein **Q3_K_M**（1.98GB）。
- 保留 `--sdoffloadcpu`，并确保没有别的程序占显存（浏览器 + 其他 GPU 应用常吃掉 1GB+）。
- 确认 `nvidia-smi` 里没有残留的 koboldcpp 进程占着显存。

## 出图太慢或画质差

- klein 是 4 步蒸馏模型，**`cfg_scale` 固定 1.0**，调高反而糊。
- 步数不要超过 4；加步数不会提升质量。
- 想要更细的细节，换更大的量化版本（Q4_K_M）或更高的输出分辨率（长边可到 1024）。

## 换衣 / 换脸效果不对

- 提示词必须写清「保留什么、改什么」：`让 image 1 的人物穿上 image 2 的 T 恤，保持脸部、发型、姿势、背景不变`。
- 多参考图时，顺序即引用顺序：第一张是被编辑的主体，后续是素材。
- 多图场景慢一些（参考图要过编码器），属正常。

## 尺寸相关

- 输出尺寸按输入图比例自动算，长边压到 1024，并对齐 16 的倍数（模型要求）。
- 强行指定非 16 倍数可能报错或降质；用 `--size 768x1024` 这类数值。
- 输入图与输出图比例差异过大时，人物会被裁切，建议比例接近。

## 只想复现同一张图

在提示词文件里固定 `"seed": 1234`；不写 seed 则每次随机。
