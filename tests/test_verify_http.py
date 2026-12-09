# -*- coding: utf-8 -*-
"""HTTP 层：草稿锁 / 冒盖拒因 / 切流 / 热修 / 三面页态。"""
from __future__ import annotations

import importlib
import sys


def _fresh_app(data_dir, monkeypatch):
    monkeypatch.setenv("MALFRAME_DATA", str(data_dir))
    monkeypatch.setenv("LAB_FRONTEND", "/workspace/frontend")
    for name in ("db", "auth", "seed", "session_util", "http_core", "main",
                 "services.verify_gate", "services.samples_svc", "services.releases_svc",
                 "services.reports_svc", "services.mal_gate", "services.policy", "services.rules"):
        if name in sys.modules:
            del sys.modules[name]
    import main
    importlib.reload(main)
    app = main.create_app()
    app.testing = True
    return app


def _login(client, user="admin"):
    r = client.post("/api/login", json={"username": user, "password": "admin123"})
    assert r.status_code == 200, r.get_data(as_text=True)
    return r.get_json()["token"]


def _isolated(tmp_path, monkeypatch, name):
    # 每个用例独立数据目录，避免模块重载后旧 DATA 残留串库
    return _fresh_app(tmp_path / name, monkeypatch)


def test_pages_render_draft_lock(tmp_path, monkeypatch):
    app = _isolated(tmp_path, monkeypatch, "test_pages_render_draft_lock")
    c = app.test_client()
    _login(c)
    for page in ("/samples.html", "/releases.html", "/reports.html"):
        html = c.get(page).get_data(as_text=True)
        assert "草稿锁" in html, page
        assert "热修" in html, page
    # 入库页有冒盖拒因、盖章详情有、对抗策略也有
    assert "冒盖拒因" in c.get("/samples.html").get_data(as_text=True)
    assert "冒盖拒因" in c.get("/releases.html").get_data(as_text=True)
    assert "假绿" in c.get("/reports.html").get_data(as_text=True)


def test_api_stamp_draft_rejected_409(tmp_path, monkeypatch):
    app = _isolated(tmp_path, monkeypatch, "test_api_stamp_draft_rejected_409")
    c = app.test_client()
    _login(c)
    r = c.post("/api/verify/stamp", json={"key": "SMP-DRAFT"})
    assert r.status_code == 409
    body = r.get_json()
    assert body["code"] == "draft_lock"
    assert body["reject_reason"].startswith("草稿签")
    # 未落盖章回执
    page = c.get("/api/samples/page").get_json()
    row = next(s for s in page["states"] if s["key"] == "SMP-DRAFT")
    assert row["page_state"] == "draft_lock"
    assert row["official_stamped"] is False


def test_api_cutover_then_stamp_then_reconcile_green(tmp_path, monkeypatch):
    app = _isolated(tmp_path, monkeypatch, "test_api_cutover_then_stamp_then_reconcile_green")
    c = app.test_client()
    _login(c)
    cut = c.post("/api/verify/cutover", json={"keys": ["SMP-DRAFT"]})
    assert cut.status_code == 200
    assert cut.get_json()["ok"] and cut.get_json()["promoted"] == ["SMP-DRAFT"]
    # 升验后两侧页态只留可推进
    page = c.get("/api/samples/page").get_json()
    row = next(s for s in page["states"] if s["key"] == "SMP-DRAFT")
    assert row["page_state"] == "verified" and row["advanceable"] is True
    assert row["draft_badge"] is False and row["verified_badge"] is True
    # 盖章成功，且不双写
    st = c.post("/api/verify/stamp", json={"key": "SMP-DRAFT", "rel_no": "REL-01"})
    assert st.status_code == 200
    st2 = c.post("/api/verify/stamp", json={"key": "SMP-DRAFT", "rel_no": "REL-01"})
    assert st2.status_code == 409 and st2.get_json()["code"] == "already_stamped"
    rec = c.get("/api/verify/reconcile").get_json()
    assert rec["pass"] is True, rec["issues"]


def test_api_pages_share_draft_lock_faces(tmp_path, monkeypatch):
    app = _isolated(tmp_path, monkeypatch, "test_api_pages_share_draft_lock_faces")
    c = app.test_client()
    _login(c)
    # 入库列表、盖章详情、对抗策略卡片同显草稿锁
    sp = c.get("/api/samples/page").get_json()
    row = next(s for s in sp["states"] if s["key"] == "SMP-DRAFT")
    faces = row["faces"]
    assert faces["inbound"]["label"] == faces["stamp"]["label"] == faces["policy"]["label"] == "草稿锁"
    assert faces["stamp"]["shadow"] == 1
    assert faces["stamp"]["official"] == 0
    rp = c.get("/api/releases/page").get_json()
    rel = next(r for r in rp["items"] if r["rel_no"] == "REL-01")
    assert rel["biz_key"] == "SMP-DRAFT"
    assert rel["page_state"] == "draft_lock" and rel["advanceable"] is False
    assert rel["reject_reason"].startswith("草稿签")
    # 缺链盖章行也显草稿锁，不得点亮可推进
    new = c.post("/api/releases", json={"rel_no": "REL-ORPHAN", "rpt_no": "RPT-XX",
                                        "signer": "值班员", "seal": "未签", "status": "草稿"})
    assert new.status_code == 200
    rp2 = c.get("/api/releases/page").get_json()
    orphan = next(r for r in rp2["items"] if r["rel_no"] == "REL-ORPHAN")
    assert orphan["page_state"] == "draft_lock" and orphan["biz_key"] == ""


def test_api_cannot_create_or_write_verified_directly(tmp_path, monkeypatch):
    app = _isolated(tmp_path, monkeypatch, "test_api_cannot_create_or_write_verified_directly")
    c = app.test_client()
    _login(c)
    # 新建入库直接标已验 → 拒
    r = c.post("/api/samples", json={"sample_tag": "SMP-NEW", "blob_kind": "原始流",
                                     "size_bytes": 8, "fixture_path": "/x", "status": "正式"})
    assert r.status_code == 400 and "切流" in r.get_json()["error"]
    # 单点直写升验 → 拒
    sids = {i["sample_tag"]: i["id"] for i in c.get("/api/samples").get_json()["items"]}
    r2 = c.post(f"/api/samples/{sids['SMP-DRAFT']}/status", json={"status": "正式"})
    assert r2.status_code == 400 and "切流" in r2.get_json()["error"]
    # 盖章行新建即已签发 → 拒（影子不得冒充正式）
    r3 = c.post("/api/releases", json={"rel_no": "REL-Z", "rpt_no": "RPT-01",
                                       "signer": "值班员", "seal": "已签", "status": "已签发"})
    assert r3.status_code == 400 and "影子" in r3.get_json()["error"]


def test_api_hotfix_endpoint_clears_false_green(tmp_path, monkeypatch):
    app = _isolated(tmp_path, monkeypatch, "test_api_hotfix_endpoint_clears_false_green")
    c = app.test_client()
    _login(c)
    hf = c.post("/api/verify/hotfix", json={})
    assert hf.status_code == 200 and hf.get_json()["ok"]
    rec = c.get("/api/verify/reconcile").get_json()
    issues = {i["issue"] for i in rec["issues"]}
    assert "shadow_pretends_official" not in issues
    assert "stamp_landed_while_draft" not in issues
    # 热修后草稿键仍草稿（不刷绿）
    page = c.get("/api/samples/page").get_json()
    row = next(s for s in page["states"] if s["key"] == "SMP-DRAFT")
    assert row["page_state"] == "draft_lock"
    assert page["hotfix"]["applied"] is True


def test_api_observer_cannot_write(tmp_path, monkeypatch):
    app = _isolated(tmp_path, monkeypatch, "test_api_observer_cannot_write")
    c = app.test_client()
    _login(c, "observer")
    for ep, body in (
        ("/api/verify/stamp", {"key": "SMP-DRAFT"}),
        ("/api/verify/cutover", {"keys": ["SMP-DRAFT"]}),
        ("/api/verify/hotfix", {}),
    ):
        r = c.post(ep, json=body)
        assert r.status_code == 403, ep


def test_gate_snapshot_and_board_surface_lock(tmp_path, monkeypatch):
    app = _isolated(tmp_path, monkeypatch, "test_gate_snapshot_and_board_surface_lock")
    c = app.test_client()
    _login(c)
    tri = c.get("/api/gate/triage").get_json()
    kinds = {i["kind"] for i in tri["items"]}
    assert "草稿锁" in kinds
    assert "热修指示" in kinds
    board = c.get("/api/gate/board").get_json()
    assert board["chain"].startswith("样本入库")
