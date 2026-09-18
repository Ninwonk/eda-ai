# EDA & AI 集成项目

本仓库把 SEMI 设备数据采集(EDA)标准与面向 AI 的工具链连接起来。当前包含一条由模拟器驱动的
alpha 候选主链路:

```text
模拟器 -> Python SDK -> 治理层 SDK 门面 -> MCP 适配器 / 演示客户端
```

## 当前状态

**状态:** 面向内部、本地、模拟器驱动验证的 alpha 候选版本。
Alpha 版本:0.1.1

本仓库已经不是空骨架:它可以跑通一条可用的端到端链路 —— EDA 模拟器、Python SDK,以及
MCP / Web 查询路径。但它**还不能**被描述为生产级、生产就绪、已通过 SEMI 正式符合性认证,
或可用于真实设备部署。

| 模块 | Alpha 状态 |
|---|---|
| 模拟器 | 实现了本地 E132/E125/E134 链路:挑战式认证、ACL 校验、会话、DCP 生命周期、记录生成、场景、诊断页面,以及可选的 SQLite 持久化。 |
| Python SDK | 提供参考门面:连接、启动默认采集、Consumer 接收、历史查询、运行时状态,以及治理访问试验。 |
| MCP 适配器 | 通过 stdio / HTTP 暴露以读为主的查询路径,覆盖 SDK 历史数据与治理边界,供本地 AI 客户端验证。 |
| Web 演示 | 提供模拟器诊断页、SDK 数据浏览器、MCP HTTP 演练场。 |
| 共享 SDK 契约 | 提供 JSON fixture 与契约方向,供未来的其他语言 SDK 参考;C# 与 C++ SDK 不在 alpha 交付范围内。 |
| 测试 | 覆盖主链路(模拟器 → SDK → MCP)、代表性的安全/治理路径,以及已关闭的 P0 加固项(会话关闭元数据、密码轮换路由、参数值解析、安全发现标志、alpha 冒烟报告)。剩余的发布卫生项记录在 [ALPHA.md](ALPHA.md)。 |

当前演示路径见 [docs/alpha-user-guide.md](docs/alpha-user-guide.md);范围、非范围、验收检查、
已知限制与下一步加固优先级见 [ALPHA.md](ALPHA.md)。

## 架构

```text
AI 客户端 / Agent / REST 客户端
        |
        v
MCP 适配器(stdio + HTTP 传输、身份识别、限流)
        |
        v
GovernedEdaService(操作分类、策略边界、审批门控、审计)
        |
        v
Python SDK / EdaService(连接、会话、DCP、Consumer 接收器、历史存储)
        |
        v
SEMI EDA gRPC 服务(E125 / E132 / E134 生成桩)
        |
        v
模拟器(Python gRPC 服务端,实现本地 alpha EDA 目标)
```

核心设计原则:Python SDK 是 SDK 契约的**第一个参考实现**,不是所有语言的规范实现。
未来的 C# 与 C++ SDK 应当用各自语言的原生运行时模式实现同一份契约。

## 标准基线

选定的 SEMI EDA freeze/version set 记录在 [docs/09-semi-conformance-matrix.md](docs/09-semi-conformance-matrix.md)。

| 标准 | 作用 |
|---|---|
| E179 | 通用数据类型 |
| E120 / E120.2 | 通用设备模型及其 protobuf 映射 |
| E125 / E125.2 | 设备自描述与元数据服务 |
| E132 / E132.2 | 认证、授权、会话、Consumer 确认、接口发现 |
| E134 / E134.2 | 数据采集计划、运行数据流、Consumer 数据采集 |
| E164 | EDA 通用元数据约定 |
| E178 | EDA freeze/version set 指南 |

Alpha 版本以生成的 SEMI gRPC 接口作为协议基础。当前的兼容性证据属于**内部验证证据**,
不等同于 SEMI 认证。

## 仓库结构

```text
eda-ai-project/
├── ALPHA.md                # 当前 alpha 范围、限制、验收检查与路线图
├── mcp_service.py          # 共享 MCP 服务(HTTP 传输,多客户端共用)
├── simulator_demo.py       # 模拟器诊断 Web 演示
├── sdk_demo.py             # SDK 数据浏览器演示
├── mcp_demo.py             # MCP HTTP 演练场演示
├── protos/                 # SEMI EDA proto 定义 + 生成的 Python 桩
├── pdfs/                   # SEMI 标准参考 PDF
├── docs/                   # 当前架构、契约与路线图文档
│   ├── alpha-user-guide.md # 本地 alpha 演示的标准路径
│   ├── roadmap.md          # Alpha 之后的路线图与里程碑范围
│   └── history/            # 历史阶段验证计划 + 归档的模块阶段笔记
├── simulator/              # Python EDA 服务端模拟器
│   ├── services/           # E125/E132/E134 gRPC servicer + gRPC 运行时
│   ├── security/           # 认证 / ACL 逻辑
│   ├── model/              # 设备定义
│   ├── persistence/        # PersistencePort 接口 + SQLite 实现
│   ├── scenario/           # 场景引擎 + 状态机 + 信号模式
│   ├── scenarios/          # YAML 场景定义
│   ├── web/                # 诊断 Web UI
│   └── config/             # 默认值 + 安全档位定义
├── sdks/
│   ├── contract/           # 共享的语言中立 SDK 契约 fixture
│   └── python/             # Python SDK 参考实现
├── mcp-server/             # MCP 适配器
├── agent/                  # 报警决策 Agent(alert_agent,Pydantic AI)与设计文档
└── tests/                  # 单元、集成与跨组件测试
```

各模块的阶段设计笔记已归档到 [docs/history/modules/](docs/history/modules/)。除非当前的 alpha
文档明确把它们链接为在研范围,否则请当作实现历史与目标设计背景来看。

## 开发快速上手

```powershell
uv sync --dev
uv run python tools/generate_proto.py
uv run pytest
```

proto 生成命令把 Python 产物写入 `protos/generated/`,E125、E132、E134 的 gRPC 实现都依赖它。

---

## 用 AI Agent 演示

这是本项目最直观的演示方式:让 Claude Code / Claude Desktop / Codex 之类的 MCP 客户端,
用自然语言查询模拟器里的设备数据。

完整的接入说明、演示话术与故障排查见
[mcp-server/CLAUDE-DESKTOP-接入指南.md](mcp-server/CLAUDE-DESKTOP-接入指南.md)。

### 两种接入方式

| | 共享服务(HTTP) | stdio |
|---|---|---|
| 命令 | `python mcp_service.py` | `python -m mcp_server.stdio_server` |
| 进程数 | 1 个,所有客户端共用 | 每个客户端各起一个 |
| E132 会话 | 1 个 | 每个客户端 1 个 |
| 采集计划(DCP) | 1 个 | 每个客户端 1 个 |
| 启动方式 | 需要先手动起服务 | 客户端自动拉起 |
| 适用 | 多个客户端 / 多个窗口 | 单客户端自检 |

**多客户端时请用共享服务。** stdio 模式下每个客户端都会自己定义并激活一个 DCP,N 个客户端
就是设备端生成 N 倍记录、每条再扇出给 N 个 Consumer(投递量 O(N²));共享服务下无论接多少
客户端,负载都是恒定的。

### 演示步骤

**第一步:启动模拟器**(终端保持打开,它在等一个回车才退出)

```powershell
uv run python simulator_demo.py --config config/local_dev.yaml
```

打印 `web=http://127.0.0.1:51080, grpc=127.0.0.1:50051` 即成功。演示时建议把
<http://127.0.0.1:51080> 投屏出来,观众可以对照"Claude 说的数字"和"设备页面上的数字"。

**第二步:启动共享 MCP 服务**(另开一个终端)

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

`EDA_MCP_DEMO_CONFIG` 是关键的一项:服务从这份配置里读模拟器端点,**以及 Agent 看到的时间戳
用哪个时区**(`config/local_dev.yaml` 里的 `display_timezone`,默认 `local` = 跟随本机)。
两项都不带就会退回到自带模拟器 + UTC 时间戳;只用 `EDA_MCP_SIMULATOR_ENDPOINT` 指端点的话,
时区得单独用下面的 `EDA_MCP_DISPLAY_TIMEZONE` 指定。

启动日志应该是这样:

```text
[mcp] attaching to external simulator at 127.0.0.1:50051
[mcp] alert policies stored in ...\data\mcp_alerts.sqlite
[mcp] connecting to HB-C2W-9000-A as the SDK default principal (pid 33488)
[mcp] activated plan 'McpDemoCollection' (06f608f3-…): 4 parameters, 14 events, 13 exceptions
[mcp-service] simulator=127.0.0.1:50051 equipment=HB-C2W-9000-A plan=06f608f3-… timestamps=local
[mcp-service] MCP endpoint: http://127.0.0.1:53100/mcp   (health: http://127.0.0.1:53100/health)
```

三个地方值得确认一眼:

| 日志片段 | 含义 |
|---|---|
| `attaching to external simulator` | 挂上了第一步起的模拟器;写着 `started in-process simulator` 说明 `EDA_MCP_DEMO_CONFIG` 没生效 |
| `activated plan 'McpDemoCollection'` | 采集计划已激活,数据开始推送 |
| `timestamps=local` | 时区已生效;显示 `UTC (as stored)` 则 Agent 回答时会说 UTC 时间 |

想临时换个时区(优先级高于配置文件):

```powershell
$env:EDA_MCP_DISPLAY_TIMEZONE = "+08:00"     # 或 "UTC" / "local"
```

> Windows 上没有系统时区库,`Asia/Shanghai` 这类 IANA 名字需要额外装 `tzdata`;
> 用 `+08:00` 或 `local` 则始终可用。写错时区会在启动时直接报错,不会静默失效。

自检:

```powershell
curl http://127.0.0.1:53100/health      # {"status":"ok","transport":"http",...}
curl http://127.0.0.1:53100/metrics     # 工具数量、调用计数、治理决策统计
```

**第三步:让客户端连上去**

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

Claude Desktop 主聊天窗口用同样的 `mcpServers` 片段,写进
`%APPDATA%\Claude\claude_desktop_config.json`。

**配置只在客户端启动时读取一次,改完要重启客户端。** 服务必须在客户端启动前就已经跑起来
—— HTTP 模式不像 stdio 会自动拉起进程。

**第四步:切场景,然后开始问**

采集数据需要积累,连上后先等 20–30 秒。默认的 `scenario-001` 不产生告警,想演示异常分析
就切到 `scenario-005`:

```powershell
Invoke-RestMethod -Uri http://127.0.0.1:51080/api/scenario/start -Method Post `
  -ContentType application/json -Body '{"scenario_id":"scenario-005","seed":42}'
```

```bash
curl -X POST http://127.0.0.1:51080/api/scenario/start \
  -H 'Content-Type: application/json' -d '{"scenario_id":"scenario-005","seed":42}'
```

| scenario_id | 名称 | 适合演示 |
|---|---|---|
| `scenario-001` | NormalOperation | 正常基线,启动默认 |
| `scenario-002` | AlignmentDrift | 对准精度缓慢漂移 |
| `scenario-003` | ParticleEvent | 颗粒污染事件 |
| `scenario-004` | BondForceAnomaly | 键合力异常 |
| `scenario-005` | MultipleAlarms | **多重告警,异常分析首选** |
| `scenario-006` | HighDcpLoad | 高 DCP 负载 |
| `scenario-007` | FullWaferBonding | 整片晶圆键合完整流程 |

演示话术(按 SEMI 标准分组):

- **设备发现(E125)**:「连上哪台设备了?现在健康状态如何?」「这台设备的结构是什么样的?」
  「它能采集哪些参数?单位和数据类型是什么?」
- **数据查询(E134)**:「最近 5 分钟 BondForce 的最大值、最小值和平均值是多少?」
  「现在 Consumer 收了多少条记录?数据在正常推送吗?」
- **异常分析**:「刚才有告警吗?严重程度如何?」「把告警发生前后的 BondForce 拉出来,分析原因。」
- **采集计划管理与治理**:「帮我建一个只采集 BondForce 的计划,周期 1 秒,然后激活。」
  「现在有哪些计划在跑?」「把刚才那个计划停掉并删除。」

### 共享给同事(同一办公网)

上面四步跑的都是本机回环地址,同事的浏览器和 Claude 都连不上。要让同一办公网里的同事也能
用,换一份配置 + 加一个 token 即可,其余步骤不变。

**只对外开两个端口**:模拟器诊断 UI(51080)和共享 MCP 服务(53100)。gRPC、SDK Consumer、
以及 `sdk_demo` / `mcp_demo` 两个页面仍然只监听本机 —— 它们要么没有认证没有 TLS,要么只是
你自己排查用的视图,没有理由暴露出去。

**准备:开防火墙**(管理员 PowerShell,一次性)

```powershell
New-NetFirewallRule -DisplayName "EDA Demo (LAN)" -Direction Inbound -Protocol TCP -LocalPort 51080,53100 -Action Allow -Profile Private
```

**第一步改为**用 `config/lan_demo.yaml`:

```powershell
uv run python simulator_demo.py --config config/lan_demo.yaml
```

启动横幅会直接打印同事能打开的地址,不用自己去查 IP:

```text
[simulator_demo] Started scenario=scenario-001 seed=42 loop=on (every scenario replays indefinitely)
Simulator demo is running. web=http://192.168.1.50:51080  (also http://127.0.0.1:51080 on this machine), grpc=127.0.0.1:50051
```

这份配置同时打开了 `scenario_loop: true`。参考场景都是有限长的(多数 `duration_seconds: 300`),
不开循环的话演示开半小时就没有新数据了。循环重放的是时间线,`tick` 继续单调递增,所以信号在
接缝处是连续的,不会每 5 分钟跳回起点。这个开关对**所有**场景生效,在 UI 里换场景也保持循环。

**第二步改为**绑定全部网卡并设置 token:

```powershell
$env:EDA_MCP_DEMO_CONFIG = "config/lan_demo.yaml"
$env:EDA_MCP_BEARER_TOKEN = "JRc4yRZAPDciVJt6wd_ZztBaaKHaj28131IpDjGTOIM"
uv run python mcp_service.py --host 0.0.0.0 --port 53100
```

生成一个像样的 token:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

**token 不是可选项**:`local_dev` 档位规定绑定到非回环地址时必须开启认证,不设 token 会直接
启动失败,而不是悄悄裸奔。

**第三步改为**同事在自己电脑上执行(IP 和 token 换成你发给他们的):

```bash
claude mcp add --transport http eda http://192.168.1.50:53100/mcp --header "Authorization: Bearer 你的token"
```

或者写进他们项目的 `.mcp.json`:

```json
{
  "mcpServers": {
    "eda": {
      "type": "http",
      "url": "http://192.168.1.50:53100/mcp",
      "headers": { "Authorization": "Bearer 你的token" }
    }
  }
}
```

连通性自检(`/health` 不需要 token):

```bash
curl http://192.168.1.50:53100/health
```

> **Claude Desktop 接不进来**:它的自定义连接器要求 https 远程地址,纯 http 的局域网地址
> 用不了。让同事改用 Claude Code;确实只能用 Desktop 的话,需要在前面挂一条隧道拿到 https
> 域名 —— 那等于暴露到公网,先过公司安全那关。

适用范围仅限**可信内网**:这套配置没有 TLS,凭证是仓库里写死的演示账号。防火墙规则、保留
窗口调整与完整排查表见 [docs/12-sharing-demos.md](docs/12-sharing-demos.md)。

### 用 stdio 模式(单客户端)

只接一个客户端时,stdio 更省事 —— 客户端自己拉起进程,不用先起服务:

```powershell
$env:PYTHONPATH=".;sdks/python;mcp-server;protos/generated"
uv run python -m mcp_server.stdio_server
```

对应的 `.mcp.json` 写法见
[mcp-server/CLAUDE-DESKTOP-接入指南.md](mcp-server/CLAUDE-DESKTOP-接入指南.md) 第 4 节
(注意 `uv --directory`、四条绝对 `PYTHONPATH`、`PYTHONIOENCODING=utf-8` 三个坑)。

不改客户端配置的前提下做一次快速自检(默认档位应打印 38 个工具,开了 `EDA_MCP_OPERATOR_PROFILE` 是 42 个):

```powershell
uv run python tools/mcp_stdio_check.py
```

这个脚本读取 `.mcp.json` 并直接拉起 stdio 子进程,**只对 stdio 配置有效**。如果 `.mcp.json`
当前指向共享 HTTP 服务,它会提示你改用 `curl http://127.0.0.1:53100/health`。

### 常用环境变量

两种模式通用:

| 变量 | 默认值 | 作用 |
|---|---|---|
| `EDA_MCP_DEMO_CONFIG` | 未设 | 指向 demo 配置(如 `config/local_dev.yaml`),据此挂载到已在跑的模拟器 |
| `EDA_MCP_SIMULATOR_ENDPOINT` | 未设 | 直接指定端点如 `127.0.0.1:50051`,优先级高于上一项 |
| `EDA_MCP_OPERATOR_PROFILE` | `0` | `1` 时启用 `dcp_write` 工具组(38 → 42 个工具) |
| `EDA_MCP_REQUIRE_APPROVAL` | 跟随 profile | `0` 关闭 DCP 写操作的审批门控;`1` 保留门控(用于演示"治理层拦住了写操作") |
| `EDA_MCP_DISPLAY_TIMEZONE` | demo 配置的 `display_timezone`(默认 `local`) | 工具结果里时间戳渲染用的时区,如 `+08:00` / `local` / `UTC`;只改呈现,存储与传输仍是 UTC |
| `EDA_MCP_PRINCIPAL_ID` | SDK 默认账号 | 客户端身份;账号必须已存在于模拟器 ACL 中 |
| `EDA_MCP_EQUIPMENT_NAME` | `HB-C2W-9000-A` | 目标设备名 |
| `EDA_MCP_SAMPLING_INTERVAL` | `1.0` | 采集周期(秒) |
| `EDA_MCP_PLAN_PARAMETERS` | 四个默认参数 | 启动时采集的参数,逗号分隔 |
| `EDA_MCP_PLAN_EVENTS` | 设备声明的全部事件 | 订阅的事件,逗号分隔 |
| `EDA_MCP_PLAN_EXCEPTIONS` | 设备声明的全部异常 | 订阅的异常(告警),逗号分隔 |
| `EDA_MCP_BEARER_TOKEN` | 未设 | 设了就要求所有调用带 `Authorization: Bearer <token>`;绑定非回环地址(`--host 0.0.0.0`)时必须设置,否则启动失败 |
| `EDA_MCP_HISTORY_MAX_RECORDS` | `14400` | 每类记录的保留条数。存储是有界队列,服务长期挂着也不会无限涨;默认值 = 4 参数 × 1 秒采样 × 3600 秒 ≈ 最近一小时。写错值会告警并退回默认 |

两个环境变量都不设时,MCP 会在自己进程内起一个模拟器(端口随机)。这适合零依赖自检,
但模拟器 Web UI 看不到这份数据,所以**演示请用挂载模式**。

时间戳时区同样来自 demo 配置(见第二步),stdio 模式也一样 —— `.mcp.json` 的 `env` 里带了
`EDA_MCP_DEMO_CONFIG` 就会生效。只影响呈现,gRPC 传输与 SQLite 存储始终是 UTC。原理与
SEMI E125 的时间格式规定见
[接入指南](mcp-server/CLAUDE-DESKTOP-接入指南.md)「关于时间戳时区」。

---

## Web 演示应用

```powershell
uv run python simulator_demo.py --config config/local_dev.yaml   # 诊断 UI          -> http://localhost:51080
uv run python sdk_demo.py --config config/local_dev.yaml         # SDK 数据浏览器    -> http://localhost:52080
uv run python mcp_demo.py --config config/local_dev.yaml         # MCP HTTP 演练场   -> http://localhost:53080
uv run python sdk_demo.py --config config/local_dev.yaml --smoke # 仅跑冒烟检查
uv run python mcp_demo.py --config config/local_dev.yaml --smoke # 仅跑冒烟检查
uv run python sdk_demo.py --reset-db                             # 清空 SDK 演示历史库后再启动
uv run python simulator_demo.py --config config/simulator_extended.yaml # 另一套端口档位
uv run python simulator_demo.py --config config/lan_demo.yaml    # 诊断 UI 对办公网开放 + 场景循环
```

标准的分步路径见 [docs/alpha-user-guide.md](docs/alpha-user-guide.md)。

### 演示配置

所有演示都从 `config/*.yaml` 读取配置:

- `config/local_dev.yaml`(默认,全部服务只监听本机)
- `config/lan_demo.yaml`(办公网共享:模拟器诊断 UI 绑 `0.0.0.0`,其余保持本机;并开启 `scenario_loop`)
- `config/simulator_extended.yaml`
- `config/simulator_tls_demo.yaml`(实验性 TLS 档位;需要证书文件,默认启用单向 TLS,mTLS 可配置)

配置里的顶层 `display_timezone` 决定 MCP 工具结果的时间戳用哪个时区呈现(默认 `local`)。

`mcp_demo.py` 会自带一个进程内模拟器;`sdk_demo.py` 不自带,它在页面的 Connection 标签里
填 gRPC 端点连到已经在跑的模拟器上。

## 发布状态

当前 alpha 发布元数据来自 `release-manifest.json`:
`project_version=0.1.1`、`release_tag=v0.1.1-alpha.1`、
`smoke_schema_version=alpha-smoke-v1`、`sdk_contract_version=alpha-api-v1`。
Alpha 发布闸会用这份 manifest 校验 README、ALPHA、`pyproject.toml`、SDK 契约常量、
冒烟 schema 元数据与 tag 构建是否一致。

| 优先级 | 工作项 | 达成标准 |
|---|---|---|
| P1 | 与 manifest 对齐的 alpha 发布闸 | CI 能拒绝版本号、契约、冒烟 schema 或 tag/ref 漂移。 |
| P1 | 用户路径冒烟证据 | CI 跑 alpha 冒烟、示例冒烟与 Web 演示 HTTP 冒烟。 |
| P2 | 内部用户实跑 | 两到三位内部用户从零按用户指南走一遍并反馈失败点。 |

### 里程碑路线图(alpha 之后)

完整内容见 [docs/roadmap.md](docs/roadmap.md):

| 里程碑 | 目标版本 | 主题 |
|---|---|---|
| 稳定化 | `v0.1.1-alpha.1` / `v0.1.2-alpha` | 发布元数据一致性、示例与 Web 冒烟、审批门控的演示写操作、alpha 用户指南。 |
| 架构 | `v0.2.0-alpha` | SDK 管理器边界、公开/内部 API 分级、可观测的降级信号。 |
| Beta 候选 | `v0.3.0-beta-candidate` | 真实设备兼容档位、SDK 打包、治理运行边界、数据持久性契约。 |
| E | Agent 层 | 只读根因分析、告警摘要、参数趋势解释、审批门控的 DCP 调整 —— 不早于里程碑 D。 |

## 文档地图

| 文档 | 用途 |
|---|---|
| [mcp-server/CLAUDE-DESKTOP-接入指南.md](mcp-server/CLAUDE-DESKTOP-接入指南.md) | AI Agent 接入、演示话术与故障排查 |
| [docs/alpha-user-guide.md](docs/alpha-user-guide.md) | 本地 alpha 安装、演示、冒烟与治理的标准路径 |
| [ALPHA.md](ALPHA.md) | 当前 alpha 范围、非范围、快速上手、验收检查、已知限制与加固路线图 |
| [docs/sdk-api-surface.md](docs/sdk-api-surface.md) | SDK 公开 / 实验 / 内部 API 边界 |
| [docs/roadmap.md](docs/roadmap.md) | Alpha 之后的路线图:发布冻结流程、`v0.1.1-alpha` 补丁范围、beta 候选、agent 层 |
| [docs/00-overview.md](docs/00-overview.md) | 当前定位、标准概览、项目结构与路线图 |
| [docs/01-eda-server-simulator.md](docs/01-eda-server-simulator.md) | 模拟器目标设计 |
| [docs/02-eda-sdk.md](docs/02-eda-sdk.md) | Python SDK 参考设计 |
| [docs/03-mcp-adapter.md](docs/03-mcp-adapter.md) | MCP 适配器设计(含 stdio 与共享 HTTP 服务的部署形态对比) |
| [docs/04-ai-agent-framework.md](docs/04-ai-agent-framework.md) | AI agent 概念与状态 |
| [agent/docs/alert-agent-usage.md](agent/docs/alert-agent-usage.md) | 报警监控 Agent 使用说明：启动、自然语言建策略、追溯决策、常见问题 |
| [agent/docs/alert-agent-design.md](agent/docs/alert-agent-design.md) | 报警自动决策与通知 Agent 的设计、决策记录与实现差异 |
| [docs/05-runtime-contracts.md](docs/05-runtime-contracts.md) | 会话、DCP 投影、重连、确认、重放 |
| [docs/06-data-contract.md](docs/06-data-contract.md) | 领域记录、身份键、时间戳、质量标记、查询语义 |
| [docs/07-governance-contract.md](docs/07-governance-contract.md) | 共享的策略、审批、限流与审计 |
| [docs/08-compatibility-profile.md](docs/08-compatibility-profile.md) | strict / simulator / vendor / local-dev 四种档位 |
| [docs/09-semi-conformance-matrix.md](docs/09-semi-conformance-matrix.md) | SEMI 符合性检查表与证据目标 |
| [docs/10-sdk-contract.md](docs/10-sdk-contract.md) | 语言中立的 SDK 契约方向 |
| [docs/11-web-demo-apps.md](docs/11-web-demo-apps.md) | 模拟器、SDK 与 MCP 演示应用设计 |
| [docs/12-sharing-demos.md](docs/12-sharing-demos.md) | 把演示共享给同一办公网的同事:端口边界、防火墙、token、长时间运行与保留窗口 |
| [docs/history/](docs/history/) | 为可追溯性保留的历史阶段验证计划 |

## 许可

待定
