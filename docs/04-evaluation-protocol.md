# 评价与复现实验规范

## 1. 论文核心指标

### 1.1 实体链接准确率

衡量每个必需模块槽位的生成描述或模块 ID，能否唯一映射到知识库中的真实模块。

实现时同时记录：

- 模块 ID 是否存在；
- 是否唯一；
- 模块所属子系统是否正确；
- 无法解析或多义解析的原因。

### 1.2 需求满足率

只有当一个任务的全部关键约束均满足时，该任务才记为成功。显式约束和由场景推导的隐式约束必须分开记录。

### 1.3 方案有效率

验证模块组合是否满足预定义工程规则，例如接口兼容性、必需模块完整性和关键依赖闭合。

### 1.4 当前统一评价输出

```text
EvaluationReport
├── dataset_version / dataset_hash / ruleset_id
├── status: passed | failed | not_evaluated
├── entity_linking
│   ├── passed / accuracy
│   ├── missing_slots / unexpected_slots
│   ├── unknown_module_ids
│   └── wrong_subsystem_module_ids
├── requirement_satisfaction
│   ├── satisfied
│   └── violation_rule_ids
├── solution_validity
│   ├── valid
│   └── violation_rule_ids
└── violations[]
    ├── rule_id
    ├── message
    └── details
```

实体链接准确率以“模块 ID 存在且属于指定子系统”的槽位数除以必需槽位数。需求满足要求实体链接完整，并且没有 `RULE-SLOT-CONSTRAINTS` 或 `RULE-SYSTEM-BUDGET` 违反。方案有效性采用共享确定性规则的最终 `valid` 结果。

规则核心只有一份，位于 `src/aerial_bomb_agent/validation_rules.py`；数据构建、Gold 重算和 `EvaluatorSuite` 共同调用。`EvaluatorSuite.evaluate` 只接收 `DesignResult` 与独立的 `EvaluationDatasetView`，评价结果不会返回给 `DesignMethod`。未成功生成方案的运行标记为 `not_evaluated`。

## 2. 补充指标

- `Recall@K`：Gold 模块是否进入检索结果。
- `MRR`：Gold 模块的倒数排名。
- 检索结果中的子系统覆盖率。
- 模块 ID 合法率和唯一解析率。
- 违反约束数量。
- 接口兼容规则通过率。
- 平均延迟、输入/输出 Token、LLM 调用次数。
- 多次运行的均值、标准差和成功率。

## 3. 公平比较规则

- 公平消融实验中，所有方法优先使用同一 LLM、温度、最大输出长度和输出 Schema。
- 论文配置复现实验与同模型公平实验分开报告。
- 所有方法使用同一数据快照和同一测试任务。
- 验证器、Gold 数据和规则集在所有方法间完全一致。
- Baseline 的验证结果不得反馈给生成过程，除非建立新的方法 ID。
- 测试任务不能用于调 Prompt、Top-K、阈值或 HDBSCAN 参数。
- 每个结果必须关联 dataset、prompt、model、method、code 和 dependency 版本。

## 4. 小数据集风险

33 个模块可能使 Full-context CoT 很容易获得较高实体链接准确率，也可能让 Flat RAG 的检索问题过于简单。因此除主实验外，建议增加：

- 相似名称/相似能力的干扰模块；
- 不相关模块；
- 不同规模知识库；
- 不同 Top-K；
- 隐含接口约束较多的困难任务。

扩展数据必须与原始 33 模块主实验分开报告。

## 5. 评价器优先级

1. 确定性程序规则。
2. 结构化数据比对。
3. 人工专家复核。
4. 无法程序化时才使用盲化 LLM Judge。

LLM Judge 不能看到方法名称，且其 Prompt、模型和版本必须固定。

## 6. 最小 Trace 要求

每次运行至少保存：

- `run_id`、`task_id`、`method_id`；
- 原始输入和规范化需求；
- 检索结果及分数；
- 最终结构化方案；
- 原始模型响应；
- 解析/重试记录；
- 三个核心指标和补充指标；
- 耗时和 Token；
- 所有版本标识。
