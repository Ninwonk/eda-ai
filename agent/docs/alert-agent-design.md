# 报警自动决策与通知 Agent 设计方案

状态：A、B、C 三个阶段已实现（2026-09-17）。本文是设计依据；实现与本文的差异见第 13 节。
日期：2026-09-17
范围：Part 4（AI Agent）首个落地能力。只做“无人值守的报警决策与通知”，不做聊天窗；主动查询与制定 DCP 继续通过现有 MCP 接入 Claude Desktop / Claude Code。

---

## 1. 目标与非目标

### 1.1 目标

1. 设备出现异常（Exception）、普通事件（Event）或参数越界（Data）时，系统能在无人操作的情况下判断是否需要通知人，并通过邮件 / Teams 等渠道发出通知。
2. 报警策略可以由用户在 Claude Desktop 这类 MCP 客户端里用自然语言创建、修改、删除。例如：
   - “当监听到 `BondForceDeviationDetected` 事件时通知我。”
   - “`HeadTemperature` 连续 30 秒超过 85 就发邮件给工艺组。”
   - “`AlignmentDrift` 报警时先看一下最近 10 分钟 `AlignmentAccuracy` 的趋势，你觉得有必要再通知。”
3. 策略、触发记录、决策记录都可追溯，且能在 Claude Desktop 里查到（“刚才那条报警为什么没通知”）。
4. LLM 供应商可替换（Anthropic / OpenAI / Gemini / 本地 Ollama），不绑定单一模型。
5. 所有写操作沿用现有治理层：分类、审批开关、审计事件。

### 1.2 非目标

- 不做自建聊天 UI。
- 不做跨天的人工审批流（“Agent 提议，等人确认后执行”）。该流程留给后续版本，见第 10 节。
- 不做 SPC 规则（Western Electric / Nelson）。`data_threshold` 触发器的设计保留扩展位。
- 不在 Agent 里做写设备操作（定义 / 激活 DCP）。Agent 只读数据、只发通知。

---

## 2. 关键设计决策

| 决策 | 选择 | 理由 |
|---|---|---|
| Agent 框架 | Pydantic AI | 多模型原生支持、结构化输出最稳、原生 MCP 客户端（streamable HTTP + 自定义 header）、全 asyncio、依赖注入便于 dry-run 测试。详见对话记录中的框架对比。 |
| 策略存放位置 | SDK 层（`eda_sdk/alerting/`），通过 MCP 工具增删改查 | 策略是共享数据，Claude Desktop 和 Agent 都要访问；放在共享 MCP 服务里才是单一事实来源。 |
| 规则匹配位置 | SDK 层，挂在 `EdaConsumer.receive` 观察者上 | 匹配是确定性逻辑，与数据同进程可做到事件驱动、零丢失；`eda_test_alert_policy` 回放历史复用同一匹配器；Agent 重启不丢触发。 |
| Agent 进程形态 | 独立进程，作为 MCP 客户端连接共享服务 | LLM 密钥、SMTP 凭据不进共享服务；Agent 崩溃不影响数据采集；与用户已有心智模型一致（“两边都连同一个 mcp_service.py”）。 |
| Agent 拉取触发的方式 | 轮询 `eda_poll_alert_triggers`（cursor + ack） | 现有 HTTP 服务无 SSE（`GET /mcp` 返回 405），notify-then-query 也未在生产路径接线。cursor 轮询最简单可靠，后续可换成 SSE 而不改 Agent 逻辑。 |
| LLM 介入范围 | 只在策略声明 `decision_mode: llm_decide` 时调用；`notify_always` 和 `log_only` 完全走代码 | 控制成本和延迟；报警风暴时不让模型成为瓶颈。 |
| 通知动作 | 先 dry-run（只写决策记录），验证决策质量后再接真邮件 | 避免误报直接骚扰用户。 |
| 写操作治理分类 | 策略 CRUD 归 `DATA_COLLECTION_WRITE` | 复用 `require_approval_for_dcp_write` 开关和 adapter 里现成的 `approval_token` 管道；运维可用 `operation_overrides` 改类而不改代码。 |

---

## 3. 总体架构

```
                         ┌────────────────────────────────────────────┐
                         │  Claude Desktop / Claude Code / Codex       │
                         │  自然语言 → eda_create_alert_policy        │
                         │  追溯     → eda_query_alert_decisions      │
                         └──────────────────┬─────────────────────────┘
                                            │ MCP (HTTP :53100)
┌───────────────────────────────────────────▼──────────────────────────────────┐
│  mcp_service.py（共享 MCP 服务，一个进程）                                    │
│                                                                              │
│   EdaMcpAdapter ── GovernedEdaService ── EdaService                          │
│         │                                   │                                │
│   新增工具组 alert_policies                 │  EdaConsumer.receive()          │
│                                             │      │ observer(record)        │
│                                             ▼      ▼                         │
│                                   AlertEngine（eda_sdk/alerting/）           │
│                                     · PolicyMatcher（确定性）                │
│                                     · 生成 AlertTrigger                      │
│                                             │                                │
│                                   AlertStorePort（policies / triggers /      │
│                                                  decisions，SQLite）         │
└──────────────────────────────────────────────────────────────────────────────┘
                                            ▲ MCP (HTTP :53100)
                                            │ eda_poll_alert_triggers
                                            │ eda_query_* (LLM 取上下文)
                                            │ eda_record_alert_decision
┌───────────────────────────────────────────┴──────────────────────────────────┐
│  agent/alert_agent（独立进程）                                                │
│                                                                              │
│   TriggerPoller ─▶ Suppressor（冷却 / 去重 / 风暴熔断）                       │
│                          │                                                   │
│            ┌─────────────┼─────────────────┐                                 │
│      notify_always   llm_decide        log_only                              │
│            │             │                 │                                 │
│            │      DecisionAgent            │                                 │
│            │      (Pydantic AI,            │                                 │
│            │       output=AlertDecision,   │                                 │
│            │       toolset=MCP eda_query_*)│                                 │
│            └─────────────┼─────────────────┘                                 │
│                          ▼                                                   │
│                     Notifier（log / smtp / teams_webhook）                    │
│                          │                                                   │
│                          ▼                                                   │
│              eda_record_alert_decision（写回共享服务，供追溯）                │
└──────────────────────────────────────────────────────────────────────────────┘
```

数据流分三段：

1. **采集 → 触发（共享服务内，事件驱动）**：每条记录进 `EdaConsumer.receive` 后，观察者把记录交给 `AlertEngine`，与已启用策略匹配，命中即写一条 `AlertTrigger`。
2. **触发 → 决策（Agent 进程，轮询）**：Agent 按 cursor 拉取新触发，先做代码层抑制，再按策略的 `decision_mode` 决定是否调用 LLM。
3. **决策 → 通知 → 回写**：Notifier 发送；无论是否通知，都把 `AlertDecision` 写回共享服务，Claude Desktop 可查。

---

## 4. 领域模型

全部沿用仓库约定：`@dataclass(frozen=True)`，用 `record_to_dict` 序列化。放在 `sdks/python/eda_sdk/models/alerting.py`。

### 4.1 AlertPolicy

```python
@dataclass(frozen=True)
class AlertPolicy:
    policy_id: str                      # "ap-" + uuid4 hex[:12]
    name: str
    description: str
    equipment_name: str                 # 不支持通配，一条策略一台设备
    trigger: AlertTrigger               # 见 4.2
    decision: AlertDecisionConfig       # 见 4.3
    action: AlertActionConfig           # 见 4.4
    enabled: bool = True
    natural_language_source: str = ""   # 用户原话，供追溯与重新解释
    created_by: str = ""                # CallerIdentity.user_id / client_id
    created_at: datetime | None = None
    updated_at: datetime | None = None
    version: int = 1
```

### 4.2 AlertTriggerSpec（触发条件）

用 `kind` 区分三类，各自只用到相关字段。字段全部可选，校验在 `AlertPolicyValidator` 里做。

| kind | 字段 | 语义 |
|---|---|---|
| `event` | `event_name: str`、`attribute_filters: dict[str, str]` | 事件名精确匹配（大小写敏感，与 E125 元数据一致）；可选按 `attributes` 键值过滤。 |
| `exception` | `exception_name: str \| None`、`severity_min: str \| None`、`state: "set" \| "cleared" \| "any"` | 名字为空表示任意报警；`severity_min` 按 `info < warning < error < critical` 比较；默认只在 `set` 时触发。 |
| `data_threshold` | `parameter_name: str`、`operator: ">" \| ">=" \| "<" \| "<=" \| "==" \| "!=" \| "outside" \| "inside"`、`threshold: float`、`threshold_high: float \| None`、`sustain_seconds: float = 0` | `outside` / `inside` 用 `[threshold, threshold_high]` 区间；`sustain_seconds > 0` 表示条件需连续成立该时长才触发（首次成立时开始计时，中途不成立则重置）。 |

v1 不做 `composite`（多条件组合）；模型里预留 `kind` 枚举位，见第 10 节。

### 4.3 AlertDecisionConfig（决策方式）

```python
@dataclass(frozen=True)
class AlertDecisionConfig:
    mode: Literal["notify_always", "llm_decide", "log_only"] = "notify_always"
    llm_instructions: str = ""          # 只在 llm_decide 时使用，例如“若最近 10 分钟 BondForce 也在漂移则升级为 critical”
    context_window_minutes: int = 10    # LLM 取上下文的默认时间窗
    context_parameters: tuple[str, ...] = ()   # 建议 LLM 查看的参数；为空则由 LLM 自行决定
```

### 4.4 AlertActionConfig（通知方式与抑制）

```python
@dataclass(frozen=True)
class AlertActionConfig:
    channels: tuple[str, ...] = ("log",)          # "log" | "email" | "teams_webhook"
    recipients: tuple[str, ...] = ()              # 邮箱地址；teams 用 webhook 名
    severity: str = "warning"                     # 通知里展示的级别，不等于设备 severity
    message_template: str = ""                    # 为空则用默认模板；支持 {equipment_name} {event_name} {value} 等占位
    cooldown_seconds: int = 300                   # 同一策略两次通知的最小间隔
    max_notifications_per_hour: int = 12          # 超过则只记录不通知，并在下一条通知里附带“已抑制 N 条”
```

### 4.5 AlertTrigger（策略命中记录，共享服务生成）

```python
@dataclass(frozen=True)
class AlertTrigger:
    trigger_id: str                     # "at-" + uuid4 hex[:12]
    sequence: int                       # 单调递增，供 Agent cursor 使用
    policy_id: str
    policy_version: int
    equipment_name: str
    record_class: str                   # "event" | "exception" | "data"
    record_id: str                      # 命中的源记录
    matched_at: datetime                # received_at 基准
    equipment_time: datetime
    summary: str                        # 一句话，例如 "HeadTemperature=87.2 > 85 sustained 31s"
    snapshot: dict[str, Any]            # 源记录的 record_to_dict，供 Agent 无需回查即可判断
    state: Literal["pending", "acked"] = "pending"
```

### 4.6 AlertDecision（Agent 决策记录，Agent 写回）

```python
@dataclass(frozen=True)
class AlertDecision:
    decision_id: str
    trigger_id: str
    policy_id: str
    equipment_name: str
    decided_at: datetime
    decided_by: str                     # "rule" | "llm:<model string>" | "suppressed"
    notify: bool
    suppression_reason: str | None      # "cooldown" | "rate_limit" | "duplicate" | "storm_breaker" | None
    severity: str
    channels: tuple[str, ...]
    recipients: tuple[str, ...]
    summary: str                        # 通知正文首句
    reasoning: str                      # LLM 给出的理由；规则决策写固定文本
    evidence: tuple[dict[str, Any], ...]  # LLM 调用了哪些查询、看到了什么（工具名 + 参数 + 摘要）
    confidence: float | None
    delivery_status: str                # "dry_run" | "sent" | "failed:<reason>" | "skipped"
    dry_run: bool
```

`evidence` 字段对应 `docs/04-ai-agent-framework.md` §6.6 的要求：结论必须带数据窗口、查询参数和过滤条件。

---

## 5. SDK 层改动（`sdks/python/eda_sdk/`）

### 5.1 新包 `eda_sdk/alerting/`

| 文件 | 内容 |
|---|---|
| `models.py` | 4 节的 dataclass（也可放 `models/alerting.py`，由实现时定）。 |
| `validator.py` | `AlertPolicyValidator.validate(policy, metadata)`：字段合法性；`event_name` / `exception_name` / `parameter_name` 是否存在于 E125 元数据（不存在只 warn，不拒绝，因为仿真场景里有元数据外的名字，见第 9 节）；`recipients` 格式；`channels` 合法值。返回 `(errors, warnings)`。 |
| `matcher.py` | `PolicyMatcher.match(policy, record) -> AlertTrigger | None`。纯函数，无 IO。`data_threshold` 的 `sustain_seconds` 需要状态，由 `SustainTracker` 按 `(policy_id, parameter_name)` 记录首次成立时间。 |
| `engine.py` | `AlertEngine`：持有启用策略的内存快照 + `AlertStorePort`；`on_record(record)` 遍历匹配、写 trigger；`reload()` 在策略变更后刷新快照。所有异常吞掉并计数，绝不影响采集（与 receiver 里 Phase 4 telemetry 的 try/except 模式一致）。 |
| `store.py` | `AlertStorePort(Protocol)`：`initialize / upsert_policy / get_policy / list_policies / delete_policy / append_trigger / poll_triggers(after_sequence, limit) / ack_triggers(ids) / append_decision / query_decisions(filter)`。`InMemoryAlertStore`（测试用）+ `SqliteAlertStore`（aiosqlite，三张表，沿用 `_CREATE_*` 常量 + `_ensure_column` 迁移习惯）。 |

不改动 `SdkPersistencePort`。策略不是采集记录，混进历史存储会让 `InMemorySdkPersistence` 的结构化匹配悄悄失效。

### 5.2 `EdaConsumer` 增加观察者

`consumer/receiver.py`：

```python
RecordObserver = Callable[[DataRecord | EventRecord | ExceptionRecord | NotificationRecord], Awaitable[None]]

def add_observer(self, observer: RecordObserver) -> None: ...
```

在 `receive()` 的 store append 之后、telemetry 之前依次 `await` 每个观察者，单个观察者异常只记日志。这是通用能力：除了 `AlertEngine`，也可以顺手把 `EdaMcpAdapter._maybe_publish_notification` 接上，补齐 Phase 4 notify-then-query 在生产路径上未接线的缺口。

### 5.3 `EdaService` 新增方法

```python
async def create_alert_policy(self, policy: AlertPolicy) -> AlertPolicy
async def update_alert_policy(self, policy_id: str, changes: dict[str, Any]) -> AlertPolicy   # version + 1
async def delete_alert_policy(self, policy_id: str) -> None
async def set_alert_policy_enabled(self, policy_id: str, enabled: bool) -> AlertPolicy
async def get_alert_policy(self, policy_id: str) -> AlertPolicy
async def list_alert_policies(self, equipment_name: str | None = None, enabled_only: bool = False) -> list[AlertPolicy]
async def test_alert_policy(self, policy: AlertPolicy, time_range: TimeRange) -> list[AlertTrigger]   # 回放历史，不落库
async def poll_alert_triggers(self, after_sequence: int, limit: int = 100, equipment_name: str | None = None) -> list[AlertTrigger]
async def ack_alert_triggers(self, trigger_ids: list[str]) -> int
async def record_alert_decision(self, decision: AlertDecision) -> AlertDecision
async def query_alert_decisions(self, equipment_name=None, policy_id=None, time_range=None, notify_only=False, limit=None) -> list[AlertDecision]
```

构造参数新增 `alert_store: AlertStorePort | None = None`；`connect()` 里 `initialize()` 并注册观察者。`interfaces.py` 的 `PublicEdaService` 同步补充。

### 5.4 `GovernedEdaService`

`_OPERATION_CLASSIFICATION` 新增：

| 操作 | 类别 |
|---|---|
| `create_alert_policy` / `update_alert_policy` / `delete_alert_policy` / `set_alert_policy_enabled` | `DATA_COLLECTION_WRITE` |
| `record_alert_decision` / `ack_alert_triggers` | `DATA_COLLECTION_WRITE`（Agent 写回；建议部署时用 `operation_overrides` 降为 `diagnostic`，避免开启审批后 Agent 被卡住） |
| `get_alert_policy` / `list_alert_policies` / `test_alert_policy` / `poll_alert_triggers` / `query_alert_decisions` | `READ` |

`test_alert_policy` 与 `query_alert_decisions` 走现有查询边界（时间范围 ≤ `max_time_range_hours`，limit ≤ `max_query_limit`）。写包装器照抄 `activate_plan` 模板，读包装器照抄 `query_events`。

---

## 6. MCP 层改动（`mcp-server/mcp_server/`）

### 6.1 新工具组 `alert_policies`

| 工具 | 主要参数 | 返回 | 使用者 |
|---|---|---|---|
| `eda_create_alert_policy` | `name, equipment_name, trigger{...}, decision{...}, action{...}, description?, natural_language_source?, approval_token?` | `{success, policy, warnings[], correlation_id}` 或 `{approval_required, ...}` | Claude 客户端 |
| `eda_update_alert_policy` | `policy_id, changes{...}, approval_token?` | 同上 | Claude 客户端 |
| `eda_delete_alert_policy` | `policy_id, approval_token?` | `{success, policy_id}` | Claude 客户端 |
| `eda_set_alert_policy_enabled` | `policy_id, enabled` | `{success, policy}` | Claude 客户端 |
| `eda_list_alert_policies` | `equipment_name?, enabled_only?` | `{policies[], count}` | 两者 |
| `eda_get_alert_policy` | `policy_id` | `{policy}` | 两者 |
| `eda_test_alert_policy` | 与 create 相同的策略体 + `start_time?, end_time?`（默认最近 1 小时） | `{would_trigger_count, sample_triggers[≤20], warnings[]}` | Claude 客户端（创建前预演） |
| `eda_poll_alert_triggers` | `after_sequence, limit?, equipment_name?` | `{triggers[], next_sequence, has_more}` | Agent |
| `eda_ack_alert_triggers` | `trigger_ids[]` | `{acked}` | Agent |
| `eda_record_alert_decision` | `decision{...}` | `{success, decision_id}` | Agent |
| `eda_query_alert_decisions` | `equipment_name?, policy_id?, start_time?, end_time?, notify_only?, limit?` | `{decisions[], count, truncated}` | 两者 |

接入清单（对应探索报告的 checklist）：adapter 方法 → `tool_registry()` → `_TOOL_GROUPS["alert_policies"]` → `bootstrap.build_config` 追加组名（与 `"notifications"` 同法）→ `jsonrpc.py` 的 `TOOL_DESCRIPTIONS` + `TOOL_SCHEMAS` → `_operation_class_for_tool` 前缀表。

### 6.2 工具描述要引导 Claude 正确建策略

自然语言到策略的转换由 Claude 客户端里的模型完成，MCP 服务只提供结构化接口。所以 `eda_create_alert_policy` 的描述文字要写清楚工作流，这是整个“自然语言建策略”体验的关键：

> 创建报警策略前：(1) 用 `eda_get_events` / `eda_get_exceptions` / `eda_get_parameters` 确认名字存在，名字大小写敏感；(2) 用 `eda_test_alert_policy` 预演最近一小时会触发多少次，触发过多时建议用户加 `cooldown_seconds` 或 `sustain_seconds`；(3) 把用户原话写入 `natural_language_source`；(4) 用户没说通知方式时默认 `channels=["log"]`，并告诉用户当前是记录模式。返回值中的 `warnings` 必须转述给用户。

### 6.3 持久化配置

`bootstrap.py` 新增环境变量 `EDA_MCP_ALERT_DB`（默认 `data/mcp_alerts.sqlite`，相对仓库根；空字符串表示内存）。策略与决策必须跨重启保留，但历史数据存储仍保持 deque，不改 `bootstrap.py:295` 那一行。

---

## 7. Agent 进程（`agent/alert_agent/`）

### 7.1 目录

```
agent/
  alert_agent/
    __init__.py
    __main__.py          # python -m alert_agent
    config.py            # AlertAgentConfig，从环境变量 / YAML 读取
    mcp_client.py        # 对 POST /mcp JSON-RPC tools/call 的薄封装（poll / ack / record / query）
    poller.py            # TriggerPoller：cursor 轮询、批量 ack、断线重连退避
    suppressor.py        # 冷却、去重、每小时上限、风暴熔断
    decision.py          # DecisionAgent（Pydantic AI）+ AlertDecisionOutput schema
    notifiers/
      base.py            # Notifier Protocol
      log.py             # 写日志 + stdout，dry-run 默认
      smtp.py            # aiosmtplib
      teams.py           # Incoming Webhook（Adaptive Card）
    state.py             # 本地状态：cursor、每策略冷却时间戳（JSON 文件，Agent 重启可恢复）
    runner.py            # 主循环
  docs/
    alert-agent-design.md   # 本文
  agents/ chains/ notebooks/ tools/   # 现有空目录，保留
```

新增依赖（放 `pyproject.toml` 的可选组 `agent`，避免核心 SDK 引入 LLM 依赖）：`pydantic-ai-slim[anthropic,openai,mcp]`、`aiosmtplib`、`httpx`。

### 7.2 配置

| 变量 | 默认 | 说明 |
|---|---|---|
| `ALERT_AGENT_MCP_URL` | `http://127.0.0.1:53100/mcp` | 共享服务地址 |
| `EDA_MCP_BEARER_TOKEN` | 空 | 与服务端一致 |
| `ALERT_AGENT_CLIENT_ID` | `alert-agent` | 写入审计的 `agent_id`；服务端无 trusted proxy 时仅作标识 |
| `ALERT_AGENT_MODEL` | `deepseek:deepseek-chat` | Pydantic AI 模型字符串；需要对应供应商的 key（`DEEPSEEK_API_KEY` / `ANTHROPIC_API_KEY` / `OPENAI_API_KEY`），可写 `anthropic:claude-opus-5`、`openai:gpt-…`、`ollama:…` |
| `ALERT_AGENT_FALLBACK_MODEL` | 空 | 主模型失败时的备用模型（Pydantic AI `FallbackModel`） |
| `ALERT_AGENT_POLL_INTERVAL` | `2.0` 秒 | 轮询间隔；无触发时逐步退避到 10 秒 |
| `ALERT_AGENT_DRY_RUN` | `true` | 为 `true` 时所有 channel 都降级为 `log`，决策照常写回 |
| `ALERT_AGENT_MAX_LLM_PER_MINUTE` | `10` | LLM 调用全局上限，超出的触发按规则处理（`notify=false`，`suppression_reason=storm_breaker`） |
| `ALERT_AGENT_SMTP_*` / `ALERT_AGENT_TEAMS_WEBHOOK_<name>` | 空 | 通知渠道凭据 |

### 7.3 主循环

```
loop:
  triggers = poll(after=cursor)                       # eda_poll_alert_triggers
  for t in triggers:
      policy = policy_cache.get(t.policy_id, t.policy_version)   # miss 时 eda_get_alert_policy
      s = suppressor.check(policy, t)                 # cooldown / rate / duplicate / storm
      if s.suppressed:
          decision = rule_decision(t, notify=False, reason=s.reason)
      elif policy.decision.mode == "log_only":
          decision = rule_decision(t, notify=False, reason=None)
      elif policy.decision.mode == "notify_always":
          decision = rule_decision(t, notify=True)
      else:  # llm_decide
          decision = await decision_agent.run(t, policy)         # 见 7.4
      if decision.notify:
          decision = await notifier.send(decision, dry_run=config.dry_run)
          suppressor.mark_sent(policy, t)
      record(decision)                                # eda_record_alert_decision
  ack(triggers); cursor = next_sequence; persist state
```

一次批量最多处理 100 条触发。LLM 决策并发上限 3，避免同时对共享服务发起过多 `eda_query_*`。

### 7.4 DecisionAgent（Pydantic AI）

```python
class AlertDecisionOutput(BaseModel):
    notify: bool
    severity: Literal["info", "warning", "error", "critical"]
    summary: str = Field(max_length=300)
    reasoning: str
    evidence: list[EvidenceItem]          # tool_name, arguments, observation
    confidence: float = Field(ge=0, le=1)
    recommended_recipients: list[str] = []   # 只能是策略 recipients 的子集，Agent 侧校验

decision_agent = Agent(
    model=config.model,                  # 或 FallbackModel(primary, fallback)
    output_type=AlertDecisionOutput,
    deps_type=DecisionDeps,              # trigger, policy, clock, 只读
    toolsets=[MCPServerStreamableHTTP(config.mcp_url, headers=auth_headers,
                                      tool_prefix="eda",
                                      allow=["eda_query_collected_data", "eda_query_events",
                                             "eda_query_exceptions", "eda_get_current_exceptions",
                                             "eda_read_parameters", "eda_query_alert_decisions"])],
    system_prompt=DECISION_SYSTEM_PROMPT,
    retries=2,
)
```

要点：

- **工具白名单只有读操作。** 写工具（策略 CRUD、DCP）不暴露给决策模型。
- **system prompt 与模型无关。** 决策规则写成清单：只依据查到的数据下结论；`evidence` 必须列出每次查询；不确定时 `notify=true` 并降低 `confidence`（宁可多通知一次，不漏报）；`llm_instructions` 作为用户补充规则注入 user message。
- **输入是 trigger 快照 + 策略 + `llm_instructions`**，模型自行决定是否调用查询工具取上下文，`context_window_minutes` / `context_parameters` 作为提示。
- **成本控制**：`max_tokens` 适中；每次 run 有超时（30 秒），超时按规则通知并在 `reasoning` 标注 `llm_timeout`。
- **Anthropic 模型选择**：默认 `claude-opus-5`；若切到 `claude-fable-5-1` 需处理 `refusal` stop reason 并启用 server-side fallbacks，由 Pydantic AI 的 Anthropic provider 透传设置。

### 7.5 Notifier

`Notifier.send(decision, *, dry_run) -> AlertDecision`（返回带 `delivery_status` 的副本）。

- `log`：始终可用，写结构化日志。
- `smtp`：`aiosmtplib`，模板：标题 `[EDA {severity}] {equipment_name} {summary}`，正文含策略名、触发摘要、LLM 理由、证据列表、指向 Claude Desktop 追溯的提示（policy_id / decision_id）。
- `teams_webhook`：Adaptive Card，同样字段。
- 发送失败不重试超过 2 次；失败写 `delivery_status=failed:<reason>`，Agent 继续。

---

## 8. 端到端流程示例

### 8.1 自然语言建策略

1. 用户在 Claude Desktop：“当 BondForceDeviationDetected 事件出现时通知我，邮箱 a@b.c，十分钟内不要重复。”
2. Claude 调用 `eda_get_events` 确认事件名存在。
3. Claude 调用 `eda_test_alert_policy` 预演，得到最近一小时会触发 3 次。
4. Claude 调用 `eda_create_alert_policy`：`trigger={kind:event, event_name:BondForceDeviationDetected}`，`decision={mode:notify_always}`，`action={channels:[email], recipients:[a@b.c], cooldown_seconds:600}`，`natural_language_source=用户原话`。
5. 若服务端开启了 `EDA_MCP_REQUIRE_APPROVAL`，返回 `approval_required`，Claude 向用户转述 `risk_summary` 并要求审批 token，再次调用。
6. 返回 `policy_id` 与 `warnings`（例如“Agent 当前处于 dry-run，邮件不会真的发出”）。

### 8.2 运行时触发

1. 仿真器推送 `BondForceDeviationDetected` 事件 → `EdaConsumer.receive` → `AlertEngine.on_record` → 命中策略 → 写 `AlertTrigger(sequence=1042)`。
2. Agent 轮询到 `1042`，Suppressor 通过（距上次 > 600 秒），`notify_always` → 规则决策 `notify=true`。
3. Notifier 发邮件（dry-run 时只写日志），`eda_record_alert_decision` 写回 `delivery_status=dry_run`。
4. Agent ack，cursor 前进。

### 8.3 追溯

用户在 Claude Desktop：“刚才 AlignmentDrift 报警 Agent 为什么没通知？” → Claude 调用 `eda_query_alert_decisions(policy_id=…, limit=5)` → 看到 `notify=false, decided_by=llm:anthropic:claude-opus-5, reasoning="最近 10 分钟 AlignmentAccuracy 均值 0.31µm，在规格内，报警 8 秒后已 cleared"`，`evidence` 列出查询窗口。

---

## 9. 已知约束与风险

| 风险 | 影响 | 应对 |
|---|---|---|
| 仿真场景里的事件 / 报警名与 E125 元数据不一致（如 `ParticleCountHigh`、`SmokeWarning` 不在目录里；目录里许多名字没有任何场景产生） | 用户按元数据建的策略可能永远不触发；按场景名建的策略校验会 warn | Validator 只 warn 不拒绝；`eda_test_alert_policy` 回放历史让用户在建策略时就看到“过去一小时 0 次” |
| 共享服务历史存储是有界 deque（默认 14400 条） | `eda_test_alert_policy` 只能回放窗口内数据；`sustain_seconds` 回放在窗口边界可能不准 | 返回值带 `retention_limited` 提示 |
| 报警风暴 | LLM 调用与通知成本失控 | 三层：策略级 `cooldown` / `max_per_hour`；Agent 级 `MAX_LLM_PER_MINUTE`；共享服务级触发写入不受影响，只是 Agent 处理变慢 |
| Agent 与服务时钟不一致 | 冷却计算偏差 | 冷却以 trigger 的 `matched_at`（服务端 received_at）为准，不用 Agent 本地时钟 |
| `record_alert_decision` 归 WRITE 类，开启审批后 Agent 被卡住 | Agent 无法写回 | 部署文档要求同时设置 `operation_overrides={"record_alert_decision":"diagnostic","ack_alert_triggers":"diagnostic"}`；实现时在 `build_config` 里默认加上 |
| 无 trusted proxy 时每个 HTTP 请求都是新的匿名 identity | 审计里 Agent 的 `client_id` 不稳定；速率限制形同虚设 | Agent 在 `arguments` 里显式带 `client_id`；后续版本考虑 `x-client-id` + `trusted_proxy` 部署 |
| LLM 误判漏报 | 真正的问题没通知 | prompt 里明确“不确定时通知”；`llm_decide` 只建议用于噪声大的事件类策略，`exception` 类默认 `notify_always` |
| 自然语言到结构化策略的转换质量取决于客户端模型 | 策略建错 | 工具描述强制“先校验名字、再预演、再创建”；`natural_language_source` 保留原话便于人工核对 |

---

## 10. 分阶段实施

| 阶段 | 内容 | 验收 | 预估 |
|---|---|---|---|
| A. SDK + MCP 策略层 | `eda_sdk/alerting/` 全部；`EdaConsumer.add_observer`；`EdaService` 新方法；治理分类；11 个 MCP 工具；`EDA_MCP_ALERT_DB`；同时把 `_maybe_publish_notification` 接到观察者上 | 单测：matcher 三类触发（含 sustain）；SQLite store CRUD 与 poll/ack；治理分类 fail-closed 检查。集成：`multiple_alarms.yaml` 跑起来后 `eda_poll_alert_triggers` 能拉到触发；`test_stdio_json_contract.py` 更新工具清单 | 2 到 3 天 |
| B. Agent 骨架 + dry-run | `agent/alert_agent/` 全部，Notifier 只有 `log`；`llm_decide` 用 Pydantic AI `TestModel` 做单测，真实模型走手动验证 | 单测：Suppressor 边界；Poller 断线重连；DecisionAgent 用 `TestModel` / `FunctionModel` 验证 schema 与工具白名单。端到端：两个进程 + 仿真器，策略触发后 `eda_query_alert_decisions` 能查到 | 2 天 |
| C. 真实通知 + 文档 | `smtp` / `teams_webhook`；`docs/04-ai-agent-framework.md` 从 conceptual 改为 Part 4 首个能力；`docs/03-mcp-adapter.md` 加工具组；`docs/07-governance-contract.md` 加分类；CLAUDE.md 加运行命令 | 内网 SMTP 发出一封真实邮件；文档评审 | 1 到 2 天 |
| D. 后续（不在本次范围） | `composite` 触发器；SPC 规则；SSE 推送替代轮询；人工审批流（Agent 提议 → Teams 确认 → 执行）；`trusted_proxy` 部署下的稳定 Agent 身份 | — | — |

---

## 11. 已确认的决策（2026-09-17）

1. **收件人来源**：策略里直接写邮箱。邮箱由人在 Claude 等客户端用自然语言说出，由客户端模型填入 `action.recipients`。不做通讯录。
2. **策略写操作不需要审批**：策略 CRUD 与 Agent 写回（`record_alert_decision` / `ack_alert_triggers`）分类为 `DIAGNOSTIC`，不受 `require_approval_for_dcp_write` 开关影响，也不受降级只读模式限制（它们不触碰设备）。第 5.4 节的分类表以本节为准。
3. **Agent 部署位置**：与 `mcp_service.py` 同一台机器，走 loopback，不需要 bearer token。
4. **默认模型**：`deepseek:deepseek-chat`（用户当前只有 DeepSeek key），可通过 `ALERT_AGENT_MODEL` 切换到其他供应商。`deepseek-reasoner` 对工具调用支持有限，决策 Agent 需要调用查询工具，故不用它。
5. **通知渠道**：邮件通过 Resend API（`POST https://api.resend.com/emails`，`RESEND_API_KEY`）发送，不做 SMTP。Teams webhook 留到 D 阶段。`channels` 合法值因此为 `"log" | "email"`。

---

## 12. 参考

- `docs/04-ai-agent-framework.md` §6.1、§6.5（SPC Monitoring Agent）、§6.6（治理要求）
- `docs/07-governance-contract.md`（操作分类、审批 token）
- `docs/03-mcp-adapter.md` §5.7.1（共享服务）
- `mcp-server/mcp_server/adapter.py` 中 `eda_define_collection_plan`（受治理写工具模板）
- `sdks/python/eda_sdk/governance/governed_service.py` 中 `activate_plan` / `query_events`（包装器模板）
- Pydantic AI 文档：Agents、Output、MCP client、FallbackModel、Testing（`TestModel` / `FunctionModel`）

---

## 13. 实现记录（与设计的差异）

实现文件：

| 层 | 文件 |
|---|---|
| SDK | `sdks/python/eda_sdk/alerting/{models,validator,matcher,store,engine}.py`；`consumer/receiver.py` 新增 `add_observer`；`service.py` 新增策略方法；`governance/governed_service.py` 分类与包装器；`contract.py` alpha 表面 |
| MCP | `adapter.py` 11 个工具 + `alert_policies` 工具组；`jsonrpc.py` 描述与 schema；`config.py` 默认启用；`bootstrap.py` `EDA_MCP_ALERT_DB` + 观察者接线（同时补齐 notify-then-query） |
| Agent | `agent/alert_agent/{config,mcp_client,suppressor,state,decision,runner,__main__}.py`，`notifiers/{base,log,resend}.py`；根目录 `alert_agent_demo.py` |
| 测试 | `tests/test_eda_sdk/test_alerting.py`、`tests/test_mcp_server/test_alert_policy_tools.py`、`tests/test_agent/test_alert_agent.py` |

与第 4 到 7 节的差异：

1. **治理分类**：策略 CRUD 与 Agent 写回归 `DIAGNOSTIC`（第 11 节决策），不是第 5.4 节最初写的 `DATA_COLLECTION_WRITE`。
2. **通知渠道**：只有 `log` 与 `email`（Resend HTTP API），没有 SMTP 和 Teams。
3. **Agent 目录**：没有独立的 `poller.py`，轮询逻辑在 `runner.py`；本地状态是 JSON 文件 `data/alert_agent_state.json`（cursor + 各策略冷却时间戳）。
4. **MCP 客户端**：Agent 的轮询 / ack / 写回走自己的轻量 JSON-RPC 客户端（`mcp_client.py`），只有 LLM 决策用 Pydantic AI 的 `MCPToolset`（`filtered` 到只读工具白名单）。这样轮询不依赖 Pydantic AI 版本。
5. **`AlertTrigger.sequence`**：SQLite 用自增主键，内存实现用计数器；`eda_poll_alert_triggers` 多取一条来计算 `has_more`。
6. **Pydantic AI 版本**：2.44，MCP 客户端类为 `pydantic_ai.mcp.MCPToolset(url, headers=...)`，与设计时假设的 `MCPServerStreamableHTTP` 不同。
7. **首次启动**：`--skip-backlog` 让新 Agent 从最新触发之后开始，避免把历史触发全部通知一遍。
8. **LLM 失败策略**：超时、异常、每分钟预算耗尽时按规则通知（`notify=true`，`confidence=0.5`），理由写入 `reasoning`，宁多报不漏报。

运行方式见 [alert-agent-usage.md](alert-agent-usage.md)。
