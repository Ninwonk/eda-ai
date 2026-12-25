---
name: eda-demo
description: 查询演示设备（混合键合机 HB-C2W-9000-A 模拟器）的数据、事件和告警，管理数据采集计划（DCP）。当用户问到 EDA 演示设备、BondForce 键合力、HeadTemperature 温度、AlignmentAccuracy 对准精度、颗粒数、设备告警，或要新建、激活、停用、删除采集计划时使用。
---

# EDA 演示设备

通过 `eda` MCP 服务的工具操作。设备是模拟器，数据不是真实产线数据。
所有同事共用同一个服务、同一份数据和同一组采集计划。

## 查询

- 参数、事件、告警的名字不确定时，先用 `eda_get_parameters`、`eda_get_events`、`eda_get_exceptions` 查，不要猜。
- 数据用 `eda_query_collected_data`，事件用 `eda_query_events`，告警用 `eda_query_exceptions`。
- 只查得到采集计划里包含的参数。默认计划每秒采集 `BondForce`、`HeadTemperature`、`AlignmentAccuracy`、`ParticleCountSurface`；要看别的参数，先建计划并激活，等几秒再查。
- 历史大约保留最近 1 小时。结果带 `retention_limited: true` 时，说明更早的数据已经没有了。
- 回答时给出数值、时间范围和记录数；没有记录就直说，不要推测数值。

## 管理采集计划

1. `eda_define_collection_plan` 新建，记下返回的 `plan_id`。计划名带上用户或用途，方便区分。
2. `eda_activate_plan` 激活，再用 `eda_query_collected_data` 按 `plan_id` 查询，确认有数据进来。
3. 不用时先 `eda_deactivate_plan`，再 `eda_delete_plan`。

停用或删除之前，先用 `eda_list_defined_plans` 核对目标：

- 不要停用或删除 `McpDemoCollection`，它是所有人共用的默认计划，删了大家都查不到新数据。
- 不是本次对话里新建的计划，可能是其他同事的，先向用户确认。
- 不要调用 `eda_disconnect`，它会断开所有人共用的连接。

## 连不上时

- 确认电脑在办公网内，并能打开 `http://172.16.4.77:53100/health`。
- 能打开但工具不可用：重启 Claude Code，或在 `/mcp` 里重新连接。
- 返回 401：服务启用了 token，需要设置环境变量 `EDA_MCP_BEARER_TOKEN` 后重启 Claude Code。
- 服务地址变了：设置环境变量 `EDA_MCP_URL`。

查询时也可以在浏览器打开 `http://172.16.4.77:51080` 看设备页面、切换场景。切换会影响所有人。
