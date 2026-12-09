# -*- coding: utf-8 -*-
"""草稿锁 / 冒盖拒因 / 双口抢盖 / 假绿对账 / 升验切流 / 热修 回归。"""
from __future__ import annotations

import importlib
import threading

import pytest


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("MALFRAME_DATA", str(tmp_path))
    monkeypatch.setenv("LAB_FRONTEND", "/workspace/frontend")
    # 模块内 DATA 在导入时求值，需重载 db 及依赖模块
    import db
    importlib.reload(db)
    import auth
    importlib.reload(auth)
    import seed
    importlib.reload(seed)
    import services.verify_gate as vg
    importlib.reload(vg)
    import services.samples_svc as ssv
    importlib.reload(ssv)
    import services.releases_svc as rsv
    importlib.reload(rsv)
    import services.mal_gate as mg
    importlib.reload(mg)
    seed.seed_data()
    return {"vg": vg, "db": db, "samples": ssv, "releases": rsv, "gate": mg, "auth": auth}


def _key(env, tag="SMP-DRAFT"):
    with env["db"].connect() as c:
        r = c.execute("SELECT * FROM sample_inbound WHERE sample_tag=?", (tag,)).fetchone()
    return dict(r)


def _status(env, tag="SMP-DRAFT"):
    return _key(env, tag)["status"]


def _stamp_receipts(env, tag="SMP-DRAFT"):
    with env["db"].connect() as c:
        return [dict(r) for r in c.execute("SELECT * FROM stamp_receipt WHERE biz_key=?", (tag,)).fetchall()]


def _linked_release(env, tag="SMP-DRAFT"):
    with env["db"].connect() as c:
        return env["vg"].linked_release_rows(c, tag)


# ── 失败测甲：盖章行已落而样本仍草稿 ──────────────────────────────────────
def test_draft_stamp_rejected_no_row_landed(env):
    vg = env["vg"]
    with pytest.raises(vg.DraftLockError) as ei:
        vg.stamp("SMP-DRAFT", "admin")
    assert ei.value.code == vg.DRAFT_LOCK_CODE
    assert _status(env) == "草稿"
    assert _stamp_receipts(env) == []  # 草稿锁：盖章行绝不落
    st = vg.state_for("SMP-DRAFT")
    assert st["page_state"] == "draft_lock"
    assert st["advanceable"] is False
    assert st["draft_badge"] is True and st["verified_badge"] is False
    assert st["reject_reason"] == vg.DRAFT_LOCK_REASON


def test_seeded_shadow_release_is_not_official(env):
    vg = env["vg"]
    st = vg.state_for("SMP-DRAFT")
    # seed 里 REL-01 挂在草稿样本上 —— 只能是影子签，不得计正式
    assert st["shadow"] is True
    assert st["official_stamped"] is False
    linked = _linked_release(env)
    assert any(r["rel_no"] == "REL-01" for r in linked)
    rec = vg.reconcile(["SMP-DRAFT"])
    assert rec["pass"] is False
    assert any(i["issue"] == "shadow_pretends_official" for i in rec["issues"])


# ── 失败测乙：对抗策略把草稿签刷成已验假绿 ────────────────────────────────
def test_release_status_cannot_promote_draft_shadow(env):
    rsv = env["releases"]
    # REL-01 链上样本仍草稿、盖章行已被 seed 预置成已签发 → 服务层拒改，且须先热修
    with env["db"].connect() as c:
        rid = c.execute("SELECT id FROM release_sign WHERE rel_no='REL-01'").fetchone()["id"]
    with pytest.raises(ValueError) as ei:
        rsv.update_status(int(rid), "正式", "admin")
    assert "草稿" in str(ei.value)
    # 先热修拆假绿，再尝试从草稿翻已验仍被拒（草稿锁不因热修而放开）
    env["vg"].hotfix("admin")
    with pytest.raises(ValueError) as ei2:
        rsv.update_status(int(rid), "已签发", "admin")
    assert "草稿" in str(ei2.value)
    with env["db"].connect() as c:
        st = c.execute("SELECT status FROM release_sign WHERE rel_no='REL-01'").fetchone()["status"]
    assert st == "草稿"  # 未假绿


def test_release_create_cannot_log_official_shadow(env):
    rsv = env["releases"]
    with pytest.raises(ValueError) as ei:
        rsv.create_item({"rel_no": "REL-X", "rpt_no": "RPT-01", "signer": "值班员",
                         "seal": "已签", "status": "已签发"}, "admin")
    assert "影子" in str(ei.value)


def test_policy_checks_never_green_for_draft(env):
    gate = env["gate"]
    snap = gate.snapshot()
    checks = {c["title"]: c for c in snap["readiness"]["checks"]}
    # 草稿键上挂影子签 → 入库草稿锁红、盖章假绿红
    assert checks["入库草稿锁"]["ok"] is False
    assert checks["盖章假绿"]["ok"] is False
    assert checks["双口抢盖"]["ok"] is True  # 单键单回执
    # 草稿锁在对抗策略面同显（list_states 不含内部 faces，改用 reconcile 的三面）
    states = snap["verify"]["states"]
    draft = next(s for s in states if s["key"] == "SMP-DRAFT")
    assert draft["page_state"] == "draft_lock"
    assert draft["shadow"] is True
    assert draft["official_stamped"] is False
    row = next(k for k in snap["verify"]["reconcile"]["keys"] if k["key"] == "SMP-DRAFT")
    faces = row["faces"]
    assert faces["inbound"]["label"] == faces["stamp"]["label"] == faces["policy"]["label"] == "草稿锁"
    # 假绿检查不能因草稿徽修饰转绿：草稿签已被标成已签发 → 必报假绿
    assert any(i["issue"] == "shadow_pretends_official" for i in snap["verify"]["reconcile"]["issues"])
    # 尚无盖章回执 → 甲类不误报
    assert not any(i["issue"] == "stamp_landed_while_draft" for i in snap["verify"]["reconcile"]["issues"])


def test_policy_checks_green_after_cutover_and_stamp(env):
    vg = env["vg"]
    assert vg.cutover(["SMP-DRAFT"], "admin")["ok"]
    vg.stamp("SMP-DRAFT", "admin", "REL-01")
    snap = env["gate"].snapshot()
    checks = {c["title"]: c for c in snap["readiness"]["checks"]}
    assert checks["盖章假绿"]["ok"] is True
    assert checks["双口抢盖"]["ok"] is True
    assert checks["入库草稿锁"]["ok"] is True


# ── 争用失败测：同样本双口抢盖章 ──────────────────────────────────────────
def test_concurrent_stamp_writes_single_row(env):
    vg = env["vg"]
    # 先合法升验，制造可盖章键
    assert vg.cutover(["SMP-DRAFT"], "admin")["ok"] is True
    errors = []

    def worker():
        try:
            vg.stamp("SMP-DRAFT", "admin", "REL-01")
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    ths = [threading.Thread(target=worker) for _ in range(2)]
    for t in ths:
        t.start()
    for t in ths:
        t.join()
    assert len(_stamp_receipts(env)) == 1, "双口抢盖只许单写盖章行"
    assert all(getattr(e, "code", "") == vg.ALREADY_STAMPED_CODE for e in errors)
    assert len(errors) == 1


def test_stamp_after_verified_succeeds(env):
    vg = env["vg"]
    res = vg.cutover(["SMP-DRAFT"], "admin")
    assert res["ok"] and res["promoted"] == ["SMP-DRAFT"]
    st = vg.state_for("SMP-DRAFT")
    assert st["page_state"] == "verified"
    assert st["advanceable"] is True and st["verified_badge"] is True and st["draft_badge"] is False
    out = vg.stamp("SMP-DRAFT", "admin", "REL-01")
    assert out["page_state"] == "verified"
    assert len(_stamp_receipts(env)) == 1
    rec = vg.reconcile(["SMP-DRAFT"])
    assert rec["pass"] is True, rec["issues"]
    # 升验后草稿冒盖不得再点亮
    with env["db"].connect() as c:
        rel = c.execute("SELECT status FROM release_sign WHERE rel_no='REL-01'").fetchone()["status"]
    assert rel == "已签发"


# ── 切流：零失败、幂等、热修不停服 ────────────────────────────────────────
def test_cutover_is_all_or_nothing(env):
    vg = env["vg"]
    res = vg.cutover(["SMP-DRAFT", "SMP-BADMAG"], "admin")
    assert res["ok"] is False and res["rolled_back"] is True
    assert res["promoted"] == []
    assert _status(env) == "草稿"  # 预检失败整体回滚，零改动


def test_cutover_idempotent(env):
    vg = env["vg"]
    first = vg.cutover(["SMP-DRAFT"], "admin")
    assert first["ok"] and first["promoted"] == ["SMP-DRAFT"]
    second = vg.cutover(["SMP-DRAFT"], "admin")
    assert second["ok"] and second["promoted"] == []  # 不改口
    assert _status(env) == "正式"


def test_direct_sample_status_promotion_blocked(env):
    ssv = env["samples"]
    with env["db"].connect() as c:
        sid = c.execute("SELECT id FROM sample_inbound WHERE sample_tag='SMP-DRAFT'").fetchone()["id"]
    with pytest.raises(ValueError) as ei:
        ssv.update_status(int(sid), "正式", "admin")
    assert "切流" in str(ei.value)


def test_hotfix_online_no_restart_reverts_false_green(env):
    vg = env["vg"]
    # 制造假绿：绕过服务层直接写库（模拟对账把草稿签刷成已验）
    with env["db"].connect() as c:
        c.execute("UPDATE release_sign SET status='已签发', seal='已签' WHERE rel_no='REL-01'")
        c.commit()
    assert any(i["issue"] == "shadow_pretends_official" for i in vg.reconcile()["issues"])
    res = vg.hotfix("admin")
    assert res["ok"] is True and res["repaired"]
    rec = vg.reconcile()
    for i in rec["issues"]:
        assert i["issue"] not in ("shadow_pretends_official", "stamp_landed_while_draft")
    # 不停服：同进程内后续读立即一致，且样本未被刷成已验
    assert _status(env) == "草稿"
    hf = vg.hotfix_status()
    assert hf["applied"] is True and "applied#" in hf["value"]


def test_hotfix_is_idempotent_and_never_promotes(env):
    vg = env["vg"]
    vg.hotfix("admin")
    first = vg.hotfix_status()["value"]
    vg.hotfix("admin")
    second = vg.hotfix_status()["value"]
    assert first != second
    # 热修只拆假绿，不刷绿：草稿键仍草稿
    assert _status(env) == "草稿"


# ── 只改入库徽标时：策略假绿与争用红须继续亮 ──────────────────────────────
def test_partial_badge_fix_leaves_policy_and_contention_red(env):
    vg = env["vg"]
    rec = vg.reconcile()
    # 入库面草稿锁已亮，但假绿与争用仍须红：制造两者
    with env["db"].connect() as c:
        c.execute("UPDATE release_sign SET status='已签发' WHERE rel_no='REL-01'")
        c.execute("INSERT INTO stamp_receipt(biz_key, rel_no, actor, created_at) VALUES ('SMP-DRAFT','X','a','now')")
        c.commit()
    rec2 = vg.reconcile()
    issues = {i["issue"] for i in rec2["issues"]}
    assert "shadow_pretends_official" in issues
    assert "stamp_landed_while_draft" in issues
    assert rec2["pass"] is False
    # 争用：双回执同键
    with env["db"].connect() as c:
        c.execute("INSERT INTO stamp_receipt(biz_key, rel_no, actor, created_at) VALUES ('SMP-DRAFT','Y','a','now')")
        c.commit()
    rec3 = vg.reconcile()
    assert any(i["issue"] == "double_stamp" for i in rec3["issues"])
    assert rec["pass"] is False
