#!/usr/bin/env python3
"""用 RPFM v5 server 校验 MOD pack：能否打开、类型、文件清单、诊断、内容完整性。

前提：已下载 RPFM v5 release，pip install websockets

用法：
  python verify_pack_rpfm.py --rpfm-dir "D:\\rpfm" \
      --pack "dist/@NoDefection_PlayerOnly.pack" \
      --expect-lua "src/no_defection.lua"
"""
import argparse
import asyncio
import hashlib
import json
import os
import subprocess
import tempfile

import websockets

WS = "ws://127.0.0.1:45127/ws"


class Client:
    def __init__(self, ws):
        self.ws = ws
        self.n = 1

    async def _recv(self):
        return json.loads(await asyncio.wait_for(self.ws.recv(), timeout=180))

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


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


async def verify(rpfm_dir, pack, expect_lua):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    srv = subprocess.Popen(
        [os.path.join(rpfm_dir, "rpfm_server.exe")],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=rpfm_dir,
    )
    await asyncio.sleep(4)
    ok = True
    try:
        async with websockets.connect(WS, open_timeout=10) as ws:
            await asyncio.wait_for(ws.recv(), timeout=10)
            c = Client(ws)

            r = await c.job("session.set_game", {"game": "three_kingdoms", "rebuild_dependencies": False})
            st = await c.call("session.status", {})
            print("[schema]", (st.get("result") or {}).get("schema_loaded"))

            po = await c.call("pack.open", {"paths": [pack]})
            if "error" in po:
                print("[FAIL] pack.open:", po["error"]["message"][:200])
                return False
            res = po["result"]
            key = res["key"]
            print(f"[open] pack_type={res['pack_type']} file_count={res['file_count']}")
            if res["pack_type"] != "Mod":
                print("[WARN] pack_type 不是 Mod")

            fl = await c.call("files.list", {"source": {"pack": key}, "limit": 50})
            files = (fl.get("result") or {}).get("files", [])
            for f in files:
                print(f"   {f.get('path')}  type={f.get('file_type')}")

            d = await c.job("diagnostics.run", {})
            print("[diagnostics.run]", json.dumps(d, ensure_ascii=False)[:300])
            ls = await c.call("diagnostics.list", {})
            diag = ls.get("result") or {}
            print(f"[diagnostics.list] total={diag.get('total')}")
            for it in (diag.get("results") or [])[:10]:
                lvl = it.get("level")
                print(f"   - {lvl} {it.get('report_type')} | {str(it.get('message',''))[:140]}")
                if lvl == "error" and it.get("report_type") != "DependenciesCacheNotGenerated":
                    ok = False

            # 校验两张表里的自定义行是否成立
            for table_path, expect in (
                ("db/loyalty_factors_tables/data__",
                 {"key": "no_defect_player_lock", "maximum_value": 200,
                  "minimum_value": 0, "ignore_reset": True}),
                ("db/loyalty_effects_tables/data__",
                 {"key": "no_defect_player_lock", "factor": "no_defect_player_lock",
                  "value": 200, "applies_to_ai": False}),
            ):
                tr = await c.call("table.rows", {
                    "file": {"source": {"pack": key}, "path": table_path},
                    "filters": [{"column": "key", "op": "equals", "value": "no_defect_player_lock"}],
                    "limit": 5,
                })
                trr = tr.get("result") or {}
                rows = trr.get("rows") or []
                cols = trr.get("columns") or []
                if not rows:
                    print(f"[table] {table_path}: 找不到自定义行")
                    ok = False
                    continue
                vals = dict(zip(cols, rows[0].get("values", [])))
                bad = {k: (vals.get(k), v) for k, v in expect.items() if str(vals.get(k)) != str(v)}
                print(f"[table] {table_path}: {'OK' if not bad else '不符 ' + str(bad)}")
                for k, v in expect.items():
                    print(f"          {k} = {vals.get(k)}  (期望 {v})")
                if bad:
                    ok = False

            if expect_lua and os.path.exists(expect_lua):
                outdir = tempfile.mkdtemp()
                src_path = files[0]["path"] if files else None
                if src_path:
                    ex = await c.call("files.extract", {
                        "source": {"pack": key}, "paths": [src_path], "destination": outdir,
                    })
                    extracted = (ex.get("result") or {}).get("extracted", [])
                    if extracted:
                        same = md5(extracted[0]) == md5(expect_lua)
                        print(f"[content] MD5 一致: {same}")
                        if not same:
                            ok = False
                    else:
                        print("[content] 提取失败:", ex)
                        ok = False

            await c.call("pack.close", {"pack": key})
    finally:
        srv.terminate()
        try:
            srv.wait(5)
        except Exception:
            srv.kill()

    print("\n==> 结果:", "PASS" if ok else "FAIL")
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rpfm-dir", required=True)
    ap.add_argument("--pack", required=True)
    ap.add_argument("--expect-lua", default=None)
    args = ap.parse_args()
    ok = asyncio.run(verify(args.rpfm_dir, args.pack, args.expect_lua))
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
