# reconstructed-v1.0.0 数据目录

本目录包含依据论文公开信息重建的内部研究数据集。它不是遗失原始数据的恢复副本，所有推断和合成内容均保留来源标记，等待论文作者后续校对。

## 发布状态

- 版本：`reconstructed-v1.0.0`
- 状态：`internal_provisional_pending_author_review`
- 规模：33 个模块、10 个测试场景、4 个开发场景
- 语言：英语
- 使用边界：概念级检索、组合和兼容性验证

## 文件结构

```text
data/
├── VERSION
├── RELEASE.json
├── SHA256SUMS
├── dataset_card.md
├── AUTHOR_REVIEW_CHECKLIST.md
├── evidence/
│   └── paper_evidence.jsonl
├── reconstructed/
│   ├── modules.jsonl
│   ├── interfaces.json
│   ├── ontology.json
│   ├── validation_rules.json
│   ├── retrieval_documents.jsonl
│   ├── kg_nodes.jsonl
│   └── kg_edges.jsonl
├── benchmarks/
│   ├── dev_scenarios.jsonl
│   ├── core_test_10.jsonl
│   └── gold_annotations.jsonl
└── schemas/
    ├── module.schema.json
    ├── scenario.schema.json
    └── gold-annotation.schema.json
```

## 实验使用规则

- `dev_scenarios.jsonl` 用于 Prompt、Top-K、阈值和流程调试。
- `core_test_10.jsonl` 只用于冻结后的正式评价。
- `gold_annotations.jsonl` 只能交给评价器，不能进入检索索引或生成 Prompt。
- Flat RAG 默认索引 `retrieval_documents.jsonl`，一个模块对应一个文档。
- GraphRAG/层次索引默认使用 `kg_nodes.jsonl` 和 `kg_edges.jsonl`。
- 每次实验必须记录 `VERSION` 和 `SHA256SUMS`。

## 重建与校验

```bash
python3 scripts/dataset/build_reconstructed_dataset.py
python3 scripts/dataset/validate_reconstructed_dataset.py --write-report
python3 -m unittest discover -s tests -v
```

## 作者校对

优先查看 [AUTHOR_REVIEW_CHECKLIST.md](AUTHOR_REVIEW_CHECKLIST.md)。建议先校对论文中仅出现 ID、未公开全名的模块，再校对合成模块属性和场景 Gold。
