# Git 开发工作流

## 1. 分支定位

`main` 始终保持可构建、质量报告为 PASS 的状态。功能开发使用短生命周期分支：

```text
feature/b0-full-context-cot
feature/b1-flat-rag
feature/b2-graphrag
feature/a1-hier-index
feature/a2-hier-reasoning
feature/full-paper-method
```

数据校对单独使用：

```text
data/author-review-warheads
data/author-review-scenarios
data/reconstructed-v1.0.1
```

这样能避免“数据变化”和“算法变化”同时发生，导致实验差异无法解释。

## 2. 标签

- `reconstructed-v1.0.0`：当前数据集冻结版本。
- 后续数据修订采用 `reconstructed-v1.0.1`、`reconstructed-v1.1.0`。
- 系统实验里程碑可使用 `experiment-b1-v1` 等独立标签。

每个实验结果必须记录 Git commit 和 dataset tag，而不能只记录文件名。

## 3. 日常开发

开始一个方法：

```bash
git switch main
git switch -c feature/b0-full-context-cot
```

开发和提交：

```bash
make verify
git status
git add <本次相关文件>
git commit -m "feat(b0): implement full-context baseline"
```

合并前再次执行：

```bash
make verify
```

## 4. 修改数据集

只修改人工源定义：

```text
scripts/dataset/reconstructed_v1_source.py
```

然后执行：

```bash
make verify
```

提交时同时包含：

- 源定义变更；
- 重新生成的数据文件；
- Gold、KG 和检索文档；
- `RELEASE.json`、`SHA256SUMS`；
- 质量报告；
- `CHANGELOG.md` 和版本更新。

不要直接修改生成的 JSONL 后只提交结果，否则下一次构建会覆盖修改。

## 5. 实验产物管理

- `runs/` 和 `artifacts/` 默认不进入 Git。
- 实验配置、评价代码和小型汇总表应提交。
- 大型原始响应、模型缓存、向量索引和中间文件放在忽略目录。
- 每次正式实验保存：Git commit、数据版本、数据哈希、Prompt 版本、模型配置和随机种子。

## 6. Commit 建议

```text
feat(b0): ...       新方法能力
data(v1.0.1): ...  数据修订
fix(eval): ...      评价或验证修复
test: ...           测试
docs: ...           文档
chore: ...          构建与维护
```

一次提交尽量只改变一个实验变量。尤其不要在同一提交里同时改数据 Gold、Prompt 和检索参数。

