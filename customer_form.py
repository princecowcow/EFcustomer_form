"""客戶填單收集表（獨立版，公網畀客戶用）

客戶逐欄填 -> 多個型號撳「➕ 加型號」-> 撳「生成標準格式文字」。
生成即時自動 copy + 提交去共用騰訊文檔「待確認」queue（本機／雲端都通）。
"""
import streamlit as st
import calendar
import csv as _csv
import json as _json
import os as _os
import uuid as _uuid
from datetime import date, datetime as _datetime

_BASE_DIR = _os.path.dirname(_os.path.abspath(__file__))
PENDING_FILE = _os.path.join(_BASE_DIR, "pending.jsonl")
CLIENTS_CSV = _os.path.join(_BASE_DIR, "clients.csv")


def _load_clients() -> list:
    """客戶 ↔ file_id：優先 Streamlit secrets（雲端 [[clients]]），再 merge 本地 clients.csv。
    同 cargo_text_parser.py 嘅 load_clients() 用同一份設定，兩邊唔使各自維護。"""
    rows = []
    try:
        sec = st.secrets.get("clients", [])
        if isinstance(sec, list):
            for c in sec:
                if isinstance(c, dict) and c.get("client_name"):
                    rows.append({
                        "client_name": str(c.get("client_name", "")),
                        "file_id": str(c.get("file_id", "")),
                        "tab_id": str(c.get("tab_id", "")),
                        "cols": str(c.get("cols", "")),
                    })
    except Exception:
        pass
    try:
        with open(CLIENTS_CSV, encoding="utf-8-sig", newline="") as _f:
            for _r in _csv.DictReader(_f):
                _nm = str(_r.get("client_name") or "").strip()
                if not _nm:
                    continue
                rows = [x for x in rows if str(x.get("client_name", "")).strip().upper() != _nm.upper()]
                rows.append({
                    "client_name": _nm,
                    "file_id": str(_r.get("file_id") or "").strip(),
                    "tab_id": str(_r.get("tab_id") or "").strip(),
                    "cols": str(_r.get("cols") or "").strip(),
                })
    except Exception:
        pass
    return rows


def _match_client(company: str, month: int) -> dict:
    """用『公司名 + 月份』對 clients（例 HT + 11 -> HT 11月）；對唔到就返空 dict。"""
    comp = (company or "").strip().upper()
    if not comp:
        return {}
    _rows = _load_clients()
    _target = f"{comp} {month}月".upper()
    # 1) 公司 + 日期月份（HT + 11 -> HT 11月；KAN + 12 -> KAN 12月）
    for _r in _rows:
        if str(_r.get("client_name") or "").strip().upper() == _target:
            return _r
    # 2) 公司名本身已經連月份／本身冇月份（KAN 12月 / RS / EFAIR / 試驗）
    #    只認全名完全相等——唔好做前綴符合，否則 HT + 12月 會誤對落 HT 11月
    for _r in _rows:
        if str(_r.get("client_name") or "").strip().upper() == comp:
            return _r
    return {}


def _submit_pending(text: str, company: str, month: int, matched: dict, seq: str = "") -> str:
    """客戶生成文字時寫入共用騰訊文檔 queue；回傳單 id。本機/雲端都用同一份。"""
    _now = _datetime.now()
    _pid = _now.strftime("%Y%m%d-%H%M%S") + "-" + _uuid.uuid4().hex[:4].upper()
    _rec = {
        "id": _pid,
        "ts": _now.strftime("%Y-%m-%d %H:%M:%S"),
        "company": (company or "").strip(),
        "seq": (seq or "").strip(),
        "month": f"{month}月",
        "client_name": str(matched.get("client_name") or "").strip() if matched else "",
        "file_id": str(matched.get("file_id") or "").strip() if matched else "",
        "tab_id": str(matched.get("tab_id") or "").strip() if matched else "",
        "text": text,
        "status": "pending",
    }
    import ef_queue
    return ef_queue.append_queue(_rec)

INOUT_OPTIONS = ["收貨", "送貨", "自提", "提貨", "轉倉(收)", "轉倉(出)",
                 "寄貨DHL", "寄貨FEDEX", "寄貨UPS", "順豐寄付", "順豐到付",
                 "收貨 FEDEX", "收貨 DHL", "收貨 UPS", "收貨 順豐", "收票"]

CIRCLED_NUMS = ["➊", "➋", "➌", "➍", "➎", "➏", "➐", "➑", "➒", "➓"]


def main():
    st.set_page_config(page_title="信杰電子 · 客戶填單", page_icon="icon.png", layout="wide")
    st.title("📋 信杰電子 · 客戶填單")
    st.divider()

    today = date.today()
    years = list(range(today.year - 2, today.year + 2))
    dc1, dc2, dc3, dc4 = st.columns([0.7, 0.6, 0.6, 3.6])
    _spacer = "<div style='height:1.8rem'></div>"
    _date_label = "<div style='height:1.8rem;line-height:1.8rem;font-weight:600;color:#262730;font-size:0.88rem;'>日期</div>"
    with dc1:
        st.markdown(_date_label, unsafe_allow_html=True)
        sel_y = st.selectbox("A. 日期", years, index=years.index(today.year),
                             format_func=lambda y: f"{y}年", key="cf_year", label_visibility="collapsed")
    with dc2:
        st.markdown(_spacer, unsafe_allow_html=True)
        sel_m = st.selectbox("月", list(range(1, 13)), index=today.month - 1,
                             format_func=lambda m: f"{m}月", key="cf_month", label_visibility="collapsed")
    with dc3:
        st.markdown(_spacer, unsafe_allow_html=True)
        max_day = calendar.monthrange(sel_y, sel_m)[1]
        sel_d = st.selectbox("日", list(range(1, max_day + 1)), index=min(today.day, max_day) - 1,
                             format_func=lambda d: f"{d}日", key="cf_day", label_visibility="collapsed")
    with dc4:
        sp, ic1, ic2, ic3, ic4, ic5 = st.columns([0.35, 1.5, 0.12, 0.7, 0.15, 1.3])
        f_comp = ic1.text_input("公司 :red[*]", key="cf_company")
        ic2.markdown("<div style='height:2.45rem'></div><div style='text-align:center;font-size:1.15rem'>—</div>", unsafe_allow_html=True)
        f_seq = ic3.text_input("流水號 :red[*]", placeholder="例 1", key="cf_seq")
        f_inout = ic5.selectbox("進出 :red[*]", [""] + INOUT_OPTIONS, key="cf_inout")
    f_date = f"{sel_y:04d}{sel_m:02d}{sel_d:02d}"
    gc1, gc2, gc3 = st.columns([1.3, 1.3, 2.0])
    with gc1:
        f_counter = st.text_input("供應商(進)/出貨客戶 :red[*]", key="cf_counter")
    with gc2:
        f_awb = st.text_input("入倉号/AWB (選填)", key="cf_awb", placeholder="入倉号/AWB（可留空）")
    with gc3:
        f_addr = st.text_input("地址(選填)", key="cf_addr", placeholder="地址／收貨地址（可留空）")
    f_company = (f_comp.strip().upper() + " - " + f_seq.strip()) if (f_comp.strip() and f_seq.strip()) else f_comp.strip().upper()

    st.markdown("**型號資料（型號／數量／備註 一組，幾多個型號就加幾組；入倉号喺上面單頭填一次）**")
    if "cf_models" not in st.session_state:
        st.session_state["cf_models"] = [{"mpn": "", "qty": "", "remark": ""}]
    for i, m in enumerate(st.session_state["cf_models"]):
        mc1, mc2, mc3, mc4 = st.columns([2, 2.5, 5.5, 0.6])
        tag = CIRCLED_NUMS[i] if i < len(CIRCLED_NUMS) else f"({i + 1})"
        m["mpn"] = mc1.text_input(f"型号 {tag} :red[*]", value=m["mpn"], key=f"cf_mpn_{i}")
        m["qty"] = mc2.text_input("數量 :red[*]", value=m["qty"], placeholder="出庫打負數 eg -500", key=f"cf_qty_{i}")
        m["remark"] = mc3.text_input("備註 (選填)", value=m["remark"], placeholder="(備註) 可留空", key=f"cf_rem_{i}")
        if mc4.button("❌", key=f"cf_del_{i}", help="刪除此型號行"):
            st.session_state["cf_models"].pop(i)
            st.rerun()
    if st.button("➕ 加型號", key="cf_add"):
        st.session_state["cf_models"].append({"mpn": "", "qty": "", "remark": ""})
        st.rerun()

    if st.button("📋 生成標準格式文字", type="primary", key="cf_gen"):
        missing = []
        if not f_comp.strip():
            missing.append("公司")
        if not f_seq.strip():
            missing.append("流水號")
        if not f_inout:
            missing.append("進出")
        if not f_counter.strip():
            missing.append("供應商(進)/出貨客戶")
        for idx, m in enumerate(st.session_state["cf_models"], 1):
            if not m["mpn"].strip():
                missing.append(f"型号（第 {idx} 組）")
            if not m["qty"].strip():
                missing.append(f"數量（第 {idx} 組）")
        if missing:
            st.error("⚠️ 尚有必填欄位未填：\n\n" + "\n".join("• " + x for x in missing) + "\n\n請填好再生成。")
            return
        date_display = f"{sel_y}年{sel_m}月{sel_d}日"
        lines = [f"日期 : {date_display}", f"公司 : {f_company}"]
        if f_inout:
            lines.append(f"進出 : {f_inout}")
        if f_counter:
            lines.append(f"供應商(進)/出貨客戶 : {f_counter}")
        if f_awb.strip():
            lines.append(f"入倉号/AWB : {f_awb.strip()}")
        for idx, m in enumerate(st.session_state["cf_models"]):
            tag = CIRCLED_NUMS[idx] if idx < len(CIRCLED_NUMS) else f"({idx + 1})"
            lines.append("")
            lines.append(f"型号{tag} :")
            lines.append(f"{m['mpn']}  [ 數量 {m['qty']} ]")
            if m["remark"]:
                lines.append(f"備註 : {m['remark']}")
        if f_addr.strip():
            lines.append("")
            lines.append(f"地址 : {f_addr.strip()}")
        st.session_state["cf_text"] = "\n".join(lines)
        # 生成即時：自動 copy + 提交去待確認 queue（唔使再撳第二個掣）
        _matched = _match_client(f_comp.strip().upper(), sel_m)
        try:
            _submit_pending(st.session_state["cf_text"], f_comp.strip().upper(), sel_m, _matched, f_seq.strip())
            st.session_state["cf_submit_ok"] = str(_matched.get("client_name") or "")
        except Exception as _e:
            st.session_state["cf_submit_err"] = str(_e)
        st.session_state["cf_auto_copy"] = True

    st.divider()
    if st.button("🔄 重填（清空表格，唔使 F5）", key="cf_reset"):
        for k in list(st.session_state.keys()):
            if k.startswith("cf_"):
                del st.session_state[k]
        st.session_state["cf_models"] = [{"mpn": "", "qty": "", "remark": "", "awb": ""}]
        st.rerun()

    if st.session_state.get("cf_text"):
        txt = st.session_state["cf_text"]
        st.code(txt, language="text")
        import streamlit.components.v1 as _components
        _payload = _json.dumps(txt, ensure_ascii=False)
        # 真 HTML 掣：客戶親手撳 = user gesture，瀏覽先肯寫入剪貼板
        # 一撳就 copy，send WeChat / email 都用得
        _copy_html = (
            '<div style="text-align:center;padding:4px">'
            '<button id="cpb" onclick="_docp()" style="background:#ff4b4b;color:#fff;border:none;'
            'border-radius:8px;padding:10px 22px;font-size:16px;cursor:pointer">'
            '✅ 文字已生成 👉🏻按此 "一鍵複製" 回傳到微信📤</button>'
            '<p id="cpm" style="display:none;color:#0a8a3a;font-weight:600;margin:8px 0 0"></p>'
            '</div>'
            '<script>const S=' + _payload + ';'
            'function _docp(){var ta=document.createElement("textarea");ta.value=S;'
            'ta.style.position="fixed";ta.style.opacity="0";document.body.appendChild(ta);'
            'ta.focus();ta.select();var ok=false;try{ok=document.execCommand("copy");}catch(e){}'
            'document.body.removeChild(ta);'
            'if(navigator.clipboard&&navigator.clipboard.writeText){'
            'try{navigator.clipboard.writeText(S);ok=true;}catch(e){}}'
            'var m=document.getElementById("cpm");m.style.display="block";'
            'm.textContent=ok?"✅ 已複製，去 WeChat 貼上就得":'
            '"❌ 複製唔到，請長按上面文字手動 copy";'
            'if(ok){document.getElementById("cpb").textContent="✅已複制📤請回傳到微信";'
            'document.getElementById("cpb").style.background="#0a8a3a";}}'
            '</script>'
        )
        _components.html(_copy_html, height=100)

        # 生成時已靜默提交去待確認；畫面唔再出綠色/黃色提示，客人淨係見到紅色掣
        st.session_state.pop("cf_auto_copy", None)
        st.session_state.pop("cf_submit_ok", None)
        st.session_state.pop("cf_submit_err", None)


if __name__ == "__main__":
    main()
