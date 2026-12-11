#!/usr/bin/env python3
"""用 RPFM v5 server 从源 Lua 构建 MOD pack。

前提：
  - 已下载 RPFM v5 release（含 rpfm_server.exe）
  - pip install websockets

用法：
  python build_pack_rpfm.py --rpfm-dir "D:\\rpfm" \
      --lua "src/no_defection.lua" \
      --out "dist/@NoDefection_PlayerOnly.pack"
"""
import argparse
import asyncio
import json
import os
import subprocess
import tempfile

import websockets

PACK_PATHS = [
    "script/_lib/mod/no_defection_player_only.lua",
    "script/campaign/mod/no_defection_player_only.lua",
]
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


async def build(rpfm_dir, lua, out):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    srv = subprocess.Popen(
        [os.path.join(rpfm_dir, "rpfm_server.exe")],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=rpfm_dir,
    )
    await asyncio.sleep(4)
    try:
        async with websockets.connect(WS, open_timeout=10) as ws:
            await asyncio.wait_for(ws.recv(), timeout=10)  # session.connected
            c = Client(ws)

            r = await c.call("pack.new", {"name": os.path.basename(out)})
            if "error" in r:
                raise SystemExit(f"pack.new 失败: {r['error']}")
            key = r["result"]["key"]

            await c.call("pack.update", {"pack": key, "pack_type": "Mod"})

            a = await c.call("files.add_from_disk", {
                "pack": key,
                "paths": [lua] * len(PACK_PATHS),
                "pack_paths": PACK_PATHS,
            })
            print("[files.add]", json.dumps(a, ensure_ascii=False)[:300])

            s = await c.call("pack.save", {"pack": key, "path": out})
            print("[pack.save]", json.dumps(s, ensure_ascii=False)[:300])
            await c.call("pack.close", {"pack": key})
            print(f"完成: {out} ({os.path.getsize(out)} bytes)")
    finally:
        srv.terminate()
        try:
            srv.wait(5)
        except Exception:
            srv.kill()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rpfm-dir", required=True, help="RPFM 解压目录（含 rpfm_server.exe）")
    ap.add_argument("--lua", required=True, help="源 Lua 路径")
    ap.add_argument("--out", required=True, help="输出 pack 路径")
    args = ap.parse_args()

    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    asyncio.run(build(args.rpfm_dir, args.lua, args.out))


if __name__ == "__main__":
    main()
