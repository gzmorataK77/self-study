# 本地知识库

一个文档驱动、可增量迭代、并同步到 GitHub 的个人知识库。

## 它是什么

- `docs/` 中放 Markdown 文档，作为唯一数据源
- 脚本自动解析文档，生成索引、标签页和本地可搜索站点
- 只重新解析新增或变更的文档，删除文档会同步从索引移除
- 一键提交并推送到 GitHub，保留完整历史版本

## 快速开始

```bash
# 1. 构建索引
python scripts/build_kb.py

# 2. 打开本地站点（浏览器）
kb/site/index.html

# 3. 文档更新后，构建 + 提交 + 推送
python scripts/sync.py
```

Windows 用户也可以直接双击 `sync.bat`。

## 文档格式

```yaml
---
title: 文档标题
tags: 标签一, 标签二
date: 2026-12-01
description: 一句话摘要
---
```

frontmatter 全部可选；缺失时自动从标题、文件修改时间等推断。详细说明见 `docs/guides/kb-usage.md`。

想了解整体设计与扩展方向，见 `docs/architecture/framework-intro.md`。

## 生成物

| 文件 | 说明 |
| --- | --- |
| `kb/INDEX.md` | GitHub 上可直接浏览的索引 |
| `kb/search-index.json` | 结构化索引，便于其他程序接入 |
| `kb/site/index.html` | 本地搜索与阅读界面 |
| `.kb-state.json` | 增量缓存，记录文档哈希 |

## 同步说明

`scripts/sync.py` 使用本地 Git 推送，需要本机已配置 GitHub 凭据（HTTPS PAT 或 SSH 密钥）。
如果没有配置，可以先执行 `--no-push` 只做本地提交，再让助手通过 GitHub 连接器推送。
