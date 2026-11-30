#!/usr/bin/env python3
"""构建知识库并把变更提交、推送到 GitHub。

用法：
  python scripts/sync.py                 # 构建 + 提交 + 推送
  python scripts/sync.py --no-push       # 只构建 + 本地提交
  python scripts/sync.py -m "说明"       # 指定提交信息
"""

from __future__ import annotations

import argparse
import datetime as dt
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run(cmd: list[str], capture: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd, cwd=ROOT, text=True, encoding="utf-8", capture_output=capture
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="同步知识库到 GitHub")
    parser.add_argument("--no-push", action="store_true", help="只提交到本地，不推送")
    parser.add_argument("-m", "--message", default=None, help="自定义提交信息")
    args = parser.parse_args()

    build = run([sys.executable, "scripts/build_kb.py"])
    if build.returncode != 0:
        return build.returncode

    if run(["git", "rev-parse", "--is-inside-work-tree"], capture=True).returncode != 0:
        run(["git", "init", "-b", "main"])

    if not run(["git", "config", "user.name"], capture=True).stdout.strip():
        run(["git", "config", "user.name", "Knowledge Base Bot"])
    if not run(["git", "config", "user.email"], capture=True).stdout.strip():
        run(["git", "config", "user.email", "kb@local.invalid"])

    run(["git", "add", "-A"])
    status = run(["git", "status", "--porcelain"], capture=True)
    if not status.stdout.strip():
        print("没有变更，无需提交。")
        return 0

    message = args.message or f"kb: 更新知识库 {dt.datetime.now().strftime('%Y-%m-%d %H:%M')}"
    commit = run(["git", "commit", "-m", message])
    if commit.returncode != 0:
        print("本地提交失败。")
        return commit.returncode
    print(f"已提交：{message}")

    if args.no_push:
        print("已跳过推送（--no-push）。")
        return 0

    remotes = run(["git", "remote"], capture=True).stdout.split()
    if "origin" not in remotes:
        print("未配置 origin 远程仓库，已保留本地提交。请先执行：")
        print("  git remote add origin <你的仓库地址>")
        return 1

    push = run(["git", "push"])
    if push.returncode != 0:
        print("推送失败：请确认 Git 凭据可用（HTTPS 需配置 PAT 或凭据管理器，SSH 需配置密钥）。")
        print("也可以直接让助手用 GitHub 连接器推送。 ")
        return push.returncode
    print("已推送到 origin。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
