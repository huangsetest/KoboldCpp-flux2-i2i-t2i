# flux2-image-gen

本地 FLUX.2 klein 4B 参考图生成 Skill（WorkBuddy / Claude Skills 格式）。

> 一张输入图 + 一个提示词文件 → 一张新图。基于 KoboldCpp 的 A1111 兼容端点 `/sdapi/v1/txt2img`，参考图走 `extra_images` 字段。全程离线，图片不出本机。

## 能力

- **参考图编辑**：换衣、换脸、换背景、改风格、保持人物一致
- **文生图**：不带参考图时退化为纯文生图
- **多参考图**：可传多张图，按顺序引用（image 1 = 主体，image 2 = 素材）
- **一键化**：提示词写进文件，脚本跑完只打印出图路径

## 目录

```
flux2-image-gen/
├── SKILL.md                      技能说明（frontmatter: name / description / agent_created）
├── scripts/
│   ├── gen.py                    出图脚本（参考图 / 文生图）
│   ├── start_server.py           启动或复用 KoboldCpp klein 服务器
│   └── check_env.py              环境自检（依赖 / 模型 / 服务器状态）
├── references/
│   ├── setup.md                  首次安装：koboldcpp、三个模型、多线程下载
│   └── troubleshooting.md        排障：空图、慢、显存、服务器自退、progressive JPEG
└── assets/
    └── prompt.example.json       提示词文件模板
```

## 安装

### 1. 拷贝到技能目录

```bash
# 用户级
cp -r flux2-image-gen ~/.workbuddy/skills/
```

### 2. 准备模型（见 references/setup.md）

```
C:\AI\koboldcpp-models\
├── koboldcpp.exe
└── zimage\
    ├── flux-2-klein-4b-Q3_K_M.gguf            1.98GB
    ├── Qwen3-4B-Instruct-2507-Q4_K_S.gguf     2.22GB
    └── flux2vae.safetensors                   321MB
```

### 3. 自检 + 启动

```bash
python scripts/check_env.py
python scripts/start_server.py
```

## 使用

提示词文件（`D:\private\prompt.json`）：

```json
{"prompt": "保持人物五官发型服装不变，把背景换成夜晚霓虹街道", "steps": 4, "seed": 42}
```

也支持直接写纯文本（整份当作 prompt）。

出图：

```bash
python scripts/gen.py                       # 自动取输入目录里最新的图
python scripts/gen.py <图片路径>              # 指定参考图
python scripts/gen.py a.png b.png           # 多参考图
python scripts/gen.py --no-image            # 纯文生图
```

常用参数：`--prompt-file` `--input-dir` `--out-dir` `--server` `--steps` `--size 768x1024` `--seed 42`

## 已知约束

1. 只支持 FLUX.2 系列模型（klein），服务器载入别的模型会直接报错退出。
2. KoboldCpp 没有 img2img 端点，参考图必须走 `extra_images`。
3. 输入图会先被转成 PNG——KoboldCpp 解不了 progressive JPEG，直接喂会返回空图。
4. `cfg_scale` 固定 1.0（4 步蒸馏模型，调高会糊）。
5. 失败时脚本只输出错误类型，不打印提示词内容。

## License

MIT