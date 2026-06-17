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


async def main() -> int:
    print(f"目标 C# 服务端: {ENDPOINT}")
    print(f"equipment_id  : {EQUIPMENT_ID}")
    sdk = EdaService(e132_endpoint=ENDPOINT, e134_endpoint=ENDPOINT)
    failures = 0
    try:
        # 1. 基础可达性: IsEquipmentServerAlive
        step(1, "health_check (E132 IsEquipmentServerAlive)")
        try:
            h = await sdk.health_check(EQUIPMENT_ID)
            print(f"    alive={h.alive} latency_ms={h.latency_ms}")
            if not h.alive:
                print("    ✗ 服务端未响应存活探测")
                failures += 1
            else:
                print("    ✓ gRPC 通道可达 (HTTP/2 明文协商成功)")
        except Exception as e:
            print(f"    ✗ 异常: {type(e).__name__}: {e}")
            traceback.print_exc()
            failures += 1
            return 1  # 通道都不通,后续无意义

        # 2. 建立会话 (GetEquipmentInformation + EstablishSession)
        step(2, "connect (建立 E132 会话 + 启动本地 E134 consumer)")
        try:
            session = await sdk.connect(EQUIPMENT_ID, principal_id=PRINCIPAL, password=PASSWORD)
            print(f"    ✓ 会话建立成功 session_id={session.session_id!r}")
        except Exception as e:
            print(f"    ✗ 异常: {type(e).__name__}: {e}")
            traceback.print_exc()
            failures += 1
            return 1

        # 3. 接口发现 (E132)
        step(3, "discover_interfaces (E132)")
        try:
            ifaces = await sdk.discover_interfaces(EQUIPMENT_ID)
            print(f"    ✓ 返回 {len(ifaces)} 个接口")
        except Exception as e:
            print(f"    ✗ 异常: {type(e).__name__}: {e}")
            failures += 1

        # 4. 设备元数据 (E125)
        step(4, "get_equipment_metadata (E125)")
        try:
            meta = await sdk.get_equipment_metadata(EQUIPMENT_ID)
            print(f"    ✓ 元数据返回 keys={list(meta.keys())[:8]}")
        except Exception as e:
            print(f"    ✗ 异常: {type(e).__name__}: {e}")
            failures += 1

        # 5. 启动默认采集计划 (E134 define + activate)
        step(5, "start_default_collection (E134)")
        try:
            plan = await sdk.start_default_collection(EQUIPMENT_ID, sampling_interval_seconds=0.2)
            print(f"    ✓ 计划已激活 plan_id={plan.plan_id!r} name={plan.plan_name!r}")
        except Exception as e:
            print(f"    ✗ 异常: {type(e).__name__}: {e}")
            failures += 1

        # 6. 等待并查询采集数据 (E134 数据面推送)
        step(6, "wait_for_records + query_collected_data (E134 数据面)")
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
