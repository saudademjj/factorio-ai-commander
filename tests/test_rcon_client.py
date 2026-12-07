"""RCON 客户端离线测试：假 RCON 服务器按 control.lua 的协议行为模拟 Mod。

模拟的行为：
- Source RCON 认证（错密码回 id=-1）
- 第一条 /silent-command 被吞（空响应，不执行），模拟成就确认
- {rid, cmd, args} 分发、rid 幂等缓存
- chunk_put / chunk_commit 上行分片；响应超过 out_chunk_size 时按字节分片、不切开 UTF-8 字符
- 长括号与 /fai 两种命令形式
"""

from __future__ import annotations

import json
import re
import socket
import struct
import threading
from typing import Any

import pytest

from server.core.config import RconSettings, Transport
from server.core.rcon_client import (
    BridgeError,
    FactorioBridge,
    RconAuthError,
    long_bracket,
    split_for_json,
)

PASSWORD = "pw-test"


class FakeMod:
    def __init__(self, out_chunk_size: int = 300) -> None:
        self.out_chunk_size = out_chunk_size
        self.cache: dict[str, str] = {}
        self.inbox: dict[str, dict[str, Any]] = {}
        self.outbox: dict[str, list[str]] = {}
        self.next_out = 1
        self.tick = 100
        self.executed: list[str] = []
        self.swallow_first_lua = True

    def _enc(self, t: dict[str, Any]) -> str:
        return json.dumps(t, ensure_ascii=False, separators=(",", ":"))

    def handle(self, req: dict[str, Any]) -> Any:
        cmd, a = req["cmd"], req.get("args", {})
        self.executed.append(cmd)
        if cmd == "ping":
            return {"pong": True}
        if cmd == "echo":
            return a
        if cmd == "big":
            return {"text": "铁板" * a["n"]}
        raise RuntimeError("未知命令 " + cmd)

    def dispatch(self, raw: str) -> str:
        req = json.loads(raw)
        rid = req.get("rid")
        if rid and rid in self.cache:
            return self.cache[rid]
        a = req.get("args", {})
        if req["cmd"] == "chunk_put":
            box = self.inbox.setdefault(a["uid"], {"parts": {}, "n": a["n"]})
            box["parts"][a["i"]] = a["data"]
            return self._enc({"ok": True, "rid": rid, "tick": self.tick, "data": {"got": len(box["parts"])}})
        if req["cmd"] == "chunk_commit":
            box = self.inbox.pop(a["uid"])
            out = self.dispatch("".join(box["parts"][i] for i in range(1, box["n"] + 1)))
            self.cache[rid] = out
            return out
        if req["cmd"] == "chunk_get":
            parts = self.outbox.get(a["id"])
            if parts is None:
                return self._enc({"ok": False, "rid": rid, "tick": self.tick, "err": "响应分片不存在"})
            part = parts[a["i"] - 1]
            self.cache[rid] = part
            return part
        try:
            resp = {"ok": True, "rid": rid, "tick": self.tick, "data": self.handle(req)}
        except RuntimeError as e:
            resp = {"ok": False, "rid": rid, "tick": self.tick, "err": str(e)}
        out = self._enc(resp)
        ob = out.encode("utf-8")
        if len(ob) > self.out_chunk_size:
            parts: list[str] = []
            i, n = 0, len(ob)
            while i < n:
                j = min(i + self.out_chunk_size, n)
                while n > j > i + 1 and 0x80 <= ob[j] < 0xC0:
                    j -= 1
                parts.append(ob[i:j].decode("utf-8"))  # 切错会在这里抛异常
                i = j
            oid = f"o{self.next_out}"
            self.next_out += 1
            self.outbox[oid] = parts
            out = self._enc({"ok": True, "rid": rid, "tick": self.tick, "chunked": {"id": oid, "parts": len(parts), "bytes": n}})
        if rid:
            self.cache[rid] = out
        return out

    def console(self, command: str) -> str:
        m = re.fullmatch(r'/silent-command remote\.call\("factorio_ai_bridge","dispatch",\[(=*)\[(.*)\]\1\]\)', command, re.S)
        if m:
            if self.swallow_first_lua:
                self.swallow_first_lua = False
                return ""
            return self.dispatch(m.group(2))
        if command.startswith("/fai "):
            return self.dispatch(command[5:])
        return "Unknown command"


class FakeRconServer:
    def __init__(self, mod: FakeMod, max_command_bytes: int = 4096) -> None:
        self.mod = mod
        self.max_command_bytes = max_command_bytes
        self.commands: list[str] = []
        self.drop_next = False
        self._srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._srv.bind(("127.0.0.1", 0))
        self._srv.listen(4)
        self.port = self._srv.getsockname()[1]
        self._stop = False
        threading.Thread(target=self._accept, daemon=True).start()

    def close(self) -> None:
        self._stop = True
        self._srv.close()

    @staticmethod
    def _recv(c: socket.socket, n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            d = c.recv(n - len(buf))
            if not d:
                raise ConnectionError
            buf += d
        return buf

    @staticmethod
    def _send(c: socket.socket, pid: int, ptype: int, body: bytes) -> None:
        p = struct.pack("<ii", pid, ptype) + body + b"\x00\x00"
        c.sendall(struct.pack("<i", len(p)) + p)

    def _accept(self) -> None:
        while not self._stop:
            try:
                c, _ = self._srv.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(c,), daemon=True).start()

    def _serve(self, c: socket.socket) -> None:
        try:
            while True:
                (size,) = struct.unpack("<i", self._recv(c, 4))
                data = self._recv(c, size)
                pid, ptype = struct.unpack("<ii", data[:8])
                body = data[8:-2].decode("utf-8")
                if ptype == 3:
                    self._send(c, pid if body == PASSWORD else -1, 2, b"")
                    continue
                assert len(data[8:-2]) <= self.max_command_bytes, "命令超过服务器单包上限"
                self.commands.append(body)
                if self.drop_next:
                    self.drop_next = False
                    c.close()
                    return
                self._send(c, pid, 0, self.mod.console(body).encode("utf-8"))
        except (ConnectionError, OSError, struct.error):
            c.close()


@pytest.fixture()
def env() -> Any:
    mod = FakeMod()
    srv = FakeRconServer(mod)
    yield mod, srv
    srv.close()


def make_bridge(srv: FakeRconServer, **kw: Any) -> FactorioBridge:
    s = RconSettings(host="127.0.0.1", port=srv.port, password=PASSWORD, timeout_s=3, max_command_bytes=2048, chunk_bytes=1000, **kw)
    b = FactorioBridge(s)
    b.connect()
    return b


def test_long_bracket_picks_free_level() -> None:
    assert long_bracket('{"a":1}') == '[[{"a":1}]]'
    assert long_bracket("x]]y") == "[=[x]]y]=]"
    assert long_bracket("x]]y]=]z") == "[==[x]]y]=]z]==]"


def _first_close(literal: str) -> int:
    """Index where Lua ends the long-bracket literal: the first matching close."""
    eq = literal[1 : literal.index("[", 1)]
    return literal.index("]" + eq + "]", len(eq) + 2)


def test_long_bracket_text_ending_in_a_close_prefix() -> None:
    # #8: a trailing "]" or "]=" used to join the closing delimiter and end the string early
    for text in ("foo]", "[1,2]", "]", "]=", "a]]b]="):
        literal = long_bracket(text)
        eq = literal[1 : literal.index("[", 1)]
        assert literal == f"[{eq}[{text}]{eq}]"
        assert _first_close(literal) == len(literal) - len(eq) - 2, text
    assert long_bracket("foo]") == "[=[foo]]=]"
    assert long_bracket("[1,2]") == "[=[[1,2]]=]"
    assert long_bracket("a]]b]=") == "[==[a]]b]=]==]"


def test_split_for_json_respects_escaped_size() -> None:
    text = '{"k":"值\\n' + '"' * 50 + "中文" * 40 + "}"
    parts = split_for_json(text, 64)
    assert "".join(parts) == text
    for p in parts:
        assert len(json.dumps(p, ensure_ascii=False).encode("utf-8")) - 2 <= 64


def test_default_transport_is_fai_command_c3() -> None:
    """约束 C3：默认通道必须是 /fai（不禁用游戏成就）。"""
    assert RconSettings().transport == Transport.FAI_COMMAND


def test_first_command_swallowed_then_retried(env: Any) -> None:
    mod, srv = env
    b = make_bridge(srv, transport=Transport.SILENT_COMMAND)
    assert b.call("ping") == {"pong": True}
    assert b.stats["empty_retries"] == 1
    assert mod.executed == ["ping"]  # 同一 rid 只执行一次


def test_bridge_error(env: Any) -> None:
    _, srv = env
    b = make_bridge(srv)
    with pytest.raises(BridgeError) as ei:
        b.call("nope")
    assert "未知命令" in ei.value.err


def test_large_request_is_chunked(env: Any) -> None:
    mod, srv = env
    b = make_bridge(srv)
    payload = {"entities": [{"n": "transport-belt", "x": i, "y": -i, "d": "east", "note": "传送带]]"} for i in range(200)]}
    assert b.call("echo", payload) == payload
    assert b.stats["chunks_up"] > 1
    assert all(len(c.encode("utf-8")) <= 2048 for c in srv.commands)
    assert mod.executed.count("echo") == 1


def test_large_response_is_chunked_on_utf8_boundary(env: Any) -> None:
    _, srv = env
    b = make_bridge(srv)
    data = b.call("big", {"n": 1001})
    assert data == {"text": "铁板" * 1001}
    assert b.stats["chunks_down"] > 1


def test_fai_transport(env: Any) -> None:
    mod, srv = env
    b = make_bridge(srv, transport=Transport.FAI_COMMAND)
    assert b.call("ping") == {"pong": True}
    assert srv.commands[0].startswith("/fai {")
    assert b.stats["empty_retries"] == 0


def test_reconnect_resends_same_rid(env: Any) -> None:
    mod, srv = env
    b = make_bridge(srv, transport=Transport.FAI_COMMAND)
    b.call("ping")
    srv.drop_next = True  # 服务器收到命令后断开，不执行
    assert b.call("echo", {"v": 1}) == {"v": 1}
    assert b.stats["reconnects"] == 1
    assert mod.executed.count("echo") == 1


def test_wrong_password(env: Any) -> None:
    _, srv = env
    s = RconSettings(host="127.0.0.1", port=srv.port, password="bad", timeout_s=3)
    with pytest.raises(RconAuthError):
        FactorioBridge(s).connect()


def test_send_once_raw_chunk_strips_only_line_endings() -> None:
    """raw_chunk=True preserves spaces/tabs at chunk boundaries; strips only CR/LF."""

    class _LineEndingServer(FakeRconServer):
        def __init__(self, mod: FakeMod, payload: bytes) -> None:
            self._payload = payload
            super().__init__(mod)

        def _serve(self, c: socket.socket) -> None:
            try:
                while True:
                    (size,) = struct.unpack("<i", self._recv(c, 4))
                    data = self._recv(c, size)
                    pid, ptype = struct.unpack("<ii", data[:8])
                    body = data[8:-2].decode("utf-8")
                    if ptype == 3:
                        self._send(c, pid if body == PASSWORD else -1, 2, b"")
                        continue
                    self._send(c, pid, 0, self._payload)
            except (ConnectionError, OSError, struct.error):
                c.close()

    mod = FakeMod()
    # Space + tab before CRLF: both must be preserved; CRLF must be removed.
    srv = _LineEndingServer(mod, b"hello \t\r\n")
    try:
        b = make_bridge(srv, transport=Transport.FAI_COMMAND)
        raw = b._send_once('{"rid":"x","cmd":"chunk_get","args":{"id":"o1","i":1}}', raw_chunk=True)
        assert raw == "hello \t"
        # Non-chunk path keeps legacy behavior (strip all surrounding whitespace).
        plain = b._send_once('{"rid":"y","cmd":"chunk_get","args":{"id":"o1","i":1}}', raw_chunk=False)
        assert plain == "hello"
    finally:
        b.close()
        srv.close()

    # LF-only line ending is also stripped.
    srv2 = _LineEndingServer(FakeMod(), b"hello \t\n")
    try:
        b2 = make_bridge(srv2, transport=Transport.FAI_COMMAND)
        raw2 = b2._send_once('{"rid":"z","cmd":"chunk_get","args":{"id":"o1","i":1}}', raw_chunk=True)
        assert raw2 == "hello \t"
    finally:
        b2.close()
        srv2.close()


def test_download_chunked_preserves_space_at_chunk_boundary() -> None:
    """End-to-end: a space at a chunk boundary survives download/reassembly."""

    class _ChunkServer(FakeRconServer):
        def _serve(self, c: socket.socket) -> None:
            try:
                while True:
                    (size,) = struct.unpack("<i", self._recv(c, 4))
                    data = self._recv(c, size)
                    pid, ptype = struct.unpack("<ii", data[:8])
                    body = data[8:-2].decode("utf-8")
                    if ptype == 3:
                        self._send(c, pid if body == PASSWORD else -1, 2, b"")
                        continue
                    if '"cmd":"chunk_get"' in body and '"i":1' in body:
                        # Chunk boundary: trailing spaces before transport CRLF, plus leading spaces in next chunk.
                        self._send(c, pid, 0, b'{"ok":true,"rid":"r1","tick":1,"data":{"text":"hello  \r\n')
                    elif '"cmd":"chunk_get"' in body and '"i":2' in body:
                        self._send(c, pid, 0, b'   world"}}\n')
                    else:
                        self._send(c, pid, 0, self.mod.console(body).encode("utf-8"))
            except (ConnectionError, OSError, struct.error):
                c.close()

    mod = FakeMod()
    srv = _ChunkServer(mod)
    try:
        b = make_bridge(srv, transport=Transport.FAI_COMMAND)
        from server.core.rcon_client import ChunkInfo
        full = '{"ok":true,"rid":"r1","tick":1,"data":{"text":"hello     world"}}'
        resp = b._download_chunked("r1", ChunkInfo(id="o1", parts=2, bytes=len(full.encode("utf-8"))))
        assert resp.ok is True
        assert resp.data == {"text": "hello     world"}
    finally:
        b.close()
        srv.close()


def test_download_chunked_accepts_chunk_made_only_of_line_breaks() -> None:
    """A chunk whose payload is only "\\n" must not be mistaken for an empty response."""

    class _ChunkServer(FakeRconServer):
        def _serve(self, c: socket.socket) -> None:
            try:
                while True:
                    (size,) = struct.unpack("<i", self._recv(c, 4))
                    data = self._recv(c, size)
                    pid, ptype = struct.unpack("<ii", data[:8])
                    body = data[8:-2].decode("utf-8")
                    if ptype == 3:
                        self._send(c, pid if body == PASSWORD else -1, 2, b"")
                        continue
                    if '"cmd":"chunk_get"' in body and '"i":1' in body:
                        self._send(c, pid, 0, b'{"ok":true,"rid":"r1",')
                    elif '"cmd":"chunk_get"' in body and '"i":2' in body:
                        # The chunk itself is "\\n"; RCON appends one more line ending.
                        self._send(c, pid, 0, b"\n\n")
                    elif '"cmd":"chunk_get"' in body and '"i":3' in body:
                        self._send(c, pid, 0, b'"tick":1,"data":{"text":"x"}}')
                    else:
                        self._send(c, pid, 0, self.mod.console(body).encode("utf-8"))
            except (ConnectionError, OSError, struct.error):
                c.close()

    mod = FakeMod()
    srv = _ChunkServer(mod)
    try:
        b = make_bridge(srv, transport=Transport.FAI_COMMAND)
        from server.core.rcon_client import ChunkInfo
        full = '{"ok":true,"rid":"r1",\n"tick":1,"data":{"text":"x"}}'
        resp = b._download_chunked("r1", ChunkInfo(id="o1", parts=3, bytes=len(full.encode("utf-8"))))
        assert resp.ok is True
        assert resp.data == {"text": "x"}
        assert b.stats["empty_retries"] == 0
    finally:
        b.close()
        srv.close()
