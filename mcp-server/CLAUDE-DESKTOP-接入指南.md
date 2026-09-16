# 将 EDA MCP 接入 Claude Desktop / Claude Code

本文说明如何把本项目的 MCP 适配器接到 Claude Desktop / Claude Code(以及 Codex 等其他
MCP 客户端),用自然语言查询半导体设备(SEMI E125/E132/E134)数据。

适配器有两种部署形态,**演示和多客户端场景请用共享 HTTP 服务**(`mcp_service.py`);
只接一个客户端做自检时 stdio(`mcp_server.stdio_server`)更省事。

---

## 1. 前置条件

| 条件 | 说明 |
|---|---|
| Python 3.11+ 与 uv | 项目用 uv 管理依赖 |
| 依赖已安装 | `uv sync --dev` |
| proto 已生成 | `uv run python tools/generate_proto.py`,产物在 `protos/generated/` |
| Claude Desktop | 已登录,能打开 Code 标签页 |

---

## 2. 两种部署形态

### 形态 A:共享 HTTP 服务(演示与多客户端推荐)

```
simulator_demo.py ──启动──> 模拟器进程 (gRPC 50051 + Web UI 51080)
                                  ▲
                                  │ 挂载(1 个 E132 会话 + 1 个 DCP)
                          mcp_service.py (HTTP 53100)
                                  ▲
                 ┌────────────────┼────────────────┐
           Claude Code      Claude Desktop       Codex
```

一个进程,一个 E132 会话,一个采集计划,一份历史库;接多少客户端都一样。

### 形态 B:stdio(每个客户端各起一个进程)

```
Claude Desktop ──stdio──> MCP 服务器进程 ──┐
Claude Code    ──stdio──> MCP 服务器进程 ──┼──> 模拟器
Codex          ──stdio──> MCP 服务器进程 ──┘
```

客户端自动拉起进程,不用先起服务。但**每个进程都会自己建一个 E132 会话、定义并激活一个
自己的 DCP** —— N 个客户端就是设备端生成 N 倍记录,每条再扇出给 N 个 Consumer,投递量是
O(N²)。只接一个客户端时没问题,多开几个窗口就会明显拖慢模拟器。

### 对比

| | 共享 HTTP 服务 | stdio |
|---|---|---|
| 命令 | `python mcp_service.py` | `python -m mcp_server.stdio_server` |
| 进程数 | 1 个,所有客户端共用 | 每个客户端各一个 |
| E132 会话 | 1 个 | 每个客户端 1 个 |
| 采集计划(DCP) | 1 个 | 每个客户端 1 个 |
| 客户端身份 | 按请求头区分,审计能对上号 | 匿名(单一隐含调用方) |
| 鉴权 / 限流 | bearer 或可信头 + 按调用方令牌桶 | 无 |
| 启动 | **必须先手动起服务** | 客户端自动拉起 |
| 适用 | 演示、多窗口、多客户端 | 单客户端自检 |

### 模拟器来源(两种形态都适用)

- **挂载外部模拟器(演示推荐)**:设置 `EDA_MCP_DEMO_CONFIG`(或
  `EDA_MCP_SIMULATOR_ENDPOINT`)。这样模拟器诊断页面(51080)和 Claude 看到的是同一份数据。
  MCP 退出时只释放自己的会话和采集计划,不会关掉模拟器。
- **自带模拟器(零依赖自检)**:两个环境变量都不设时,MCP 在自己进程内起一个模拟器,
  端口随机。适合单独验证 MCP 能否跑通,但 Web UI 看不到这份数据。

---

## 3. 接入共享 HTTP 服务

### 3.1 启动服务

先起模拟器(见第 6 节第一步),再起服务:

```powershell
$env:EDA_MCP_DEMO_CONFIG = "config/local_dev.yaml"
$env:EDA_MCP_OPERATOR_PROFILE = "1"
$env:EDA_MCP_REQUIRE_APPROVAL = "0"
uv run python mcp_service.py --port 53100
```

```bash
EDA_MCP_DEMO_CONFIG=config/local_dev.yaml \
EDA_MCP_OPERATOR_PROFILE=1 \
EDA_MCP_REQUIRE_APPROVAL=0 \
uv run python mcp_service.py --port 53100
```

看到这三行说明已挂载到模拟器并激活了采集计划:

```
[mcp] attaching to external simulator at 127.0.0.1:50051
[mcp] activated plan 'McpDemoCollection' (…): 4 parameters, 14 events, 13 exceptions
[mcp-service] MCP endpoint: http://127.0.0.1:53100/mcp   (health: http://127.0.0.1:53100/health)
```

**这个终端也不要关。** 服务是前台进程,关掉终端客户端就连不上了。

自检:

```bash
curl http://127.0.0.1:53100/health    # {"status":"ok","transport":"http",...}
curl http://127.0.0.1:53100/metrics   # 工具数量、调用计数、治理决策统计
```

### 3.2 配置客户端

项目根目录的 `.mcp.json`(Claude Code 项目级配置):

```json
{
  "mcpServers": {
    "eda": {
      "type": "http",
      "url": "http://127.0.0.1:53100/mcp"
    }
  }
}
```

不需要 `PYTHONPATH`、不需要 `uv --directory`、不需要 `PYTHONIOENCODING` —— 这些都是
stdio 子进程才有的问题,HTTP 模式下全部消失,换机器也不用改绝对路径。

Claude Desktop 主聊天窗口(不是 Code 标签)用同样的 `mcpServers` 片段,写进:

```
%APPDATA%\Claude\claude_desktop_config.json
```

**配置只在客户端启动时读取一次,改完要重启客户端。** 重启后在 Code 会话里用 `/mcp`
确认 `eda` 已连接。

---

## 4. 接入 stdio(单客户端)

`.mcp.json` 写成命令式:

```json
{
  "mcpServers": {
    "eda": {
      "command": "uv",
      "args": ["--directory", "D:\\Projects\\SEMI\\eda&ai-proejct", "run", "python", "-m", "mcp_server.stdio_server"],
      "env": {
        "PYTHONPATH": "D:\\Projects\\SEMI\\eda&ai-proejct;D:\\Projects\\SEMI\\eda&ai-proejct\\sdks\\python;D:\\Projects\\SEMI\\eda&ai-proejct\\mcp-server;D:\\Projects\\SEMI\\eda&ai-proejct\\protos\\generated",
        "PYTHONIOENCODING": "utf-8",
        "EDA_MCP_DEMO_CONFIG": "D:\\Projects\\SEMI\\eda&ai-proejct\\config\\local_dev.yaml",
        "EDA_MCP_OPERATOR_PROFILE": "1",
        "EDA_MCP_REQUIRE_APPROVAL": "0"
      }
    }
  }
}
```

几个必须注意的点:

- **`uv --directory` 不能省**。Claude Desktop 启动子进程时的工作目录不保证是项目根目录。
- **`PYTHONPATH` 必须写绝对路径**,四条都要,少了 `protos/generated` 会 import 失败。
- **`PYTHONIOENCODING=utf-8`**。服务端用 `ensure_ascii=False` 输出 JSON,
  Windows 默认 cp1252 时遇到中文/非 ASCII 字符会直接抛 `UnicodeEncodeError`。
- **路径换项目就要改**。仓库换机器后这四处绝对路径都要改。

快速自检(应打印 31 个工具):

```bash
uv run python tools/mcp_stdio_check.py
```

这个脚本读 `.mcp.json` 并直接拉起 stdio 子进程,**只对 stdio 配置有效**。如果当前
`.mcp.json` 指向 HTTP 服务,它会提示你改用 `curl .../health`。

> 在 HTTP 和 stdio 之间来回切时,建议把另一份配置留一个备份(比如
> `.mcp.json.stdio.bak`),切回去直接覆盖即可。

---

## 5. 环境变量参考

两种形态通用:

| 变量 | 默认值 | 作用 |
|---|---|---|
| `EDA_MCP_DEMO_CONFIG` | 未设 | 指向 demo 配置(如 `config/local_dev.yaml`),从中读取模拟器 host/grpc_port 并挂载 |
| `EDA_MCP_SIMULATOR_ENDPOINT` | 未设 | 直接指定端点如 `127.0.0.1:50051`,优先级高于上一项 |
| `EDA_MCP_OPERATOR_PROFILE` | `0` | `1` 时启用 `dcp_write` 工具组(27 → 31 个工具) |
| `EDA_MCP_REQUIRE_APPROVAL` | 跟随 profile | `0` 时关闭 DCP 写操作的审批门控;`1` 时保留(见下) |
| `EDA_MCP_DISPLAY_TIMEZONE` | demo 配置的 `display_timezone`(未配置时为 UTC) | 工具结果里时间戳渲染用的时区,如 `+08:00` / `local` / `UTC`。只改呈现,不改存储与传输(见下) |
| `EDA_MCP_PRINCIPAL_ID` | SDK 默认账号 | 连接模拟器用的身份;账号必须已存在于模拟器 ACL 中 |
| `EDA_MCP_PASSWORD` | SDK 默认口令 | 配合上一项使用 |
| `EDA_MCP_EQUIPMENT_NAME` | `HB-C2W-9000-A` | 目标设备名 |
| `EDA_MCP_SAMPLING_INTERVAL` | `1.0` | 采集周期(秒) |
| `EDA_MCP_PLAN_PARAMETERS` | `BondForce,HeadTemperature,AlignmentAccuracy,ParticleCountSurface` | 启动时采集的参数,逗号分隔 |
| `EDA_MCP_PLAN_EVENTS` | 设备声明的全部事件 | 订阅的事件,逗号分隔 |
| `EDA_MCP_PLAN_EXCEPTIONS` | 设备声明的全部异常 | 订阅的异常(告警),逗号分隔 |

共享服务的监听地址用命令行参数指定:`mcp_service.py --host 127.0.0.1 --port 53100`。

### 关于时间戳时区

Agent 看到的时间戳默认是 UTC(`...T10:22:05+00:00`),它回答时就会说 UTC 时间。

这个开关已经写在 demo 配置里,**用 `EDA_MCP_DEMO_CONFIG` 起服务就自动生效**,不用每次记着设
环境变量:

```yaml
# config/local_dev.yaml
display_timezone: local      # 跟随运行服务的机器;也可写 "+08:00" / "UTC"
```

临时改用环境变量覆盖(优先级更高):

```powershell
$env:EDA_MCP_DISPLAY_TIMEZONE = "+08:00"
```

服务启动日志最后一行会打印当前生效的值,一眼能看出开没开:

```
[mcp-service] simulator=… plan=… timestamps=local
```

之后工具返回的是 `...T18:22:05+08:00` —— **同一个瞬间,只是换了偏移量呈现**,
仍是合法的 ISO 8601,也仍符合 SEMI E125 §9.4.2.2「本地时间 + UTC 偏移」的形式。
gRPC 线上传输(`protobuf.Timestamp`)和 SQLite 存储**一个字节都没变**,始终是 UTC。

响应里还会多一个顶层 `"timezone"` 字段说明用的是哪个时区,Agent 不用自己去推。
写错时区名会在启动时直接报错,不会静默地什么都不做。

> Windows 上没有系统时区库,`Asia/Shanghai` 这类 IANA 名字需要额外装 `tzdata`;
> 用 `+08:00` 或 `local` 则始终可用。

### 关于身份

模拟器默认只种了一个账号。用 stdio 时多个客户端进程会共用它 —— `local_dev` 档位允许同一
principal 并存多个会话,所以不会互相顶掉,但审计日志里分不出谁是谁。想区分就给每个客户端
配不同的 `EDA_MCP_PRINCIPAL_ID`,并先在模拟器 ACL 里加上对应账号。

用共享服务时这个问题不存在:只有一个会话,客户端之间靠 HTTP 请求头区分,审计能对上号。

### 关于审批门控

`EDA_MCP_OPERATOR_PROFILE=1` 会同时打开审批要求,此时 Claude 调用
`eda_define_collection_plan` 等写操作会收到:

```json
{"approval_required": true, "risk_summary": {...}, "correlation_id": "gov-..."}
```

而不是执行结果。MCP 客户端没有拿审批令牌的通道,所以:

- **想演示"治理层拦住了写操作"** → 设 `EDA_MCP_REQUIRE_APPROVAL=1`
- **想演示"Claude 真的建了个采集计划"** → 设 `EDA_MCP_REQUIRE_APPROVAL=0`(当前默认)

---

## 6. 演示操作流程

### 第一步:启动模拟器

```bash
uv run python simulator_demo.py --config config/local_dev.yaml
```

终端会打印:

```
[simulator_demo] Started scenario=scenario-001 seed=42
Simulator demo is running. web=http://127.0.0.1:51080, grpc=127.0.0.1:50051
```

**这个终端不要关**(它在等一个回车才退出)。浏览器打开
<http://127.0.0.1:51080> 可以看到设备模型树、实时参数和场景状态 —— 演示时建议投屏这一页,
让观众看到"Claude 说的数字"和"设备页面上的数字"是同一份。

> 页面上的时间显示的是**本地时间并带 UTC 偏移后缀**(如 `2026-09-15 18:22:05.007 UTC+8`);
> 线上传输与存储仍然是 UTC。对日志时不用心算时差。

### 第二步:启动共享 MCP 服务

另开一个终端,按 3.1 节启动,同样**不要关**。

(用 stdio 形态时跳过这一步,客户端会自己拉起进程。)

### 第三步:启动 Claude

打开 Claude Desktop → Code 标签 → 选中本项目。用 `/mcp` 确认 `eda` 已连接。

> 采集数据需要时间积累。连上后先等 20–30 秒再开始问,否则查询会返回空列表。

### 第四步:自然语言演示话术

**A. 设备发现 —— 展示 E125 元数据**

- 「连上哪台设备了?现在健康状态如何?」
- 「这台设备的结构是什么样的?有哪些模块和子系统?」
- 「它能采集哪些参数?各自的单位和数据类型是什么?」
- 「它定义了哪些告警?按严重等级列一下。」

**B. 数据查询 —— 展示 E134 采集**

- 「最近 5 分钟 BondForce 的最大值、最小值和平均值是多少?」
- 「把 HeadTemperature 和 AlignmentAccuracy 最近的数据拉出来,看看有没有异常趋势。」
- 「现在 Consumer 收了多少条记录?数据在正常推送吗?」

**C. 异常分析 —— 演示的高光环节**

先在模拟器 Web UI(51080)的场景面板切到 **scenario-005 MultipleAlarms**,
或者用命令行切:

```powershell
Invoke-RestMethod -Uri http://127.0.0.1:51080/api/scenario/start -Method Post -ContentType application/json -Body '{"scenario_id":"scenario-005","seed":42}'
```

```bash
curl -X POST http://127.0.0.1:51080/api/scenario/start \
  -H 'Content-Type: application/json' -d '{"scenario_id":"scenario-005","seed":42}'
```

等 30–60 秒后问 Claude:

- 「刚才有告警吗?都是什么?严重程度如何?」
- 「HeadTemperatureHigh 这个告警是什么意思?它挂在设备的哪个节点上?」
- 「把告警发生前后的 BondForce 数据拉出来,分析一下是什么原因。」

**D. 采集计划管理 —— 展示 E134 写操作与治理**

- 「帮我建一个只采集 BondForce 的计划,采样周期 1 秒,然后激活它。」
- 「现在有哪些计划在跑?」
- 「把刚才那个计划停掉并删除。」

如果开了审批门控,Claude 会收到 `approval_required` 并把风险摘要念给你听 —— 这本身就是
治理层的演示素材。

> 用共享服务时,写操作是**所有客户端共享的**:一个窗口建了计划,别的窗口也看得到。
> 这正是"一台设备、多个观察者"的真实形态,写操作本身有治理门控兜底。

### 可用场景列表

| scenario_id | 名称 | 适合演示 |
|---|---|---|
| `scenario-001` | NormalOperation | 正常基线,启动默认 |
| `scenario-002` | AlignmentDrift | 对准精度缓慢漂移 |
| `scenario-003` | ParticleEvent | 颗粒污染事件 |
| `scenario-004` | BondForceAnomaly | 键合力异常 |
| `scenario-005` | MultipleAlarms | **多重告警,异常分析首选** |
| `scenario-006` | HighDcpLoad | 高 DCP 负载 |
| `scenario-007` | FullWaferBonding | 整片晶圆键合完整流程 |

---

## 7. 工具清单

两种形态暴露的工具完全一致(共用同一份 `mcp_server/jsonrpc.py` 工具目录)。
启用 operator profile 后共 31 个;不启用是 27 个(少了「计划写」那一组)。

| 分组 | 工具 |
|---|---|
| 连接 | `eda_connect` `eda_disconnect` `eda_health_check` `eda_get_equipment_info` `eda_discover_interfaces` |
| 元数据 (E125) | `eda_get_equipment_structure` `eda_get_node_descriptions` `eda_get_parameters` `eda_get_state_machines` `eda_get_events` `eda_get_exceptions` `eda_get_type_definitions` `eda_get_units` `eda_get_metadata_revision` |
| 数据查询 | `eda_list_connections` `eda_get_consumer_status` `eda_query_collected_data` `eda_query_events` `eda_query_exceptions` `eda_query_notifications` |
| 计划读 | `eda_list_defined_plans` `eda_list_active_plans` `eda_get_plan_definition` `eda_get_current_performance_status` |
| 计划写 | `eda_define_collection_plan` `eda_activate_plan` `eda_deactivate_plan` `eda_delete_plan` |
| 通知 | `eda_subscribe_notifications` `eda_get_notifications` `eda_unsubscribe_notifications` |

另有 8 个 MCP resource(`eda://connections`、`eda://{equipment}/structure` 等)。

共享服务上另有几个非 MCP 协议的诊断端点:`/health`、`/readiness`、`/metrics`、`/mcp/audit`,
以及本项目自己的 REST 调用接口 `/mcp/call`(`{"tool_name": ..., "arguments": ...}`)。
MCP 客户端走的是 `/mcp`,不是 `/mcp/call`。

---

## 8. 故障排查

**`/mcp` 里 eda 显示 failed,报 `ConnectionRefused` / "Unable to connect"**

共享服务没在跑。HTTP 形态下客户端**不会**自动拉起服务 —— 这是它和 stdio 最大的运维差异。
先确认:

```bash
curl http://127.0.0.1:53100/health
```

没响应就按 3.1 节把服务起起来,然后重启客户端。服务是前台进程,终端一关就没了;
放到后台跑时也要确认它真的活着,别被父进程退出带走。

**stdio 形态下 `/mcp` 里 eda 显示 failed**

先手动跑一遍看报错:

```bash
uv run python tools/mcp_stdio_check.py
```

**`EdaConnectionError: ... Connection refused ... 127.0.0.1:50051`**

模拟器没起来。先跑 `simulator_demo.py`,再重启 MCP 服务(或客户端的 MCP 连接)。
挂载模式下会在约 3 秒内快速失败,不会静默挂起。

**`ModuleNotFoundError: No module named 'eda_sdk' / 'simulator' / 'semi_e125_...'`**

stdio 形态专属:`PYTHONPATH` 少了路径,或用了相对路径。四条绝对路径都要有,
`protos/generated` 缺失时还要先跑 `uv run python tools/generate_proto.py`。

**查询全部返回空 `records: []`**

数据还没积累。连接后等 20–30 秒;也检查模拟器是否在跑场景
(`http://127.0.0.1:51080/api/scenario/status` 中 `active` 应为 `true`)。

**告警查询为空,但 Web UI 上有告警**

`scenario-001` 本身不产生异常。切到 `scenario-005` 再等 30 秒。

**模拟器负载异常高 / 多个窗口后明显变慢**

stdio 形态下每个客户端一个 DCP,投递量按 O(N²) 涨。关掉用不到的窗口,或者改用共享服务。
可以在 `http://127.0.0.1:51080/api/debug/delivery` 看 `generated_records_total` 与
`active_consumers`,在 `/api/debug/sessions` 和 `/api/debug/dcps` 看会话数和计划数。

**`UnicodeEncodeError` / stdout 乱码**

stdio 形态专属:`PYTHONIOENCODING=utf-8` 没设。

**端口 50051 / 51080 / 53100 被占用**

上一次的进程没退干净。结束残留的 python 进程,或改端口:模拟器在
`config/local_dev.yaml` 里改(改完 `EDA_MCP_DEMO_CONFIG` 指向同一份配置即可,端点自动跟着变),
MCP 服务用 `--port` 改(同时要改客户端配置里的 URL)。

**跑 `uv run pytest` 时 `test_alpha_smoke` 失败**

那几个用例要绑 `127.0.0.1:50051`,演示用的 `simulator_demo.py` 正占着。停掉再跑。

---

## 9. 相关文档

- [../README.md](../README.md) —— 「用 AI Agent 演示」章节(本文的精简版)
- [../docs/03-mcp-adapter.md](../docs/03-mcp-adapter.md) —— MCP 适配器设计,§5.7.1 是两种部署形态的对比
- [../docs/07-governance-contract.md](../docs/07-governance-contract.md) —— 治理策略、审批、限流、审计
- [../docs/11-web-demo-apps.md](../docs/11-web-demo-apps.md) —— 三个 Web 演示应用
