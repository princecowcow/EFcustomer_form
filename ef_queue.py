"""共用「待確認 queue」——用騰訊文檔做中轉，客戶版/內部版（本機或唔同雲端 app）都讀到同一份。

文檔：EF待確認queue  file_id=NJErlRgrNzxA  sheet_id=BB08J2
欄：id | ts | company | seq | month | client_name | status | text

token 來源：env → st.secrets → 本機 .env（同 cargo_text_parser.py 一致）。
"""
import os
import json
import time
import urllib.request
import urllib.error

QUEUE_FILE_ID = os.environ.get("QUEUE_FILE_ID", "NJErlRgrNzxA")
QUEUE_SHEET_ID = os.environ.get("QUEUE_SHEET_ID", "BB08J2")
QUEUE_COLS = ["id", "ts", "company", "seq", "month", "client_name", "status", "text"]
_TDOCS_EP = os.environ.get("TDOCS_ENDPOINT", "https://docs.qq.com/openapi/mcp")


def _secret(key: str) -> str:
    v = os.environ.get(key, "").strip()
    if v:
        return v
    try:
        import streamlit as st
        v = str(st.secrets.get(key, "")).strip()
        if v:
            return v
    except Exception:
        pass
    for pp in (os.path.join(os.path.dirname(__file__), ".env"),
               r"C:\Users\ExpertFair12D2\Desktop\mpc-sync\.env"):
        if os.path.exists(pp):
            for line in open(pp, encoding="utf-8"):
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, val = line.split("=", 1)
                    if k.strip() == key:
                        return val.strip().strip('"').strip("'")
    return ""


class _MCP:
    def __init__(self, token: str):
        self.auth = "Bearer " + token if token else ""
        self.session = None
        self.tools = None

    def _post(self, method, params=None, notify=False):
        headers = {"Content-Type": "application/json",
                   "Accept": "application/json, text/event-stream",
                   "Authorization": self.auth}
        if self.session:
            headers["Mcp-Session-Id"] = self.session
        body = json.dumps({"jsonrpc": "2.0", "id": int(time.time() * 1000),
                           "method": method, "params": params or {}}).encode("utf-8")
        req = urllib.request.Request(_TDOCS_EP, data=body, headers=headers, method="POST")
        resp = urllib.request.urlopen(req, timeout=60)
        sid = resp.headers.get("mcp-session-id")
        if sid:
            self.session = sid
        text = resp.read().decode("utf-8", "replace")
        if notify:
            return None
        if text.strip().startswith("{"):
            obj = json.loads(text)
        else:
            lines = [l for l in text.splitlines() if l.startswith("data:")]
            obj = json.loads(lines[-1][5:].strip()) if lines else None
        if obj and obj.get("error"):
            raise RuntimeError(str(obj["error"]))
        return obj.get("result") if obj else None

    def ensure_init(self):
        if self.tools is not None:
            return
        try:
            r = self._post("tools/list", {})
        except Exception:
            self._post("initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                                      "clientInfo": {"name": "ef-queue", "version": "1"}})
            try:
                self._post("notifications/initialized", {}, notify=True)
            except Exception:
                pass
            r = self._post("tools/list", {})
        self.tools = [t["name"] for t in (r or {}).get("tools", [])]

    def call(self, cands, args):
        self.ensure_init()
        for c in cands:
            hit = next((n for n in self.tools if n == c), None)
            if not hit:
                hit = next((n for n in self.tools if n.endswith(c)), None)
            if not hit:
                hit = next((n for n in self.tools if c in n), None)
            if hit:
                r = self._post("tools/call", {"name": hit, "arguments": args})
                if isinstance(r, dict) and "structuredContent" in r:
                    return r["structuredContent"]
                if isinstance(r, dict) and isinstance(r.get("content"), list) and r["content"]:
                    txt = r["content"][0].get("text")
                    if txt:
                        try:
                            return json.loads(txt)
                        except Exception:
                            return txt
                return r
        raise RuntimeError("搵唔到工具：" + " / ".join(cands))


def _mcp() -> _MCP:
    token = _secret("TENCENT_DOCS_TOKEN")
    if not token:
        raise RuntimeError("未搵到 TENCENT_DOCS_TOKEN（請設 env / Streamlit secrets）")
    m = _MCP(token)
    m.ensure_init()
    return m


def _parse_csv(text: str):
    rows, row, field, in_q, i = [], [], "", False, 0
    while i < len(text):
        ch = text[i]
        if in_q:
            if ch == '"':
                if text[i + 1:i + 2] == '"':
                    field += '"'
                    i += 1
                else:
                    in_q = False
            else:
                field += ch
        elif ch == '"':
            in_q = True
        elif ch == ",":
            row.append(field)
            field = ""
        elif ch == "\n":
            row.append(field)
            rows.append(row)
            row, field = [], ""
        elif ch != "\r":
            field += ch
        i += 1
    if field or row:
        row.append(field)
        rows.append(row)
    return rows


def read_queue() -> list:
    """回傳 pending 嘅 dict list（最新喺前）。"""
    m = _mcp()
    d = m.call(["sheet.get_cell_data", "get_cell_data"], {
        "file_id": QUEUE_FILE_ID, "sheet_id": QUEUE_SHEET_ID,
        "start_row": 0, "start_col": 0, "end_row": 499, "end_col": len(QUEUE_COLS) - 1,
        "return_csv": True,
    })
    grid = _parse_csv(d.get("csv_data", "") if isinstance(d, dict) else "")
    if not grid:
        return []
    hdr = [str(x).strip() for x in grid[0]]
    idx = {c: hdr.index(c) for c in QUEUE_COLS if c in hdr}
    if "id" not in idx:
        return []
    out = []
    for r in grid[1:]:
        def g(c):
            i = idx.get(c)
            return str(r[i]).strip() if i is not None and i < len(r) else ""
        if not g("id"):
            continue
        if g("status") and g("status").lower() != "pending":
            continue
        out.append({c: g(c) for c in QUEUE_COLS})
    out.reverse()
    return out


def append_queue(rec: dict) -> str:
    """加一行去文檔尾；回傳 id。"""
    m = _mcp()
    d = m.call(["sheet.get_cell_data", "get_cell_data"], {
        "file_id": QUEUE_FILE_ID, "sheet_id": QUEUE_SHEET_ID,
        "start_row": 0, "start_col": 0, "end_row": 499, "end_col": len(QUEUE_COLS) - 1,
        "return_csv": True,
    })
    grid = _parse_csv(d.get("csv_data", "") if isinstance(d, dict) else "")
    last = -1
    for i, r in enumerate(grid):
        if any(str(x).strip() for x in r):
            last = i
    row = last + 1
    vals = []
    for c, v in zip(QUEUE_COLS, [
        rec.get("id", ""), rec.get("ts", ""), rec.get("company", ""), rec.get("seq", ""),
        rec.get("month", ""), rec.get("client_name", ""), rec.get("status", "pending"), rec.get("text", ""),
    ]):
        vals.append({"row": row, "col": QUEUE_COLS.index(c), "value_type": "STRING", "string_value": str(v)})
    m.call(["sheet.set_range_value", "set_range_value"], {
        "file_id": QUEUE_FILE_ID, "sheet_id": QUEUE_SHEET_ID, "values": vals,
    })
    return str(rec.get("id", ""))


def update_queue_status(pid: str, status: str) -> None:
    m = _mcp()
    d = m.call(["sheet.get_cell_data", "get_cell_data"], {
        "file_id": QUEUE_FILE_ID, "sheet_id": QUEUE_SHEET_ID,
        "start_row": 0, "start_col": 0, "end_row": 499, "end_col": len(QUEUE_COLS) - 1,
        "return_csv": True,
    })
    grid = _parse_csv(d.get("csv_data", "") if isinstance(d, dict) else "")
    for i, r in enumerate(grid):
        if r and str(r[0]).strip() == pid:
            m.call(["sheet.set_range_value", "set_range_value"], {
                "file_id": QUEUE_FILE_ID, "sheet_id": QUEUE_SHEET_ID,
                "values": [{"row": i, "col": QUEUE_COLS.index("status"),
                            "value_type": "STRING", "string_value": status}],
            })
            return


def delete_queue_row(pid: str) -> None:
    """清空成行（唔真删 row，避免影響 append 定位）。"""
    m = _mcp()
    d = m.call(["sheet.get_cell_data", "get_cell_data"], {
        "file_id": QUEUE_FILE_ID, "sheet_id": QUEUE_SHEET_ID,
        "start_row": 0, "start_col": 0, "end_row": 499, "end_col": len(QUEUE_COLS) - 1,
        "return_csv": True,
    })
    grid = _parse_csv(d.get("csv_data", "") if isinstance(d, dict) else "")
    for i, r in enumerate(grid):
        if r and str(r[0]).strip() == pid:
            vals = [{"row": i, "col": j, "value_type": "STRING", "string_value": ""}
                    for j in range(len(QUEUE_COLS))]
            m.call(["sheet.set_range_value", "set_range_value"], {
                "file_id": QUEUE_FILE_ID, "sheet_id": QUEUE_SHEET_ID, "values": vals,
            })
            return
