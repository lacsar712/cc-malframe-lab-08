/* 畸形字节流台 · 对抗报告（对抗策略卡片） */
(function () {
  const api = "/api/reports";
  const title = "对抗报告";

  function chip(p) {
    return p === "verified" ? '<span class="chip verified">已验</span>' : '<span class="chip draft">草稿锁</span>';
  }

  function renderRows(page, rows) {
    const el = document.getElementById("data-table");
    if (!rows.length) { el.innerHTML = '<p class="muted">暂无数据</p>'; return; }
    el.innerHTML = "<table><thead><tr>" +
      ["id", "报告单号", "status", "现行页态", "可推进?"].map((k) => "<th>" + k + "</th>").join("") +
      "</tr></thead><tbody>" + rows.map((r) => {
        const st = String(r.status || "");
        const draft = MF.isDraft(st);
        return "<tr>" +
          "<td>" + (r.id ?? "") + "</td>" +
          "<td>" + (r.rpt_no ?? "") + "</td>" +
          "<td>" + MF.chipForStatus(st) + "</td>" +
          "<td>" + (draft ? '<span class="chip draft">草稿锁</span>' : '<span class="chip verified">已验</span>') + "</td>" +
          "<td>" + (draft
            ? '<span class="chip reject">冒盖拒因·草稿签不得冒充已验</span>'
            : '<span class="chip ok">可推进</span>') + "</td>" +
          "</tr>";
      }).join("") + "</tbody></table>";
    void page;
  }

  function renderFaces(page) {
    const grid = document.getElementById("policy-face-grid");
    const states = page.states || [];
    grid.innerHTML = states.map((s) => {
      const f = s.faces || {};
      const inbound = f.inbound || {};
      const stamp = f.stamp || {};
      const policy = f.policy || {};
      return '<div class="face-box">' +
        "<h3>" + s.key + "</h3>" +
        '<div class="badge-row">' + chip(inbound.label) + (s.shadow ? '<span class="chip reject">影子签冒已验</span>' : "") + "</div>" +
        "<div><b>入库主档</b> · status=" + (inbound.status || "") + "</div>" +
        "<div><b>盖章边</b> · 行=" + (stamp.rows ?? 0) + " 正式=" + (stamp.official ?? 0) + " 影子=" + (stamp.shadow ?? 0) + "</div>" +
        "<div><b>验章策略边</b> · " + (policy.advanceable ? '<span class="chip ok">可推进</span>' : '<span class="chip reject">' + (policy.reject_reason || "拒因") + "</span>") + "</div>" +
        "</div>";
    }).join("") || '<p class="muted">无业务键</p>';
  }

  function renderReconcile(page) {
    const rec = page.reconcile || {};
    document.getElementById("policy-lock-panel").classList.toggle("ok", !!rec.pass);
    const s = rec.summary || {};
    document.getElementById("policy-reconcile-summary").innerHTML = (rec.pass
      ? '<span class="chip ok">账实一致</span>'
      : '<span class="chip warn">账实撕裂</span>') +
      ' 键=' + (s.keys ?? 0) + ' 一致=' + (s.consistent ?? 0) + ' 问题=' + (s.issues ?? 0) +
      ' 影子=' + (s.shadow ?? 0) + ' 盖章=' + (s.official_stamped ?? 0);
    const el = document.getElementById("policy-reconcile-table");
    const issues = rec.issues || [];
    if (!issues.length) { el.innerHTML = '<p class="muted">无对账问题（三面页态齐套）</p>'; return; }
    el.innerHTML = "<table><thead><tr><th>业务键</th><th>问题</th><th>说明</th></tr></thead><tbody>" +
      issues.map((i) => "<tr><td>" + (i.key || "") + "</td><td>" + '<span class="chip warn">' + i.issue + "</span>" + "</td><td>" + (i.detail || "") + "</td></tr>").join("") +
      "</tbody></table>";
  }

  function renderHotfix(page) {
    document.getElementById("policy-hotfix-indicator").innerHTML =
      "热修指示：" + MF.hotfixChip(page.hotfix);
    if (page.lock_reason) document.getElementById("policy-lock-reason").textContent = page.lock_reason;
  }

  async function refresh() {
    const rows = await MF.get(api);
    const page = await MF.get("/api/samples/page");
    renderRows(page, rows.items || []);
    renderFaces(page);
    renderReconcile(page);
    renderHotfix(page);
    const sum = await MF.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
  }

  function bind() {
    MF.wireChrome();
    document.getElementById("btn-refresh").onclick = () => refresh().catch((e) => MF.flash(e, true));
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
