# -*- coding: utf-8 -*-
"""联读门闩 · 畸形字节流对抗编解码台。"""
from __future__ import annotations
from typing import Any
from db import connect
from services.codec_core import probe_chain
from services import verify_gate


def snapshot(ref: str = "") -> dict[str, Any]:
    with connect() as conn:
        packs = {
        "samples": conn.execute("SELECT * FROM sample_inbound ORDER BY id DESC LIMIT 8").fetchall(),
        "frames": conn.execute("SELECT * FROM frame_parse ORDER BY id DESC LIMIT 8").fetchall(),
        "inflate": conn.execute("SELECT * FROM inflate_job ORDER BY id DESC LIMIT 8").fetchall(),
        "archives": conn.execute("SELECT * FROM archive_expand ORDER BY id DESC LIMIT 8").fetchall(),
        "checksums": conn.execute("SELECT * FROM checksum_verify ORDER BY id DESC LIMIT 8").fetchall(),
        "reports": conn.execute("SELECT * FROM fight_report ORDER BY id DESC LIMIT 8").fetchall(),
        "releases": conn.execute("SELECT * FROM release_sign ORDER BY id DESC LIMIT 8").fetchall(),
        }
    out = {k: [dict(r) for r in rows] for k, rows in packs.items()}
    checks = []
    for k, rows in out.items():
        ok = bool(rows)
        checks.append({
            "title": k,
            "ok": ok,
            "detail": ("已有记录" if ok else "尚无记录") + (f" · 引用={ref}" if ref else ""),
        })
    # 草稿锁 / 假绿 / 争用：三方现行页态必须只择一
    rec = verify_gate.reconcile()
    checks.append({
        "title": "入库草稿锁",
        "ok": rec["pass"],
        "detail": ("账实一致" if rec["pass"] else f"对账 {rec['summary']['issues']} 条问题"),
    })
    checks.append({
        "title": "盖章假绿",
        "ok": not any(i["issue"] in ("shadow_pretends_official",) for i in rec["issues"]),
        "detail": ("无草稿冒已验" if not any(i["issue"] == "shadow_pretends_official" for i in rec["issues"]) else "草稿签被刷成已验假绿"),
    })
    checks.append({
        "title": "双口抢盖",
        "ok": not any(i["issue"] == "double_stamp" for i in rec["issues"]),
        "detail": ("盖章串行" if not any(i["issue"] == "double_stamp" for i in rec["issues"]) else "同一键双写盖章行"),
    })
    from services.rules import rules_bundle
    return {
        "ref": ref,
        "pages": out,
        "rules": rules_bundle(),
        "verify": {
            "states": verify_gate.list_states(),
            "reconcile": rec,
            "hotfix": verify_gate.hotfix_status(),
        },
        "readiness": {
            "summary_zh": "编解码链齐套概览",
            "checks": checks,
        },
    }


def triage() -> dict[str, Any]:
    items = []
    snap = snapshot()
    for c in snap["readiness"]["checks"]:
        if not c["ok"]:
            items.append({"kind": "缺册", "ref": c["title"], "text": c["detail"]})
    for slug, _, table, title, *_ in [('samples', 'samples_svc', 'sample_inbound', '样本入库', 'sample_tag', 'blob_kind', 'size_bytes', ['sample_tag', 'blob_kind', 'size_bytes', 'fixture_path']), ('frames', 'frames_svc', 'frame_parse', '魔数与帧解析', 'frame_no', 'sample_tag', 'magic_hex', ['frame_no', 'sample_tag', 'magic_hex', 'payload_len']), ('inflate', 'inflate_svc', 'inflate_job', '压缩层解压', 'job_no', 'frame_no', 'algo', ['job_no', 'frame_no', 'algo', 'ratio']), ('archives', 'archives_svc', 'archive_expand', '归档展开', 'arc_no', 'job_no', 'inner_count', ['arc_no', 'job_no', 'inner_count', 'depth']), ('checksums', 'checksums_svc', 'checksum_verify', '校验和核验', 'chk_no', 'arc_no', 'algo', ['chk_no', 'arc_no', 'expect_hex', 'got_hex']), ('reports', 'reports_svc', 'fight_report', '对抗报告', 'rpt_no', 'chk_no', 'score', ['rpt_no', 'chk_no', 'score', 'verdict']), ('releases', 'releases_svc', 'release_sign', '放行签发', 'rel_no', 'rpt_no', 'signer', ['rel_no', 'rpt_no', 'signer', 'seal'])]:
        with connect() as conn:
            bad = conn.execute(
                f"SELECT count(*) AS c FROM {table} WHERE status IN ('失败','坏魔数','截断','越界')"
            ).fetchone()["c"]
        if bad:
            items.append({"kind": "对抗未闭", "ref": title, "text": f"有{bad}条失败或畸形态"})
    from services.rules import all_rule_entries
    for e in all_rule_entries():
        if e.get("status") in {"草稿", "试解", "失败"}:
            items.append({"kind": "规则提示", "ref": e["slug"], "text": e["hint"]})
    # 草稿锁 / 冒盖拒因 / 假绿 / 争用 —— 与 snapshot 同源核对
    rec = verify_gate.reconcile()
    for st in verify_gate.list_states():
        if st.get("page_state") == "draft_lock":
            items.append({
                "kind": "草稿锁",
                "ref": st["key"],
                "text": verify_gate.DRAFT_LOCK_REASON + " · 拒因=" + st.get("reject_reason", ""),
            })
    for i in rec.get("issues", []):
        items.append({
            "kind": "冒盖拒因" if i["issue"] in ("stamp_landed_while_draft", "shadow_pretends_official") else "对账",
            "ref": i["key"],
            "text": str(i.get("detail", i["issue"])),
        })
    hf = verify_gate.hotfix_status()
    items.append({"kind": "热修指示", "ref": "hotfix", "text": hf["indicator"]})
    return {"count": len(items), "items": items}


def dashboard() -> dict[str, Any]:
    return verify_gate.dashboard()


def samples_page() -> dict[str, Any]:
    with connect() as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM sample_inbound ORDER BY id DESC LIMIT 50").fetchall()]
    states = verify_gate.list_states()
    return {
        "items": rows,
        "states": states,
        "reconcile": verify_gate.reconcile(),
        "hotfix": verify_gate.hotfix_status(),
        "lock_reason": verify_gate.DRAFT_LOCK_REASON,
    }


def stamps_page() -> dict[str, Any]:
    with connect() as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM release_sign ORDER BY id DESC LIMIT 50").fetchall()]
        receipt_rows = [dict(r) for r in conn.execute(
            "SELECT * FROM stamp_receipt ORDER BY created_at DESC").fetchall()]
        # 盖章详情与入库列表/对抗策略卡片同显草稿锁：逐行挂现行页态
        for r in rows:
            key = verify_gate.key_for_release(conn, str(r.get("rel_no") or ""))
            if key:
                page = verify_gate.page_state(verify_gate.sample_status(conn, key))
                r["biz_key"] = key
            else:
                page = verify_gate.page_state(None)
                page["reject_reason"] = verify_gate.DRAFT_LOCK_REASON
                r["biz_key"] = ""
            r.update(page)
            r["shadow"] = page["page_state"] == "draft_lock"
            r["official_stamped"] = page["page_state"] == "verified"
    states = verify_gate.list_states()
    return {
        "items": rows,
        "receipts": receipt_rows,
        "states": states,
        "reconcile": verify_gate.reconcile(),
        "hotfix": verify_gate.hotfix_status(),
        "lock_reason": verify_gate.DRAFT_LOCK_REASON,
    }


def board() -> dict[str, Any]:
    t = triage()
    from services.rules import rules_bundle
    return {
        "title": "畸形字节流对抗编解码台",
        "triage": t,
        "chain": "样本入库 → 魔数帧解析 → 压缩解压 → 归档展开 → 校验核验 → 对抗报告 → 放行签发",
        "rules": rules_bundle(),
    }


def run_probe(hex_payload: str, expect: str = "") -> dict[str, Any]:
    data = bytes.fromhex(hex_payload.replace(" ", "")) if hex_payload else b""
    return probe_chain(data, expect or None)
