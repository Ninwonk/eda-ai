"""
互操作测试: Python eda_sdk 客户端 <-> C# EDAServerLib.Demo 服务端

将 examples/basic_sdk_query.py 中的 in-process Python simulator 替换为
独立运行的 C# Demo gRPC 服务端,逐步验证连接与通讯。
"""
from __future__ import annotations

import asyncio
import io
import sys
import traceback
from pathlib import Path

if sys.stdout.encoding and sys.stdout.encoding.lower() not in ("utf-8", "utf8"):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent
for _p in (ROOT, ROOT / "sdks" / "python"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from eda_sdk.service import EdaService
from eda_sdk.models.records import DataQuery

ENDPOINT = sys.argv[1] if len(sys.argv) > 1 else "127.0.0.1:50051"
EQUIPMENT_ID = "urn:semi-org:equipment:demo"
PRINCIPAL = "phase1-sdk"
PASSWORD = "phase1-secret"


def step(n, msg):
    print(f"\n[{n}] {msg}", flush=True)


async def test_auth_rejects_wrong_password() -> bool:
    """负向用例: 错误密码必须被服务端的挑战-应答认证拒绝。"""
    step(0, "认证负向测试: 错误密码应被拒绝 (E132 challenge-response)")
    bad = EdaService(e132_endpoint=ENDPOINT, e134_endpoint=ENDPOINT)
    try:
        await bad.connect(EQUIPMENT_ID, principal_id=PRINCIPAL, password="wrong-password")
        print("    ✗ 错误密码竟然建立了会话 —— 认证未生效!")
        return False
    except Exception as e:
        msg = str(e)
        if "auth" in msg.lower() or "unauthenticat" in msg.lower() or "Challenge" in msg:
            print(f"    ✓ 已正确拒绝: {type(e).__name__}: {msg.splitlines()[0][:120]}")
            return True
        print(f"    ✗ 被拒但原因不符合预期: {type(e).__name__}: {msg.splitlines()[0][:120]}")
        return False
    finally:
        try:
            bad.close()
        except Exception:
            pass


async def main() -> int:
    print(f"目标 C# 服务端: {ENDPOINT}")
    print(f"equipment_id  : {EQUIPMENT_ID}")
    failures = 0

    # 步骤 0: 认证负向测试 (用独立的 service 实例,避免污染后续状态)
    if not await test_auth_rejects_wrong_password():
        failures += 1

    sdk = EdaService(e132_endpoint=ENDPOINT, e134_endpoint=ENDPOINT)
    try:
        # 1. 建立会话 (GetEquipmentInformation + EstablishSession)
        step(1, "connect (建立 E132 会话 + 启动本地 E134 consumer)")
        try:
            session = await sdk.connect(EQUIPMENT_ID, principal_id=PRINCIPAL, password=PASSWORD)
            print(f"    ✓ 会话建立成功 session_id={session.session_id!r}")
        except Exception as e:
            print(f"    ✗ 异常: {type(e).__name__}: {e}")
            traceback.print_exc()
            failures += 1
            return 1

        # 2. 会话内存活探测: IsEquipmentServerAlive 需要携带 E132 session metadata
        step(2, "health_check (E132 IsEquipmentServerAlive, after session)")
        try:
            h = await sdk.health_check(EQUIPMENT_ID)
            print(f"    alive={h.alive} connected={h.connected} latency_ms={h.latency_ms}")
            if not h.alive:
                print("    ✗ 已建立会话,但服务端未响应存活探测")
                failures += 1
            else:
                print("    ✓ 会话内存活探测成功")
        except Exception as e:
            print(f"    ✗ 异常: {type(e).__name__}: {e}")
            traceback.print_exc()
            failures += 1

        # 3. 接口发现 (E132)
        step(3, "discover_interfaces (E132)")
        try:
            ifaces = await sdk.discover_interfaces(EQUIPMENT_ID)
            names = {iface.name for iface in ifaces}
            expected = {
                "E132SessionManagement",
                "E132SecurityAdmin",
                "E125EquipmentMetadataManagement",
                "E134DataCollectionManagement",
            }
            missing = expected - names
            if missing:
                print(f"    ✗ 接口发现缺失: {sorted(missing)}; 返回={sorted(names)}")
                failures += 1
            else:
                print(f"    ✓ 返回 {len(ifaces)} 个接口: {sorted(names)}")
        except Exception as e:
            print(f"    ✗ 异常: {type(e).__name__}: {e}")
            failures += 1

        # 4. 设备元数据 (E125)
        step(4, "security snapshot + SessionPing settings (E132 SecurityAdmin)")
        try:
            security = await sdk.get_e132_security_snapshot(EQUIPMENT_ID)
            print(
                "    ✓ SecurityAdmin 快照: "
                f"active={len(security['active_sessions'])} "
                f"max={security['max_sessions']} ping={security['session_ping_settings']}"
            )
            await sdk.set_e132_session_ping_settings(
                equipment_name=EQUIPMENT_ID,
                ping_interval=12,
                ping_response_timeout=4,
                ping_maximum_failures=2,
                ping_retry_interval=9,
            )
            ping = await sdk.get_e132_session_ping_settings(EQUIPMENT_ID)
            if ping["ping_interval"] != 12 or ping["ping_response_timeout"] != 4:
                print(f"    ✗ SessionPing 设置回读不一致: {ping}")
                failures += 1
            else:
                print(f"    ✓ SessionPing 设置 round-trip 成功: {ping}")

            changed_endpoint = await sdk.initiate_change_session_endpoint(EQUIPMENT_ID)
            print(f"    ✓ endpoint change round-trip 成功: {changed_endpoint}")
        except Exception as e:
            print(f"    ✗ 异常: {type(e).__name__}: {e}")
            traceback.print_exc()
            failures += 1

        # 5. 设备元数据 (E125)
        step(5, "get_equipment_metadata (E125)")
        try:
            meta = await sdk.get_equipment_metadata(EQUIPMENT_ID)
            print(f"    ✓ 元数据返回 keys={list(meta.keys())[:8]}")
            await sdk.notify_on_metadata_revisions(True, EQUIPMENT_ID)
            print("    ✓ NotifyOnRevisions 设置成功")
            nodes = await sdk.get_node_descriptions(EQUIPMENT_ID, filter_mask=1 | 2 | 8)
            print(f"    ✓ NodeDescriptions filter 返回 {len(nodes)} 个节点")
        except Exception as e:
            print(f"    ✗ 异常: {type(e).__name__}: {e}")
            failures += 1

        # 6. 启动默认采集计划 (E134 define + activate)
        step(6, "start_default_collection (E134)")
        try:
            plan = await sdk.start_default_collection(EQUIPMENT_ID, sampling_interval_seconds=0.2)
            print(f"    ✓ 计划已激活 plan_id={plan.plan_id!r} name={plan.plan_name!r}")
        except Exception as e:
            print(f"    ✗ 异常: {type(e).__name__}: {e}")
            failures += 1

        # 7. 等待并查询采集数据 (E134 数据面推送)
        step(7, "wait_for_records + query_collected_data (E134 数据面)")
        try:
            await sdk.wait_for_records(EQUIPMENT_ID, min_records=1, timeout_seconds=8.0)
            recs = await sdk.query_collected_data(DataQuery(equipment_name=EQUIPMENT_ID, limit=20))
            print(f"    ✓ 收到 {len(recs)} 条数据记录")
            for r in recs[:5]:
                print(f"      {r.parameter_name}={r.value}")
        except Exception as e:
            print(f"    ✗ 异常: {type(e).__name__}: {e}")
            failures += 1

    finally:
        try:
            sdk.close()
        except Exception:
            pass

    print("\n" + "=" * 50)
    print(f"测试结束, 失败步骤数: {failures}")
    return 0 if failures == 0 else 2


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
