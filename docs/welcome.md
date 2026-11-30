---
title: 欢迎使用本地知识库
tags: 知识库, 入门
date: 2026-12-01
description: 这个仓库是一个可迭代的本地知识库：文档是源，索引和站点自动生成。
---

# 欢迎使用本地知识库

这是一个**文档驱动**的知识库：`docs/` 里的 Markdown 是唯一数据源，其余内容都由脚本生成。

## 目录结构

| 路径 | 作用 |
| --- | --- |
| `docs/` | 你写的源文档（Markdown） |
| `kb/INDEX.md` | 自动生成的 GitHub 可浏览索引 |
| `kb/search-index.json` | 结构化索引，供其他工具消费 |
| `kb/site/index.html` | 本地可搜索的知识库站点 |
| `.kb-state.json` | 增量构建缓存（记录文档哈希） |
| `scripts/` | 构建与同步脚本 |

## 日常流程

1. 在 `docs/` 中新增或修改 `.md` 文档。
2. 运行 `python scripts/build_kb.py`，只处理变化过的文档。
3. 运行 `python scripts/sync.py`，提交并推送到 GitHub。

> 也可以直接双击 `sync.bat`（Windows），它会依次执行构建、提交、推送。

## 文档格式

在文档开头可选地写 frontmatter：

```yaml
---
title: 文档标题
tags: 标签一, 标签二
date: 2026-12-01
description: 一句话摘要
---
```

不写也能用：标题会取第一个 `# 标题` 或文件名，日期取文件修改时间。
