# reconstructed-v1.0.0 数据重建说明

## 定位

`reconstructed-v1.0.0` 是依据论文公开证据构建的内部研究基准，不是遗失原始数据的恢复副本。它用于尽快推进 Agent/RAG 方法实现，同时保留作者后续校对和替换数据的空间。

## 来源等级

| 等级 | 含义 |
|---|---|
| `paper_exact` | 论文中明确打印的 ID、名称、数量、关系或场景文本 |
| `author_confirmed` | 后续由论文作者确认的内容 |
| `inferred` | 根据论文结构和案例合理推断的内容 |
| `synthetic` | 为形成可运行实验而受控合成的内容 |

每个模块和场景都包含字段级 `provenance`，并带 `confidence`、`source_ref` 和 `review_status`。

## 组成

- 33 个标准化概念模块，按六个子系统组织；
- 16 个概念级接口；
- 模块级检索文档；
- 从模块确定性派生的知识图谱节点和边；
- 10 个冻结测试场景和 4 个开发场景；
- 确定性兼容/约束规则；
- 由规则枚举产生的 Gold 标注；
- JSON Schema、版本清单和 SHA-256 清单。

## 重建边界

- 不包含制造参数和操作流程；
- 数值属性是 1—5 或 1—3 的概念等级，不表示真实工程量；
- 合成名称、属性和兼容关系必须由作者在对外发布前复核；
- 主测试集只能用于最终评价，Prompt、Top-K 和剪枝阈值应使用开发场景调整。

## 已恢复的论文关键证据

- 数据规模：33 个模块、10 个测试场景；
- 六个完整方案模块槽位；
- Table 2 的 8 个模块 ID 与名称；
- Figure 5 的 7 个 Warhead ID；
- `CTRL-GUIDE-LINK`、`SCS-ACT-ELEC` 和 `GDS-COMP-MAIN` 的兼容关系；
- 低成本反车队案例；
- 强化固定目标的结构化 Prompt 示例；
- 论文领域本体和三项评价指标。

## Gold 生成

Gold 不是由被测 LLM 生成。构建脚本枚举六个模块槽位的所有组合，并依次检查：

1. 每个槽位恰好一个模块；
2. 模块类型与槽位一致；
3. 必需接口闭合；
4. 依赖闭合且不存在冲突；
5. 槽位级标签、成本、可靠性和环境要求；
6. 系统总成本和平均可靠性。

有效组合的并集用于检索相关性标注；作者指定的参考组合必须通过同一规则集。

## 可重复构建

```bash
python3 scripts/dataset/build_reconstructed_dataset.py
python3 scripts/dataset/validate_reconstructed_dataset.py --write-report
python3 -m unittest discover -s tests -v
```

构建脚本不需要第三方 Python 包。
