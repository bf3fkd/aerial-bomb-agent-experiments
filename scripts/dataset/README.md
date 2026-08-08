# Dataset Build Scripts

本目录完整拥有 `reconstructed-v1.0.0` 的可重复构建流程。

## 文件职责

| 文件 | 职责 |
|---|---|
| `reconstructed_v1_source.py` | 人工可编辑的模块、接口、论文证据、场景和规则源定义 |
| `dataset_validation.py` | 调用公共规则核心，执行组合枚举和源数据完整性检查 |
| `build_reconstructed_dataset.py` | 生成 JSONL、KG、检索文档、Gold、Schema、发布清单和哈希 |
| `validate_reconstructed_dataset.py` | 独立读取发布产物并执行发布级质量检查 |

确定性方案规则的唯一实现位于 `src/aerial_bomb_agent/validation_rules.py`。数据构建与运行时评价共同调用该模块，禁止在脚本目录复制另一份规则。

## 标准命令

从项目根目录运行：

```bash
PYTHONPATH=src python3 scripts/dataset/build_reconstructed_dataset.py
PYTHONPATH=src python3 scripts/dataset/validate_reconstructed_dataset.py --write-report
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## 修改原则

1. 不直接编辑 `data/reconstructed/` 和 `data/benchmarks/gold_annotations.jsonl`。
2. 数据修订优先修改 `reconstructed_v1_source.py`。
3. 修改后重新构建、校验和运行测试。
4. 只有质量报告为 `PASS` 才提交数据变更。
5. 数据版本变化时同步更新 `VERSION`、`CHANGELOG.md` 和 Git 标签。
