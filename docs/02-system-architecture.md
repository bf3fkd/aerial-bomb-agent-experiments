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
EvaluatorSuite.evaluate(DesignResult, EvaluationDatasetView)
        │
        └──> EvaluationReport（不反馈给 DesignMethod）
```

## 2. 方法接口 v1

公共 Python 契约位于 `aerial_bomb_agent.contracts`。v1 采用严格字段、禁止额外字段并禁止模型字段重新赋值；后续优先通过新增可选字段保持兼容。

```python
class DesignMethod(Protocol):
    method_id: str

    def prepare(
        self,
        dataset: MethodDatasetView,
        config: RunConfig,
    ) -> PreparedArtifact: ...

    def solve(
        self,
        request: DesignRequest,
        artifact: PreparedArtifact,
        config: RunConfig,
        trace: TraceSink,
    ) -> CandidateSolution: ...
```

关键边界：

- 方法只返回候选方案，不自行计算评价结果；
- `ExperimentRunner` 负责将候选方案、运行状态、证据和用量包装为 `DesignResult`；
- `EvaluatorSuite` 独立读取 Gold 并评分，评价反馈不回流到 baseline；
- `MethodDatasetView` 只暴露模块和检索文档，不提供 Gold；
- 无需索引的方法仍返回一个可追溯的 no-op `PreparedArtifact`。

### 2.1 数据访问边界

```text
FileDatasetRepository
├── get_request / iter_requests ──> DesignRequest
├── method_view ──> MethodDatasetView
│   ├── iter_modules
│   └── iter_retrieval_documents
└── evaluation_view ──> EvaluationDatasetView
    ├── iter_modules
    ├── iter_gold_annotations / get_gold
    └── validation_rules
```

方法实现只能接收 `MethodDatasetView`，其中没有 Gold、验证规则或数据目录路径。评价器由运行器单独获得 `EvaluationDatasetView`。两个视图共享由 `SHA256SUMS` 内容计算出的快照哈希，以便确认输入数据与判题数据属于同一发布版本。

文件仓库在加载时保存 JSON 文本快照，迭代时返回新解析的记录，防止某次方法运行修改后污染后续运行。该边界用于防止实验代码误用 Gold，不替代操作系统级安全沙箱。

### 2.2 单任务运行流程

```text
ExperimentRunner.run_task
├── 校验 method / dataset version / dataset hash
├── 从仓库读取 DesignRequest
├── DesignMethod.prepare(MethodDatasetView)
├── DesignMethod.solve(..., TraceSink)
└── DesignResult + 独立 TraceEvent 序列
```

`InMemoryTraceSink` 为每个 `run_id` 自动分配从 0 开始的连续序号，因此 Runner 和方法实现不需要共享计数器。`trace_level=none` 时 Runner 向方法传入空 Trace sink。

当前 Runner 能区分 `success`、`invalid_output`、`method_error` 和显式抛出的 `timeout`。`timeout_seconds` 的真实中断能力由后续模型 Provider 或工作流执行层实现；本阶段不会创建后台线程强制终止方法。

### 2.3 方法注册与 Trace 持久化

`MethodRegistry` 只接受显式注册的 `DesignMethod`，按稳定 `method_id` 获取方法，并拒绝重复 ID。它不扫描 Python 模块，也不自动加载插件，因此正式实验的方法集合可以从配置精确重建。

`JSONLTraceSink` 每行追加一个完整 `TraceEvent`，以 `run_id` 独立分配连续序号。重新打开文件时会验证历史记录并从下一个序号继续；损坏 JSON 或序号缺口会直接报错。当前使用进程内锁保护同一个 sink 实例，不支持多个进程同时写同一文件。

## 3. 公共输入草案

```text
DesignRequest
├── task_id
├── requirement_text
├── explicit_constraints[]
├── required_slots[]
├── language
└── metadata

RunConfig
├── run_id
├── method_id
├── dataset_version
├── dataset_hash
├── prompt_version
├── model_provider / model_name
├── temperature / max_output_tokens
├── random_seed
├── timeout_seconds / max_retries
├── trace_level
└── method_params
```

`method_params` 承载检索 Top-K 等方法专属参数，避免 Flat RAG、GraphRAG 和层次推理的配置污染公共字段。

## 4. 公共输出 v1

```text
CandidateSolution
├── modules[]
│   ├── subsystem_slot
│   ├── module_id
│   ├── module_name（可选）
│   └── rationale
└── overall_rationale

DesignResult
├── run_id
├── task_id
├── method_id
├── status
├── solution（CandidateSolution，可选）
├── evidence_refs[]
├── usage
    ├── latency_ms
    ├── input_tokens
    ├── output_tokens
    └── llm_call_count
└── error_message（失败时必需）
```

`status` 的首版取值为：`success`、`invalid_output`、`unknown_module`、`model_error`、`method_error` 和 `timeout`。评价指标与验证报告不属于 `DesignResult`，由后续评价契约单独定义。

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

`DesignResult` 只承载跨方法可比较的生成结果。`TraceEvent` 通过 `TraceSink` 逐条写入；以下内容进入 `RunTrace`：

- 完整 Prompt 和模型原始响应；
- 检索候选、相似度和排名；
- 社区树节点和摘要版本；
- 每个 Evaluator 的输入、评分和理由；
- 剪枝阈值和被剪枝节点；
- 状态快照与检查点；
- 解析失败、重试和异常；
- 依赖、模型、Prompt、数据集和代码版本。

## 7. 目录结构候选

目录随增量逐步演化，不提前创建空目录：

```text
src/aerial_bomb_agent/
├── contracts.py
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

当前已创建契约、数据、运行时、注册、Trace、确定性规则和评价模块；其余目录在对应能力首次落地时创建。

## 8. B0 与模型 Provider

```text
FullContextCoTMethod.prepare
└── MethodDatasetView.iter_modules() ──> 完整 33 模块 Artifact

FullContextCoTMethod.solve
├── 版本化 system/user Prompt
├── LLMProvider.complete(LLMRequest)
├── DashScopeOpenAIProvider ──> deepseek-r1
├── CandidateSolution 严格解析
└── TraceEvent: llm.request / llm.response / llm.error / llm.parse_failed
```

`LLMProvider` 隔离方法逻辑和具体 SDK，测试使用确定性 Mock，真实适配器通过 `DASHSCOPE_API_KEY` 和百炼 OpenAI 兼容端点调用。密钥只在 Provider 初始化时由进程环境读取，不进入 `RunConfig`、Prompt 或 Trace。

Full Trace 保存完整消息、最终 `content` 和可选 `reasoning_content`；Basic Trace 只保存模型、Prompt 版本、Token 等元数据。Runner 监听标准 `llm.request` 和 `llm.response` 事件，把调用次数及 Token 汇总到 `DesignResult.usage`，但不会把评价结果反馈给 B0。

B0 单任务入口默认采用 300 秒超时和 8192 输出 tokens。`run.started` 保存完整且不含密钥的 `RunConfig`；Runner 结束且独立评价完成后，入口通过 `emit_experiment_outcome` 追加 `run.result` 与 `evaluation.completed`。因此 JSONL 同时保留模型原文、规范化结果和评价结果，但事件顺序仍保证评价发生在生成之后。
