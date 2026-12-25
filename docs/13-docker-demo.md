# 13. 用 Docker 部署演示

一个容器包含演示需要的全部东西：设备模拟器、诊断页面、共享 MCP 服务。
Claude 等客户端连上 MCP 后，可以查询设备数据、管理采集计划（DCP）。
这个版本不含报警策略、轮询 Agent 和自动邮件。

| 端口 | 用途 | 认证 |
|---|---|---|
| 51080 | 模拟器诊断页面（浏览器打开，可切换场景） | 无 |
| 53100 | MCP 服务（客户端连 `/mcp`） | Bearer token，可关闭（见 13.1） |

gRPC 和 SDK Consumer 只在容器内部使用，不对外开放。

> 仅限可信内网：没有 TLS，诊断页面没有登录，能访问的人都能切换场景。

## 13.1 首次部署

以下命令在目标电脑的 **WSL 终端**里执行。先确认 Docker 可用：

```bash
docker version && docker compose version
```

拉取代码：

```bash
git clone -b demo-docker https://github.com/Ninwonk/eda-ai.git
cd eda-ai
```

生成配置和新的 token（以前文档里出现过的 token 已经公开，不要再用）：

```bash
cp .env.example .env
sed -i "s/^EDA_MCP_BEARER_TOKEN=.*/EDA_MCP_BEARER_TOKEN=$(openssl rand -hex 32)/" .env
grep EDA_MCP_BEARER_TOKEN .env
```

**不想用 token**：把 `.env` 里的 `EDA_MCP_BEARER_TOKEN=` 留空，并设置 `EDA_MCP_ALLOW_ANONYMOUS=1`。
之后网络上能访问 53100 端口的任何人都可以查询数据，以及新建、停用、删除采集计划。
两项都设置时以 token 为准。已经在运行的服务，改完执行 `docker compose up -d` 生效。

可选：把 `.env` 里的 `EDA_PUBLIC_HOST` 改成这台 Windows 的办公网 IP，日志就会打印同事能用的地址。

构建并启动：

```bash
docker compose up -d --build
```

## 13.2 检查是否正常

```bash
docker compose ps                      # 约 40 秒内 STATUS 应变成 healthy
curl http://localhost:53100/health     # {"status":"ok",...}
docker compose logs --tail 20
```

再从 Windows 浏览器打开 <http://localhost:51080>。

## 13.3 日常操作

| 操作 | 命令 |
|---|---|
| 启动 | `docker compose up -d` |
| 停止 | `docker compose down` |
| 看日志 | `docker compose logs -f` |
| 重启（恢复初始状态） | `docker compose restart` |
| 更新代码 | `git pull && docker compose up -d --build` |

所有数据都在内存里：重启后历史数据和自建的采集计划会清空，默认采集计划会自动重建。
查询窗口默认约为最近 1 小时，可用 `.env` 里的 `EDA_MCP_HISTORY_MAX_RECORDS` 调整。

容器会随 Docker 自动启动，但 **WSL 空闲时可能整个关闭**，容器也会跟着停。用 WSL 内的
Docker Engine 时，演示期间请保留一个 WSL 窗口，例如在 PowerShell 里运行：

```powershell
wsl --exec sleep infinity
```

### 开机自动恢复

在 `eda-ai` 目录的管理员 PowerShell 里执行一次：

```powershell
powershell -ExecutionPolicy Bypass -File tools\autostart.ps1 -Install
```

以后每次**登录 Windows** 后，后台任务会自动启动 WSL 和容器，并在 WSL 地址变化时重新配置
13.4 的端口转发，不用再手动保留窗口。日志在 `%LOCALAPPDATA%\eda-demo-autostart.log`，
加 `-Remove` 可以取消。用 `docker compose down` 停掉的容器不会自动恢复，需要手动 `up -d`。

## 13.4 让办公网同事访问

**Docker 装在 WSL 里时，最省事的办法是用脚本。** 在 `eda-ai` 目录打开管理员 PowerShell：

```powershell
powershell -ExecutionPolicy Bypass -File tools\share_lan.ps1
```

它会设置端口转发，并只放行 51080 和 53100（域网络和专用网络）。WSL 重启后地址会变，
需要再运行一次；加 `-Remove` 可以撤销。下面是手动配置的方法。

先在 PowerShell 里查本机 IP 和网络类型：

```powershell
Get-NetIPAddress -AddressFamily IPv4 | Select-Object InterfaceAlias, IPAddress
```
```powershell
Get-NetConnectionProfile | Select-Object InterfaceAlias, NetworkCategory
```

用管理员 PowerShell 放行端口。加入公司域的网络（`DomainAuthenticated`）用 `Domain`；
显示为 `Private` 的网络把最后的参数改成 `Private`。不要放宽到 `Public`。

```powershell
New-NetFirewallRule -DisplayName "EDA Demo (LAN)" -Direction Inbound -Protocol TCP -LocalPort 51080,53100 -Action Allow -Profile Domain
```

**如果用 Docker Desktop**，到这里就可以了。

**如果 Docker 装在 WSL 里**，WSL 默认的网络只有本机能访问，还要在下面两种方式里选一种。

方式一，mirrored 网络（Windows 11 22H2 及以上，推荐先试）。编辑
`%UserProfile%\.wslconfig`，已有 `[wsl2]` 段就只加一行：

```ini
[wsl2]
networkingMode=mirrored
```

再用管理员 PowerShell 放行 WSL 的防火墙，然后重启 WSL（会关闭所有 WSL 程序）：

```powershell
New-NetFirewallHyperVRule -Name "EDA-Demo" -DisplayName "EDA Demo (LAN)" -Direction Inbound -VMCreatorId "{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}" -Protocol TCP -LocalPorts 51080,53100 -Action Allow
```
```powershell
wsl --shutdown
```

方式二，端口转发（mirrored 不可用时）。先在 WSL 里用 `hostname -I` 取第一个地址，
再用管理员 PowerShell 执行。WSL 重启后地址会变，需要重新设置：

```powershell
netsh interface portproxy add v4tov4 listenaddress=0.0.0.0 listenport=51080 connectaddress=<WSL地址> connectport=51080
```
```powershell
netsh interface portproxy add v4tov4 listenaddress=0.0.0.0 listenport=53100 connectaddress=<WSL地址> connectport=53100
```

最后让同事在他们的电脑上验证：

```bash
curl http://<这台电脑的IP>:53100/health
```

演示结束后清理（用过哪种就删哪种）：

```powershell
Remove-NetFirewallRule -DisplayName "EDA Demo (LAN)"
```
```powershell
Remove-NetFirewallHyperVRule -Name "EDA-Demo"
```
```powershell
netsh interface portproxy delete v4tov4 listenaddress=0.0.0.0 listenport=51080
```
```powershell
netsh interface portproxy delete v4tov4 listenaddress=0.0.0.0 listenport=53100
```

## 13.5 客户端接入

### 同事推荐：安装插件

插件包含 MCP 连接和使用说明（skill），在终端里执行两条命令即可：

```bash
claude plugin marketplace add Ninwonk/eda-ai#demo-docker --sparse .claude-plugin plugins
```
```bash
claude plugin install eda-demo@eda-demo
```

重启 Claude Code 后直接提问。桌面版的 Code 标签页（本地会话）也能用；Chat 和 Cowork 不适用。

- 默认连接 `http://172.16.4.77:53100/mcp`。地址变了，改 `plugins/eda-demo/` 下的 `plugin.json`
  （同时调高 `version`）和 `SKILL.md`，推送后同事执行 `claude plugin marketplace update eda-demo`
  和 `claude plugin update eda-demo@eda-demo`。个人临时改地址可设置环境变量 `EDA_MCP_URL`。
- 服务启用了 token 时，同事还要设置环境变量 `EDA_MCP_BEARER_TOKEN`。
- 以前用 `claude mcp add` 加过 `eda` 的，先执行 `claude mcp remove eda`，避免重复。

### 手动添加

免 token 时去掉下面的 `--header` 部分。

**Claude Code**（本机把 IP 写成 `localhost`）：

```bash
claude mcp add --transport http eda http://<IP>:53100/mcp --header "Authorization: Bearer <token>"
```

**Claude Desktop** 需要安装 Node，通过 `mcp-remote` 连接，配置见
[12-sharing-demos.md](12-sharing-demos.md) 的 12.4 节。

接好后可以这样说：

- 「设备有哪些可以采集的参数？」
- 「最近 5 分钟 BondForce 的最大值、最小值是多少？」
- 「最近有没有告警？」
- 「建一个只采集 BondForce 的计划，每秒一次，然后激活。」
- 「现在有哪些计划在跑？把刚才那个停掉并删除。」

演示时可以在 51080 页面切换场景，再让 Claude 查询，数据会跟着变化。
场景会一直循环，不会跑完就停。

MCP 可以直接新建、激活、停用、删除采集计划，不需要审批。想改成只读，在
`compose.yaml` 的 `environment` 里加 `EDA_MCP_OPERATOR_PROFILE: "0"`。

## 13.6 不用 Docker 运行

开发调试时可以直接在 Windows 上跑同一个入口：

```powershell
$env:EDA_MCP_BEARER_TOKEN = "<token>"
```
```powershell
uv run python demo_server.py
```

## 13.7 排查

| 现象 | 处理 |
|---|---|
| 容器反复重启，日志提示 `set EDA_MCP_BEARER_TOKEN, or EDA_MCP_ALLOW_ANONYMOUS=1` | `.env` 不存在，或 token 和免 token 开关都没设，见 13.1 |
| 拉取 `python:3.14-slim` 超时 | 在 `.env` 设置 `BASE_IMAGE`，指向公司可用的镜像仓库 |
| 安装依赖超时 | 在 `.env` 设置 `BUILD_PROXY`。`PIP_INDEX_URL` 只影响 uv 自身的安装，其余依赖按 `uv.lock` 从 PyPI 下载 |
| `port is already allocated` | 端口被占用，先关掉以前手动启动的 `simulator_demo.py` / `mcp_service.py` |
| 本机能打开，同事打不开 | 按 13.4 检查防火墙的网络类型和 WSL 网络方式 |
| 改成 mirrored 后 `localhost` 打不开 | 部分 WSL / Docker 版本组合不兼容。删掉 `networkingMode=mirrored`，执行 `wsl --shutdown`，改用 13.4 的方式二 |
| 返回 401 | token 不一致，或请求头不是 `Authorization: Bearer <token>` |
| 过一段时间容器没了 | WSL 空闲关闭，见 13.3 |
