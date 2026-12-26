# KoboldCpp flux2 i2i t2i

本地 FLUX.2 klein 4B 参考图生成 Skill（WorkBuddy / Claude Skills 格式）。

> 一张输入图 + 一个提示词文件 → 一张新图。基于 KoboldCpp 的 A1111 兼容端点 `/sdapi/v1/txt2img`，参考图走 `extra_images` 字段。全程离线，图片不出本机。

- **i2i（参考图编辑）**：换衣、换脸、换背景、改风格、保持人物一致，可多张参考图
- **t2i（文生图）**：不带参考图时退化为纯文生图

## 安装（不会踩路径坑）

把 `gen.py` 放到**任意目录**即可，脚本以「自己所在目录」为基准找提示词、输入图、输出目录，不绑定任何盘符。

推荐零配置布局：

```
<任意目录>/koboldcpp-flux2-i2i-t2i/
├── gen.py            ← 出图脚本（scripts/gen.py 拷到这里，或直接跑 scripts/gen.py）
├── config.json       ← 可选：自定义路径（模板见 config.example.json）
├── prompt.json       ← 提示词（JSON 或纯文本都行）
├── input/            ← 输入图（也可把图片直接放在本目录）
└── output/           ← 产物（不存在会自动创建）
```

### 三个文件放哪（照着放就不会找不到）

| 要放的东西 | 推荐位置 | 说明 |
| --- | --- | --- |
| 提示词 | 脚本同级 `prompt.json` | 纯文本内容也支持，整份当 prompt 用 |
| 输入图 | `input/` 目录 | 也可以直接放脚本同级目录，脚本自动取最新一张 |
| 产物 | `output/` 目录 | 不存在会自动创建 |

放别处也行，三种方式任选：

```bash
python gen.py --prompt-file /path/to/prompt.json   # 命令行指定
export FLUX2_PROMPT_FILE=/path/to/prompt.json      # 环境变量
# 或在脚本同级的 config.json 里写 prompt_file / input_dir / out_dir
```

**路径优先级**：命令行参数 > 环境变量(`FLUX2_*`) > `config.json` > 脚本同级 > 旧版默认(`D:\private\prompt.json`、`D:\output`)

`config.json`（与脚本同级）键名：

```json
{
  "prompt_file": "prompt.json",
  "input_dir": "input",
  "out_dir": "output",
  "server": "http://127.0.0.1:5001"
}
```

相对路径按**脚本所在目录**解析，也可写绝对路径指向任意位置。

## 目录结构

```
koboldcpp-flux2-i2i-t2i/
├── SKILL.md                      技能说明（frontmatter: name / description / agent_created）
├── config.example.json           路径配置模板
├── scripts/
│   ├── gen.py                    出图脚本（参考图 i2i / 文生图 t2i）
│   ├── start_server.py           启动或复用 KoboldCpp klein 服务器
│   └── check_env.py              环境自检（依赖 / 模型 / 服务器状态）
├── references/
│   ├── setup.md                  首次安装：koboldcpp、三个模型、多线程下载
│   └── troubleshooting.md        排障：空图、慢、显存、服务器自退、progressive JPEG
├── examples/
│   ├── prompt.example.json       提示词模板（JSON 写法，已脱敏）
│   └── prompt.example.txt        提示词模板（纯文本写法，已脱敏）
└── assets/prompt.example.json    提示词模板
```

## 准备模型（见 references/setup.md）

```
C:\AI\koboldcpp-models\
├── koboldcpp.exe
└── zimage\
    ├── flux-2-klein-4b-Q3_K_M.gguf            1.98GB
    ├── Qwen3-4B-Instruct-2507-Q4_K_S.gguf     2.22GB
    └── flux2vae.safetensors                   321MB
```

模型路径可以用 `scripts/start_server.py --root / --model-dir` 改。

## 使用

```bash
python scripts/check_env.py            # 环境自检
python scripts/start_server.py         # 起服务器（已在跑会自动复用）

python scripts/gen.py                  # 自动取输入目录里最新的图
python scripts/gen.py a.png b.png      # 多参考图
python scripts/gen.py --no-image       # 纯文生图
python scripts/gen.py --size 768x1024  # 指定输出尺寸
python scripts/gen.py --seed 42        # 固定种子复现
```

提示词文件（`prompt.json`）两种写法都支持：

```json
{"prompt": "保持人物五官发型服装不变，把背景换成夜晚霓虹街道", "steps": 4, "seed": 42}
```

```text
保持人物五官发型服装不变，把背景换成夜晚霓虹街道
```

## 已知约束

1. 只支持 FLUX.2 系列模型（klein），服务器载入别的模型会直接报错退出。
2. KoboldCpp 没有 img2img 端点，参考图必须走 `extra_images`。
3. 输入图会先被转成 PNG——KoboldCpp 解不了 progressive JPEG，直接喂会返回空图。
4. `cfg_scale` 固定 1.0（4 步蒸馏模型，调高会糊）。
5. 失败时脚本只输出错误类型，不打印提示词内容。

## License

MIT
