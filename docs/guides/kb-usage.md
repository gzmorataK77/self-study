---
title: 知识库使用指南
tags: 知识库, 指南
date: 2026-12-01
description: 增量构建、搜索、标签过滤与 GitHub 同步的完整说明。
---

# 知识库使用指南

## 增量迭代是怎么工作的

构建脚本会计算每个文档的 SHA-256 哈希，并和 `.kb-state.json` 中的记录比对：

- **新增文档**：解析并加入索引
- **内容变更**：重新解析，更新摘要、标签和正文
- **未变化**：直接复用缓存，不重复解析
- **已删除**：从索引中移除

然后重新生成 `kb/INDEX.md`、`kb/search-index.json` 和 `kb/site/index.html`。

## 本地搜索

用浏览器打开 `kb/site/index.html`：

- 顶部搜索框支持标题、正文、标签的全文匹配
- 标签按钮用于过滤
- 左侧列表点击即可阅读，右侧「查看源文档」跳回 Markdown

## 同步到 GitHub

```bash
python scripts/sync.py
```

它会：构建索引 → `git add -A` → 提交 → `git push`。如果没有变更则不会创建空提交。

如果只想本地提交：

```bash
python scripts/sync.py --no-push
```

## 强制全量重建

当你修改了构建脚本本身，或怀疑缓存不一致时：

```bash
python scripts/build_kb.py --force
```
