#!/usr/bin/env python3
"""用 RPFM v5 server 构建本 MOD 的 pack。

MOD 由两部分组成，缺一不可：
  1. 两张 DB 表的副本（db/loyalty_factors_tables、db/loyalty_effects_tables），
     各自追加一行自定义记录 no_defect_player_lock；
  2. 一份 Lua 脚本（放在两个候选加载路径下），对玩家派系武将调用
     add_loyalty_effect("no_defect_player_lock")。

为什么必须改表：
  3K 官方脚本接口只提供 MODIFY_CHARACTER.add_loyalty_effect(String)，
  数值由 DB 决定，脚本无法直接设定忠诚值。要让效果足够强且永久，
  只能新增一个自定义 loyalty factor（ignore_reset=True 才不会被每回合清零）。

前提：
  - 已下载 RPFM v5 release（含 rpfm_server.exe）
  - pip install websockets

用法：
  python build_pack_rpfm.py \
      --rpfm-dir "D:\\rpfm" \
      --game-data "<游戏根目录>\\data" \
      --lua "src/no_defection.lua" \
      --out "dist/@NoDefection_PlayerOnly.pack"
"""
import argparse
import asyncio
import json
import os
import shutil
import subprocess
import tempfile

import websockets

WS = "ws://127.0.0.1:45127/ws"

TABLE_FACTORS = "db/loyalty_factors_tables/data__"
TABLE_EFFECTS = "db/loyalty_effects_tables/data__"
SCRIPT_PATHS = [
    "script/_lib/mod/no_defection_player_only.lua",
    "script/campaign/mod/no_defection_player_only.lua",
]

FACTOR_KEY = "no_defect_player_lock"
FACTOR_ROW = {
    "key": FACTOR_KEY,
    "maximum_value": 200,
    "minimum_value": 0,
    "ignore_reset": True,                       # 关键：不随回合重置
    "data_driven_factor_requires_ceo_equipped_in_set": "",
}
EFFECT_ROW = {
    "key": FACTOR_KEY,
    "factor": FACTOR_KEY,
    "value": 200,
    "duration": -1,                             # 0xFFFFFFFF，视为永久
    "applies_to_ai": False,                     # 双保险：AI 即使获得也不生效
}


class Client:
    def __init__(self, ws):
        self.ws = ws
        self.n = 1

    async def _recv(self):
        return json.loads(await asyncio.wait_for(self.ws.recv(), timeout=300))

    async def call(self, method, params=None):
        rid = self.n
        self.n += 1
        req = {"jsonrpc": "2.0", "id": rid, "method": method}
        if params is not None:
            req["params"] = params
        await self.ws.send(json.dumps(req))
        while True:
            msg = await self._recv()
            if msg.get("id") == rid:
                return msg

    async def job(self, method, params=None):
        r = await self.call(method, params)
        if "error" in r:
            return r
        jid = r.get("result", {}).get("job")
        if jid is None:
            return r
        while True:
            msg = await self._recv()
            if msg.get("method") == "job.updated" and msg["params"].get("job") == jid:
                state = msg["params"].get("state")
                if state == "finished":
                    return {"result": msg["params"].get("result")}
                if state in ("failed", "cancelled"):
                    return {"error": msg["params"].get("error") or {"message": state}}


async def build(rpfm_dir, game_data, lua, out):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    tmpdir = tempfile.mkdtemp()
    srv = subprocess.Popen(
        [os.path.join(rpfm_dir, "rpfm_server.exe")],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=rpfm_dir,
    )
    await asyncio.sleep(4)
    try:
        async with websockets.connect(WS, open_timeout=10) as ws:
            await asyncio.wait_for(ws.recv(), timeout=10)
            c = Client(ws)
            await c.job("session.set_game", {"game": "three_kingdoms", "rebuild_dependencies": False})

            # 1) 从官方 database.pack 提取两张表的原始副本
            db = os.path.join(game_data, "database.pack")
            po = await c.job("pack.open", {"paths": [db]})
            if "error" in po:
                raise SystemExit(f"打开 database.pack 失败: {po['error']}")
            dbkey = po["result"]["key"]
            ex = await c.call("files.extract", {
                "source": {"pack": dbkey}, "paths": [TABLE_FACTORS, TABLE_EFFECTS],
                "destination": tmpdir,
            })
            extracted = (ex.get("result") or {}).get("extracted", [])
            if len(extracted) != 2:
                raise SystemExit(f"提取官方表失败: {ex}")
            await c.call("pack.close", {"pack": dbkey})
            print("[extract] 已提取两张官方表")

            src_factors = next(p for p in extracted if "loyalty_factors" in p)
            src_effects = next(p for p in extracted if "loyalty_effects" in p)

            # 2) 新建 Mod pack 并放入表副本与脚本
            r = await c.call("pack.new", {"name": os.path.basename(out)})
            if "error" in r:
                raise SystemExit(f"pack.new 失败: {r['error']}")
            key = r["result"]["key"]
            await c.call("pack.update", {"pack": key, "pack_type": "Mod"})

            a = await c.call("files.add_from_disk", {
                "pack": key,
                "paths": [src_factors, src_effects, lua, lua],
                "pack_paths": [TABLE_FACTORS, TABLE_EFFECTS] + SCRIPT_PATHS,
            })
            print("[add]", json.dumps(a.get("result", a), ensure_ascii=False)[:300])

            # 3) 各追加一行自定义记录
            e1 = await c.call("table.edit", {
                "pack": key, "path": TABLE_FACTORS,
                "edits": [{"op": "insert", "values": FACTOR_ROW}],
            })
            print("[edit factors]", json.dumps(e1.get("result", e1), ensure_ascii=False)[:200])
            e2 = await c.call("table.edit", {
                "pack": key, "path": TABLE_EFFECTS,
                "edits": [{"op": "insert", "values": EFFECT_ROW}],
            })
            print("[edit effects]", json.dumps(e2.get("result", e2), ensure_ascii=False)[:200])

            # 4) 保存
            os.makedirs(os.path.dirname(os.path.abspath(out)) or ".", exist_ok=True)
            s = await c.call("pack.save", {"pack": key, "path": out})
            if "error" in s:
                raise SystemExit(f"pack.save 失败: {s['error']}")
            await c.call("pack.close", {"pack": key})
            print(f"完成: {out} ({os.path.getsize(out)} bytes)")
    finally:
        srv.terminate()
        try:
            srv.wait(5)
        except Exception:
            srv.kill()
        shutil.rmtree(tmpdir, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rpfm-dir", required=True, help="RPFM 解压目录（含 rpfm_server.exe）")
    ap.add_argument("--game-data", required=True, help="游戏 data 目录（含 database.pack）")
    ap.add_argument("--lua", required=True, help="源 Lua 路径")
    ap.add_argument("--out", required=True, help="输出 pack 路径")
    args = ap.parse_args()
    asyncio.run(build(args.rpfm_dir, args.game_data, args.lua, args.out))


if __name__ == "__main__":
    main()
