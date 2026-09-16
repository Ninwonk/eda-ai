# 将 EDA MCP 接入 Claude Desktop / Claude Code

本文说明如何把本项目的 MCP 适配器(`mcp-server/mcp_server/stdio_server.py`)接到
Claude Desktop 的 Claude Code 中,用自然语言查询半导体设备(SEMI E125/E132/E134)数据。

---

## 1. 前置条件

| 条件 | 说明 |
|---|---|
| Python 3.11+ 与 uv | 项目用 uv 管理依赖 |
| 依赖已安装 | `uv sync --dev` |
| proto 已生成 | `uv run python tools/generate_proto.py`,产物在 `protos/generated/` |
| Claude Desktop | 已登录,能打开 Code 标签页 |

快速自检(应打印 31 个工具):

```bash
uv run python tools/mcp_stdio_check.py
```

---

## 2. 两种运行模式

MCP 服务器可以自己拉起模拟器,也可以挂载到一个已经在跑的模拟器上。
**演示场景请用挂载模式**,这样模拟器诊断页面(51080)和 Claude 看到的是同一份数据。

### 模式 A:挂载外部模拟器(演示推荐)

```
simulator_demo.py  ──启动──>  模拟器进程 (gRPC 50051 + Web UI 51080)
                                    ▲
                                    │ 挂载
Claude Desktop ──stdio──> MCP 服务器 ┘
```

设置 `EDA_MCP_DEMO_CONFIG`(或 `EDA_MCP_SIMULATOR_ENDPOINT`)即进入该模式。
MCP 退出时只释放自己的会话和采集计划,不会关掉模拟器。

### 模式 B:自带模拟器(零依赖自检)

两个环境变量都不设时,MCP 会在自己进程内起一个模拟器,端口随机。
适合单独验证 MCP 是否能跑通,但 Web UI 看不到这份数据。

---

## 3. 接入 Claude Code(项目级 `.mcp.json`)

项目根目录已经有 `.mcp.json`:

```json
{
  "mcpServers": {
    "eda": {
      "command": "uv",
      "args": ["--directory", "D:\Projects\SEMI\eda&ai-proejct", "run", "python", "-m", "mcp_server.stdio_server"],
      "env": {
        "PYTHONPATH": "D:\Projects\SEMI\eda&ai-proejct;D:\Projects\SEMI\eda&ai-proejct\sdks\python;D:\Projects\SEMI\eda&ai-proejct\mcp-server;D:\Projects\SEMI\eda&ai-proejct\protos\generated",
        "PYTHONIOENCODING": "utf-8",
        "EDA_MCP_DEMO_CONFIG": "D:\Projects\SEMI\eda&ai-proejct\config\local_dev.yaml",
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

改完重启 Claude Desktop,在 Code 会话里用 `/mcp` 查看 `eda` 是否已连接。

---

## 4. 接入 Claude Desktop 主聊天窗口(可选)

如果想在 Claude Desktop 的普通对话(不是 Code 标签)里用,编辑:

```
%APPDATA%\Claude\claude_desktop_config.json
```

内容与上面 `.mcp.json` 的 `mcpServers` 部分完全一致,保存后重启 Claude Desktop。

---

## 5. 环境变量参考

| 变量 | 默认值 | 作用 |
|---|---|---|
| `EDA_MCP_DEMO_CONFIG` | 未设 | 指向 demo 配置(如 `config/local_dev.yaml`),从中读取模拟器 host/grpc_port 并挂载 |
| `EDA_MCP_SIMULATOR_ENDPOINT` | 未设 | 直接指定端点如 `127.0.0.1:50051`,优先级高于上一项 |
| `EDA_MCP_OPERATOR_PROFILE` | `0` | `1` 时启用 `dcp_write` 工具组(27 → 31 个工具) |
| `EDA_MCP_REQUIRE_APPROVAL` | 跟随 profile | `0` 时关闭 DCP 写操作的审批门控;`1` 时保留(见下) |
| `EDA_MCP_EQUIPMENT_NAME` | `HB-C2W-9000-A` | 目标设备名 |
| `EDA_MCP_SAMPLING_INTERVAL` | `1.0` | 采集周期(秒) |
| `EDA_MCP_PLAN_PARAMETERS` | `BondForce,HeadTemperature,AlignmentAccuracy,ParticleCountSurface` | 启动时采集的参数,逗号分隔 |
| `EDA_MCP_PLAN_EVENTS` | 设备声明的全部事件 | 订阅的事件,逗号分隔 |
| `EDA_MCP_PLAN_EXCEPTIONS` | 设备声明的全部异常 | 订阅的异常(告警),逗号分隔 |

### 关于审批门控

`EDA_MCP_OPERATOR_PROFILE=1` 会同时打开审批要求,此时 Claude 调用
`eda_define_collection_plan` 等写操作会收到:

```json
{"approval_required": true, "risk_summary": {...}, "correlation_id": "gov-..."}
```

而不是执行结果。stdio 客户端没有拿审批令牌的通道,所以:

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

### 第二步:启动 Claude

打开 Claude Desktop → Code 标签 → 选中本项目。MCP 会自动启动并挂载到 50051。
在 stderr 日志里能看到:

```
[mcp] attaching to external simulator at 127.0.0.1:50051
[mcp] activated plan 'McpDemoCollection' (…): 4 parameters, 14 events, 13 exceptions
```

> 采集数据需要时间积累。连上后先等 20–30 秒再开始问,否则查询会返回空列表。

### 第三步:自然语言演示话术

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

启用 operator profile 后共 31 个工具:

| 分组 | 工具 |
|---|---|
| 连接 | `eda_connect` `eda_disconnect` `eda_health_check` `eda_get_equipment_info` `eda_discover_interfaces` |
| 元数据 (E125) | `eda_get_equipment_structure` `eda_get_node_descriptions` `eda_get_parameters` `eda_get_state_machines` `eda_get_events` `eda_get_exceptions` `eda_get_type_definitions` `eda_get_units` `eda_get_metadata_revision` |
| 数据查询 | `eda_list_connections` `eda_get_consumer_status` `eda_query_collected_data` `eda_query_events` `eda_query_exceptions` `eda_query_notifications` |
| 计划读 | `eda_list_defined_plans` `eda_list_active_plans` `eda_get_plan_definition` `eda_get_current_performance_status` |
| 计划写 | `eda_define_collection_plan` `eda_activate_plan` `eda_deactivate_plan` `eda_delete_plan` |
| 通知 | `eda_subscribe_notifications` `eda_get_notifications` `eda_unsubscribe_notifications` |

另有 8 个 MCP resource(`eda://connections`、`eda://{equipment}/structure` 等)。

---

## 8. 故障排查

**`/mcp` 里 eda 显示 failed**

先手动跑一遍看报错:

```bash
uv run python tools/mcp_stdio_check.py
```

**`EdaConnectionError: ... Connection refused ... 127.0.0.1:50051`**

模拟器没起来。先跑 `simulator_demo.py`,再重启 Claude 的 MCP 连接。
挂载模式下 MCP 会在约 3 秒内快速失败,不会静默挂起。

**`ModuleNotFoundError: No module named 'eda_sdk' / 'simulator' / 'semi_e125_...'**

`PYTHONPATH` 少了路径,或用了相对路径。四条绝对路径都要有,
`protos/generated` 缺失时还要先跑 `uv run python tools/generate_proto.py`。

**查询全部返回空 `records: []`**

数据还没积累。连接后等 20–30 秒;也检查模拟器是否在跑场景
(`http://127.0.0.1:51080/api/scenario/status` 中 `active` 应为 `true`)。

**告警查询为空,但 Web UI 上有告警**

`scenario-001` 本身不产生异常。切到 `scenario-005` 再等 30 秒。

**`UnicodeEncodeError` / stdout 乱码**

`PYTHONIOENCODING=utf-8` 没设。

**端口 50051 / 51080 被占用**

上一次的 `simulator_demo.py` 没退干净。结束残留的 python 进程,或在
`config/local_dev.yaml` 里改端口(改完 `.mcp.json` 里的 `EDA_MCP_DEMO_CONFIG` 指向同一份配置即可,
端点会自动跟着变)。

---

## 9. 相关文档

- [../docs/03-mcp-adapter.md](../docs/03-mcp-adapter.md) —— MCP 适配器设计
- [../docs/07-governance-contract.md](../docs/07-governance-contract.md) —— 治理策略、审批、限流、审计
- [../docs/11-web-demo-apps.md](../docs/11-web-demo-apps.md) —— 三个 Web 演示应用
