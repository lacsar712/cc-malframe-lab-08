# -*- coding: utf-8 -*-
"""畸形字节流对抗编解码台 · 放行签发。"""
from __future__ import annotations
from typing import Any
from db import audit, connect, now_iso
from services.policy import validate_status
from services import verify_gate


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM release_sign ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        items = [dict(r) for r in rows]
        for r in items:
            key = verify_gate.key_for_release(conn, str(r.get("rel_no") or ""))
            if key:
                r["biz_key"] = key
                r.update(verify_gate.page_state(verify_gate.sample_status(conn, key)))
            else:
                r["biz_key"] = ""
                r.update({
                    "page_state": "draft_lock",
                    "advanceable": False,
                    "draft_badge": True,
                    "verified_badge": False,
                    "badges": ["草稿锁"],
                    "reject_reason": verify_gate.DRAFT_LOCK_REASON,
                })
            r["shadow"] = r["page_state"] == "draft_lock"
            r["official_stamped"] = r["page_state"] == "verified"
    return items


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM release_sign WHERE id=?", (item_id,)).fetchone()
    return dict(r) if r else None


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("status", "草稿")
    data.setdefault("note", "")
    # 草稿影子签不得直接以已验正式入库
    if str(data.get("status") or "") in verify_gate.RELEASE_OFFICIAL_SET:
        raise ValueError(verify_gate.SHADOW_REASON + "（须先升验样本再盖章）")
    for key in ['rel_no', 'rpt_no', 'signer', 'seal']:
        if data.get(key) in (None, ""):
            raise ValueError(f"{key}不能为空")
    if "signer" in data and "signer" != "fixture_path":
        try:
            if data["signer"] not in ("", None):
                data["signer"] = float(data["signer"])
        except (TypeError, ValueError):
            pass
    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    data["actor"] = actor or "system"
    cols = ['rel_no', 'rpt_no', 'signer', 'seal', 'status', 'note', 'actor', 'created_at', 'updated_at']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO release_sign (" + ", ".join(cols) + ") VALUES (" + ph + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit("release_sign", item_id, "create", "放行签发写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    validate_status("release_sign", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    with connect() as conn:
        key = verify_gate.key_for_release(conn, str(old.get("rel_no") or ""))
    # 草稿锁：链上样本仍草稿时，盖章行不得翻成已验/正式（对抗策略假绿源头）
    if str(status) in verify_gate.RELEASE_OFFICIAL_SET and key:
        with connect() as conn:
            st = verify_gate.sample_status(conn, key)
        if st not in verify_gate.VERIFIED_SET:
            raise ValueError(verify_gate.DRAFT_LOCK_REASON + "（草稿影子签不得刷成已验）")
    with connect() as conn:
        conn.execute(
            "UPDATE release_sign SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit("release_sign", item_id, "status", str(old.get("status")) + " -> " + status, actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    return item


def summarize() -> dict[str, Any]:
    rows = list_items(500)
    by: dict[str, int] = {}
    for r in rows:
        st = str(r.get("status") or "未知")
        by[st] = by.get(st, 0) + 1
    return {"title": "放行签发", "total": len(rows), "by_status": by}


def page_bundle() -> dict[str, Any]:
    return {
        "service": "releases_svc",
        "title": "放行签发",
        "table": "release_sign",
        "summary": summarize(),
        "note": "放行签发写口服务本工序；下游联读走 mal_gate。",
        "key_field": "rel_no",
    }

def rels_check_01() -> str:
    """值班核对 1：放行签发与编解码链对照。"""
    s = summarize()
    return "放行签发|核对1|total=" + str(s.get("total")) + "|by=" + str(s.get("by_status"))

def rels_check_02() -> str:
    """值班核对 2：放行签发与编解码链对照。"""
    s = summarize()
    return "放行签发|核对2|total=" + str(s.get("total")) + "|by=" + str(s.get("by_status"))

def rels_check_03() -> str:
    """值班核对 3：放行签发与编解码链对照。"""
    s = summarize()
    return "放行签发|核对3|total=" + str(s.get("total")) + "|by=" + str(s.get("by_status"))

def rels_check_04() -> str:
    """值班核对 4：放行签发与编解码链对照。"""
    s = summarize()
    return "放行签发|核对4|total=" + str(s.get("total")) + "|by=" + str(s.get("by_status"))

def rels_check_05() -> str:
    """值班核对 5：放行签发与编解码链对照。"""
    s = summarize()
    return "放行签发|核对5|total=" + str(s.get("total")) + "|by=" + str(s.get("by_status"))

def rels_check_06() -> str:
    """值班核对 6：放行签发与编解码链对照。"""
    s = summarize()
    return "放行签发|核对6|total=" + str(s.get("total")) + "|by=" + str(s.get("by_status"))

def rels_check_07() -> str:
    """值班核对 7：放行签发与编解码链对照。"""
    s = summarize()
    return "放行签发|核对7|total=" + str(s.get("total")) + "|by=" + str(s.get("by_status"))

def rels_check_08() -> str:
    """值班核对 8：放行签发与编解码链对照。"""
    s = summarize()
    return "放行签发|核对8|total=" + str(s.get("total")) + "|by=" + str(s.get("by_status"))

def rels_check_09() -> str:
    """值班核对 9：放行签发与编解码链对照。"""
    s = summarize()
    return "放行签发|核对9|total=" + str(s.get("total")) + "|by=" + str(s.get("by_status"))

def rels_check_10() -> str:
    """值班核对 10：放行签发与编解码链对照。"""
    s = summarize()
    return "放行签发|核对10|total=" + str(s.get("total")) + "|by=" + str(s.get("by_status"))

def rels_check_11() -> str:
    """值班核对 11：放行签发与编解码链对照。"""
    s = summarize()
    return "放行签发|核对11|total=" + str(s.get("total")) + "|by=" + str(s.get("by_status"))

def rels_check_12() -> str:
    """值班核对 12：放行签发与编解码链对照。"""
    s = summarize()
    return "放行签发|核对12|total=" + str(s.get("total")) + "|by=" + str(s.get("by_status"))

def rels_check_13() -> str:
    """值班核对 13：放行签发与编解码链对照。"""
    s = summarize()
    return "放行签发|核对13|total=" + str(s.get("total")) + "|by=" + str(s.get("by_status"))

def rels_check_14() -> str:
    """值班核对 14：放行签发与编解码链对照。"""
    s = summarize()
    return "放行签发|核对14|total=" + str(s.get("total")) + "|by=" + str(s.get("by_status"))

def rels_check_15() -> str:
    """值班核对 15：放行签发与编解码链对照。"""
    s = summarize()
    return "放行签发|核对15|total=" + str(s.get("total")) + "|by=" + str(s.get("by_status"))

def rels_check_16() -> str:
    """值班核对 16：放行签发与编解码链对照。"""
    s = summarize()
    return "放行签发|核对16|total=" + str(s.get("total")) + "|by=" + str(s.get("by_status"))

def rels_check_17() -> str:
    """值班核对 17：放行签发与编解码链对照。"""
    s = summarize()
    return "放行签发|核对17|total=" + str(s.get("total")) + "|by=" + str(s.get("by_status"))

def rels_check_18() -> str:
    """值班核对 18：放行签发与编解码链对照。"""
    s = summarize()
    return "放行签发|核对18|total=" + str(s.get("total")) + "|by=" + str(s.get("by_status"))

def rels_check_19() -> str:
    """值班核对 19：放行签发与编解码链对照。"""
    s = summarize()
    return "放行签发|核对19|total=" + str(s.get("total")) + "|by=" + str(s.get("by_status"))

def rels_check_20() -> str:
    """值班核对 20：放行签发与编解码链对照。"""
    s = summarize()
    return "放行签发|核对20|total=" + str(s.get("total")) + "|by=" + str(s.get("by_status"))

def rels_check_21() -> str:
    """值班核对 21：放行签发与编解码链对照。"""
    s = summarize()
    return "放行签发|核对21|total=" + str(s.get("total")) + "|by=" + str(s.get("by_status"))

def rels_check_22() -> str:
    """值班核对 22：放行签发与编解码链对照。"""
    s = summarize()
    return "放行签发|核对22|total=" + str(s.get("total")) + "|by=" + str(s.get("by_status"))

def rels_check_23() -> str:
    """值班核对 23：放行签发与编解码链对照。"""
    s = summarize()
    return "放行签发|核对23|total=" + str(s.get("total")) + "|by=" + str(s.get("by_status"))

def rels_check_24() -> str:
    """值班核对 24：放行签发与编解码链对照。"""
    s = summarize()
    return "放行签发|核对24|total=" + str(s.get("total")) + "|by=" + str(s.get("by_status"))

def rels_check_25() -> str:
    """值班核对 25：放行签发与编解码链对照。"""
    s = summarize()
    return "放行签发|核对25|total=" + str(s.get("total")) + "|by=" + str(s.get("by_status"))


def rels_bundle() -> list[str]:
    return [fn() for fn in [rels_check_01, rels_check_02, rels_check_03, rels_check_04, rels_check_05, rels_check_06, rels_check_07, rels_check_08, rels_check_09, rels_check_10, rels_check_11, rels_check_12, rels_check_13, rels_check_14, rels_check_15, rels_check_16, rels_check_17, rels_check_18, rels_check_19, rels_check_20, rels_check_21, rels_check_22, rels_check_23, rels_check_24, rels_check_25]]

