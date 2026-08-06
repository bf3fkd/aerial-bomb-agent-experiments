# 统一接口与系统架构

## 1. 架构原则

统一点放在端到端方法接口、数据 Schema、评价入口和 Trace 规范上；不要求所有方法实现相同的检索器、图结构或 Agent 节点。

```text
ExperimentRunner
        │
        ▼
MethodRegistry ──> DesignMethod.prepare(...)
        │          DesignMethod.solve(...)
        │
        ├── FullContextCoTMethod
        ├── FlatRAGMethod
        ├── GraphRAGMethod
        ├── HierIndexSingleMethod
        ├── FlatHierReasoningMethod
        └── FullHierarchicalMethod
        │
        ▼
EvaluatorSuite ──> Metrics + ValidationReport + RunTrace
```

## 2. 方法接口草案

```python
class DesignMethod(Protocol):
    method_id: str

    def prepare(self, dataset: DatasetSnapshot) -> ArtifactRef:
        """生成本方法需要的离线产物；无需索引的方法返回 no-op 产物。"""

    def solve(
        self,
        request: DesignRequest,
        config: RunConfig,
    ) -> DesignResult:
        """完成一次端到端方案生成。"""
```

## 3. 公共输入草案

```text
DesignRequest
├── task_id
├── requirement_text
├── explicit_constraints[]
├── expected_subsystem_slots[]（仅在实验协议允许时提供）
└── metadata

RunConfig
├── run_id
├── method_id
├── dataset_version
├── prompt_version
├── model_config
├── retrieval_config
├── random_seed
└── trace_level
```

## 4. 公共输出草案

```text
DesignResult
├── run_id
├── task_id
├── method_id
├── status
├── requirement_spec
├── solution
│   ├── modules[]
│   │   ├── subsystem_slot
│   │   ├── module_id
│   │   ├── module_name
│   │   └── rationale
│   └── overall_rationale
├── evidence_refs[]
├── requirement_validation
├── engineering_validation
├── trace_ref
└── usage
    ├── latency_ms
    ├── input_tokens
    ├── output_tokens
    └── llm_call_count
```

## 5. 层次推理状态

论文所需的记忆采用结构化运行状态：

```text
ReasoningState
├── run_id
├── enhanced_requirement
├── global_constraints[]
├── active_communities[]
├── branch_contexts{}
├── evaluation_records[]
├── pruned_communities[]
├── candidate_modules[]
└── selected_modules[]
```

单个分支 Evaluator 接收：

```text
EvaluatorContext
├── enhanced_requirement
├── current_node_id
├── current_node_summary
├── ancestor_path[]
├── accumulated_constraints[]
└── inherited_decisions[]
```

分支状态应从父状态复制/派生。不同分支不能通过共享聊天消息相互污染。

## 6. Trace 与业务输出分离

`DesignResult` 只承载跨方法可比较的数据。以下内容进入 `RunTrace`：

- 完整 Prompt 和模型原始响应；
- 检索候选、相似度和排名；
- 社区树节点和摘要版本；
- 每个 Evaluator 的输入、评分和理由；
- 剪枝阈值和被剪枝节点；
- 状态快照与检查点；
- 解析失败、重试和异常；
- 依赖、模型、Prompt、数据集和代码版本。

## 7. 目录结构候选

正式开始编码时，建议演化为：

```text
src/aerial_bomb_agent/
├── domain/
├── methods/
├── retrieval/
├── knowledge/
├── workflows/
├── evaluation/
├── tracing/
└── providers/

configs/
├── methods/
├── models/
└── experiments/

tests/
experiments/
artifacts/
runs/
```

当前不提前创建空代码目录，待数据 Schema 确认后再初始化。

