# 12. 在办公网内共享 Demo

把这台机器上的 demo 开放给同一办公网内的同事：他们用浏览器看 simulator 诊断 UI，
用自己电脑上的 Claude Code 连 MCP 服务。**对外只开两个端口**，其余一切留在本机。

> 适用范围：**可信的内部网络**。这套配置没有 TLS，凭证是仓库里写死的演示账号
> （`ADMIN/admin`、`phase1-sdk/phase1-secret`），只适合内网演示，不能放到公网。

## 12.1 开放了什么，没开放什么

| 端口 | 服务 | 绑定 | 谁能访问 |
|---|---|---|---|
| 51080 | Simulator 诊断 UI | `0.0.0.0` | **局域网** |
| 53100 | 共享 MCP 服务（Claude 连这个） | `0.0.0.0` | **局域网，需要 Bearer token** |
| 50051 | Simulator gRPC | `127.0.0.1` | 仅本机 |
| 50100 | SDK Consumer 回推端口 | `127.0.0.1` | 仅本机 |
| 52080 | SDK 数据浏览器 | `127.0.0.1` | 仅本机 |
| 53080 | MCP Playground | `127.0.0.1` | 仅本机 |

同事需要的只有两样东西：一个能看设备在跑什么的页面，和一个 Claude 能连的端点。
`sdk_demo` / `mcp_demo` 是本机调试视图，`gRPC` 和 `Consumer` 没有认证也没有 TLS，
而且所有进程都在同一台机器上、通过 loopback 互访就够了，所以四个都不对外。

`config/lan_demo.yaml` 里 simulator 的 `host`（gRPC）和 `web_host`（诊断 UI）
是分开的，正是为了在开放 UI 的同时把 gRPC 留在 loopback。

## 12.2 一次性准备：防火墙

用**管理员权限**的 PowerShell 开放端口。`-Profile Private` 让规则只在你把办公网
标记为"专用网络"时生效；如果 Windows 把公司网络识别成了"公用网络"，把它改成
`Private`，不要把规则放宽到 `Public`。

```powershell
New-NetFirewallRule -DisplayName "EDA Demo (LAN)" -Direction Inbound -Protocol TCP -LocalPort 51080,53100 -Action Allow -Profile Private
```

确认本机的局域网地址（同事要用它）：

```powershell
(Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.PrefixOrigin -ne 'WellKnown' }).IPAddress
```

演示结束后删除规则：

```powershell
Remove-NetFirewallRule -DisplayName "EDA Demo (LAN)"
```

## 12.3 启动服务

Simulator 换成 LAN 配置启动，横幅会直接打印同事能打开的地址：

```powershell
uv run python simulator_demo.py --config config/lan_demo.yaml
```

```
Simulator demo is running. web=http://172.16.4.161:51080  (also http://127.0.0.1:51080 on this machine), grpc=127.0.0.1:50051
```

`sdk_demo.py` / `mcp_demo.py` 用同一份配置也能跑，只是仍然只监听本机 —— 它们是
你自己排查用的视图，不在共享范围内。

共享 MCP 服务是独立进程，需要一个 token。`local_dev` 兼容性档位规定：
**绑定到非 loopback 地址时必须开启认证**，所以不设 token 会直接启动失败，
而不是悄悄裸奔。

```powershell
$env:EDA_MCP_BEARER_TOKEN = "换成你自己的随机字符串"

$env:EDA_MCP_BEARER_TOKEN = "JRc4yRZAPDciVJt6wd_ZztBaaKHaj28131IpDjGTOIM" 

uv run python mcp_service.py --host 0.0.0.0
```

生成一个像样的 token：

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

要让 MCP 服务接到 `simulator_demo.py` 已经起好的 simulator（而不是自己再起一个
进程内 simulator），加上：

```powershell
$env:EDA_MCP_DEMO_CONFIG = "config/lan_demo.yaml"
```

启动横幅会打印真实的局域网地址，直接发给同事：

```
[mcp-service] MCP endpoint: http://172.16.4.161:53100/mcp   (health: http://172.16.4.161:53100/health)
[mcp-service] reachable from the network; clients register "url": "http://172.16.4.161:53100/mcp" and send 'Authorization: Bearer <EDA_MCP_BEARER_TOKEN>'
```

## 12.3.1 让它跑一整天

参考场景是**有限长**的：`normal_operation.yaml` 的 `duration_seconds: 300`，跑满
5 分钟后 [engine.py](simulator/scenario/engine.py) 会把它停掉，之后设备就静止了，
UI 上看着还"连着"，但不再产生新数据。共享演示要开一整天，必须打开循环：

```yaml
simulator:
  scenario_loop: true      # config/lan_demo.yaml 里已经设好
```

启动横幅会确认：

```
[simulator_demo] Started scenario=scenario-001 seed=42 loop=on (replays indefinitely)
```

循环重放的是**时间线**（状态迁移、告警等会再走一遍），`tick` 继续单调递增，
所以正弦、随机游走这些信号在接缝处是连续的，不会每 5 分钟跳回起点。
`/api/runtime/summary` 里的 `scenario_status.loops_completed` 可以看它转了几圈。

这个开关是**整个 simulator 级别**的，不是只对开机自启的那个场景生效：在 UI 里换
成任何别的场景，同样会一直重放。想让某一次运行跑完就停，在请求里显式关掉：

```bash
curl -X POST http://127.0.0.1:51080/api/scenario/start -H "Content-Type: application/json" -d "{\"scenario_id\":\"scenario-002\",\"loop\":false}"
```

注意 `scenario-007 FullWaferBonding` 的 `duration_seconds` 是 5400（90 分钟），
本身就够长，演示一上午都不用循环。

### 内存与保留窗口

历史都存在**有界队列**里，跑再久也不会无限涨：

| 存储 | 上限 | 大致时间窗 |
|---|---|---|
| `InMemorySdkPersistence`（MCP 服务查的就是它） | 每类 14400 条 | 4 参数 × 1s 采样 ≈ **最近 1 小时** |
| `InMemorySimulatorPersistence` | 总共 10000 条 | 取决于事件频率 |

想要更长或更短，调这个环境变量（只影响 MCP 共享服务）：

```powershell
$env:EDA_MCP_HISTORY_MAX_RECORDS = "43200"   # 3 小时
```

写错值不会让服务崩掉，会打一条警告并退回默认的 14400。

## 12.4 同事侧：接入 Claude Code

把下面的 IP 和 token 换成你发给他们的值。

```bash
claude mcp add --transport http eda http://172.16.4.161:53100/mcp --header "Authorization: Bearer 你的token"

claude mcp add --transport http eda http://172.16.4.161:53100/mcp --header "Authorization: Bearer JRc4yRZAPDciVJt6wd_ZztBaaKHaj28131IpDjGTOIM"
```

或者写进项目的 `.mcp.json`：

```json
{
  "mcpServers": {
    "eda": {
      "type": "http",
      "url": "http://172.16.4.161:53100/mcp",
      "headers": { "Authorization": "Bearer 你的token" }
    }
  }
}
```

连通性自检（不需要 token，`/health` 是开放的探针）：

```bash
curl http://172.16.4.161:53100/health
```

带 token 列出工具：

```bash
curl -s -X POST http://172.16.4.161:53100/mcp -H "Content-Type: application/json" -H "Authorization: Bearer 你的token" -d "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"tools/list\"}"
```

### Claude Desktop（Chat / Cowork）

Desktop 的 Chat 和 Cowork **不读** Claude Code 的配置，得单独配一份，而且要经
`mcp-remote` 桥接——设置界面里的"自定义连接器"没有地方填静态 token，它的前提是
OAuth。

编辑 `%APPDATA%\Claude\claude_desktop_config.json`：

```json
{
  "mcpServers": {
    "eda": {
      "command": "npx",
      "args": [
        "-y", "mcp-remote",
        "http://172.16.4.161:53100/mcp",
        "--allow-http",
        "--header", "Authorization: Bearer 你的token"
      ]
    }
  }
}
```

改完重启 Desktop。同事那边只需要装了 Node，`npx -y` 会自己拉 mcp-remote，不需要
Python、不需要仓库。

Windows 上如果 server 起不来，把 `"command": "npx"` 换成 `"npx.cmd"`——没有扩展名
的 `npx` 过不了 Windows 的 `CreateProcess`。

一句话总结三个界面：

| 界面 | 配置文件 | 要 mcp-remote 吗 |
|---|---|---|
| Chat / Cowork | `claude_desktop_config.json` | 要 |
| Code 标签页 | `.mcp.json` 或 `claude mcp add` | 不要，原生支持 |

## 12.5 为什么所有人应该连同一个服务

`python -m mcp_server.stdio_server` 是**每个客户端各起一份**：N 个同事就是 N 个
E132 会话、N 个 DCP，simulator 产生 N 倍记录再向 N 个 Consumer 分发。
`mcp_service.py` 是一个进程、一个会话、一个 DCP、一份历史库，无论接多少客户端
负载都不变。多人演示必须用后者。详见 `docs/03-mcp-adapter.md` 5.7.1。

## 12.6 排查

| 现象 | 原因 |
|---|---|
| 同事 `curl /health` 超时 | 防火墙规则没建，或办公网被 Windows 归为"公用网络"而规则只开了 `Private` |
| 启动报 `local_dev HTTP transport must bind to a local host...` | 绑了 `0.0.0.0` 但没设 `EDA_MCP_BEARER_TOKEN` |
| 所有调用返回 401 | token 不一致，或 header 写成了 `Bearer:` 而不是 `Bearer ` |
| 返回 429 | 触发限流，默认 60 次/分钟、突发 10；见 `mcp_server/rate_limiter.py` |
| 横幅显示 `0.0.0.0` | 说明没走 `tools/lan_address.py`，请更新到当前版本 |
| 开了几小时后数据不再更新 | 场景跑完没有重放，检查 `scenario_loop: true` |
| 查不到一小时前的数据 | 超出保留窗口，调大 `EDA_MCP_HISTORY_MAX_RECORDS` |
