"""ASTM E1381 / E1394 - the language of Sysmex analyzers (XN, XS, XT ...) over TCP or a COM port.

  Analyzer -> us   H P O R ... L   (results)        we answer ACK, then hand the results to the engine
  Analyzer -> us   H Q L           (host query)     we answer with the order(s) for that sample (O record)
The sample ID the analyzer reads from the tube barcode must be the OBR number, so results match the order.
"""
import socket
import threading
import time

ENQ, ACK, NAK, EOT, STX, ETX, ETB, CR, LF = (bytes([x]) for x in (5, 6, 21, 4, 2, 3, 23, 13, 10))


def checksum(body: bytes) -> bytes:
    return ("%02X" % (sum(body) % 256)).encode()


def frame(n, text):
    body = str(n % 8).encode() + text.encode("latin-1", "replace") + CR + ETX
    return STX + body + checksum(body) + CR + LF


def parse_records(raw):
    """list of record strings -> {'patient':..., 'results':[...], 'queries':[sample ids]}"""
    pat, results, queries, cur = {}, [], [], None
    sender = ""
    for rec in raw:
        f = rec.split("|")
        t = f[0][:1]
        if t == "H":
            sender = f[4].split("^")[0] if len(f) > 4 else ""
        elif t == "P":
            name = (f[5] if len(f) > 5 else "").split("^")
            pat = {"id": (f[4] if len(f) > 4 and f[4] else (f[3] if len(f) > 3 else "")).split("^")[0],
                   "last": name[0] if name else "", "first": name[1] if len(name) > 1 else "",
                   "birth": (f[7] if len(f) > 7 else "")[:8], "sex": (f[8] if len(f) > 8 else "")[:1]}
        elif t == "O":
            sid = (f[2] if len(f) > 2 else "").split("^")[0] or (f[3] if len(f) > 3 else "").split("^")[0]
            cur = {"placer": sid.strip(), "filler": "", "name": "", "code": "", "obs": [], "text": "", "when": ""}
            results.append(cur)
        elif t == "R" and cur is not None:
            tid = (f[2] if len(f) > 2 else "").split("^")
            code = next((c for c in tid[3:5] if c), tid[-1] if tid else "")
            val = f[3] if len(f) > 3 else ""
            if val != "":
                cur["obs"].append({"code": code, "name": code, "value": val.split("^")[0],
                                   "unit": (f[4] if len(f) > 4 else "").split("^")[0], "range": f[5] if len(f) > 5 else "",
                                   "flag": f[6] if len(f) > 6 else "", "status": f[8] if len(f) > 8 else ""})
        elif t == "Q":
            sid = (f[2] if len(f) > 2 else "").split("^")
            queries.append(next((c.strip().lstrip("^") for c in sid if c.strip()), ""))
        elif t == "C" and cur is not None and len(f) > 3:
            cur["text"] += (("\n" if cur["text"] else "") + f[3])
    results = [r for r in results if r["obs"] or r["text"]]
    if results and results[0]["obs"]:
        results[0]["name"] = ", ".join(o["code"] for o in results[0]["obs"][:6])
    return {"kind": "RESULT", "sender": sender, "patient": pat, "results": results, "queries": [q for q in queries if q]}


class Stream:
    """The same API for a socket and for a COM port."""

    def __init__(self, sock=None, ser=None):
        self.sock, self.ser = sock, ser

    def read(self, timeout):
        if self.sock:
            self.sock.settimeout(timeout)
            try:
                return self.sock.recv(1)
            except socket.timeout:
                return b""
            except OSError:
                return None
        self.ser.timeout = timeout
        return self.ser.read(1)

    def write(self, data):
        (self.sock.sendall if self.sock else self.ser.write)(data)

    def close(self):
        try:
            (self.sock or self.ser).close()
        except OSError:
            pass


def receive_session(st, first=b"", idle=15):
    """After an ENQ: ACK it, read frames until EOT. Returns the list of records, or None on a stream error."""
    st.write(ACK)
    records, text, buf = [], b"", b""
    deadline = time.time() + idle
    while time.time() < deadline:
        c = st.read(1.0)
        if c is None:
            return None
        if not c:
            continue
        deadline = time.time() + idle
        if c == EOT:
            return records
        if c == STX:
            buf = b""
            while True:
                x = st.read(2.0)
                if not x:
                    break
                if x == LF:
                    break
                buf += x
            body = buf[:-1] if buf.endswith(CR) else buf
            # body = FN + text + CR + ETX|ETB + C1C2
            if len(body) >= 5:
                cs_given, inner = body[-2:], body[:-2]
                ok = checksum(inner) == cs_given.upper()
                if ok:
                    chunk = inner[1:-1] if inner[-1:] in (ETX, ETB) else inner[1:]
                    text += chunk
                    if inner[-1:] == ETX:
                        records += [r for r in text.decode("latin-1").split("\r") if r.strip()]
                        text = b""
                    st.write(ACK)
                else:
                    st.write(NAK)
    return records


def send_session(st, records, retries=2):
    """We send records (an order for a query). Returns True when the analyzer accepted everything."""
    for _ in range(retries + 1):
        st.write(ENQ)
        a = st.read(5)
        if a == ACK:
            break
        time.sleep(1)
    else:
        return False
    for i, rec in enumerate(records, 1):
        for _try in range(3):
            st.write(frame(i, rec))
            if st.read(5) == ACK:
                break
        else:
            st.write(EOT)
            return False
    st.write(EOT)
    return True


def order_records(sample_id, patient, tests):
    """H P O L for one sample. tests: list of test codes the analyzer should run."""
    nm = "%s^%s" % (patient.get("last", ""), patient.get("first", ""))
    ts = time.strftime("%Y%m%d%H%M%S")
    return ["H|\\^&|||Evergreen|||||||P|1", "P|1||%s||%s||%s|%s" % (patient.get("id", ""), nm, patient.get("birth", ""), patient.get("sex", "")),
            "O|1|%s||%s|||%s|||||||||||||||||F" % (sample_id, "\\".join("^^^" + t for t in tests), ts), "L|1|N"]


class AstmListener:
    """TCP: the analyzer connects to us (we are the server). One thread per connection."""

    def __init__(self, host, port, on_results, on_query):
        self.on_results, self.on_query = on_results, on_query
        self.srv = socket.socket()
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind((host or "0.0.0.0", int(port)))
        self.srv.listen(5)
        self.srv.settimeout(0.5)
        self.run = True
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while self.run:
            try:
                s, _ = self.srv.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            threading.Thread(target=self._conn, args=(s,), daemon=True).start()

    def _conn(self, s):
        st = Stream(sock=s)
        try:
            idle = 0
            while self.run and idle < 120:
                c = st.read(1.0)
                if c is None:
                    break
                if not c:
                    idle += 1
                    continue
                idle = 0
                if c == ENQ:
                    recs = receive_session(st)
                    if recs:
                        self._dispatch(st, recs)
        finally:
            st.close()

    def _dispatch(self, st, recs):
        data = parse_records(recs)
        if data["results"]:
            self.on_results(data)
        for sid in data["queries"]:
            out = self.on_query(sid)
            if out:
                send_session(st, out)

    def stop(self):
        self.run = False
        try:
            self.srv.close()
        except OSError:
            pass


class AstmSerial:
    """COM port (needs pyserial). Same session logic."""

    def __init__(self, port, baud, on_results, on_query):
        import serial                              # noqa: PLC0415 - optional package
        self.ser = serial.Serial(port, int(baud), timeout=1)
        self.on_results, self.on_query = on_results, on_query
        self.run = True
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        st = Stream(ser=self.ser)
        while self.run:
            try:
                c = st.read(1.0)
            except Exception:                      # noqa: BLE001
                time.sleep(2)
                continue
            if c == ENQ:
                recs = receive_session(st)
                if recs:
                    AstmListener._dispatch(self, st, recs)

    def stop(self):
        self.run = False
        try:
            self.ser.close()
        except Exception:                          # noqa: BLE001
            pass
