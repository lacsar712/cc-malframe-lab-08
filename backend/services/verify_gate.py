# -*- coding: utf-8 -*-
"""草稿锁 / 冒盖拒因 / 盖章串行 / 账实对账 / 升验切流 / 热修。

单一事实源：业务键（sample_tag）的现行页态只能择一，
要么 `draft_lock`（草稿锁，不可推进），要么 `verified`（已验，可推进）。
草稿徽与已验徽互斥；拒因与可推进互斥；草稿影子签不得冒充已验正式。
"""
from __future__ import annotations

import sqlite3
from typing import Any, Iterable

from db import connect, now_iso

# ── 状态常量 ────────────────────────────────────────────────────────────────
VERIFIED_SET = {"正式", "已完成", "已封", "已签发"}
RELEASE_OFFICIAL_SET = {"已签发", "正式", "已封", "已完成"}
PROMOTABLE_FROM = {"草稿", "试解", "试用", "待验", "进行中", "待开", "待展"}

DRAFT_LOCK_CODE = "draft_lock"
ALREADY_STAMPED_CODE = "already_stamped"
DRAFT_LOCK_REASON = "草稿签不得冒充已验触发盖章"
SHADOW_REASON = "草稿影子签不得冒充已验正式"
HOTFIX_FLAG = "hotfix"


class DraftLockError(ValueError):
    """草稿签冒盖被拒。"""

    code = DRAFT_LOCK_CODE

    def __init__(self, key: str, reason: str = DRAFT_LOCK_REASON):
        super().__init__(reason)
        self.key = key
        self.reason = reason
        self.code = DRAFT_LOCK_CODE


class AlreadyStampedError(ValueError):
    """同一业务键已被盖章（串行化后第二个口落败）。"""

    code = ALREADY_STAMPED_CODE

    def __init__(self, key: str):
        super().__init__("该业务键已盖章，禁止双写盖章行")
        self.key = key
        self.code = ALREADY_STAMPED_CODE


# ── 连接 / 事务 ────────────────────────────────────────────────────────────
def _tx() -> sqlite3.Connection:
    """独占写事务：BEGIN IMMEDIATE 串行化双口抢盖。"""
    conn = connect()
    conn.isolation_level = None
    conn.execute("BEGIN IMMEDIATE")
    return conn


def _rollback(conn: sqlite3.Connection) -> None:
    try:
        conn.execute("ROLLBACK")
    except Exception:
        pass


# ── 读侧 ───────────────────────────────────────────────────────────────────
def sample_status(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute(
        "SELECT status FROM sample_inbound WHERE sample_tag=? ORDER BY id DESC LIMIT 1",
        (key,),
    ).fetchone()
    return str(row["status"]) if row else None


def _all_keys(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute("SELECT DISTINCT sample_tag FROM sample_inbound ORDER BY sample_tag").fetchall()
    return [str(r["sample_tag"]) for r in rows]


_LINK_SQL = """
SELECT rs.* FROM release_sign rs
WHERE rs.rpt_no IN (
  SELECT fr.rpt_no FROM fight_report fr
  WHERE fr.chk_no IN (
    SELECT cv.chk_no FROM checksum_verify cv
    WHERE cv.arc_no IN (
      SELECT ae.arc_no FROM archive_expand ae
      WHERE ae.job_no IN (
        SELECT ij.job_no FROM inflate_job ij
        WHERE ij.frame_no IN (
          SELECT fp.frame_no FROM frame_parse fp WHERE fp.sample_tag = ?
        )
      )
    )
  )
)
"""


def linked_release_rows(conn: sqlite3.Connection, key: str) -> list[dict[str, Any]]:
    rows = conn.execute(_LINK_SQL, (key,)).fetchall()
    return [dict(r) for r in rows]


def receipts(conn: sqlite3.Connection, key: str) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM stamp_receipt WHERE biz_key=?", (key,)).fetchall()
    return [dict(r) for r in rows]


def key_for_release(conn: sqlite3.Connection, rel_no: str) -> str | None:
    """盖章行 → 业务键（反查链）。"""
    row = conn.execute(
        """
        SELECT fp.sample_tag FROM release_sign rs
        JOIN fight_report fr ON fr.rpt_no = rs.rpt_no
        JOIN checksum_verify cv ON cv.chk_no = fr.chk_no
        JOIN archive_expand ae ON ae.arc_no = cv.arc_no
        JOIN inflate_job ij ON ij.job_no = ae.job_no
        JOIN frame_parse fp ON fp.frame_no = ij.frame_no
        WHERE rs.rel_no = ? LIMIT 1
        """,
        (rel_no,),
    ).fetchone()
    return str(row["sample_tag"]) if row else None


# ── 现行页态（唯一择一）────────────────────────────────────────────────────
def page_state(status: str | None) -> dict[str, Any]:
    draft = str(status or "") not in VERIFIED_SET
    if draft:
        return {
            "page_state": "draft_lock",
            "advanceable": False,
            "draft_badge": True,
            "verified_badge": False,
            "badges": ["草稿锁"],
            "reject_reason": DRAFT_LOCK_REASON,
        }
    return {
        "page_state": "verified",
        "advanceable": True,
        "draft_badge": False,
        "verified_badge": True,
        "badges": ["已验"],
        "reject_reason": "",
    }


def state_for(key: str) -> dict[str, Any]:
    with connect() as conn:
        status = sample_status(conn, key)
        if status is None:
            raise ValueError("业务键不存在: " + str(key))
        page = page_state(status)
        linked = linked_release_rows(conn, key)
        rcs = receipts(conn, key)
    page["key"] = key
    page["sample_status"] = status
    rc_rel = {str(x.get("rel_no") or "") for x in rcs}
    official = [r for r in linked if str(r.get("rel_no") or "") in rc_rel]
    shadow = [r for r in linked if str(r.get("rel_no") or "") not in rc_rel]
    page["shadow"] = bool(shadow) and str(status) not in VERIFIED_SET
    page["shadow_rel_nos"] = [r.get("rel_no") for r in shadow]
    page["official_stamped"] = bool(rcs) and str(status) in VERIFIED_SET
    page["official_rel_nos"] = [r.get("rel_no") for r in official]
    page["receipts"] = len(rcs)
    label = page["badges"][0]
    page["faces"] = {
        "inbound": {"label": label, "status": status},
        "stamp": {
            "label": label,
            "rows": len(linked),
            "official": len(official),
            "shadow": len(shadow),
            "shadow_rel_nos": [r.get("rel_no") for r in shadow],
            "official_rel_nos": [r.get("rel_no") for r in official],
        },
        "policy": {
            "label": label,
            "page_state": page["page_state"],
            "advanceable": page["advanceable"],
            "reject_reason": page["reject_reason"],
        },
    }
    return page


def list_states() -> list[dict[str, Any]]:
    with connect() as conn:
        keys = _all_keys(conn)
    out: list[dict[str, Any]] = []
    for k in keys:
        try:
            out.append(state_for(k))
        except ValueError:
            continue
    return out


# ── 账实对账（入库主档 / 盖章边 / 验章策略边）─────────────────────────────
def reconcile(keys: Iterable[str] | None = None) -> dict[str, Any]:
    with connect() as conn:
        chosen = list(keys) if keys else _all_keys(conn)
    rows: list[dict[str, Any]] = []
    issues: list[dict[str, Any]] = []
    for key in chosen:
        with connect() as conn:
            status = sample_status(conn, key)
            linked = linked_release_rows(conn, key)
            rcs = receipts(conn, key)
        if status is None:
            issue = {"key": key, "issue": "missing_inbound", "detail": "入库主档无此键"}
            issues.append(issue)
            rows.append({"key": key, "consistent": False, "issues": [issue]})
            continue

        page = page_state(status)
        label = page["badges"][0]
        draft = page["page_state"] == "draft_lock"
        rel_in_receipts = {str(r.get("rel_no") or "") for r in rcs}
        official = [r for r in linked if str(r.get("rel_no") or "") in rel_in_receipts]
        shadow = [r for r in linked if str(r.get("rel_no") or "") not in rel_in_receipts]

        key_issues: list[dict[str, Any]] = []

        # 甲类：盖章行已落（存在盖章回执）而样本仍草稿
        if draft and rcs:
            key_issues.append({
                "issue": "stamp_landed_while_draft",
                "detail": "样本仍草稿却已有盖章回执",
                "rel_no": [r.get("rel_no") for r in rcs],
            })
        # 乙类：影子签被刷成已验/正式（对抗策略假绿）
        for r in linked:
            if draft and str(r.get("status") or "") in RELEASE_OFFICIAL_SET:
                key_issues.append({
                    "issue": "shadow_pretends_official",
                    "detail": "草稿影子签被标成已验正式",
                    "rel_no": r.get("rel_no"),
                    "status": r.get("status"),
                })
        # 争用类：同一键双写
        if len(rcs) > 1:
            key_issues.append({"issue": "double_stamp", "detail": "同一业务键多枚盖章回执"})
        # 页态自洽：三面标签必须一致，徽章互斥
        labels = {
            "inbound": label,
            "stamp": label,
            "policy": label,
        }
        if page["draft_badge"] and page["verified_badge"]:
            key_issues.append({"issue": "badge_conflict", "detail": "草稿徽与已验徽并写"})
        if page["advanceable"] and page["reject_reason"]:
            key_issues.append({"issue": "state_conflict", "detail": "拒因与可推进并列"})
        if len(set(labels.values())) != 1:
            key_issues.append({"issue": "face_label_mismatch", "detail": str(labels)})

        faces = {
            "inbound": {"label": label, "status": status},
            "stamp": {
                "label": label,
                "rows": len(linked),
                "official": len(official),
                "shadow": len(shadow),
                "shadow_rel_nos": [r.get("rel_no") for r in shadow],
                "official_rel_nos": [r.get("rel_no") for r in official],
            },
            "policy": {
                "label": label,
                "page_state": page["page_state"],
                "advanceable": page["advanceable"],
                "reject_reason": page["reject_reason"],
                "draft_badge": page["draft_badge"],
                "verified_badge": page["verified_badge"],
            },
        }
        rows.append({
            "key": key,
            "sample_status": status,
            "page_state": page["page_state"],
            "advanceable": page["advanceable"],
            "draft_badge": page["draft_badge"],
            "verified_badge": page["verified_badge"],
            "reject_reason": page["reject_reason"],
            "shadow": bool(shadow),
            "shadow_rel_nos": [r.get("rel_no") for r in shadow],
            "official_rel_nos": [r.get("rel_no") for r in official],
            "receipts": len(rcs),
            "faces": faces,
            "consistent": not key_issues,
            "issues": key_issues,
        })
        for i in key_issues:
            issues.append({"key": key, **i})

    summary = {
        "keys": len(rows),
        "consistent": sum(1 for r in rows if r.get("consistent")),
        "issues": len(issues),
        "shadow": sum(1 for r in rows if r.get("shadow")),
        "official_stamped": sum(
            1 for r in rows if r.get("receipts") and r.get("page_state") == "verified"
        ),
    }
    return {
        "pass": not issues,
        "issues": issues,
        "keys": rows,
        "summary": summary,
    }


# ── 盖章：串行 + 拒因 + 单写 ──────────────────────────────────────────────
def stamp(key: str, actor: str, rel_no: str | None = None) -> dict[str, Any]:
    key = str(key or "").strip()
    if not key:
        raise ValueError("业务键不能为空")
    conn = _tx()
    try:
        status = sample_status(conn, key)
        if status is None:
            raise ValueError("业务键不存在: " + key)
        if status not in VERIFIED_SET:
            # 草稿签冒盖：直接拒绝，绝不落盖章行（外层统一回滚）
            raise DraftLockError(key)
        existing = conn.execute(
            "SELECT count(*) AS c FROM stamp_receipt WHERE biz_key=?", (key,)
        ).fetchone()["c"]
        if existing:
            # 串行化后第二个口落败：绝不双写盖章行
            raise AlreadyStampedError(key)
        conn.execute(
            "INSERT INTO stamp_receipt(biz_key, rel_no, actor, created_at) VALUES (?,?,?,?)",
            (key, rel_no or key, actor or "system", now_iso()),
        )
        if rel_no:
            conn.execute(
                "UPDATE release_sign SET status=?, seal=?, updated_at=? WHERE rel_no=?",
                ("已签发", "已签·" + (actor or "system"), now_iso(), rel_no),
            )
        conn.execute(
            "INSERT INTO audit_log(table_name, row_id, action, detail, actor, created_at) VALUES (?,?,?,?,?,?)",
            ("stamp_receipt", 0, "stamp", key + " 盖章串行落账", actor or "system", now_iso()),
        )
        conn.execute("COMMIT")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.close()
    return state_for(key)


# ── 升验切流：零失败、幂等、事务内全有或全无 ─────────────────────────────
def cutover(keys: Iterable[str], actor: str) -> dict[str, Any]:
    target = [str(k).strip() for k in (keys or []) if str(k).strip()]
    if not target:
        raise ValueError("切流目标键不能为空")
    target = list(dict.fromkeys(target))
    conn = _tx()
    try:
        plan: list[str] = []
        preflight: list[dict[str, Any]] = []
        for key in target:
            status = sample_status(conn, key)
            if status is None:
                preflight.append({"key": key, "issue": "missing_inbound"})
                continue
            if status in VERIFIED_SET:
                continue  # 幂等：已验键不再改口
            if status not in PROMOTABLE_FROM:
                preflight.append({"key": key, "issue": "not_promotable", "status": status})
                continue
            if receipts(conn, key):
                preflight.append({"key": key, "issue": "stamp_landed_while_draft"})
                continue
            plan.append(key)

        if preflight:
            # 零失败：任一预检不过则整批不动
            _rollback(conn)
            return {"ok": False, "promoted": [], "skipped": [], "preflight": preflight, "rolled_back": True}

        promoted: list[str] = []
        for key in plan:
            cur = conn.execute(
                "UPDATE sample_inbound SET status=?, updated_at=? WHERE sample_tag=? AND status=?",
                ("正式", now_iso(), key, sample_status(conn, key)),
            )
            if cur.rowcount < 1:
                _rollback(conn)
                return {
                    "ok": False,
                    "promoted": [],
                    "skipped": [],
                    "preflight": [{"key": key, "issue": "write_failed"}],
                    "rolled_back": True,
                }
            conn.execute(
                "INSERT INTO audit_log(table_name, row_id, action, detail, actor, created_at) VALUES (?,?,?,?,?,?)",
                ("sample_inbound", 0, "cutover", key + " 草稿升验切流", actor or "system", now_iso()),
            )
            promoted.append(key)

        conn.execute("COMMIT")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.close()
    return {
        "ok": True,
        "promoted": promoted,
        "skipped": [k for k in target if k not in promoted],
        "preflight": [],
        "rolled_back": False,
        "states": [state_for(k) for k in target if sample_status_key(k)],
    }


def sample_status_key(key: str) -> bool:
    with connect() as conn:
        return sample_status(conn, key) is not None


# ── 热修：不停服、幂等、只拆假绿不刷绿 ───────────────────────────────────
def hotfix(actor: str) -> dict[str, Any]:
    conn = _tx()
    repaired: list[dict[str, Any]] = []
    try:
        with connect() as rc:
            draft_keys = {
                str(r["sample_tag"])
                for r in rc.execute(
                    "SELECT DISTINCT sample_tag FROM sample_inbound WHERE status NOT IN ('正式','已完成','已封','已签发')"
                ).fetchall()
            }
        # 1) 拆掉草稿键上的非法盖章回执（假绿源头），恢复影子签
        for key in sorted(draft_keys):
            got = conn.execute("DELETE FROM stamp_receipt WHERE biz_key=?", (key,)).rowcount
            if got:
                repaired.append({"key": key, "action": "drop_illegal_receipt", "count": got})
        # 2) 草稿键上的盖章行若被标成已验正式，退回草稿影子签
        for key in sorted(draft_keys):
            for r in linked_release_rows(conn, key):
                if str(r.get("status") or "") in RELEASE_OFFICIAL_SET:
                    conn.execute(
                        "UPDATE release_sign SET status=?, seal=?, updated_at=? WHERE rel_no=?",
                        ("草稿", "未签", now_iso(), r.get("rel_no")),
                    )
                    repaired.append({"key": key, "action": "demote_shadow_to_draft", "rel_no": r.get("rel_no")})
        # 3) 记热修指示（不停服、进程内完成）
        serial = int(conn.execute(
            "SELECT count(*) AS c FROM audit_log WHERE action='hotfix'"
        ).fetchone()["c"]) + 1
        nxt = now_iso()
        conn.execute(
            "INSERT INTO system_flag(flag_key, flag_value, updated_at) VALUES (?,?,?) "
            "ON CONFLICT(flag_key) DO UPDATE SET flag_value=excluded.flag_value, updated_at=excluded.updated_at",
            (HOTFIX_FLAG, "applied#" + str(serial), nxt),
        )
        conn.execute(
            "INSERT INTO audit_log(table_name, row_id, action, detail, actor, created_at) VALUES (?,?,?,?,?,?)",
            ("system_flag", 0, "hotfix", "热修 applied#" + str(serial), actor or "system", nxt),
        )
        conn.execute("COMMIT")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.close()
    # 热修后自检：假绿/草稿冒盖须清零，否则算未完成；只拆绿不刷绿
    post = reconcile()
    ok = not any(
        i["issue"] in ("shadow_pretends_official", "stamp_landed_while_draft", "double_stamp")
        for i in post["issues"]
    )
    return {
        "ok": ok,
        "serial": serial,
        "applied_at": nxt,
        "repaired": repaired,
        "reconcile_pass": post["pass"],
        "post_issues": [i["issue"] for i in post["issues"]],
    }


def hotfix_status() -> dict[str, Any]:
    with connect() as conn:
        row = conn.execute("SELECT * FROM system_flag WHERE flag_key=?", (HOTFIX_FLAG,)).fetchone()
    if not row:
        return {"applied": False, "value": "", "updated_at": "", "indicator": "热修未应用"}
    return {
        "applied": True,
        "value": str(row["flag_value"] or ""),
        "updated_at": str(row["updated_at"] or ""),
        "indicator": "热修 " + str(row["flag_value"] or "") + " @" + str(row["updated_at"] or ""),
    }


def dashboard() -> dict[str, Any]:
    rec = reconcile()
    return {
        "states": list_states(),
        "reconcile": rec,
        "hotfix": hotfix_status(),
        "lock_reason": DRAFT_LOCK_REASON,
        "reconcile_pass": bool(rec.get("pass")),
    }


def stampable_count() -> int:
    """盖章主计数：仅已验且已落回执的键。草稿影子签不计入。"""
    with connect() as conn:
        keys = _all_keys(conn)
        n = 0
        for k in keys:
            if sample_status(conn, k) in VERIFIED_SET and receipts(conn, k):
                n += 1
        return n
