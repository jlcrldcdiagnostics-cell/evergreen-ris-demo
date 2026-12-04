"""HL7 over TCP (MLLP).  HCLAB, Sysmex and most machines use this.
Server: waits for messages (results, orders), hands each one to `handler(text) -> (ok, note)` and answers with an ACK.
Client: send_mllp() sends one message (an order) and returns the machine's answer.
"""
import socket
import socketserver
import threading

from .. import hl7_standard as S

SB, EB, CR = b"\x0b", b"\x1c", b"\x0d"


class _Handler(socketserver.BaseRequestHandler):
    def handle(self):
        buf = b""
        self.request.settimeout(60)
        while True:
            try:
                chunk = self.request.recv(65536)
            except (socket.timeout, OSError):
                return
            if not chunk:
                return
            buf += chunk
            while EB in buf:
                head, _, rest = buf.partition(EB)
                buf = rest[1:] if rest[:1] == CR else rest
                text = head.replace(SB, b"").decode("utf-8", "replace")
                if not text.strip():
                    continue
                try:
                    ok, note = self.server.handler(text, self.client_address[0])
                except Exception as e:                       # noqa: BLE001
                    ok, note = False, str(e)
                ack = S.build_ack(text, "AA" if ok else "AE", note)
                try:
                    self.request.sendall(S.mllp(ack))
                except OSError:
                    return


class MllpServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, host, port, handler):
        super().__init__((host, int(port)), _Handler)
        self.handler = handler
        self.thread = threading.Thread(target=self.serve_forever, kwargs={"poll_interval": 0.4}, daemon=True)
        self.thread.start()

    def stop(self):
        self.shutdown()
        self.server_close()


def send_mllp(host, port, text, timeout=8):
    """Send one HL7 message; returns the ACK text ('' when the machine did not answer)."""
    with socket.create_connection((host, int(port)), timeout=timeout) as s:
        s.settimeout(timeout)
        s.sendall(S.mllp(text))
        buf = b""
        try:
            while EB not in buf:
                c = s.recv(65536)
                if not c:
                    break
                buf += c
        except socket.timeout:
            pass
    return buf.replace(SB, b"").replace(EB, b"").decode("utf-8", "replace").strip()


def ack_ok(ack):
    for line in ack.replace("\n", "\r").split("\r"):
        if line.startswith("MSA|"):
            return line.split("|")[1] in ("AA", "CA")
    return False
