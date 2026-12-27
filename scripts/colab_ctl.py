"""Colab 会话管家：状态 / 保活 / 跑任务 / 释放。

    python colab_ctl.py status                 # 列出所有会话 + 服务 + keepalive 状态
    python colab_ctl.py keep flux4             # 起远端 keepalive + 本机 Chrome 挂 Colab 页面
    python colab_ctl.py run flux4 script.py    # 上传脚本到 /content 并后台执行
    python colab_ctl.py stop flux4             # 释放会话（只在用户明确要求时用）

⚠️ 释放规则（2026-12-27 用户确认）：**闲置 10 分钟没有动作就会被释放**（Colab 与 Kaggle 通用）。
因此：
  - 远端 keepalive 每 45 秒探测服务 → 保证 VM 内部一直在动
  - Chrome 常驻 Colab 页面 + 注入 JS 心跳 → 保证客户端连接不断
  - 两者都无法保证 100% 留住实例（回收由平台判定），所以任务跑完后立刻下载产物
  - 长任务（>10 分钟）优先放 Kaggle：script kernel 一次跑完出结果，不存在闲置回收
"""
import json
import os
import subprocess
import sys
import time

COLAB = r"C:\Users\Administrator\.local\bin\colab.exe"
CDP = "http://127.0.0.1:9222"
ENV = {"MSYS_NO_PATHCONV": "1"}


def cli(*args, capture=True):
    env = dict(os.environ)
    env.update(ENV)
    env["PATH"] = env.get("PATH", "") + r";C:\Users\Administrator\.local\bin"
    p = subprocess.run([COLAB] + list(args), capture_output=capture, text=True,
                       env=env, timeout=900)
    return p.stdout if capture else ""


def ssh(session, cmd, timeout=600):
    env = dict(os.environ)
    env.update(ENV)
    env["PATH"] = env.get("PATH", "") + r";C:\Users\Administrator\.local\bin"
    p = subprocess.run([COLAB, "--auth=adc", "ssh", "-s", session, "--", cmd],
                       capture_output=True, text=True, env=env, timeout=timeout)
    return (p.stdout or "") + (p.stderr or "")


def upload(local, remote, session):
    env = dict(os.environ)
    env.update(ENV)
    env["PATH"] = env.get("PATH", "") + r";C:\Users\Administrator\.local\bin"
    subprocess.run([COLAB, "--auth=adc", "upload", local, remote, "-s", session],
                   capture_output=True, text=True, env=env, timeout=600)


def keep_remote(session):
    ka = '''import json, time, urllib.request
n = 0
while True:
    n += 1
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open("http://127.0.0.1:5001/sdapi/v1/sd-models", timeout=10) as r:
            d = json.load(r)
        print(f"{ts} alive#{n} model={d[0].get('model_name','?')}", flush=True)
    except Exception as e:
        print(f"{ts} alive#{n} (probe {type(e).__name__})", flush=True)
    time.sleep(45)
'''
    ssh(session, "cat > /content/keepalive.py <<'PYEOF'\n" + ka + "PYEOF")
    ssh(session, "cd /content && (nohup python keepalive.py > /content/keepalive.log 2>&1 &) ; sleep 3; tail -2 /content/keepalive.log")


def keep_browser(session):
    url = cli("--auth=adc", "url", "-s", session).strip().splitlines()[-1]
    if not url.startswith("http"):
        print("!! 拿不到网页地址:", url[:120])
        return
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.connect_over_cdp(CDP)
        ctx = b.contexts[0]
        page = ctx.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=120000)
        time.sleep(10)
        # 注入页面内心跳：即使 CDP 断开，页面自己每 60 秒打一次后端，维持会话不被判闲置
        try:
            page.evaluate("""() => {
                if (window.__wbKeepalive) return 'already';
                window.__wbKeepalive = setInterval(() => {
                    fetch('/api/kernels/list', {credentials: 'include'}).catch(() => {});
                    fetch('/drive/v3/internal/userdata', {credentials: 'include'}).catch(() => {});
                }, 60000);
                return 'ok';
            }""")
        except Exception as e:
            print("心跳注入失败:", type(e).__name__)
        print("Chrome 已挂 Colab 页面:", page.title()[:50], "| 心跳已注入")
        # 不 close browser：标签页留在 Chrome 里持续保活


def cmd_status():
    print("=== 会话 ===")
    print(cli("--auth=adc", "sessions").strip() or "(无)")
    for line in cli("--auth=adc", "sessions").splitlines():
        if line.startswith("["):
            name = line[1:].split("]")[0]
            print(f"\n--- {name} ---")
            print(cli("--auth=adc", "status", "-s", name).strip())
            print("服务:", ssh(name, "curl -s -m 6 http://127.0.0.1:5001/sdapi/v1/sd-models | head -c 60").strip()
                  or "(无响应)")
            print("keepalive:", ssh(name, "tail -1 /content/keepalive.log 2>/dev/null").strip() or "(未启动)")


def cmd_keep(session):
    print("=== 远端 keepalive ===")
    print(keep_remote(session))
    print("=== 浏览器挂页面 ===")
    keep_browser(session)


def cmd_run(session, script, extra=""):
    upload(script, "/content/" + os.path.basename(script), session)
    name = os.path.basename(script)
    ssh(session, f"cd /content && (nohup python {name} > /content/{name}.log 2>&1 &) ; sleep 2; echo STARTED {name}")
    print(f"已在 {session} 后台跑 {name}，日志: /content/{name}.log")


def cmd_stop(session):
    print(cli("--auth=adc", "stop", "-s", session).strip())


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(0)
    act = sys.argv[1]
    if act == "status":
        cmd_status()
    elif act == "keep" and len(sys.argv) >= 3:
        cmd_keep(sys.argv[2])
    elif act == "run" and len(sys.argv) >= 4:
        cmd_run(sys.argv[2], sys.argv[3])
    elif act == "stop" and len(sys.argv) >= 3:
        cmd_stop(sys.argv[2])
    else:
        print(__doc__)
        sys.exit(1)
