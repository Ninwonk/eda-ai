# 报警监控 Agent 使用说明

这份说明面向要跑演示或日常使用的人。设计背景与决策记录见 [alert-agent-design.md](alert-agent-design.md)。

它解决的问题：设备出现报警、事件或参数越界时，不用有人盯着 Claude，系统自己判断要不要通知人，并把通知发到邮箱；而“什么情况要通知谁”这条规则，是你在 Claude Desktop / Claude Code 里用一句话说出来的。

---

## 1. 组成与分工

```
你（Claude Desktop / Claude Code / Codex）
   │  自然语言："当 BondForceHigh 报警时发邮件给 ops@xxx"
   ▼
mcp_service.py（共享 MCP 服务）
   · 保存报警策略
   · 每条采集记录到达时匹配策略，命中就记一条“触发”
   ▼
alert_agent_demo.py（报警 Agent，独立进程）
   · 轮询触发 → 冷却 / 去重 → 按策略决定：直接通知 / 问 LLM / 只记录
   · 发邮件（Resend）
   · 把每次决策写回共享服务，你可以在 Claude 里追问
```

三个进程，两类角色：

| 角色 | 谁 | 用途 |
|---|---|---|
| 交互 | Claude Desktop 等 MCP 客户端 | 建策略、改策略、查设备数据、追溯“为什么没通知我” |
| 无人值守 | `alert_agent_demo.py` | 收触发、做决策、发通知 |

两边连的是同一个 `mcp_service.py`，看到的是同一份数据和策略。

---

## 2. 前置条件

| 项 | 要求 |
|---|---|
| Python 环境 | 已能跑 `uv run pytest` 的仓库环境 |
| Agent 依赖 | `uv sync --group agent`（安装 Pydantic AI 与供应商客户端，只装一次） |
| LLM key | `DEEPSEEK_API_KEY`（默认模型 `deepseek:deepseek-chat`）。只有 `llm_decide` 模式的策略会用到；纯规则策略不需要 key |
| 邮件 | Resend 账号：`RESEND_API_KEY` 和一个已在 Resend 验证过域名的发件地址。dry-run 阶段不需要 |
| MCP 客户端 | 已按 [mcp-server/CLAUDE-DESKTOP-接入指南.md](../../mcp-server/CLAUDE-DESKTOP-接入指南.md) 接好共享服务 |

---

## 3. 启动步骤

### 3.1 启动共享 MCP 服务

单机演示：

```powershell
uv run python mcp_service.py
```

LAN 演示（带 token，配合 `simulator_demo.py --config config/lan_demo.yaml`）：

```powershell
$env:EDA_MCP_BEARER_TOKEN = "JRc4yRZAPDciVJt6wd_ZztBaaKHaj28131IpDjGTOIM"
$env:EDA_MCP_DEMO_CONFIG = "config/lan_demo.yaml"
uv run python mcp_service.py --host 0.0.0.0
```

启动日志里有一行 `[mcp] alert policies stored in .../data/mcp_alerts.sqlite`，说明策略存储已就位。策略跨重启保留。

### 3.2 启动 Agent（先用 dry-run）

新开一个终端。**如果服务带 token 启动，这里要设同一个 token**，否则会提示 `the MCP service requires a bearer token`。

```powershell
$env:EDA_MCP_BEARER_TOKEN = "JRc4yRZAPDciVJt6wd_ZztBaaKHaj28131IpDjGTOIM"   # 服务没设 token 就跳过
$env:DEEPSEEK_API_KEY = "re_QxSNuWZy_Mi6C3HL3ivrpkbmgBgMDjwGS"                     # 只有 llm_decide 策略需要
uv run python alert_agent_demo.py --skip-backlog
```

看到这两行即正常：

```
[alert-agent] mcp=http://127.0.0.1:53100/mcp model=deepseek:deepseek-chat dry_run=True cursor=... state=data\alert_agent_state.json
[alert-agent] DRY RUN: emails are logged, not sent. Set ALERT_AGENT_DRY_RUN=false to send.
```

参数说明：

| 参数 | 作用 |
|---|---|
| `--skip-backlog` | 第一次启动时跳过已经存在的历史触发，只处理之后的新触发。建议演示时始终带上 |
| `--once` | 处理一批就退出，适合验证配置 |
| `--dry-run` / `--send` | 强制只记录 / 真发邮件，覆盖环境变量 |

Agent 的进度（处理到第几条触发、各策略的冷却时间）保存在 `data/alert_agent_state.json`，重启后接着跑。想从头来，删掉这个文件。

### 3.3 切换到真发邮件

dry-run 跑一段时间、在 Claude 里查过决策质量之后：

```powershell
$env:RESEND_API_KEY = "re_QxSNuWZy_Mi6C3HL3ivrpkbmgBgMDjwGS"
$env:ALERT_AGENT_EMAIL_FROM = "alerts@ninwonk.tech"
uv run python alert_agent_demo.py --send --skip-backlog
```

发件地址的域名必须在 Resend 后台验证过，否则 Resend 返回 422，决策记录里的 `delivery_status` 会是 `email=failed:http_422`。

---

## 4. 用自然语言建策略

在 Claude Desktop 里直接说。Claude 会自己调用 `eda_get_events` / `eda_get_exceptions` / `eda_get_parameters` 核对名字，用 `eda_test_alert_policy` 预演过去一小时会触发几次，再调用 `eda_create_alert_policy`。

### 4.1 三种触发类型的例子

**报警（Exception）**

> 当 `BondForceHigh` 报警出现时，发邮件通知 ops@example.com，十分钟内不要重复。

**普通事件（Event）**，也就是你说的“不是报警类型只是普通事件”的情况：

> 监听到 `BondForceDeviationDetected` 事件就通知我，邮箱 ning.wang@example.com。

**参数越界（Data threshold）**

> `HeadTemperature` 连续 30 秒超过 85 就通知工艺组 process@example.com，级别 critical。

**让 LLM 先判断再决定**

> `AlignmentDrift` 报警时，先看一下最近 10 分钟 `AlignmentAccuracy` 有没有持续变差，只有确实在漂移才通知 ops@example.com，否则只记录。

最后这条会生成 `decision.mode = llm_decide`，你说的判断规则会存进 `llm_instructions`，Agent 收到触发时把它和设备数据一起交给 DeepSeek 判断。

### 4.2 建好之后 Claude 会告诉你的事

- 策略 ID（`ap-xxxx`），改和删都用它。
- 预演结果：“过去一小时会触发 N 次”。0 次不一定是错，可能只是最近没发生。
- 警告列表。常见两条：
  - 名字不在设备元数据里。仿真器的部分场景会发元数据里没有的名字（如 `ParticleCountHigh`），这条策略照样能触发，只是提醒你核对拼写。
  - 通知渠道只有 `log`。你没说邮箱时会这样，策略只记录不通知。

### 4.3 管理策略

也是自然语言：

> 列出所有报警策略。
> 把 BondForceHigh 那条的冷却改成 30 分钟。
> 先把 HeadTemperature 那条停掉。
> 删掉 ap-xxxx。

对应工具：`eda_list_alert_policies`、`eda_update_alert_policy`、`eda_set_alert_policy_enabled`、`eda_delete_alert_policy`。策略写操作不需要审批。

---

## 5. 看 Agent 做了什么

### 5.1 在 Claude 里追溯

> 刚才 AlignmentDrift 报警 Agent 为什么没通知？
> 最近一小时 Agent 发出了哪些通知？

Claude 会调用 `eda_query_alert_decisions`。每条决策包含：

| 字段 | 含义 |
|---|---|
| `notify` | 是否通知 |
| `decided_by` | `rule`（规则）、`llm:deepseek:deepseek-chat`（模型）、`suppressed`（被抑制） |
| `suppression_reason` | `cooldown` 冷却中、`rate_limit` 每小时上限、`duplicate` 重复记录、`storm_breaker` 报警风暴熔断、`policy_disabled` |
| `reasoning` | 模型给出的理由，或规则的固定说明 |
| `evidence` | 模型查了哪些数据、看到了什么 |
| `delivery_status` | `email=dry_run`、`email=sent`、`email=failed:...` |
| `dry_run` | 当时是否处于 dry-run |

### 5.2 在 Agent 终端里

每次通知会打一行 `ALERT WARNING | to=ops@example.com | [EDA WARNING] HB-C2W-9000-A ...`，dry-run 时是 `DRY-RUN email to ...`。退出时打印统计：`polled`、`notified`、`suppressed`、`llm_calls`、`errors`。

### 5.3 邮件长什么样

标题：`[EDA ERROR] HB-C2W-9000-A exception BondForceHigh set (severity error)`

正文含设备、策略名与 ID、触发摘要、设备时间、决策方式、模型理由、证据列表、期间被抑制的触发数、你建策略时的原话，以及触发 ID 和决策 ID，方便回到 Claude 里追问。

---

## 6. 抑制规则（为什么有的触发没通知）

这些都是代码层面的确定性规则，不经过模型：

| 规则 | 默认 | 在哪改 |
|---|---|---|
| 同一策略两次通知的最小间隔 | 300 秒 | 策略的 `cooldown_seconds`，自然语言说“十分钟内不要重复”即可 |
| 同一策略每小时最多通知 | 12 次 | 策略的 `max_notifications_per_hour` |
| 同一条源记录只处理一次 | 总是 | 无 |
| 全局每分钟触发超过 60 条 | 熔断，只记录 | Agent 代码 `Suppressor(storm_threshold_per_minute=...)` |
| 每分钟最多调用 LLM | 10 次 | `ALERT_AGENT_MAX_LLM_PER_MINUTE`，超出的按规则通知 |

被抑制的触发仍会写决策记录，下一封通知里会带“期间有 N 条被抑制”。

模型超时、出错或预算耗尽时，Agent 按规则通知并在 `reasoning` 里注明，原则是宁多报不漏报。

---

## 7. 环境变量一览

| 变量 | 默认 | 说明 |
|---|---|---|
| `ALERT_AGENT_MCP_URL` | `http://127.0.0.1:53100/mcp` | 共享服务地址 |
| `EDA_MCP_BEARER_TOKEN` | 空 | 与服务一致的 token |
| `ALERT_AGENT_MODEL` | `deepseek:deepseek-chat` | Pydantic AI 模型字符串。可换 `anthropic:claude-opus-5`、`openai:gpt-5.2`、`ollama:...`，需要对应 key |
| `DEEPSEEK_API_KEY` | 空 | 默认模型的 key。不要用 `deepseek-reasoner`，它对工具调用支持有限 |
| `ALERT_AGENT_FALLBACK_MODEL` | 空 | 主模型失败时的备用模型 |
| `ALERT_AGENT_DRY_RUN` | `true` | `false` 才真发邮件 |
| `RESEND_API_KEY` | 空 | 真发邮件必需 |
| `ALERT_AGENT_EMAIL_FROM` | 空 | 发件地址，域名须在 Resend 验证过 |
| `ALERT_AGENT_POLL_INTERVAL` | `2.0` 秒 | 轮询间隔，空闲时自动退避到 10 秒 |
| `ALERT_AGENT_EQUIPMENT_NAME` | 空 | 只处理某台设备的触发 |
| `ALERT_AGENT_STATE_PATH` | `data/alert_agent_state.json` | 进度文件 |
| `ALERT_AGENT_LOG_LEVEL` | `INFO` | 日志级别 |
| `EDA_MCP_ALERT_DB`（服务端） | `data/mcp_alerts.sqlite` | 策略与决策的存储文件，给 `mcp_service.py` 设 |

---

## 8. 常见问题

**启动就退出，提示 `the MCP service requires a bearer token`**
服务带 token 启动了，Agent 终端里没设或设错了 `EDA_MCP_BEARER_TOKEN`。

**`MCP service ... is not reachable`**
`mcp_service.py` 没起来，或 `ALERT_AGENT_MCP_URL` 端口不对。

**建了策略但一直没触发**
在 Claude 里问“这条策略过去一小时会触发几次”（走 `eda_test_alert_policy`）。0 次的常见原因：名字拼写或大小写不对；参数没在当前采集计划里（默认计划采集 BondForce、HeadTemperature、AlignmentAccuracy、ParticleCountSurface）；仿真器场景已跑完，检查 `scenario_loop: true`。

**有触发但没收到邮件**
先查决策：`delivery_status` 是 `dry_run` 说明还在 dry-run；`failed:http_422` 多为发件域名未验证；`suppression_reason` 有值说明被冷却或上限抑制。

**Resend 返回 422 `Invalid from field`**
`ALERT_AGENT_EMAIL_FROM` 格式不对。合法写法只有 `alerts@yourdomain.com` 或 `EDA Alerts <alerts@yourdomain.com>`，PowerShell 里整个值要用双引号包起来，不能用中文尖括号，域名要完整。没有自己的验证域名时可以先用 Resend 的测试地址 `onboarding@resend.dev`，但只能发给注册 Resend 的那个邮箱。Agent 现在会在启动时校验这个格式并直接报错。

**Agent 一启动就发了一堆历史通知**
第一次启动没带 `--skip-backlog`。删掉 `data/alert_agent_state.json`，加 `--skip-backlog` 重启。

**想换模型**
设 `ALERT_AGENT_MODEL` 和对应供应商的 key 即可，不改代码。

**服务重启后策略还在吗**
在。策略存在 `data/mcp_alerts.sqlite`，只有采集历史是内存中的有界窗口。

---

## 9. 一次完整演示的建议流程

1. 启动 `simulator_demo.py --config config/lan_demo.yaml` 与 `mcp_service.py`。
2. 启动 Agent：`alert_agent_demo.py --skip-backlog`（dry-run）。
3. 在 Claude Desktop 里说：“当 BondForceHigh 报警出现时通知 ops@example.com，十分钟内不重复。” 观察 Claude 核对名字、预演、创建。
4. 等仿真器跑到 `bond_force_anomaly` 或 `multiple_alarms` 场景，Agent 终端出现 `DRY-RUN email to ops@example.com`。
5. 回到 Claude 问：“刚才 BondForceHigh 的报警 Agent 是怎么处理的？” 看决策与证据。
6. 再建一条 `llm_decide` 策略（第 4.1 节最后一个例子），观察 `decided_by` 变成 `llm:deepseek:deepseek-chat`，`evidence` 里出现它查过的数据。
7. 确认没问题后设 Resend 变量，`--send` 重启，收真实邮件。
