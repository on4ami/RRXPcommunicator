#!/usr/bin/env python3
"""Regression and load tests for the RRXP 1.2.3 25+ user CAT frontend."""
from __future__ import annotations

import base64
import hashlib
import importlib
import json
import os
import socket
import struct
import sys
import threading
import time
import types
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Protocol tests do not touch radio/TMate2/DX hardware. Stubs keep the engine
# importable on non-Windows CI hosts.
try:
    import serial  # noqa: F401
except ImportError:
    serial = types.ModuleType("serial")
    serial.Serial = object
    serial.PARITY_NONE = "N"
    serial.PARITY_EVEN = "E"
    serial.PARITY_ODD = "O"
    sys.modules["serial"] = serial

if "tmate2_display_driver" not in sys.modules:
    mod = types.ModuleType("tmate2_display_driver")
    mod.TMate2Display = object
    sys.modules["tmate2_display_driver"] = mod
if "dxcluster_client" not in sys.modules:
    mod = types.ModuleType("dxcluster_client")
    mod.DXClusterClient = object
    sys.modules["dxcluster_client"] = mod

rrxp = importlib.import_module("rrxp_communicator")

ORIGIN = "http://bev.rrxp.be:2305"
WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
REQUIRED_USERS = 25
TEST_CAPACITY = 32
POLL_LOOPS = 20


def recv_until(sock: socket.socket, marker: bytes) -> bytes:
    data = b""
    while marker not in data:
        chunk = sock.recv(4096)
        if not chunk:
            break
        data += chunk
    return data


def recv_exact(sock: socket.socket, n: int) -> bytes:
    data = b""
    while len(data) < n:
        chunk = sock.recv(n - len(data))
        if not chunk:
            raise ConnectionError("socket closed")
        data += chunk
    return data


def masked_frame(payload: bytes, opcode: int = 1) -> bytes:
    mask = os.urandom(4)
    n = len(payload)
    if n < 126:
        head = struct.pack(">BB", 0x80 | opcode, 0x80 | n)
    elif n < 65536:
        head = struct.pack(">BBH", 0x80 | opcode, 0x80 | 126, n)
    else:
        head = struct.pack(">BBQ", 0x80 | opcode, 0x80 | 127, n)
    body = bytes(value ^ mask[i % 4] for i, value in enumerate(payload))
    return head + mask + body


def read_frame(sock: socket.socket) -> tuple[int, bytes]:
    b1, b2 = recv_exact(sock, 2)
    opcode = b1 & 0x0F
    n = b2 & 0x7F
    if n == 126:
        n = struct.unpack(">H", recv_exact(sock, 2))[0]
    elif n == 127:
        n = struct.unpack(">Q", recv_exact(sock, 8))[0]
    if b2 & 0x80:
        mask = recv_exact(sock, 4)
        body = bytes(value ^ mask[i % 4] for i, value in enumerate(recv_exact(sock, n)))
    else:
        body = recv_exact(sock, n)
    return opcode, body


class WsClient:
    def __init__(self, host: str, port: int, path: str = "/proxy", origin: str = ORIGIN):
        self.sock = socket.create_connection((host, port), timeout=10)
        self.sock.settimeout(10)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        request = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Origin: {origin}\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            "Sec-WebSocket-Protocol: rrxp-cat-v1\r\n\r\n"
        )
        self.sock.sendall(request.encode("ascii"))
        self.response = recv_until(self.sock, b"\r\n\r\n")
        if self.response.startswith(b"HTTP/1.1 101"):
            expected = base64.b64encode(hashlib.sha1((key + WS_GUID).encode()).digest())
            assert b"Sec-WebSocket-Accept: " + expected in self.response

    def send(self, text: str) -> str:
        self.sock.sendall(masked_frame(text.encode("utf-8")))
        opcode, body = read_frame(self.sock)
        if opcode != 1:
            raise AssertionError(f"expected text frame, got opcode {opcode}")
        return body.decode("utf-8")

    def close(self):
        try:
            self.sock.sendall(masked_frame(struct.pack(">H", 1000), opcode=8))
            read_frame(self.sock)
        except (OSError, ConnectionError, socket.timeout):
            pass
        self.sock.close()


class CatFrontendTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rrxp.MODE_WRITABLE = False
        rrxp.ACCEPT_CLIENT_MODE = True
        handler = rrxp._WsRigctlHandler
        handler.allowed_origins = {ORIGIN}
        handler.allow_ptt = False
        handler.log_traffic = False
        handler.max_clients = TEST_CAPACITY
        with handler._clients_lock:
            handler._clients.clear()
        cls.server = rrxp._ThreadingTCP(("127.0.0.1", 0), handler)
        cls.host, cls.port = cls.server.server_address
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)

    def setUp(self):
        rrxp.set_state(freq_khz=7100.0, mode="usb")

    def http(self, path: str, origin: str = ORIGIN) -> tuple[str, bytes]:
        with socket.create_connection((self.host, self.port), timeout=5) as sock:
            sock.sendall((
                f"GET {path} HTTP/1.1\r\nHost: {self.host}:{self.port}\r\n"
                f"Origin: {origin}\r\nConnection: close\r\n\r\n"
            ).encode("ascii"))
            raw = b""
            while True:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                raw += chunk
        head, _, body = raw.partition(b"\r\n\r\n")
        return head.decode("latin-1"), body

    def wait_for_clients(self, count: int):
        deadline = time.time() + 5
        while time.time() < deadline:
            if rrxp._WsRigctlHandler.cat_status()["connected_clients"] == count:
                return
            time.sleep(0.02)
        self.fail(f"CAT client count did not become {count}")

    def test_capacity_floor_default_and_backlog(self):
        self.assertEqual(rrxp.normalize_cat_client_limit(None), 32)
        self.assertEqual(rrxp.normalize_cat_client_limit(1), 25)
        self.assertEqual(rrxp.normalize_cat_client_limit(25), 25)
        self.assertEqual(rrxp.normalize_cat_client_limit(32), 32)
        self.assertEqual(rrxp.normalize_cat_client_limit(999), 256)
        self.assertGreaterEqual(rrxp._ThreadingTCP.request_queue_size, TEST_CAPACITY)

    def test_32_simultaneous_users_and_sustained_polling(self):
        clients: list[WsClient] = []
        started = time.monotonic()
        try:
            # A concurrent burst validates the listen backlog as well as slots.
            with ThreadPoolExecutor(max_workers=TEST_CAPACITY) as pool:
                clients = list(pool.map(lambda _i: WsClient(self.host, self.port),
                                        range(TEST_CAPACITY)))
            self.assertLess(time.monotonic() - started, 10.0)
            for client in clients:
                self.assertTrue(client.response.startswith(b"HTTP/1.1 101"))
                self.assertIn(b"Sec-WebSocket-Protocol: rrxp-cat-v1", client.response)

            head, body = self.http("/cat/status")
            self.assertIn("200 OK", head)
            status = json.loads(body)
            self.assertEqual(status["connected_clients"], TEST_CAPACITY)
            self.assertEqual(status["max_clients"], TEST_CAPACITY)
            self.assertEqual(status["minimum_supported_clients"], REQUIRED_USERS)
            self.assertEqual(status["slots"], list(range(1, TEST_CAPACITY + 1)))
            self.assertGreaterEqual(status["listen_backlog"], TEST_CAPACITY)

            # Keep at least 25 clients active and polling. This performs 500
            # request/response cycles across 25 simultaneous user connections.
            def poll_user(client: WsClient) -> int:
                completed = 0
                for _ in range(POLL_LOOPS):
                    reply = client.send(";f\n;m\n")
                    if ("get_freq:;Frequency: 7100000;RPRT 0" not in reply or
                            "get_mode:;Mode: USB;Passband: 2400;RPRT 0" not in reply):
                        raise AssertionError(reply)
                    completed += 1
                return completed

            load_started = time.monotonic()
            with ThreadPoolExecutor(max_workers=REQUIRED_USERS) as pool:
                counts = list(pool.map(poll_user, clients[:REQUIRED_USERS]))
            self.assertEqual(sum(counts), REQUIRED_USERS * POLL_LOOPS)
            self.assertLess(time.monotonic() - load_started, 15.0)

            overflow = WsClient(self.host, self.port)
            try:
                self.assertTrue(overflow.response.startswith(b"HTTP/1.1 503"))
                self.assertIn(b"Retry-After: 2", overflow.response)
            finally:
                overflow.sock.close()

            self.assertIn("RPRT 0", clients[0].send(";F 7101250\n"))
            self.assertIn("Frequency: 7101250", clients[24].send(";f\n"))
            self.assertIn("RPRT 0", clients[1].send(";M CW 500\n"))
            self.assertIn("Mode: CW", clients[25].send(";m\n"))
        finally:
            for client in clients:
                client.close()
        self.wait_for_clients(0)

    def test_origin_and_path_are_restricted(self):
        wrong_path = WsClient(self.host, self.port, path="/not-cat")
        try:
            self.assertTrue(wrong_path.response.startswith(b"HTTP/1.1 404"))
        finally:
            wrong_path.sock.close()

        wrong_origin = WsClient(self.host, self.port, origin="https://example.invalid")
        try:
            self.assertTrue(wrong_origin.response.startswith(b"HTTP/1.1 403"))
        finally:
            wrong_origin.sock.close()
        self.wait_for_clients(0)

        head, _ = self.http("/cat/status", origin="https://example.invalid")
        self.assertIn("403 Forbidden", head)

    def test_unmasked_client_frame_is_rejected(self):
        client = WsClient(self.host, self.port)
        try:
            self.assertTrue(client.response.startswith(b"HTTP/1.1 101"))
            client.sock.sendall(b"\x81\x02;f")
            self.assertEqual(client.sock.recv(1), b"")
        finally:
            client.sock.close()
        self.wait_for_clients(0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
