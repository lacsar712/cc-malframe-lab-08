/* 畸形字节流台 · 样本入库 */
(function () {
  const api = "/api/samples";
  const title = "样本入库";

  function badgeFor(row) {
    // 草稿徽与已验徽禁并写：只渲染现行页态择一的那一枚
    if (row.page_state === "verified") return '<span class="chip verified">已验</span>';
    return '<span class="chip draft">草稿锁</span>';
  }
  function rejectFor(row) {
    if (row.page_state === "verified") return '<span class="chip ok">可推进</span>';
    return '<span class="chip reject">' + (row.reject_reason || "冒盖拒因") + "</span>";
  }

  function renderRows(page) {
    const el = document.getElementById("data-table");
    const rows = page.items || [];
    if (!rows.length) { el.innerHTML = '<p class="muted">暂无数据</p>'; return; }
    const keys = ["id", "sample_tag", "status", "page_state", "advanceable", "reject_reason"];
    el.innerHTML = "<table><thead><tr>" +
      ["id", "样本标号", "status", "现行页态", "盖章回执", "可推进?"].map((k) => "<th>" + k + "</th>").join("") +
      "</tr></thead><tbody>" + rows.map((r) => {
        const st = String(r.status || "");
        return "<tr>" +
          "<td>" + (r.id ?? "") + "</td>" +
          "<td>" + (r.sample_tag ?? "") + "</td>" +
          "<td>" + MF.chipForStatus(st) + "</td>" +
          "<td>" + badgeFor(r) + "</td>" +
          "<td>" + (r.stamp_receipt ? '<span class="chip warn">回执已落</span>' : '<span class="chip">无</span>') + "</td>" +
          "<td>" + (r.advanceable ? '<span class="chip ok">可推进</span>' : '<span class="chip reject">' + (r.reject_reason || "拒因") + "</span>") + "</td>" +
          "</tr>";
      }).join("") + "</tbody></table>";
    void keys;
  }

  function renderFaces(page) {
    const grid = document.getElementById("face-grid");
    const states = page.states || [];
    grid.innerHTML = states.map((s) => {
      const f = s.faces || {};
      const inbound = f.inbound || {};
      const stamp = f.stamp || {};
      const policy = f.policy || {};
      const chip = (p) => p === "verified" ? '<span class="chip verified">已验</span>' : '<span class="chip draft">草稿锁</span>';
      return '<div class="face-box">' +
        "<h3>" + s.key + "</h3>" +
        '<div class="badge-row">' + chip(inbound.label) + (s.shadow ? '<span class="chip reject">影子签</span>' : "") + "</div>" +
        "<div><b>入库主档</b> · status=" + (inbound.status || "") + " " + chip(inbound.label) + "</div>" +
        "<div><b>盖章边</b> · 行=" + (stamp.rows ?? 0) + " 正式=" + (stamp.official ?? 0) + " 影子=" + (stamp.shadow ?? 0) + " " + chip(stamp.label) + "</div>" +
        "<div><b>验章策略边</b> · " + chip(policy.label) + " " +
        (policy.advanceable ? '<span class="chip ok">可推进</span>' : '<span class="chip reject">' + (policy.reject_reason || "拒因") + "</span>") +
        "</div>" +
        "</div>";
    }).join("") || '<p class="muted">无业务键</p>';
  }

  function renderReconcile(page) {
    const sum = document.getElementById("reconcile-summary");
    const rec = page.reconcile || {};
    const s = rec.summary || {};
    const ok = !!rec.pass;
    document.getElementById("draft-lock-panel").classList.toggle("ok", ok);
    sum.innerHTML = (ok
      ? '<span class="chip ok">账实一致</span>'
      : '<span class="chip warn">账实撕裂</span>') +
      ' 键=' + (s.keys ?? 0) + ' 一致=' + (s.consistent ?? 0) + ' 问题=' + (s.issues ?? 0) +
      ' 影子=' + (s.shadow ?? 0) + ' 盖章=' + (s.official_stamped ?? 0);
    const el = document.getElementById("reconcile-table");
    const issues = rec.issues || [];
    if (!issues.length) { el.innerHTML = '<p class="muted">无对账问题（三面页态齐套）</p>'; return; }
    el.innerHTML = "<table><thead><tr><th>业务键</th><th>问题</th><th>说明</th></tr></thead><tbody>" +
      issues.map((i) => "<tr><td>" + (i.key || "") + "</td><td>" + '<span class="chip warn">' + i.issue + "</span>" + "</td><td>" + (i.detail || "") + "</td></tr>").join("") +
      "</tbody></table>";
  }

  function renderHotfix(page) {
    document.getElementById("hotfix-indicator").innerHTML =
      "热修指示：" + MF.hotfixChip(page.hotfix) +
      ' <span class="muted">' + (page.hotfix && page.hotfix.updated_at ? page.hotfix.updated_at : "") + "</span>";
    if (page.lock_reason) document.getElementById("lock-reason").textContent = page.lock_reason;
  }

  async function refresh() {
    const page = await MF.get(api + "/page");
    renderRows(page);
    renderFaces(page);
    renderReconcile(page);
    renderHotfix(page);
    const sum = await MF.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
  }

  function bind() {
    MF.wireChrome();
    document.getElementById("btn-refresh").onclick = () => refresh().catch((e) => MF.flash(e, true));
    document.getElementById("btn-hotfix").onclick = async () => {
      try {
        const res = await MF.post("/api/verify/hotfix", {});
        MF.flash("热修已应用 " + (res.value || "") + "（不停服）", false);
        await refresh();
      } catch (ex) { MF.flash(ex, true); }
    };
    document.getElementById("btn-stamp").onclick = async () => {
      try {
        const key = document.getElementById("stamp-key").value.trim() || document.getElementById("cross-ref").value.trim();
        const res = await MF.post("/api/verify/stamp", { key });
        MF.flash("盖章成功：" + key + "（串行落账）", false);
        await refresh();
        void res;
      } catch (ex) { MF.flash(ex, true); }
    };
    document.getElementById("btn-cutover").onclick = async () => {
      try {
        const key = document.getElementById("cutover-key").value.trim() || document.getElementById("cross-ref").value.trim();
        const res = await MF.post("/api/verify/cutover", { keys: [key] });
        MF.flash(res.ok ? ("切流完成：" + key) : ("切流预检未过，已整体回滚：" + JSON.stringify(res.preflight)), !res.ok);
        await refresh();
      } catch (ex) { MF.flash(ex, true); }
    };
    document.getElementById("action-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(e.target);
        const body = {};
        fd.forEach((v, k) => { body[k] = v; });
        await MF.post(api, body);
        MF.flash(title + "已写入", false);
        e.target.reset();
        await refresh();
      } catch (ex) { MF.flash(ex, true); }
    };
    document.getElementById("btn-cross").onclick = async () => {
      try {
        const ref = document.getElementById("cross-ref").value.trim();
        const out = await MF.get("/api/gate/snapshot?ref=" + encodeURIComponent(ref));
        document.getElementById("cross-out").textContent = JSON.stringify(out, null, 2);
        MF.renderReadiness(document.getElementById("readiness-box"), out.readiness);
      } catch (ex) { MF.flash(ex, true); }
    };

  }
  function start() {
    bind();
    setTimeout(async () => {
      try { await MF.boot(title); await refresh(); }
      catch (e) { MF.flash(e, true); }
    }, 50);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
