const $ = (s) => document.querySelector(s),
  $$ = (s) => [...document.querySelectorAll(s)];
const S = {
  token: sessionStorage.getItem("ys_token") || "",
  user: JSON.parse(sessionStorage.getItem("ys_user") || "null"),
  page: "overview",
  dashboard: null,
  agents: [],
  calls: [],
  callsPage: 1,
  callsPageSize: 10,
  phrasePage: 1,
  auditPage: 1,
  auditRows: [],
  auditTotal: 0,
  search: "",
  qcFilter: null,
  health: null,
  integrationActivationReport: null,
  uploadLimitEnabled: true,
  uploadMaxFiles: 3,
  phrases: null,
  phrasesLoaded: false,
  chatUsers: [],
  chatGroups: [],
  chatWith: "",
  chatType: "direct",
  chatGroupId: null,
  chatGroupName: "",
  chatMessages: [],
  chatQuery: "",
  chatUnread: 0,
};
const labels = {
  home: ["Ana Sayfa", "VY SPEECH AI çağrı merkezi analiz platformu."],
  overview: [
    "Genel Bakış",
    "Çağrı merkezinizin bugünkü performansına genel bakış.",
  ],
  agents: [
    "Agent Yönetimi",
    "Ekibinizi, performanslarını ve görüşme geçmişlerini yönetin.",
  ],
  agentProfile: [
    "Agent Profili",
    "Agent performansı ve geçmiş görüşme analizleri.",
  ],
  recordings: [
    "Ses Kayıtları",
    "Görüşmeleri yükleyin, dinleyin ve analiz sürecini takip edin.",
  ],
  analyses: [
    "AI Analizleri",
    "AI'nın satış, QC ve kalite sonuçlarını görüntüleyin.",
  ],
  phrases: [
    "Yasaklı İfadeler",
    "Satış ve iletişim kurallarınız için kontrol listesini yönetin.",
  ],
  reports: [
    "Satış Raporları",
    "Görüşme sonuçlarını ve ekip performansını raporlayın.",
  ],
  quality: [
    "QC Kararları",
    "AI'nın otomatik onay, ret ve belirsiz sonuçları.",
  ],
  chat: ["Sohbet", "Kullanıcı adına göre ara ve özel mesaj gönder."],
  integrations: [
    "Entegrasyonlar",
    "AI sağlayıcınızı ve veri aktarım kanallarınızı yapılandırın.",
  ],
  users: [
    "Kullanıcı ve Yetki",
    "Yönetici ve analist hesaplarını yönetin.",
  ],
  settings: ["Sistem Ayarları", "Oturum ve veri yönetimi ayarları."],
};
const iconPaths = {
  overview: '<path d="M3 3v18h18"/><path d="m7 14 4-4 4 4 6-7"/><path d="M17 7h4v4"/>',
  agents: '<path d="M16 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="10" cy="7" r="4"/><path d="M20 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75"/>',
  recordings: '<path d="M2 10v4m4-8v12m4-15v18m4-14v10m4-12v14m4-10v4"/>',
  ai: '<path d="m12 3 1.9 5.8L20 11l-6.1 2.2L12 19l-1.9-5.8L4 11l6.1-2.2L12 3Z"/><path d="m19 14 1.2 2.8L23 18l-2.8 1.2L19 22l-1.2-2.8L15 18l2.8-1.2L19 14Z"/>',
  phrases: '<path d="M21 11.5a8.4 8.4 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.4 8.4 0 0 1-3.8-.9L3 21l1.9-5.7a8.4 8.4 0 0 1-.9-3.8A8.5 8.5 0 0 1 8.7 3.9a8.4 8.4 0 0 1 3.8-.9h.5a8.5 8.5 0 0 1 8 8v.5Z"/><path d="m9 9 6 6m0-6-6 6"/>',
  reports: '<path d="M4 20v-6m5 6V8m5 12V4m5 16v-9"/>',
  quality: '<path d="M12 22s8-4 8-11V5l-8-3-8 3v6c0 7 8 11 8 11Z"/><path d="m9 12 2 2 4-4"/>',
  chat: '<path d="M21 11.5a8.5 8.5 0 0 1-8.5 8.5 8.4 8.4 0 0 1-4-.99L3 21l1.99-5.5A8.4 8.4 0 0 1 4 11.5 8.5 8.5 0 1 1 21 11.5Z"/><path d="M8 11h8m-8 4h5"/>',
  integrations: '<circle cx="6" cy="5" r="2"/><circle cx="18" cy="19" r="2"/><circle cx="6" cy="19" r="2"/><path d="M6 7v10m0-5h7a5 5 0 0 0 5-5V5"/><path d="M16 5h2v2"/>',
  users: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0M19 8v6m-3-3h6"/>',
  settings: '<path d="M4 6h16M4 12h16M4 18h16"/><circle cx="9" cy="6" r="2"/><circle cx="15" cy="12" r="2"/><circle cx="8" cy="18" r="2"/>',
};
document.querySelectorAll(".ico[data-icon]").forEach((node) => {
  node.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${iconPaths[node.dataset.icon] || ""}</svg>`;
});
const esc = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
function auth() {
  return { Authorization: "Bearer " + S.token };
}
async function api(path, opts = {}) {
  let r = await fetch("/api" + path, {
    ...opts,
    headers: { ...auth(), ...(opts.headers || {}) },
  });
  let data;
  try {
    data = await r.json();
  } catch {
    data = {};
  }
  if (r.status === 401) {
    showLogin();
    throw Error(data.detail || "Oturum sona erdi");
  }
  if (!r.ok) throw Error(data.detail || "İşlem başarısız");
  return data;
}
function showLogin() {
  S.token = "";
  sessionStorage.removeItem("ys_token");
  $("#floatingChatRoot")?.classList.add("hidden");
  $("#login").classList.remove("hidden");
}
function avatarKey() {
  return `vy_profile_photo_${S.user?.username || "guest"}`;
}
const defaultUserIcon = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="8" r="3.5"/><path d="M4.5 20a7.5 7.5 0 0 1 15 0"/></svg>';
function updateAvatarDisplay() {
  let photo = "";
  try { photo = localStorage.getItem(avatarKey()) || ""; } catch {}
  [$("#topAvatar"), $("#sidebarAvatar")].filter(Boolean).forEach((avatar) => {
    avatar.innerHTML = photo ? `<img src="${photo}" alt="Profil fotoğrafı" />` : defaultUserIcon;
    avatar.classList.toggle("has-photo", Boolean(photo));
  });
  $("#avatarRemoveAction")?.classList.toggle("hidden", !photo);
}
function installProfilePhoto(file) {
  if (!file) return;
  if (!/^image\/(png|jpeg|webp)$/.test(file.type)) { toast("PNG, JPG veya WEBP fotoğraf seçin."); return; }
  if (file.size > 8 * 1024 * 1024) { toast("Fotoğraf en fazla 8 MB olabilir."); return; }
  const objectUrl = URL.createObjectURL(file), image = new Image();
  image.onload = () => {
    try {
      const side = Math.min(image.naturalWidth, image.naturalHeight);
      const canvas = document.createElement("canvas"); canvas.width = 192; canvas.height = 192;
      const context = canvas.getContext("2d");
      context.drawImage(image, (image.naturalWidth - side) / 2, (image.naturalHeight - side) / 2, side, side, 0, 0, 192, 192);
      localStorage.setItem(avatarKey(), canvas.toDataURL("image/jpeg", .84));
      updateAvatarDisplay(); toast("Profil fotoğrafı kaydedildi.");
    } catch { toast("Fotoğraf kaydedilemedi. Daha küçük bir görsel deneyin."); }
    URL.revokeObjectURL(objectUrl);
  };
  image.onerror = () => { URL.revokeObjectURL(objectUrl); toast("Fotoğraf okunamadı."); };
  image.src = objectUrl;
}
function applyRole() {
  let role = S.user?.role || "admin";
  let name = role === "master" ? "Master" : role === "admin" ? "Yönetici" : role === "analyst" ? "Analist" : "Kalite kontrol";
  $(".user-info small").textContent = name;
  updateAvatarDisplay();
  $("#floatingChatRoot")?.classList.remove("hidden");
  const isAdmin = role === "admin" || role === "master";
  const isMaster = role === "master";
  const isAnalyst = role === "analyst";
  $("#managementCaption")?.classList.toggle("hidden", !isMaster);
  $("#managementNav")?.classList.toggle("hidden", !isMaster);
  // Analysts can work with recordings and their results, but cannot manage
  // agents, forbidden phrases, or sales reports from the sidebar.
  ["agents", "phrases", "reports"].forEach((page) => {
    document.querySelectorAll(`.nav-item[data-page="${page}"]`).forEach((item) => {
      item.classList.toggle("hidden", isAnalyst);
      item.setAttribute("aria-hidden", String(isAnalyst));
    });
  });
  $("#aiNotice")?.classList.toggle("hidden", !isAdmin || S.health?.ai_configured === true);
  $("#notificationsButton")?.classList.toggle("hidden", !isAdmin);
}
function toast(msg) {
  let t = $("#toast");
  t.textContent = msg;
  t.classList.add("show");
  setTimeout(() => t.classList.remove("show"), 2800);
}
document.addEventListener("contextmenu", (event) => {
  event.preventDefault();
  toast("Merhaba, Admin kapatmıştır.");
});
function setPage(p) {
  if (S.user?.role === "analyst" && ["agents", "phrases", "reports", "agentProfile"].includes(p)) {
    toast("Bu bölüm Analist rolünde kullanılamaz.");
    p = "recordings";
  }
  if (S.user?.role !== "master" && ["integrations", "users", "settings"].includes(p)) {
    toast("Entegrasyonlar, kullanıcı yönetimi ve sistem ayarları yalnızca Master kullanıcısına açıktır.");
    p = "overview";
  }
  if (S.page !== p) S.callsPage = 1;
  S.page = p;
  if (p !== "quality") S.qcFilter = null;
  $("#mainContent").classList.toggle("home-mode", p === "home");
  $(".layout").classList.toggle("home-mode", p === "home");
  $$(".nav-item").forEach((a) =>
    a.classList.toggle("active", a.dataset.page === p),
  );
  $("#pageTitle").textContent = labels[p][0];
  $("#pageSubtitle").textContent = labels[p][1];
  $("#welcomeTitle").textContent =
    p === "overview" ? "Günaydın 👋" : labels[p][0];
  renderSafely();
}
function renderSafely() {
  try {
    render();
    return true;
  } catch (error) {
    console.error("Sayfa çizilemedi:", error);
    const body = $("#pageBody");
    if (body) {
      body.innerHTML = `<div class="panel"><div class="panel-title">Bu bölüm görüntülenemedi</div><p class="panel-sub">Sayfa verileri gösterilirken bir hata oluştu. Yeniden deneyin.</p><button type="button" class="secondary" id="retryPageRender">↻ Yeniden dene</button></div>`;
      $("#retryPageRender")?.addEventListener("click", () => {
        if (!renderSafely()) refresh();
      });
    }
    return false;
  }
}
async function refresh(renderPage = true) {
  const isAdmin = ["admin", "master"].includes(S.user?.role);
  const results = await Promise.allSettled([
    api("/dashboard"), api("/agents"), api("/calls"),
    isAdmin ? api("/calls/alerts") : Promise.resolve([]),
  ]);
  try {
    const [dashboardResult, agentsResult, callsResult, alertsResult] = results;
    if (dashboardResult.status === "fulfilled") {
      S.dashboard = dashboardResult.value;
      updateQcSummary(S.dashboard);
    }
    if (agentsResult.status === "fulfilled" && Array.isArray(agentsResult.value)) S.agents = agentsResult.value;
    if (callsResult.status === "fulfilled" && Array.isArray(callsResult.value)) S.calls = callsResult.value;
    $("#aiNotice")?.classList.toggle(
      "hidden",
      S.dashboard?.ai_configured === true || S.health?.ai_configured === true || !isAdmin,
    );
    if (alertsResult.status === "fulfilled") updateNotifications(alertsResult.value, isAdmin);
    let sel = $("#uploadAgent");
    if (sel) {
      let current = sel.value;
      sel.required = true;
      sel.innerHTML =
        '<option value="" disabled>Agent seçiniz</option>' +
        S.agents
          .filter((x) => x.active)
          .map(
            (x) =>
              `<option value="${x.id}">${esc(x.agent_code)} · ${esc(x.name)}</option>`,
          )
          .join("");
      sel.value = current;
    }
    if (renderPage) renderSafely();
    const failed = results.filter((result) => result.status === "rejected").length;
    if (failed) toast(`Panel açıldı; ${failed} veri isteği yenilenemedi. Tekrar Yenile'ye basabilirsiniz.`);
  } catch (e) {
    console.error("Panel yenilenemedi:", e);
    if (renderPage) renderSafely();
    if (S.token) toast("Panel yenilenirken bir sorun oluştu. Yeniden deneyin.");
  }
}
function readNotificationKeys() {
  try { return new Set(JSON.parse(localStorage.getItem("vy_read_notifications") || "[]")); }
  catch { return new Set(); }
}
function markNotificationRead(key) {
  const read = readNotificationKeys();
  read.add(key);
  try { localStorage.setItem("vy_read_notifications", JSON.stringify([...read])); } catch {}
}
function updateNotifications(issues, enabled = false) {
  const read = readNotificationKeys();
  const badge = $("#notificationBadge"), button = $("#notificationsButton"), panel = $("#notificationPanel");
  if (!badge || !button || !panel) return;
  button.classList.toggle("hidden", !enabled);
  if (!enabled) { badge.classList.add("hidden"); panel.classList.add("hidden"); return; }
  const issueKey = (c) => `${c.call_id}|${c.issue_type}`;
  const unreadCount = issues.filter((c) => !read.has(issueKey(c))).length;
  badge.textContent = unreadCount > 99 ? "99+" : String(unreadCount);
  badge.classList.toggle("hidden", unreadCount === 0);
  button.title = unreadCount ? `${unreadCount} okunmamış bildirim` : "Yeni okunmamış bildirim yok";
  panel.innerHTML = issues.length ? `<div class="notification-head"><b>AI uyarıları</b><span>${unreadCount} okunmamış · ${issues.length} toplam</span></div>${issues.slice(0, 8).map((c) => { const key = issueKey(c); const isRead = read.has(key); return `<button type="button" class="notification-item ${isRead ? "read" : "unread"}" title="${esc(c.detail || "")}" data-call-id="${esc(c.call_id)}" data-notification-key="${encodeURIComponent(key)}"><span class="notification-dot ${c.issue_type === "analysis_error" || c.issue_type === "translation_error" ? "error" : "uncertain"}"></span><span class="notification-copy"><b>${esc(c.issue_title)}</b><small>${esc(c.call_id)} · ${esc(c.agent_name || "Agent atanmamış")} · ${fmtDate(c.occurred_at)}</small></span><span class="notification-read-label">${isRead ? "Okundu" : "Yeni"}</span><span class="notification-arrow">›</span></button>`; }).join("")}${issues.length > 8 ? `<button type="button" class="notification-all" data-notification-all>Diğer ${issues.length - 8} bildirimi göster</button>` : ""}` : '<div class="notification-head"><b>AI uyarıları</b><span>0 okunmamış</span></div><div class="notification-empty">Yeni AI uyarısı yok.</div>';
  button.onclick = (e) => { e.stopPropagation(); panel.classList.toggle("hidden"); };
  panel.onclick = (e) => {
    const item = e.target.closest("[data-call-id]");
    if (item) {
      try { markNotificationRead(decodeURIComponent(item.dataset.notificationKey)); } catch {}
      panel.classList.add("hidden");
      refresh(false);
      openCall(item.dataset.callId);
      return;
    }
    if (e.target.closest("[data-notification-all]")) { panel.classList.add("hidden"); setPage("analyses"); }
  };
}
function updateQcSummary(d) {
  const root = $("#qcSummary");
  if (!root) return;
  const counts = d.qc_decisions || {};
  const items = [
    ["approved", "Onaylandı", "AI QC kararı"],
    ["rejected", "Onaylanmadı", "AI QC kararı"],
    ["uncertain", "Belirsiz", "Yeterli kanıt yok"],
  ];
  root.innerHTML = items.map(([key, label, hint]) =>
    `<button type="button" class="qc-summary-card ${key} ${S.page === "quality" && S.qcFilter === key ? "selected" : ""}" data-qc-filter="${key}" aria-label="${label}: ${counts[key] || 0} görüşme"><span class="qc-summary-label">QC · ${label}</span><span class="qc-summary-bottom"><b class="qc-summary-count">${counts[key] || 0}</b><span class="qc-summary-hint">${hint} · Görüşmeleri göster →</span></span></button>`,
  ).join("");
  root.hidden = false;
  root.querySelectorAll("[data-qc-filter]").forEach((button) => {
    button.onclick = () => {
      const filter = button.dataset.qcFilter;
      S.qcFilter = S.qcFilter === filter ? null : filter;
      setPage("quality");
      updateQcSummary(S.dashboard || d);
    };
  });
}
function stat(label, val, ico, color, foot = "") {
  return `<div class="stat-card"><div class="stat-top"><span class="stat-label">${label}</span><span class="stat-icon ${color}">${ico}</span></div><div class="stat-val ${val == null ? "na" : ""}">${val == null ? "—" : val}</div><div class="stat-foot">${foot}</div></div>`;
}
function chartSvg(data) {
  if (!data?.length)
    return '<div class="empty-chart">Görüşme verisi geldikçe grafik burada oluşacak.</div>';
  let max = Math.max(...data.map((x) => x.calls), 1),
    w = 600,
    h = 145,
    pts = data.map((x, i) => [
      40 + i * (520 / Math.max(data.length - 1, 1)),
      110 - (x.calls / max) * 87,
    ]);
  let line = pts.map((p, i) => `${i ? "L" : "M"} ${p[0]} ${p[1]}`).join(" "),
    area = `${line} L ${pts.at(-1)[0]} 116 L ${pts[0][0]} 116 Z`;
  return `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none"><defs><linearGradient id="areaFill" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="#5d7bf0" stop-opacity=".18"/><stop offset="1" stop-color="#5d7bf0" stop-opacity="0"/></linearGradient></defs>${[24, 53, 82, 111].map((y) => `<line class="gridline" x1="32" y1="${y}" x2="590" y2="${y}"/>`).join("")}<path class="area" d="${area}"/><path class="line" d="${line}"/>${pts.map((p, i) => `<circle class="dot" cx="${p[0]}" cy="${p[1]}" r="3"/><text class="chart-label" x="${p[0]}" y="137" text-anchor="middle">${esc(data[i].day.slice(5))}</text>`).join("")}</svg>`;
}
function dash() {
  let d = S.dashboard || {},
    sales = d.sales || {},
    qc = d.qc_decisions || {},
    rows = S.agents.slice(0, 5);
  let total = sales.successful + sales.failed + sales.uncertain;
  let pct = total ? Math.round((sales.successful / total) * 100) : 0;
  return `<div class="stats-grid">${stat("Toplam Agent", d.agents, "♙", "i-blue", "Aktif ekip")}${stat("Bugünkü görüşme", d.calls_today, "◉", "i-green", "Kayıt adedi")}${stat("Analiz edilen", d.calls_analyzed, "✳", "i-blue", "Gerçek sonuçlar")}${stat("Başarılı satış", sales.successful, "↗", "i-green", "AI kararı")}${stat("Başarısız satış", sales.failed, "↘", "i-red", "AI kararı")}${stat("Yasaklı ifade", d.violations, "⚑", "i-orange", "Tespit edilen")}${stat("Ortalama kalite", d.average_quality == null ? null : d.average_quality + " / 100", "◈", "i-blue", "AI puanı")}${stat("QC onaylandı", qc.approved || 0, "✓", "i-green", "AI kararı")}${stat("QC onaylanmadı", qc.rejected || 0, "×", "i-red", "AI kararı")}${stat("Belirsiz QC", qc.uncertain || 0, "?", "i-orange", "AI yeterli kanıt bulamadı")}</div>
<div class="grid-2"><div class="panel"><div class="panel-head"><div><div class="panel-title">Günlük görüşme hacmi</div><div class="panel-sub">Son 7 gün · Yüklenen çağrı kayıtları</div></div><span class="tag">SON 7 GÜN</span></div><div class="chart">${chartSvg(d.daily_calls)}</div></div><div class="panel"><div class="panel-head"><div><div class="panel-title">Satış sonuçları</div><div class="panel-sub">Tamamlanan AI analizlerinden</div></div><span class="tag">GENEL</span></div><div class="sales-content"><div class="donut"><svg viewBox="0 0 100 100"><circle class="base" cx="50" cy="50" r="39"/><circle class="value" cx="50" cy="50" r="39" stroke-dasharray="${pct * 2.45} 245"/></svg><div class="donut-center"><strong>${total ? pct + "%" : "—"}</strong><small>başarılı satış</small></div></div><div class="legend"><div class="legend-row"><i class="legend-dot dot-green"></i>Başarılı<b>${sales.successful || 0}</b></div><div class="legend-row"><i class="legend-dot dot-gray"></i>Başarısız<b>${sales.failed || 0}</b></div><div class="legend-row"><i class="legend-dot" style="background:#e6b456"></i>Belirsiz<b>${sales.uncertain || 0}</b></div></div></div></div></div>
<div class="lower-grid"><div class="panel table-panel"><div class="panel-head"><div><div class="panel-title">Agent performansı</div><div class="panel-sub">Görüşme hacmine göre öne çıkan agentlar</div></div><button class="cell-link" data-page="agents">Tümünü gör →</button></div><div class="table-wrap"><table><thead><tr><th>AGENT</th><th>GÖRÜŞME</th><th>ORT. KALİTE</th><th>SATIŞ</th></tr></thead><tbody>${rows.length ? rows.map((a) => `<tr><td><div class="agent-cell"><span class="agent-avatar">${initials(a.name)}</span>${esc(a.name)}</div></td><td>${a.calls || 0}</td><td>${a.avg_quality == null ? "—" : `<span class="score">${Math.round(a.avg_quality)}</span>`}</td><td>${a.sales || 0}</td></tr>`).join("") : '<tr><td colspan="4" class="empty-row"><b>Henüz agent kaydı yok</b>Agent eklediğinizde performans özeti burada görünür.</td></tr>'}</tbody></table></div></div>
<div class="panel table-panel"><div class="panel-head"><div><div class="panel-title">Son görüşmeler</div><div class="panel-sub">En son eklenen kayıtlar</div></div><button class="cell-link" data-page="recordings">Tümünü gör →</button></div><div class="table-wrap"><table><thead><tr><th>GÖRÜŞME ID</th><th>AGENT</th><th>DURUM</th><th>QC KARARI</th><th>TARİH</th></tr></thead><tbody>${S.calls.length ? S.calls.slice(0, 5).map(callRow).join("") : '<tr><td colspan="5" class="empty-row"><b>Henüz görüşme kaydı yok</b>Ses dosyası yükleyerek başlayın.</td></tr>'}</tbody></table></div></div></div>`;
}
function initials(n = "?") {
  return n
    .split(/\s+/)
    .map((x) => x[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();
}
function fmtDate(s) {
  if (!s) return "—";
  return new Intl.DateTimeFormat("tr-TR", {
    day: "2-digit",
    month: "short",
  }).format(new Date(s));
}
function status(s, analysis = {}) {
  const analysisFailed = Boolean(analysis?.analysis_error || analysis?.fatal_error);
  if (analysisFailed) return `<span class="status error-status" title="${esc(analysis.analysis_error || analysis.fatal_error)}">Analiz hatası</span>`;
  let names = {
    queued: "Bekliyor",
    processing: "Analiz ediliyor",
    completed: "Tamamlandı",
    error: "Hata oluştu",
    review_required: "Tamamlandı",
  };
  // QC review is a completed analysis state; the QC decision is shown in its
  // own column. Keep the processing status green like other completed calls.
  let klass = s === "processing" ? "processing" : s === "error" ? "error-status" : s === "review_required" ? "completed" : esc(s);
  return `<span class="status ${klass}">${names[s] || s}</span>`;
}
function qcStatus(decision, callStatus) {
  if (!decision) {
    if (callStatus === "queued" || callStatus === "processing")
      return `<span class="status qc-pending">Bekliyor</span>`;
    if (callStatus === "error" || callStatus === "review_required")
      return `<span class="status error-status">Analiz hatası</span>`;
    decision = "uncertain";
  }
  const labels = { approved: "Onaylandı", rejected: "Onaylanmadı", uncertain: "Belirsiz" };
  const state = ["approved", "rejected", "uncertain"].includes(decision) ? decision : "uncertain";
  return `<span class="status qc-${state}">${labels[state]}</span>`;
}
function callRow(c) {
  return `<tr><td><button class="cell-link call-open" data-id="${esc(c.call_id)}">${esc(c.call_id)}</button></td><td>${esc(c.agent_name || "—")}</td><td>${status(c.status, c.analysis)}</td><td>${qcStatus(c.analysis?.qc_decision, c.status)}</td><td>${fmtDate(c.occurred_at)}</td></tr>`;
}
function tableCalls(calls, analysis = false) {
  return `<div class="panel table-panel"><div class="table-wrap"><table><thead><tr><th>GÖRÜŞME ID</th><th>AGENT</th><th>TARİH</th><th>DİL</th><th>DURUM</th><th>QC KARARI</th>${analysis ? "" : "<th>DOSYA</th>"}<th></th></tr></thead><tbody>${
    calls.length
      ? calls
          .map((c) => {
            const qc = c.analysis?.qc_decision;
            const deleteAction = ["admin", "master"].includes(S.user?.role) && S.page === "recordings"
              ? ` <button class="cell-link call-delete" data-id="${esc(c.call_id)}" style="color:#c34f56">Sil</button>`
              : "";
            const importantControl = ["admin", "master"].includes(S.user?.role) && S.page === "recordings"
              ? `<label class="call-important-control" title="Önemli kayıt olarak işaretle"><input type="checkbox" class="call-important" data-id="${esc(c.call_id)}" ${c.important ? "checked" : ""} aria-label="${esc(c.call_id)} kaydını önemli olarak işaretle"><span aria-hidden="true">★</span></label>`
              : "";
            return `<tr class="${c.important ? "important-call-row" : ""}"><td><button class="cell-link call-open" data-id="${esc(c.call_id)}">${esc(c.call_id)}</button></td><td>${esc(c.agent_name || "—")}</td><td>${fmtDate(c.occurred_at)}</td><td>${esc(c.language || "de-DE")}</td><td>${status(c.status, c.analysis)}</td><td>${qcStatus(qc, c.status)}</td>${analysis ? "" : `<td>${esc(c.filename)}</td>`}<td><button class="cell-link call-open" data-id="${esc(c.call_id)}">Görüntüle</button>${deleteAction}${importantControl}</td></tr>`;
          })
          .join("")
      : `<tr><td colspan="${analysis ? 7 : 8}" class="empty-row"><b>Kayıt bulunamadı</b>Filtreyle eşleşen bir görüşme yok.</td></tr>`
  }</tbody></table></div></div>`;
}
function agentsPage() {
  const canManage = ["admin", "master"].includes(S.user?.role);
  return `<div class="panel"><div class="panel-head"><div><div class="panel-title">Agentlar <span class="tag">${S.agents.length} kayıt</span></div><div class="panel-sub">Agent bilgileri ve gerçek görüşme performansı</div></div>${canManage ? `<form id="agentForm" class="inline-form agent-form"><label class="id-toggle"><input id="manualAgentId" type="checkbox"> ID'yi kendim gireceğim</label><input name="agent_code" id="agentCodeInput" placeholder="Agent ID · otomatik" disabled><input name="name" placeholder="Ad soyad" required><button class="primary">＋ Ekle</button></form>` : ""}</div><div class="table-wrap"><table><thead><tr><th>AGENT</th><th>AGENT ID</th><th>GÖRÜŞME</th><th>SATIŞ</th><th>ORT. PUAN</th>${canManage ? "<th>DURUM</th><th>İŞLEM</th>" : ""}</tr></thead><tbody>${S.agents.length ? S.agents.map((a) => `<tr class="${a.active ? "" : "inactive-row"}"><td><div class="agent-cell"><span class="agent-avatar">${initials(a.name)}</span><button class="cell-link agent-open" data-id="${a.id}">${esc(a.name)}</button></div></td><td>${esc(a.agent_code)}</td><td>${a.calls || 0}</td><td>${a.sales || 0}</td><td>${a.avg_quality == null ? "—" : Math.round(a.avg_quality)}</td>${canManage ? `<td><span class="tag ${a.active ? "agent-active" : "agent-off"}">${a.active ? "Aktif" : "Devre dışı"}</span></td><td class="agent-actions"><button class="cell-link agent-toggle" data-id="${a.id}" data-active="${a.active ? "false" : "true"}">${a.active ? "Devre dışı bırak" : "Etkinleştir"}</button><button class="cell-link agent-hard-delete" data-id="${a.id}" data-name="${esc(a.name)}">Kalıcı sil</button></td>` : ""}</tr>`).join("") : `<tr><td colspan="${canManage ? 7 : 5}" class="empty-row"><b>Ekibinizi oluşturmaya başlayın</b>Agent ekleyin; ID otomatik oluşturulur veya kendiniz girebilirsiniz.</td></tr>`}</tbody></table></div></div>`;
}
function agentProfile(a) {
  const from = a.calls_count ? a.calls_offset + 1 : 0;
  const to = Math.min(a.calls_offset + a.calls_limit, a.calls_count);
  const pages = Math.max(1, Math.ceil(a.calls_count / a.calls_limit));
  const currentPage = Math.floor(a.calls_offset / a.calls_limit) + 1;
  return `<button class="secondary" id="backAgents">← Agent listesine dön</button><div class="page-head" style="margin-top:14px"><div><h1>${esc(a.name)}</h1><p>${esc(a.agent_code)} · ${a.active ? "Aktif" : "Devre dışı"}</p></div></div><div class="stats-grid">${stat("Toplam görüşme", a.calls_count, "◉", "i-blue", "Geçmiş kayıt")}${stat("Başarılı satış", a.successful_sales, "↗", "i-green", "AI sonucu")}${stat("Ortalama kalite", a.average_quality == null ? null : a.average_quality + " / 100", "◈", "i-blue", "AI puanı")}${stat("İhlal tespiti", a.violations, "⚑", "i-orange", "Kayıt analizlerinden")}</div>${tableCalls(a.calls, true)}<div class="calls-pagination"><span>${from}–${to} / ${a.calls_count} kayıt</span>${pages > 1 ? `<div><button class="agent-call-page secondary" data-offset="${Math.max(0, a.calls_offset - a.calls_limit)}" ${currentPage <= 1 ? "disabled" : ""}>← Önceki</button><span class="page-indicator">Sayfa ${currentPage} / ${pages}</span><button class="agent-call-page secondary" data-offset="${a.calls_offset + a.calls_limit}" ${currentPage >= pages ? "disabled" : ""}>Sonraki →</button></div>` : ""}</div>`;
}
function phrasesPage() {
  return `<div class="panel"><div class="panel-head"><div><div class="panel-title">Kontrol listesi</div><div class="panel-sub">AI ifade listesini konuşma bağlamıyla değerlendirir; tek başına kelime eşleşmesi ihlal sayılmaz.</div></div><div class="phrase-import-tools"><select id="phraseImportSeverity" aria-label="Dosyadan eklenecek ifadelerin önem derecesi"><option value="medium">Orta önem</option><option value="high">Yüksek önem</option><option value="low">Düşük önem</option><option value="critical">Kritik önem</option></select><input id="phraseImportFile" type="file" accept=".txt,text/plain" hidden><button type="button" id="phraseImportButton" class="secondary">↑ TXT dosyası yükle</button></div></div><p class="panel-sub" style="padding:0 16px">Dosyada her satıra bir kelime veya ifade yazın. Boş satırlar ve tekrarlar atlanır; en fazla 800 ifade, 1 MB.</p><form id="phraseForm" class="inline-form" style="padding:0 16px 16px"><input name="phrase" placeholder="Yasaklı kelime veya ifade" required style="flex:1"><input name="category" placeholder="Kategori" value="Yanıltıcı satış"><select name="severity"><option value="medium">Orta önem</option><option value="high">Yüksek önem</option><option value="low">Düşük önem</option><option value="critical">Kritik önem</option></select><button class="primary">＋ İfade ekle</button></form><div class="table-wrap"><table><thead><tr><th>İFADE</th><th>KATEGORİ</th><th>ÖNEM</th><th>DURUM</th><th></th></tr></thead><tbody id="phraseRows"><tr><td colspan="5" class="empty-row">Yükleniyor…</td></tr></tbody></table></div><div id="phrasePagination" class="calls-pagination"></div></div>`;
}
function renderPager(target, total, page, scope, onChange) {
  if (!target) return;
  const pages = Math.max(1, Math.ceil(total / 10));
  page = Math.min(page, pages);
  const from = total ? (page - 1) * 10 + 1 : 0;
  const to = Math.min(page * 10, total);
  target.innerHTML = `<span>${from}–${to} / ${total} kayıt</span>${total > 10 ? `<div><button class="list-page" data-scope="${scope}" data-step="-1" ${page <= 1 ? "disabled" : ""}>← Önceki</button><span class="page-indicator">Sayfa ${page} / ${pages}</span><button class="list-page" data-scope="${scope}" data-step="1" ${page >= pages ? "disabled" : ""}>Sonraki →</button></div>` : ""}`;
  target.querySelectorAll(".list-page").forEach((button) => button.addEventListener("click", () => onChange(page + Number(button.dataset.step))));
}
function renderPhraseRows() {
  const target = $("#phraseRows");
  if (!target) return;
  const phrases = S.phrases || [];
  const totalPages = Math.max(1, Math.ceil(phrases.length / 10));
  S.phrasePage = Math.min(S.phrasePage, totalPages);
  const start = (S.phrasePage - 1) * 10;
  const pagePhrases = phrases.slice(start, start + 10);
  target.innerHTML = phrases.length ? pagePhrases.map((x) => `<tr><td>${esc(x.phrase)}</td><td>${esc(x.category)}</td><td><span class="tag">${esc(x.severity)}</span></td><td>${x.active ? "Aktif" : "Kapalı"}</td><td><button class="cell-link phrase-toggle" data-id="${x.id}" data-active="${x.active ? "false" : "true"}">${x.active ? "Devre dışı bırak" : "Etkinleştir"}</button></td></tr>`).join("") : '<tr><td colspan="5" class="empty-row"><b>Liste henüz boş</b>İfade ekleyerek yönetici kontrol listenizi oluşturun.</td></tr>';
  renderPager($("#phrasePagination"), phrases.length, S.phrasePage, "phrases", (page) => { S.phrasePage = page; renderPhraseRows(); });
  $$(".phrase-toggle").forEach((button) => button.onclick = async () => {
    const active = button.dataset.active === "true";
    try {
      await api(`/forbidden-phrases/${button.dataset.id}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ active }) });
      S.phrases = S.phrases.map((phrase) => phrase.id === Number(button.dataset.id) ? { ...phrase, active: active ? 1 : 0 } : phrase);
      renderPhraseRows();
      toast(active ? "İfade etkinleştirildi" : "İfade devre dışı bırakıldı");
    } catch (e) { toast(e.message); }
  });
}
async function loadPhrases(force = false) {
  const target = $("#phraseRows");
  if (!force && S.phrasesLoaded) { renderPhraseRows(); return; }
  if (target) target.innerHTML = '<tr><td colspan="5" class="empty-row">Liste yükleniyor…</td></tr>';
  try {
    S.phrases = await api("/forbidden-phrases");
    S.phrasesLoaded = true;
    renderPhraseRows();
  } catch (e) {
    if (target) target.innerHTML = `<tr><td colspan="5" class="empty-row">${esc(e.message)} <button class="cell-link" id="phraseRetry">Tekrar dene</button></td></tr>`;
    $("#phraseRetry")?.addEventListener("click", () => loadPhrases(true));
  }
}
function integrations() {
  const eleven = !!S.health?.elevenlabs_configured;
  const assembly = !!S.health?.assemblyai_configured;
  const openai = !!S.health?.openai_review_configured;
  const xai = !!S.health?.xai_configured;
  const gemini = !!S.health?.gemini_configured;
  const openrouter = !!S.health?.openrouter_configured;
  const groq = !!S.health?.groq_configured;
  const claude = !!S.health?.anthropic_configured;
  const deepl = !!S.health?.deepl_configured;
  const speechmatics = !!S.health?.speechmatics_configured;
  const gladia = !!S.health?.gladia_configured;
  const ollama = !!S.health?.ollama_configured;
  const perplexityReview = !!S.health?.perplexity_review_configured;
  const rest = !!S.health?.rest_ingest_configured;
  const activate = (id, configured, keyPresent = configured) => S.user?.role === "master" ? `<button class="secondary" id="${id}" ${keyPresent ? "" : "disabled"}>Bağlantıyı test et ve etkinleştir</button>` : "";
  return `<div class="integration-grid">
    <div class="panel integration"><span class="stat-icon i-green">✦</span><h3>ElevenLabs Scribe</h3><p>Birincil Almanca ses tanıma; zaman damgaları ve konuşmacı ayrımı.</p><span class="tag">${eleven ? "Bağlı · Birincil transkripsiyon" : "VY_ELEVENLABS_API_KEY bekleniyor"}</span></div>
    <div class="panel integration"><span class="stat-icon i-blue">✳</span><h3>OpenAI · GPT-6.2 Astra</h3><p>QC/satış analizine ek olarak Almanca→Türkçe çeviri yedeği ve bağımsız çeviri kontrolü.</p><span class="tag">${openai ? "Etkin · kredi ve istek sınırı uygunsa kullanılır" : "Pasif veya kredi gerekli · bağlanınca çeviri yedeği/kontrolü"}</span>${activate("activateOpenAI", openai, !!S.health?.openai_key_present)}</div>
    <div class="panel integration"><span class="stat-icon i-green">✦</span><h3>xAI Grok · ${S.health?.xai_model || "grok-4.7"}</h3><p>QC/satış analizine ek olarak çeviri yedeği ve bağımsız Türkçe çeviri kontrolü.</p><span class="tag">${xai ? "Bağlantı doğrulandı · analiz ve çeviri için hazır" : S.health?.xai_test_status === "failed" ? "Bağlantı başarısız · xAI anahtarını kontrol edip test edin" : S.health?.xai_key_present ? "Anahtar bulundu · bağlantı testi bekliyor" : "VY_XAI_API_KEY bekleniyor"}</span>${activate("activateXAI", xai, !!S.health?.xai_key_present)}</div>
    <div class="panel integration"><span class="stat-icon i-blue">✦</span><h3>Google Gemini · ${S.health?.gemini_model || "gemini-3.8-flash"}</h3><p>QC/satış analizine ek olarak çeviri yedeği ve bağımsız Türkçe çeviri kontrolü. Ses transkripsiyonu yapmaz.</p><span class="tag">${gemini ? "Etkin · servis ve kota uygunsa kullanılır" : S.health?.gemini_test_status === "failed" ? "Önceki bağlantı başarısız · anahtarı yenileyip test edin" : S.health?.gemini_key_present ? "Anahtar bulundu · bağlantı testi bekliyor" : "VY_GEMINI_API_KEY bekleniyor"}</span>${activate("activateGemini", gemini, !!S.health?.gemini_key_present)}</div>
    <div class="panel integration"><span class="stat-icon i-blue">◈</span><h3>OpenRouter</h3><p>Etkin model erişimi ve yeterli kredi varsa çeviri yedeği ve bağımsız çeviri kontrolü.</p><span class="tag">${openrouter ? "Etkin · kredi/limit uygun olduğunda kullanılabilir" : "Pasif, kredi yetersiz veya bağlantı testi gerekli"}</span>${activate("activateOpenRouter", openrouter, !!S.health?.openrouter_key_present)}</div>
    <div class="panel integration"><span class="stat-icon i-green">✺</span><h3>Groq · GPT-OSS 120B</h3><p>Yedek görüşme analizi, çeviri yedeği ve bağımsız Türkçe çeviri kontrolü.</p><span class="tag">${groq ? "Etkin · servis ve kota uygunsa kullanılır" : "Pasif veya bağlantı başarısız · API erişimini test edin"}</span>${activate("activateGroq", groq, !!S.health?.groq_key_present)}</div>
    <div class="panel integration"><span class="stat-icon i-blue">✧</span><h3>Claude Opus 5.5</h3><p>Bağımsız QC/satış kararı ve Türkçe çeviri kontrolü; anlaşmazlıkta ana çeviri korunur.</p><span class="tag">${claude ? "Etkin · servis ve kota uygunsa kullanılır" : S.health?.anthropic_test_status === "failed" ? "Bağlantı başarısız · anahtarı kontrol edin" : "Pasif veya API anahtarı bekleniyor"}</span>${activate("activateClaude", claude, !!S.health?.anthropic_key_present)}</div>
    <div class="panel integration"><span class="stat-icon i-blue">⌕</span><h3>Perplexity · Kamu/yasal makam incelemesi</h3><p>Polis, mahkeme, avukat ve kamu görevlisi ifadeleri bağlamıyla ikinci kez incelenir. Eşleşen kısa cümleler kişisel bilgiler kısmen maskelenerek Perplexity API’ye gönderilir. QC kararı ve renkler değişmez; API kullanımı ücret oluşturabilir.</p><span class="tag">${perplexityReview ? `API anahtarı bulundu · ${esc(S.health?.perplexity_model || "perplexity/sonar")}` : "VY_PERPLEXITY_API_KEY bekleniyor · .env dosyasına ekleyin"}</span></div>
    <div class="panel integration"><span class="stat-icon i-orange">⇄</span><h3>AssemblyAI</h3><p>Bağımsız transkript karşılaştırması ve ElevenLabs başarısız olursa yedek transkripsiyon.</p><span class="tag">${assembly ? "Bağlı · Karşılaştırma ve yedek" : "VY_ASSEMBLYAI_API_KEY bekleniyor"}</span></div>
    <div class="panel integration"><span class="stat-icon i-green">文</span><h3>DeepL</h3><p>Almanca konuşma metninin birincil Türkçe çevirisi. Çok sayıda kısa parça tek istekte toplu çevrilir; etkin metin AI’ları ayrıca kontrol eder.</p><span class="tag">${deepl ? "Bağlı · Birincil toplu çeviri" : "VY_DEEPL_API_KEY bekleniyor"}</span></div>
    <div class="panel integration"><span class="stat-icon i-blue">S</span><h3>Speechmatics</h3><p>Kayıtlı Almanca görüşmeler için ek konuşma tanıma ve karşılaştırma sağlayıcısı.</p><span class="tag">${speechmatics ? "Etkin" : "VY_SPEECHMATICS_API_KEY bekleniyor · etkinleştirilmedi"}</span></div>
    <div class="panel integration"><span class="stat-icon i-green">G</span><h3>Gladia</h3><p>ElevenLabs ve AssemblyAI ikisi de başarısız olursa devreye giren ses tanıma yedeği.</p><span class="tag">${gladia ? "Bağlantı doğrulandı · yedek olarak etkin" : S.health?.gladia_test_status === "failed" ? "Bağlantı başarısız · Gladia anahtarını kontrol edin" : "VY_GLADIA_API_KEY bekleniyor"}</span>${activate("activateGladia", gladia, !!S.health?.gladia_key_present)}</div>
    <div class="panel integration"><span class="stat-icon i-orange">◉</span><h3>Ollama · Yerel</h3><p>Yerel model hazır olduğunda çeviri yedeği ve çeviri/QC kontrolü; Ollama sunucusu ve model bu bilgisayarda çalışır durumda olmalıdır.</p><span class="tag">${ollama ? "Etkin · yerel model kullanılır" : "Pasif veya yerel Ollama/model bekleniyor"}</span></div>
    <div class="panel integration"><span class="stat-icon i-green">↗</span><h3>REST API / Webhook</h3><p>Telefon sistemi kayıtları <code>/api/integrations/records</code> adresine aktarabilir. <code>X-VY-Ingest-Key</code> başlığı gerekir. <a href="/docs" target="_blank" rel="noopener">REST API belgelerini aç →</a></p><span class="tag">${rest ? "Anahtar ayarlı" : "VY_INGEST_API_KEY bekleniyor"}</span></div>
    <div class="panel integration"><span class="stat-icon i-orange">⇧</span><h3>SFTP aktarımı</h3><p>Harici sunucu bilgileri tanımlanınca eklenecek.</p><span class="tag">Henüz bağlı değil</span></div>
    </div><div class="panel" style="margin-top:13px"><div class="panel-title">AI görev dağılımı</div><p class="panel-sub" style="line-height:1.8"><b>Ses tanıma (STT):</b> ElevenLabs birincil; AssemblyAI yedek/karşılaştırma. Speechmatics ve Gladia yalnızca etkin, anahtarı geçerli ses tanıma sağlayıcılarıdır; ses API’leri metin çevirmeni değildir.<br><b>Almanca→Türkçe çeviri:</b> DeepL birincil ve toplu çevirmen. DeepL kullanılamazsa ayarlarda etkin ve bağlantısı çalışan metin modelleri (OpenAI, Grok, Gemini, OpenRouter, Groq, Claude veya yerel Ollama) yedek çeviri yapabilir.<br><b>Çeviri kontrolü:</b> Çeviri karşılaştırması açıksa etkin metin modelleri eşzamanlı ve bağımsız kontrol eder. Aynı düzeltmede uzlaşmazlarsa ana çeviri korunur; kritik vurgular ve korunan bilgiler değiştirilmez. Kredi, bağlantı veya servis hatası veren modeller atlanır; Master bağlantı testini yenileyince yeniden denenir.<br><b>QC/satış analizi:</b> Analiz yönlendirme ayarındaki seçili sağlayıcılarla yürütülür. Bir AI başarısızsa sonuç uydurulmaz; karar uyuşmazlığı belirsiz bırakılır. Hiçbir AI için sıfır hata garantisi yoktur.</p><div class="panel-title">REST API / Webhook</div><p class="panel-sub">Kayıt alım anahtarı sunucuda tutulur; <a href="/docs" target="_blank" rel="noopener">REST API belgelerini aç →</a></p><p class="panel-sub">Analiz kuyruğu: ${S.dashboard?.calls_queued || 0} · Belirsiz QC: ${S.dashboard?.qc_uncertain || 0}</p><div class="integration-bulk"><div><b>Tüm API’leri etkinleştir</b><p>Yapılandırılmış AI sağlayıcılarını test eder ve bağlantısı başarılı olanları açar. Mevcut görev yönlendirmesini değiştirmez. Bağlantı testleri ve sonraki API kullanımları sağlayıcı hesabında kota veya ücret oluşturabilir. Perplexity ve REST/Webhook gibi anahtar ile otomatik çalışan bağlantılarda ayrıca açma düğmesi yoktur.</p></div>${S.user?.role === "master" ? `<button type="button" class="primary" id="activateAllProviders">Tüm API’leri etkinleştir</button>` : ""}</div>${S.integrationActivationReport ? `<div class="integration-bulk-result"><b>Son toplu işlem</b><span>Etkin: ${S.integrationActivationReport.enabled.length} · Başarısız: ${S.integrationActivationReport.failed.length} · Anahtarı/bağlantısı olmayan: ${S.integrationActivationReport.skipped.length}</span>${S.integrationActivationReport.failed.length ? `<small>${S.integrationActivationReport.failed.map((item) => `${esc(item.label)}: ${esc(item.reason)}`).join("<br>")}</small>` : ""}${S.integrationActivationReport.skipped.length ? `<small>Atlanan: ${S.integrationActivationReport.skipped.map((item) => esc(item)).join(", ")}</small>` : ""}</div>` : ""}</div>`;
}
function usersPage() {
  if (S.user?.role !== "master") return `<div class="panel"><div class="panel-title">Bu bölüme yalnızca Master kullanıcısı erişebilir.</div></div>`;
  return `<div class="panel"><div class="panel-head"><div><div class="panel-title">Kullanıcı hesapları</div><div class="panel-sub">Master tüm bölümlere erişir. Yönetici yalnızca çalışma alanını kullanır. Parolalar güvenli biçimde saklanır.</div></div></div><form id="userForm" class="inline-form" autocomplete="off" style="padding:0 16px 16px"><input name="new_account_username" autocomplete="new-username" autocapitalize="none" spellcheck="false" placeholder="Kullanıcı adı" minlength="3" required readonly><div class="password-control compact"><input id="newUserPassword" name="new_account_password" type="password" autocomplete="new-password" placeholder="En az 12 karakter parola" minlength="12" required readonly><button type="button" id="toggleNewUserPassword" class="secondary password-toggle">Göster</button></div><select name="role"><option value="master">Master · Tam erişim</option><option value="admin">Yönetici · Çalışma alanı</option><option value="analyst">Analist</option><option value="reviewer">Kalite kontrol</option></select><button class="primary">＋ Kullanıcı ekle</button></form><div class="panel-title" style="padding:0 16px 9px">Master parolası</div><form id="adminPasswordForm" class="inline-form admin-password-form" style="padding:0 16px 16px"><input name="current_password" type="password" autocomplete="current-password" placeholder="Mevcut Master parolası" required><input name="new_password" type="password" autocomplete="new-password" placeholder="Yeni parola (en az 12 karakter)" minlength="12" maxlength="256" required><input name="confirm_password" type="password" autocomplete="new-password" placeholder="Yeni parolayı tekrar yazın" minlength="12" maxlength="256" required><button class="primary">Master parolasını değiştir</button></form><div class="table-wrap"><table><thead><tr><th>KULLANICI ADI</th><th>PAROLA</th><th>ROL</th><th>DURUM</th><th>EKLENME TARİHİ</th><th></th></tr></thead><tbody id="userRows"><tr><td colspan="6" class="empty-row">Yükleniyor…</td></tr></tbody></table></div></div>`;
}
async function loadUsers() {
  try {
    let users = await api("/users");
    $("#userRows").innerHTML = users
      .map(
        (u) =>
          `<tr><td>${esc(u.username)}</td><td><span class="user-password-value">••••••••</span> <button type="button" class="user-password-eye" data-id="${u.id ?? ""}" data-source="${u.created_at === "environment" ? "environment" : "user"}" aria-label="Parolayı göster" title="Parolayı göster"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/></svg></button></td><td>${u.role === "master" ? "Master" : u.role === "admin" ? "Yönetici" : u.role === "analyst" ? "Analist" : "Kalite kontrol"}</td><td>${u.active ? "Aktif" : "Kapalı"}</td><td>${u.created_at === "environment" ? "Ortam değişkeni" : fmtDate(u.created_at)}</td><td>${u.id ? `<button class="cell-link user-password-reset" data-id="${u.id}" data-name="${esc(u.username)}">Parolayı değiştir</button> <button class="cell-link user-toggle" data-id="${u.id}" data-name="${esc(u.username)}" data-active="${u.active ? "1" : "0"}">${u.active ? "Devre dışı bırak" : "Etkinleştir"}</button> <button class="cell-link user-delete" data-id="${u.id}" data-name="${esc(u.username)}">Sil</button>` : `<button class="cell-link env-admin-password-change">Master parolasını değiştir</button>`}</td></tr>`,
      )
      .join("");
    $$(".user-password-eye").forEach((el) => el.onclick = async () => {
      const value = el.closest("td").querySelector(".user-password-value");
      if (el.dataset.revealed === "1") {
        value.textContent = "••••••••";
        el.dataset.revealed = "0";
        el.setAttribute("aria-label", "Parolayı göster");
        el.title = "Parolayı göster";
        return;
      }
      try {
        const path = el.dataset.source === "environment" ? "/users/environment/password" : `/users/${el.dataset.id}/password`;
        const result = await api(path);
        value.textContent = result.password;
        el.dataset.revealed = "1";
        el.setAttribute("aria-label", "Parolayı gizle");
        el.title = "Parolayı gizle";
      } catch (e) { toast(e.message); }
    });
    $$(".env-admin-password-change").forEach((el) => el.onclick = () => {
      const field = $('[name="current_password"]');
      field?.scrollIntoView({ behavior: "smooth", block: "center" });
      field?.focus({ preventScroll: true });
    });
    $$(".user-password-reset").forEach((el) => el.onclick = async () => {
      const password = prompt(`${el.dataset.name} için yeni parola yazın (en az 12 karakter):`);
      if (password === null) return;
      if (password.length < 12 || password.length > 256) { toast("Parola 12–256 karakter arasında olmalı"); return; }
      try {
        await api(`/users/${el.dataset.id}/password`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ password }) });
        toast("Parola güncellendi. Kullanıcı yeniden giriş yapmalı.");
      } catch (e) { toast(e.message); }
    });
    $$(".user-toggle").forEach((el) => el.onclick = async () => {
      const active = el.dataset.active !== "1";
      const action = active ? "etkinleştirilsin" : "devre dışı bırakılsın";
      if (!confirm(`${el.dataset.name} hesabı ${action} mı?`)) return;
      el.disabled = true;
      try {
        await api(`/users/${el.dataset.id}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ active }) });
        await loadUsers();
        toast(active ? "Kullanıcı etkinleştirildi" : "Kullanıcı devre dışı bırakıldı");
      } catch (e) {
        el.disabled = false;
        toast(e.message);
      }
    });
    $$(".user-delete").forEach((el) => el.onclick = async () => {
      if (!confirm(`${el.dataset.name} hesabı kalıcı olarak silinsin mi? Bu işlem geri alınamaz.`)) return;
      el.disabled = true;
      try {
        await api(`/users/${el.dataset.id}/permanent`, { method: "DELETE" });
        await loadUsers();
        toast("Kullanıcı kalıcı olarak silindi");
      } catch (e) {
        el.disabled = false;
        toast(e.message);
      }
    });
  } catch (e) {
    $("#userRows").innerHTML =
      `<tr><td colspan="6" class="empty-row">${esc(e.message)}</td></tr>`;
  }
}
function settings() {
  let admin = S.user?.role === "master";
  return `<div class="panel"><div class="panel-head"><div><div class="panel-title">Ses kayıtları için saklama süresi</div><div class="panel-sub">0 gün seçilirse otomatik silme kapalı kalır. Süre dolunca ses ve analiz metadatası silinir, denetim kaydı korunur.</div></div></div>${admin ? `<form id="retentionForm" class="inline-form" style="padding-bottom:18px"><label>Saklama süresi (gün)<input name="retention_days" type="number" min="0" max="3650" value="0" required></label><button class="primary">Politikayı kaydet</button><span id="retentionState" class="panel-sub"></span></form><form id="uploadLimitForm" class="upload-limit-setting"><div><b>Toplu ses yükleme sınırı</b><span class="panel-sub">Açıkken kullanıcılar bir seferde en fazla 3 kayıt seçip yükleyebilir. Kapalıyken sınır kaldırılır.</span></div><label class="id-toggle"><input type="checkbox" name="limit_enabled"><span>3 kayıt sınırı açık</span></label><button class="secondary">Kaydet</button><span id="uploadLimitState" class="panel-sub"></span></form><form id="qcGuideForm" class="qc-guide-form"><label for="qcGuideText"><b>LOTTO QC Leitfaden (birebir metin)</b><span class="panel-sub">Metni buraya ekleyin. AI kayıttaki Agent konuşmasını bu metinle karşılaştırır. Metin yokken kontrol "Doğrulanamadı" kalır.</span></label><textarea id="qcGuideText" name="text" rows="8" maxlength="50000" placeholder="QC sırasında aynen okunması gereken Almanca metni buraya yapıştırın."></textarea><div class="qc-guide-actions"><button class="primary">QC Leitfaden kaydet</button><span id="qcGuideState" class="panel-sub"></span></div></form><form id="qualityWeightsForm" class="qc-guide-form"><div class="panel-title">Kalite kriteri ağırlıkları</div><div class="panel-sub">AI kriter başına 0–10 puan verir; toplam puan aşağıdaki yüzdelere göre hesaplanır. Toplam ağırlık 100 olmalı.</div><div class="weight-grid">${[["customer_communication","Müşteri iletişimi"],["speech_quality","Konuşma kalitesi"],["sales_approach","Satış yaklaşımı"],["product_explanation","Ürün açıklaması"],["compliance","Kurallara uyum"],["closing","Satışı sonuçlandırma"]].map(([key,label]) => `<label>${label} (%)<input name="${key}" type="number" min="0" max="100" required></label>`).join("")}</div><div class="qc-guide-actions"><button class="primary">Ağırlıkları kaydet</button><span id="qualityWeightsState" class="panel-sub"></span></div></form>` : `<p class="panel-sub">Saklama politikası, QC Leitfaden, puan ağırlıkları ve toplu yükleme sınırını yalnızca Master değiştirebilir.</p>`}<div class="panel-title">Yedekleme</div><p class="panel-sub">Veritabanı ve tüm ses dosyalarını tek bir ZIP dosyası olarak indirin. Yedek hassas görüşme verisi içerir; güvenli saklayın.</p>${admin ? `<button id="downloadBackup" class="secondary">↓ Veritabanı ve sesleri yedekle</button><span id="backupState" class="panel-sub" style="margin-left:10px"></span>` : ""}<div class="panel-title" style="margin-top:18px">Güvenlik ve veri yönetimi</div><p class="panel-sub" style="line-height:1.8">Giriş bilgileri sunucu ortam değişkenlerinden alınır. Oturum belirteçleri hash'lenerek tutulur. Ses dosyalarına oturum açmış kullanıcı erişebilir; erişim ve silme işlemleri denetim günlüğüne yazılır. Yükleme sırasında analiz için işleme yetkinizi onaylamanız istenir.</p>${admin ? `<div class="panel table-panel" style="margin-top:18px"><div class="panel-head"><div><div class="panel-title">Denetim günlüğü</div><div class="panel-sub">Kayıt görüntüleme, ses erişimi ve yönetim işlemleri</div></div><button id="auditRefresh" class="secondary">↻ Yenile</button></div><div class="table-wrap"><table><thead><tr><th>KULLANICI</th><th>İŞLEM</th><th>KAYNAK</th><th>TARİH</th></tr></thead><tbody id="auditRows"><tr><td colspan="4" class="empty-row">Yükleniyor…</td></tr></tbody></table></div><div id="auditPagination" class="calls-pagination"></div></div>` : ""}<button id="logoutSettings" class="secondary" style="margin-top:16px">Oturumu kapat</button></div>`;
}
async function loadDataSettings() {
  try {
    let d = await api("/settings/data"),
      f = $("#retentionForm");
    if (f) f.elements.retention_days.value = d.retention_days;
    $("#retentionState").textContent = d.auto_delete
      ? "Otomatik silme açık"
      : "Otomatik silme kapalı";
    const uploadPolicy = await api("/upload-policy");
    S.uploadLimitEnabled = !!uploadPolicy.limit_enabled;
    S.uploadMaxFiles = Number(uploadPolicy.max_files) || 3;
    const uploadForm = $("#uploadLimitForm");
    if (uploadForm) uploadForm.elements.limit_enabled.checked = S.uploadLimitEnabled;
    updateUploadLimitHint();
    let guideForm = $("#qcGuideForm");
    if (guideForm) {
      let guide = await api("/settings/qc-guideline");
      guideForm.elements.text.value = guide.text || "";
      $("#qcGuideState").textContent = guide.text ? `${guide.text.length} karakter kayıtlı` : "Henüz metin eklenmedi";
    }
    let weightsForm = $("#qualityWeightsForm");
    if (weightsForm) {
      const weights = await api("/settings/quality-weights");
      Object.entries(weights).forEach(([key, value]) => { weightsForm.elements[key].value = value; });
    }
  } catch (e) {
    toast(e.message);
  }
}
async function loadAudit() {
  let target = $("#auditRows");
  if (!target) return;
  try {
    const result = await api(`/audit?limit=10&offset=${(S.auditPage - 1) * 10}`);
    S.auditRows = result.items || [];
    S.auditTotal = result.total || 0;
    renderAuditRows();
  } catch (e) {
    target.innerHTML = `<tr><td colspan="4" class="empty-row">${esc(e.message)}</td></tr>`;
  }
}
function renderAuditRows() {
  const target = $("#auditRows");
  if (!target) return;
  const rows = S.auditRows || [];
  const pages = Math.max(1, Math.ceil(S.auditTotal / 10));
  S.auditPage = Math.min(S.auditPage, pages);
  target.innerHTML = rows.length
      ? rows
          .map(
            (r) =>
              `<tr><td>${esc(r.username)}</td><td>${esc(r.action)}</td><td>${esc(r.resource)}</td><td>${fmtDate(r.created_at)} ${new Date(r.created_at).toLocaleTimeString("tr-TR", { hour: "2-digit", minute: "2-digit" })}</td></tr>`,
          )
          .join("")
      : '<tr><td colspan="4" class="empty-row">Henüz denetim kaydı yok.</td></tr>';
  renderPager($("#auditPagination"), S.auditTotal, S.auditPage, "audit", (page) => { S.auditPage = page; loadAudit(); });
}
function report() {
  let a = S.dashboard || {};
  return `<div class="stats-grid">${stat("Toplam görüşme", a.calls_total || 0, "◉", "i-blue", "Tüm kayıtlar")}${stat("Başarılı satış", a.sales?.successful || 0, "↗", "i-green", "Analiz sonucu")}${stat("Başarısız satış", a.sales?.failed || 0, "↘", "i-red", "Analiz sonucu")}${stat("Belirsiz", a.sales?.uncertain || 0, "◈", "i-orange", "Analiz sonucu")}${stat("Harici satış sonucu", a.external_sales?.total || 0, "▣", "i-blue", "Doğrulanmış kayıt")}${stat("AI ile çelişen", a.external_sales?.conflict || 0, "!", "i-red", "Harici kaynakla")}</div><div class="panel"><div class="panel-head"><div><div class="panel-title">Görüşme raporu</div><div class="panel-sub">Dışa aktarımlar gerçek görüşme ve analiz sonuçlarını içerir.</div></div><div style="display:flex;gap:7px"><button class="primary export-link" data-format="csv">↓ CSV</button><button class="secondary export-link" data-format="xlsx">↓ Excel</button></div></div><div class="table-wrap"><table><thead><tr><th>AGENT</th><th>GÖRÜŞME</th><th>GÖRÜŞME HACMİ</th></tr></thead><tbody>${S.agents.length ? S.agents.map((x) => `<tr><td>${esc(x.name)}</td><td>${x.calls || 0}</td><td><div class="bar-row" style="margin:0;grid-template-columns:1fr 35px"><div class="bar-bg"><div class="bar-fill" style="width:${Math.min(100, Math.round((x.calls / Math.max(...S.agents.map((a) => a.calls || 0), 1)) * 100))}%"></div></div><b>${x.calls || 0}</b></div></td></tr>`).join("") : '<tr><td colspan="3" class="empty-row">Agent verisi geldikçe rapor oluşur.</td></tr>'}</tbody></table></div></div>`;
}
function detail(c) {
  let a = c.analysis || {};
  let seg = a.transcript || [];
  let violations = a.violations || [];
  let personNames = extractCallPersonNames(c, seg, a.speaker_roles || {});
  let roles = a.speaker_roles || {};
  let finalScore = a.quality_score;
  let finalSale = a.sales_outcome;
  let externalSale = a.external_sales;
  let salesVerification = a.sales_verification;
  let analysisFailed = Boolean(a.analysis_error || a.fatal_error);
  let finalQcDecision = analysisFailed ? null : a.qc_decision ?? "uncertain";
  let saleLabel = {
    successful: "Başarılı",
    failed: "Başarısız",
    uncertain: "Belirsiz",
  };
  let qcLabel = { approved: "Onaylandı", rejected: "Onaylanmadı", uncertain: "Belirsiz" };
  let salesVerificationHtml = externalSale ? `<div class="notice ${salesVerification === "conflict" ? "warning" : "success"}" style="margin-top:12px"><span class="notice-icon">${salesVerification === "matched" ? "✓" : "!"}</span><div><b>Harici satış kaydı: ${esc(saleLabel[externalSale.outcome] || externalSale.outcome)}</b><span>${salesVerification === "matched" ? "AI sonucu harici kayıtla eşleşiyor." : salesVerification === "conflict" ? "AI sonucu harici satış kaydıyla çelişiyor; satış raporunda ayrıca gösterilir." : "AI sonucu belirsiz; harici satış sonucu doğrulanmış kaynaktır."} ${externalSale.external_reference ? `Referans: ${esc(externalSale.external_reference)}` : ""}</span></div></div>` : "";
  let checkLabels = { qc_script_exact: "QC Leitfaden birebir okundu", relevant_questions: "QC soruları ve konuşma uygun", sales_promise_compliance: "Yanıltıcı ödeme vaadi yok", customer_data_match: "Müşteri bilgileri sistemle eşleşti", contract_customer_match: "Sözleşme doğru müşteriyle yapıldı", professional_behavior: "Küfür, alay veya uygunsuz davranış yok" };
  let qcChecks = Object.entries(a.qc_checks || {}).map(([key, value]) => `<div class="qc-check-row"><span>${esc(checkLabels[key] || key)}</span><span class="tag qc-${esc(value)}">${value === "pass" ? "Geçti" : value === "fail" ? "Başarısız" : "Doğrulanamadı"}</span></div>`).join("");
  let qcExternalHtml = (a.qc_external_pending || []).length ? `<div class="notice warning" style="margin-top:12px"><span class="notice-icon">!</span><div><b>Harici doğrulamalar bekliyor</b><span>${a.qc_external_pending.map(esc).join(" ")}</span></div></div>` : "";
  let providerLabel = { elevenlabs: "ElevenLabs Scribe", assemblyai: "AssemblyAI", speechmatics: "Speechmatics", gladia: "Gladia", ollama: "Ollama (yerel)", openai: "OpenAI", openrouter: "OpenRouter", groq: "Groq", anthropic: "Claude (Anthropic)", deepl: "DeepL" };
  let aiUsed = [];
  if (a.provider) aiUsed.push(`Ses metni: ${providerLabel[a.provider] || a.provider}${a.model ? ` · ${a.model}` : ""}`);
  if (a.compared && a.alternative_provider) aiUsed.push(`Bağımsız ses kontrolü: ${providerLabel[a.alternative_provider] || a.alternative_provider}`);
  if (a.analysis_provider) aiUsed.push(`Görüşme/QC analizi: ${a.analysis_provider}${a.analysis_model ? ` · ${a.analysis_model}` : ""}`);
  if (a.analysis_review?.provider) aiUsed.push(`Bağımsız QC kontrolü: ${providerLabel[a.analysis_review.provider.toLowerCase()] || a.analysis_review.provider} · ${a.analysis_review.status === "completed" ? "kararlar eşleşti" : a.analysis_review.status === "disagreement" ? "kararlar uyuşmadı" : a.analysis_review.status === "error" ? "kontrol hatası" : "bekliyor"}`);
  if (a.translation_model) aiUsed.push(`Türkçe çeviri: ${a.translation_model}`);
  if (a.translation_review?.provider) aiUsed.push(`Çeviri kontrolü: ${providerLabel[a.translation_review.provider.toLowerCase()] || a.translation_review.provider} · ${a.translation_review.status === "completed" || a.translation_review.status === "partial" ? "tamamlandı" : a.translation_review.status === "error" ? "hata" : "bekliyor"}`);
  let aiAttributionHtml = aiUsed.length ? `<div class="ai-used"><b>Bu kayıtta kullanılan AI</b><span>${aiUsed.map(esc).join(" · ")}</span></div>` : "";
  const authorityReview = ["admin", "master"].includes(S.user?.role) ? a.authority_review : null;
  const authorityCitations = (authorityReview?.citations || []).filter((item) => /^https?:\/\//i.test(String(item.url || "")));
  const authorityReviewHtml = authorityReview && authorityReview.status !== "not_applicable" ? `<div class="panel" style="margin-top:12px"><div class="panel-title">Perplexity · Kamu/yasal makam incelemesi</div><p class="panel-sub">${esc(authorityReview.status === "completed" ? authorityReview.summary : authorityReview.status === "waiting_for_key" ? "Eşleşen ifade bulundu. API anahtarı eklenince ikinci inceleme yapılacak." : `İnceleme tamamlanamadı: ${authorityReview.reason || "Bilinmeyen hata"}`)}</p>${(authorityReview.matches || []).map((match) => `<p class="panel-sub"><button class="cell-link seek" data-time="${Number(match.timestamp) || 0}" data-segment-id="${esc(match.segment_id || "")}">${fmtTime(match.timestamp)}</button> · ${esc(match.speaker || "")} · ${esc(match.text || "")}</p>`).join("")}${authorityCitations.length ? `<p class="panel-sub"><b>Kaynaklar:</b> ${authorityCitations.map((item) => `<a href="${esc(item.url)}" target="_blank" rel="noopener noreferrer">${esc(item.title || "Kaynak")}</a>`).join(" · ")}</p>` : ""}</div>` : "";
  let reviewReasons = [a.transcription_review?.reason, a.translation_review?.reason].filter(Boolean);
  let aiCreditError = reviewReasons.some((reason) => /HTTP\s*(402|429)|no credits remaining|insufficient_quota|billing_hard_limit|more credits|kredi\/limit hatas/i.test(String(reason)));
  let translatedReady = seg.some((segment) => Boolean(segment.translation_tr));
  let aiCreditNotice = aiCreditError ? `<div class="notice warning" style="margin:10px 0"><span class="notice-icon">!</span><div><b>AI çeviri kontrolü için kredi/limit yetersiz</b><span>${translatedReady ? `${esc(a.translation_model || "Ana çeviri")} hazır; ` : "Transkript kayıtlı; "}bağımsız AI kontrolü tamamlanamadı. Entegrasyonlar bölümünde ilgili sağlayıcının kredi ve bağlantı durumunu kontrol edin. Ana çeviri korunur.</span></div></div>` : "";
  let qcEvidence = (a.qc_check_evidence || []).map(x => `<p class="panel-sub"><button class="cell-link seek" data-time="${Number(x.timestamp) || 0}">${fmtTime(x.timestamp)}</button> · ${esc(checkLabels[x.check] || x.check)}: “${esc(x.phrase)}” — ${esc(x.explanation || "")}</p>`).join("");
  let consentLabels = { explicit: "Müşteri açıkça onayladı", refused: "Müşteri açıkça reddetti", unclear: "Müşteri cevabı belirsiz" };
  let consentEvidence = a.consent_evidence;
  let consentHtml = a.customer_consent ? `<p class="panel-sub"><b>Müşteri onayı:</b> ${esc(consentLabels[a.customer_consent] || "Belirsiz")}${consentEvidence ? ` · <button class="cell-link seek" data-time="${Number(seg.find(x => String(x.id) === String(consentEvidence.segment_id))?.start) || 0}">“${esc(consentEvidence.phrase)}”</button>` : ""}</p>` : "";
  let stornoReasons = (a.storno_reasons || []).map(x => `<p class="panel-sub"><button class="cell-link seek" data-time="${Number(x.timestamp) || 0}">${fmtTime(x.timestamp)}</button> · ${esc(x.reason)}: “${esc(x.phrase)}” — ${esc(x.explanation || "")}</p>`).join("");
  let rationale = (a.quality_reasons || [])
    .map((x) => `<li>${esc(x)}</li>`)
    .join("");
  let evidence = (a.evidence || [])
    .map((e) => {
      let s = seg.find((x) => String(x.id) === String(e.segment_id));
      return `<p class="panel-sub">${s ? `<button class="cell-link seek" data-time="${s.start}">${fmtTime(s.start)}</button> · “${esc(s.text)}” — ` : ""}${esc(e.reason || "")}</p>`;
    })
    .join("");
  return `<button class="secondary" id="backCalls">← Görüşmelere dön</button><div class="grid-2 detail"><div class="panel"><div class="panel-head"><div><div class="panel-title">${esc(c.call_id)}</div><div class="panel-sub">${esc(c.agent_name || "Agent atanmamış")} · ${fmtDate(c.occurred_at)} · Almanca</div></div>${status(c.status, a)}</div><audio controls preload="metadata" data-call-id="${esc(c.call_id)}" style="width:100%;height:38px"></audio><div class="transcript-heading" style="margin-top:22px"><h3 class="panel-title">Transkript · Almanca</h3>${["admin", "master", "analyst"].includes(S.user?.role) ? `<button class="secondary" id="translateTranscript">${seg.length && seg.every((segment) => segment.translation_tr) ? "Türkçeyi yenile" : "Türkçeye çevir"}</button>` : ""}</div>${a.translation_error ? `<p class="error">Türkçe çeviri tamamlanamadı: ${esc(a.translation_error)}</p>` : ""}${aiCreditNotice}${!aiCreditError && a.transcription_review ? `<p class="panel-sub">Ses metni kontrolü: ${esc(a.transcription_review.reason || (a.transcription_review.status === "completed" ? "OpenAI ile ses metni karşılaştırıldı" : a.transcription_review.status === "pending" ? "OpenAI API anahtarı eklenince ikinci kontrol etkinleşecek" : "OpenAI kontrolü tamamlanamadı"))}</p>` : ""}${!aiCreditError && a.translation_review ? `<p class="panel-sub">Türkçe çeviri kontrolü: ${esc(a.translation_review.status === "completed" || a.translation_review.status === "partial" ? `${a.translation_model || "Çeviri"}, ${a.translation_review.provider || "AI sağlayıcısı"} ile gözden geçirildi` : a.translation_review.reason || "Çeviri kontrolü tamamlanamadı")}</p>` : ""}${
    seg.length
      ? `<div class="translation-legend"><span><i class="violation-highlight">Sarı</i> Tam ifade eşleşmesi</span><span><i class="violation-highlight violation-highlight-similar">Mavi</i> Benzer ifade adayı; QC belirsiz</span><span><i class="violation-highlight violation-highlight-red">Kırmızı</i> Polis, avukat veya kamu/yasal makam</span><span><i class="violation-highlight violation-highlight-green">Yeşil</i> Görüşme başında tanıtılan Agent/müşteri adı</span></div><div class="transcript">${seg
          .map((s) => {
            let speakerRole = roles[s.speaker] || (s.speaker === "agent" ? "agent" : s.speaker === "customer" ? "customer" : "unknown");
            let who =
              speakerRole === "agent"
                ? "Agent"
                : speakerRole === "customer"
                  ? "Kunde"
                  : `Sprecher ${s.speaker}`;
            return `<p data-segment-id="${esc(s.id)}">${s.unclear ? '<span class="tag" style="background:#fff0ef;color:#d46a64">Düşük güven</span> ' : ""}<button class="cell-link seek" data-time="${Number(s.start) || 0}" data-segment-id="${esc(s.id)}">${fmtTime(s.start)}</button> <strong>${esc(who)}:</strong> ${highlightTranscript(s, violations, personNames)}${s.translation_tr ? `<span class="transcript-translation"><b>TR:</b> ${highlightTranslatedTranscript(s, personNames)}</span>` : ""}</p>`;
          })
          .join("")}</div>`
      : `<div class="empty-state"><div class="empty-icon">✳</div><b>${c.error_message ? "Analiz sırasında sorun oluştu" : "Transkript henüz oluşturulmadı"}</b>${esc(c.error_message || (c.status === "queued" ? "AI sağlayıcısı ve iş kuyruğu yapılandırıldığında analiz edilecek." : "Bu kayıt için transkript verisi bulunmuyor."))}</div>`
  }</div><div><div class="panel ai-evaluation-panel"><div class="panel-head ai-evaluation-heading"><div><div class="panel-title">AI değerlendirmesi</div><div class="panel-sub">Ses kaydından AI QC kararı · CRM karşılaştırması ayrıca gösterilir</div></div><span class="stat-icon i-blue">✳</span></div><div class="stats-grid ai-evaluation-stats">${stat("Kalite puanı", finalScore == null ? null : finalScore + " / 100", "◈", "i-blue", "")}${stat("Satış sonucu", finalSale ? saleLabel[finalSale] || finalSale : null, "↗", "i-green", "")}${stat("QC kararı", analysisFailed ? "Analiz yapılamadı" : qcLabel[finalQcDecision], "✓", analysisFailed ? "i-red" : finalQcDecision === "approved" ? "i-green" : finalQcDecision === "rejected" ? "i-red" : "i-orange", analysisFailed ? "Sağlayıcı hatası" : "AI kararı")}</div><p class="ai-evaluation-summary">${esc(a.summary || a.analysis_error || "Gerçek AI analizi bulunmuyor. Sağlayıcı bağlantısı olmadan değerlendirme oluşturulmaz.")}</p>${aiAttributionHtml}${authorityReviewHtml}${a.qc_decision_reason ? `<p class="panel-sub"><b>QC kararı:</b> ${esc(a.qc_decision_reason)}</p>` : ""}${qcExternalHtml}${consentHtml}${a.sales_reason ? `<p class="panel-sub"><b>Satış gerekçesi:</b> ${esc(a.sales_reason)}</p>` : ""}${salesVerificationHtml}${["admin", "master"].includes(S.user?.role) ? `<form id="externalSaleForm" class="inline-form external-sale-form"><label>Kesin satış sonucu<select name="outcome" required><option value="">Harici veri gir</option><option value="successful">Başarılı</option><option value="failed">Başarısız</option></select></label><label>Harici referans (isteğe bağlı)<input name="external_reference" maxlength="200" placeholder="Sipariş / işlem numarası"></label><button class="secondary">Harici sonucu kaydet</button></form>` : ""}${qcChecks ? `<div class="qc-checks"><b class="panel-sub">QC kontrol listesi</b>${qcChecks}${qcEvidence}</div>` : ""}${stornoReasons ? `<div class="panel-sub"><b>Storno nedenleri</b>${stornoReasons}</div>` : ""}${rationale ? `<div class="panel-sub"><b>Kalite gerekçeleri</b><ul>${rationale}</ul></div>` : ""}${evidence ? `<div><b class="panel-sub">Kanıt bölümleri</b>${evidence}</div>` : ""}<div class="ai-evaluation-actions"><button class="primary" id="reanalyze" data-id="${esc(c.call_id)}">↻ Analizi yeniden kuyruğa al</button></div></div><div class="panel" style="margin-top:12px"><div class="panel-title">İhlal tespitleri <span class="tag">${violations.length}</span></div>${violations.length ? violations.map((v) => `<p class="panel-sub"><button type="button" class="cell-link seek" data-time="${Number(v.timestamp) || 0}" data-segment-id="${esc(v.segment_id || "")}" title="Kayıttaki bu ana git ve sesi oynat">${fmtTime(v.timestamp)}</button> · ${esc(v.speaker || "")} · <button type="button" class="violation-jump seek" data-time="${Number(v.timestamp) || 0}" data-segment-id="${esc(v.segment_id || "")}" title="Kayıttaki bu ana git ve sesi oynat">${esc(v.phrase)}</button><br>${esc(v.explanation || "")} <span class="tag">${esc(v.severity || "")}</span></p>`).join("") : '<div class="empty-state" style="padding:20px 10px">İhlal tespit edilmedi veya analiz verisi yok.</div>'}</div><div class="panel" style="margin-top:12px"><div class="panel-title">Kalite kriterleri</div>${
    a.criteria
      ? Object.entries(a.criteria)
          .map(
            ([k, v]) =>
              `<div class="bar-row"><span>${esc({ customer_communication: "Müşteri iletişimi", speech_quality: "Konuşma kalitesi", sales_approach: "Satış yaklaşımı", product_explanation: "Ürün açıklaması", compliance: "Kurallara uyum", closing: "Satışı kapatma" }[k] || k)}</span><div class="bar-bg"><div class="bar-fill" style="width:${Math.max(0, Math.min(100, Number(v) * 10))}%"></div></div><b>${esc(v)}/10</b></div>`,
          )
          .join("")
      : '<div class="empty-state" style="padding:16px">Analiz sonucu bekleniyor.</div>'
  }</div></div></div>`;
}
function extractCallPersonNames(call, segments, roles = {}) {
  const names = new Map();
  const add = (value, kind) => {
    const name = String(value || "").trim().replace(/[.,!?;:]+$/, "").replace(/\s+/g, " ");
    if (name.length < 2 || name.length > 80 || !/[\p{L}]/u.test(name)) return;
    const key = name.toLocaleLowerCase("de-DE");
    if (!names.has(key) || kind === "agent") names.set(key, { name, kind });
    // Once a participant's full name is explicitly introduced, later first-name
    // mentions refer to that participant too.
    if (name.includes(" ")) {
      const firstName = name.split(" ")[0];
      const firstKey = firstName.toLocaleLowerCase("de-DE");
      if (!names.has(firstKey)) names.set(firstKey, { name: firstName, kind });
    }
  };
  const titleName = String.raw`[\p{Lu}][\p{L}\p{M}'’.-]*`;
  const selfIntroPatterns = [
    { pattern: new RegExp(String.raw`\bmein\s+name\s+ist\s+(${titleName}(?:\s+${titleName})?)`, "giu"), allowLowercase: true },
    { pattern: new RegExp(String.raw`\bich\s+hei(?:ß|ss)e\s+(${titleName}(?:\s+${titleName})?)`, "giu"), allowLowercase: true },
    { pattern: new RegExp(String.raw`\b(?:ich\s+bin|hier\s+(?:ist|spricht))\s+(?:herrn?|frau)?\s*(${titleName}(?:\s+${titleName})?)`, "giu"), allowLowercase: false },
  ];
  // From agent speech, take a customer name only in an explicit opening
  // identity check, never from an arbitrary later Herr/Frau mention.
  const agentAsksCustomerPatterns = [
    new RegExp(String.raw`\b(?:spreche\s+ich\s+mit|mit)\s+(?:herrn?|frau)?\s*(${titleName}(?:\s+${titleName})?)\s*(?:sprechen|verbunden)\b`, "giu"),
    new RegExp(String.raw`\b(?:spreche\s+ich\s+mit|mit)\s+(?:herrn?|frau)\s+(${titleName}(?:\s+${titleName})?)\s*[?!.]`, "giu"),
  ];
  const opening = segments.filter((segment) => Number(segment.start) <= 90);
  const genericIntroWords = new Set([
    "einverstanden", "bereit", "verantwortlich", "zuständig", "zustaendig",
    "froh", "sicher", "neu", "hier", "gut", "okay", "ok",
  ]);
  const roleOf = (segment) => {
    // Most stored transcripts already label speakers as "agent"/"customer"
    // and may not include a separate speaker_roles map. Use the direct label
    // as a fallback, otherwise introductions from those speakers are ignored.
    const value = String(roles[segment.speaker] || segment.speaker || "").toLowerCase();
    if (value.includes("agent")) return "agent";
    if (value.includes("customer") || value.includes("kunde")) return "customer";
    return "unknown";
  };
  const selectedAgent = String(call.agent_name || "").trim().toLocaleLowerCase("de-DE");
  for (const segment of opening) {
    const text = String(segment.text || "");
    const role = roleOf(segment);
    for (const { pattern, allowLowercase } of selfIntroPatterns) for (const match of text.matchAll(pattern)) {
      const candidate = match[1].trim();
      const normalizedCandidate = candidate.toLocaleLowerCase("de-DE");
      // Name-introduction wording is strong evidence even when speech
      // recognition lowercases a proper name. We still exclude common
      // non-name replies such as "Ich bin einverstanden".
      if (genericIntroWords.has(normalizedCandidate) || (!allowLowercase && !/^\p{Lu}/u.test(candidate))) continue;
      if (role === "agent") add(candidate, "agent");
      else if (role === "customer") add(candidate, "customer");
      else if (selectedAgent && candidate.toLocaleLowerCase("de-DE") === selectedAgent) add(candidate, "agent");
      else add(candidate, "participant");
    }
    if (role === "agent") {
      for (const pattern of agentAsksCustomerPatterns) for (const match of text.matchAll(pattern)) {
        if (genericIntroWords.has(match[1].toLocaleLowerCase("de-DE"))) continue;
        add(match[1], "customer");
      }
    }
    // If the registered agent's exact name is spoken in an opening agent turn,
    // permit that name even when diarization has no role label for the speaker.
    if (selectedAgent && role !== "customer") {
      const escaped = String(call.agent_name || "").trim().replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      if (escaped && new RegExp(`(?<![\\p{L}\\p{N}])${escaped}(?![\\p{L}\\p{N}])`, "iu").test(text)) add(call.agent_name, "agent");
    }
  }
  return [...names.values()].sort((a, b) => b.name.length - a.name.length);
}
function highlightTranscript(segment, violations, personNames = []) {
  const text = String(segment.text || "");
  const ranges = [];
  for (const violation of violations) {
    if (String(violation.segment_id) !== String(segment.id)) continue;
    const phrase = String(violation.phrase || "").trim();
    if (!phrase) continue;
    const escaped = phrase.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    for (const match of text.matchAll(new RegExp(escaped, "giu"))) {
      const color = transcriptHighlightColor(violation);
      ranges.push({ start: match.index, end: match.index + match[0].length, color, similar: color === "blue", red: color === "red", priority: color === "red" ? 4 : color === "yellow" ? 3 : 2 });
    }
  }
  for (const person of personNames) {
    const escaped = person.name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    for (const match of text.matchAll(new RegExp(`(?<![\\p{L}\\p{N}])${escaped}(?![\\p{L}\\p{N}])`, "giu"))) {
      // A confirmed intro name should remain green when it overlaps an AI's
      // broader blue candidate span; explicit exact/red findings still win.
      ranges.push({ start: match.index, end: match.index + match[0].length, color: "green", person: true, priority: 2.5 });
    }
  }
  ranges.sort((a, b) => b.priority - a.priority || a.start - b.start || b.end - a.end);
  const selectedRanges = [];
  for (const range of ranges) {
    if (!selectedRanges.some((selected) => range.start < selected.end && range.end > selected.start)) selectedRanges.push(range);
  }
  selectedRanges.sort((a, b) => a.start - b.start);
  let cursor = 0;
  let html = "";
  for (const range of selectedRanges) {
    if (range.start < cursor) continue;
    html += esc(text.slice(cursor, range.start));
    const phrase = text.slice(range.start, range.end);
    const violation = violations.find((v) => String(v.segment_id) === String(segment.id) && String(v.phrase || "").toLocaleLowerCase("de-DE") === phrase.toLocaleLowerCase("de-DE"));
    const matchLabel = range.person ? "Görüşmede geçen isim" : range.red ? "Yasaklı listede bulunan ifade" : range.similar ? "Anlamca benzer Storno adayı; QC sonucu belirsiz" : "Tespit edilen ifade";
    const explanation = violation?.explanation ? ` — ${violation.explanation}` : "";
    html += `<button type="button" class="violation-highlight violation-highlight-${range.color} seek" data-time="${Number(segment.start) || 0}" title="${esc(`${matchLabel}: ${phrase}${explanation}`)}">${esc(phrase)}</button>`;
    cursor = range.end;
  }
  return html + esc(text.slice(cursor));
}
function transcriptHighlightColor(highlight) {
  const categoryAndPhrase = `${highlight?.category || ""} ${highlight?.phrase || highlight?.text_tr || ""}`;
  const publicAuthority = /\b(?:rechtsanwalt\w*|rechtsbeistand\w*|anwalt\w*|polizei\w*|gericht\w*|klage\w*|rechtliche\s+schritte|verbraucherschutz\w*|verbraucherzentrale\w*|staatsanwalt\w*|richter\w*|datenschutzbeh(?:ö|oe)rde\w*|beh(?:ö|oe)rde\w*|bürgermeister\w*|buergermeister\w*|landrat\w*|regierungspräsident\w*|regierungspräsidentin\w*|öffentliche[rn]?\s+amt|öffentliche[rn]?\s+dienst|public\s+authority|government\s+office|avukat\w*|polis\w*|mahkeme\w*|savcılık\w*|tüketici\s+haklar\w*|tüketici\s+merkez\w*|hukuki\s+işlem\w*|dava\w*)\b/i;
  if (highlight?.highlight_color === "red" || publicAuthority.test(categoryAndPhrase)) return "red";
  if (["similar", "contextual"].includes(highlight?.match_type) || highlight?.highlight_color === "blue") return "blue";
  return "yellow";
}
function normalizeHighlightText(value) {
  const source = String(value || "");
  let normalized = "";
  const starts = [], ends = [];
  let sourceOffset = 0;
  for (const sourceChar of source) {
    const sourceStart = sourceOffset;
    sourceOffset += sourceChar.length;
    const folded = sourceChar.normalize("NFKC").toLocaleLowerCase("tr-TR").replace(/ß/g, "ss");
    for (const char of folded) {
      if (/\p{M}/u.test(char)) continue;
      if (/[\p{L}\p{N}]/u.test(char)) {
        normalized += char;
        starts.push(sourceStart);
        ends.push(sourceOffset);
      } else if (normalized && !normalized.endsWith(" ")) {
        normalized += " ";
        starts.push(sourceStart);
        ends.push(sourceOffset);
      }
    }
  }
  while (normalized.endsWith(" ")) { normalized = normalized.slice(0, -1); starts.pop(); ends.pop(); }
  return { text: normalized, starts, ends };
}
function highlightTranslatedTranscript(segment, personNames = []) {
  const text = String(segment.translation_tr || "");
  const normalizedText = normalizeHighlightText(text);
  const highlights = Array.isArray(segment.translation_highlights) ? segment.translation_highlights : [];
  const ranges = [];
  for (const highlight of highlights) {
    const phrase = String(highlight.text_tr || "").trim();
    if (!phrase) continue;
    const normalizedPhrase = normalizeHighlightText(phrase).text;
    if (!normalizedPhrase) continue;
    const escaped = normalizedPhrase.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    for (const match of normalizedText.text.matchAll(new RegExp(escaped, "gu"))) {
      const endIndex = match.index + match[0].length - 1;
      if (match.index == null || normalizedText.starts[match.index] == null || normalizedText.ends[endIndex] == null) continue;
      const color = transcriptHighlightColor(highlight);
      ranges.push({ start: normalizedText.starts[match.index], end: normalizedText.ends[endIndex], color, similar: color === "blue", red: color === "red", priority: color === "red" ? 4 : color === "yellow" ? 3 : 2, explanation: highlight.explanation || highlight.category || "" });
    }
  }
  for (const person of personNames) {
    const normalizedPhrase = normalizeHighlightText(person.name).text;
    if (!normalizedPhrase) continue;
    const escaped = normalizedPhrase.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    for (const match of normalizedText.text.matchAll(new RegExp(`(?<![\\p{L}\\p{N}])${escaped}(?![\\p{L}\\p{N}])`, "gu"))) {
      const endIndex = match.index + match[0].length - 1;
      if (normalizedText.starts[match.index] == null || normalizedText.ends[endIndex] == null) continue;
      ranges.push({ start: normalizedText.starts[match.index], end: normalizedText.ends[endIndex], color: "green", person: true, priority: 2.5 });
    }
  }
  ranges.sort((a, b) => b.priority - a.priority || a.start - b.start || b.end - a.end);
  const selectedRanges = [];
  for (const range of ranges) {
    if (!selectedRanges.some((selected) => range.start < selected.end && range.end > selected.start)) selectedRanges.push(range);
  }
  selectedRanges.sort((a, b) => a.start - b.start);
  let cursor = 0;
  let html = "";
  for (const range of selectedRanges) {
    if (range.start < cursor) continue;
    html += esc(text.slice(cursor, range.start));
    const phrase = text.slice(range.start, range.end);
    const label = range.person ? "Görüşmede geçen isim" : range.red ? "Yasaklı listedeki ifadenin Türkçe karşılığı" : range.similar ? "Anlamca benzer ifade; QC kararı belirsiz" : "Tespit edilen ifadenin Türkçe karşılığı";
    const title = `${label}${range.explanation ? ` — ${range.explanation}` : ""}`;
    html += `<button type="button" class="violation-highlight violation-highlight-${range.color} seek" data-time="${Number(segment.start) || 0}" title="${esc(title)}">${esc(phrase)}</button>`;
    cursor = range.end;
  }
  return html + esc(text.slice(cursor));
}
function fmtTime(s) {
  let n = Math.max(0, Number(s) || 0);
  return `${Math.floor(n / 60)}:${String(Math.floor(n % 60)).padStart(2, "0")}`;
}
function chatTime(value) {
  if (!value) return "";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "" : new Intl.DateTimeFormat("tr-TR", { hour: "2-digit", minute: "2-digit" }).format(date);
}
function chatPage() {
  const selected = S.chatType === "group" ? S.chatGroupId : S.chatWith;
  const title = S.chatType === "group" ? S.chatGroupName : S.chatWith;
  const canCreate = ["admin", "master"].includes(S.user?.role);
  return `<section class="chat-shell panel"><aside class="chat-sidebar"><div class="chat-sidebar-head"><div><div class="panel-title">Sohbet</div><div class="panel-sub">Kullanıcı adıyla ara</div></div><span class="chat-total-unread hidden" id="chatTotalUnread"></span></div>${canCreate ? `<button type="button" class="secondary chat-create-group" id="chatCreateGroup">＋ Grup oluştur</button>` : ""}<label class="chat-search"><span aria-hidden="true">⌕</span><input id="chatSearchInput" type="search" value="${esc(S.chatQuery)}" placeholder="Kullanıcı adı ara" autocomplete="off"></label><div class="chat-user-list" id="chatUserList"><div class="chat-empty">Kullanıcılar yükleniyor…</div></div></aside><section class="chat-room" id="chatRoom">${selected ? `<div class="chat-room-head"><div class="chat-avatar">${esc(String(title || "?").slice(0, 1).toLocaleUpperCase("tr"))}</div><div><b>${esc(title)}</b><small>${S.chatType === "group" ? "Grup sohbeti" : "Özel sohbet"}</small></div></div><div class="chat-messages" id="chatMessages"><div class="chat-empty">Mesajlar yükleniyor…</div></div><form class="chat-compose" id="chatCompose"><textarea id="chatMessageInput" maxlength="3000" rows="2" placeholder="Mesajınızı yazın…" required></textarea><button class="primary" type="submit">Gönder <span>→</span></button></form>` : `<div class="chat-welcome"><div class="chat-welcome-icon">${iconSvg("chat")}</div><b>Bir sohbet başlatın</b><span>Soldan kullanıcı adı arayın veya grup sohbeti seçin.</span></div>`}</section></section>`;
}
function renderChatWidget() {
  const panel = $("#floatingChatPanel"), body = $("#floatingChatBody");
  if (!panel || !body) return;
  const selected = S.chatType === "group" ? S.chatGroupId : S.chatWith;
  const title = S.chatType === "group" ? S.chatGroupName : S.chatWith;
  if (selected) {
    body.innerHTML = `<div class="chat-widget-room-head"><button type="button" id="chatWidgetBack" aria-label="Sohbet listesine dön">←</button><span class="chat-avatar">${esc(String(title || "?").slice(0, 1).toLocaleUpperCase("tr"))}</span><b>${esc(title)}</b></div><div class="chat-widget-messages" id="chatMessages"><div class="chat-empty">Mesajlar yükleniyor…</div></div><form class="chat-widget-compose" id="chatCompose"><textarea id="chatMessageInput" maxlength="3000" rows="2" placeholder="Mesajınızı yazın…" required></textarea><button type="submit" aria-label="Mesaj gönder">➤</button></form>`;
    $("#chatWidgetBack").onclick = () => { S.chatWith = ""; S.chatGroupId = null; S.chatGroupName = ""; S.chatType = "direct"; S.chatQuery = ""; renderChatWidget(); loadChatUsers(); };
    $("#chatCompose").onsubmit = async (event) => {
      event.preventDefault();
      const input = $("#chatMessageInput"), button = event.currentTarget.querySelector("button"), message = input.value.trim();
      if (!message || !selected) return;
      button.disabled = true;
      try {
        const endpoint = S.chatType === "group" ? `/chat/groups/${S.chatGroupId}/messages` : "/chat/messages";
        const payload = S.chatType === "group" ? { message } : { recipient_username: S.chatWith, message };
        await api(endpoint, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
        input.value = "";
        await loadChatMessages(true);
      } catch (error) { toast(error.message); }
      finally { button.disabled = false; input.focus(); }
    };
    $("#chatMessageInput").onkeydown = (event) => {
      if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        $("#chatCompose").requestSubmit();
      }
    };
  } else {
    body.innerHTML = `${["admin", "master"].includes(S.user?.role) ? `<button type="button" class="chat-widget-create-group" id="chatWidgetCreateGroup">＋ Grup oluştur</button>` : ""}<label class="chat-widget-search"><span>⌕</span><input id="chatSearchInput" type="search" value="${esc(S.chatQuery)}" placeholder="Kullanıcı adı ara" autocomplete="off"></label><div class="chat-widget-users" id="chatUserList"><div class="chat-empty">Kullanıcılar yükleniyor…</div></div>`;
    $("#chatWidgetCreateGroup")?.addEventListener("click", openChatGroupDialog);
    $("#chatSearchInput").oninput = (event) => {
      S.chatQuery = event.target.value;
      clearTimeout(chatSearchTimer);
      chatSearchTimer = setTimeout(loadChatUsers, 180);
    };
    $("#chatUserList").onclick = (event) => {
      const item = event.target.closest("[data-chat-user], [data-chat-group]");
      if (!item) return;
      if (item.dataset.chatGroup) {
        const group = S.chatGroups.find((entry) => String(entry.id) === item.dataset.chatGroup);
        if (!group) return;
        S.chatType = "group"; S.chatGroupId = group.id; S.chatGroupName = group.name; S.chatWith = "";
      } else { S.chatType = "direct"; S.chatWith = item.dataset.chatUser; S.chatGroupId = null; S.chatGroupName = ""; }
      renderChatWidget();
      loadChatMessages();
    };
    renderChatUsers();
  }
}
function iconSvg(name) {
  return `<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${iconPaths[name] || ""}</svg>`;
}
let chatSearchTimer = null, chatUsersRequest = 0, chatPollBusy = false;
function renderChatUsers() {
  const host = $("#chatUserList");
  if (!host) return;
  if (!S.chatUsers.length && !S.chatGroups.length) {
    host.innerHTML = `<div class="chat-empty">${S.chatQuery ? "Aradığınız kullanıcı bulunamadı. Kullanıcı adını kontrol edin." : "Kullanıcı bulmak için adını arama alanına yazın."}</div>`;
    return;
  }
  const users = S.chatUsers;
  const groups = S.chatGroups;
  host.innerHTML = `${groups.map((group) => {
    const last = group.last_message;
    const preview = last ? `${last.sender_username === S.user?.username ? "Sen: " : `${last.sender_username}: `}${last.body}` : "Grup oluşturuldu";
    return `<button type="button" class="chat-user chat-group-user ${S.chatType === "group" && String(S.chatGroupId) === String(group.id) ? "active" : ""}" data-chat-group="${group.id}"><span class="chat-avatar">👥</span><span class="chat-user-copy"><b>${esc(group.name)}</b><small>${esc(preview)}</small></span>${group.unread_count ? `<span class="chat-user-unread">${group.unread_count > 99 ? "99+" : group.unread_count}</span>` : last ? `<time>${esc(chatTime(last.created_at))}</time>` : ""}</button>`;
  }).join("")}${users.map((user) => {
    const last = user.last_message;
    const preview = last ? `${last.sender_username === S.user?.username ? "Sen: " : ""}${last.body}` : "Sohbet başlat";
    return `<button type="button" class="chat-user ${S.chatType === "direct" && S.chatWith === user.username ? "active" : ""}" data-chat-user="${esc(user.username)}"><span class="chat-avatar">${esc(user.username.slice(0, 1).toLocaleUpperCase("tr"))}</span><span class="chat-user-copy"><b>${esc(user.username)}</b><small>${esc(preview)}</small></span>${user.unread_count ? `<span class="chat-user-unread">${user.unread_count > 99 ? "99+" : user.unread_count}</span>` : last ? `<time>${esc(chatTime(last.created_at))}</time>` : ""}</button>`;
  }).join("")}`;
}
async function openChatGroupDialog() {
  if (!["admin", "master"].includes(S.user?.role)) return;
  try {
    const result = await api("/chat/users?all=true");
    const candidates = (result.users || []).filter((entry) => entry.username !== S.user?.username);
    const overlay = document.createElement("div");
    overlay.className = "modal-overlay chat-group-overlay";
    overlay.innerHTML = `<form class="modal chat-group-modal" id="chatGroupForm"><div class="modal-head"><div><div class="panel-title">Grup sohbeti oluştur</div><div class="panel-sub">Üyeler gruptaki tüm mesajları görebilir.</div></div><button type="button" class="close-modal" id="chatGroupCancel">×</button></div><label>Grup adı<input name="name" maxlength="80" placeholder="Örn. Sabah ekibi" required></label><div class="chat-group-member-heading">Üyeler</div><input id="chatGroupMemberSearch" type="search" placeholder="Kullanıcı ara" autocomplete="off"><div class="chat-group-members">${candidates.map((entry) => `<label class="chat-group-member"><input type="checkbox" name="members" value="${esc(entry.username)}"><span class="chat-avatar">${esc(entry.username.slice(0, 1).toLocaleUpperCase("tr"))}</span><b>${esc(entry.username)}</b><small>${esc(entry.role || "Kullanıcı")}</small></label>`).join("") || `<div class="chat-empty">Eklenecek başka etkin kullanıcı yok.</div>`}</div><div class="error" id="chatGroupError"></div><div class="modal-actions"><button type="button" class="secondary" id="chatGroupCancelBottom">İptal</button><button class="primary" type="submit">Grubu oluştur</button></div></form>`;
    document.body.append(overlay);
    const close = () => overlay.remove();
    $("#chatGroupCancel").onclick = close;
    $("#chatGroupCancelBottom").onclick = close;
    overlay.addEventListener("click", (event) => {
      event.stopPropagation();
      if (event.target === overlay) close();
    });
    $("#chatGroupMemberSearch").oninput = (event) => {
      const query = event.target.value.trim().toLocaleLowerCase("tr-TR");
      $$(".chat-group-member").forEach((label) => { label.hidden = !label.textContent.toLocaleLowerCase("tr-TR").includes(query); });
    };
    $("#chatGroupForm").onsubmit = async (event) => {
      event.preventDefault();
      const form = event.currentTarget;
      const submit = form.querySelector("button[type='submit']");
      submit.disabled = true;
      try {
        const members = [...form.querySelectorAll("input[name='members']:checked")].map((input) => input.value);
        const created = await api("/chat/groups", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: form.elements.name.value, members }) });
        S.chatType = "group"; S.chatGroupId = created.group.id; S.chatGroupName = created.group.name; S.chatWith = ""; S.chatMessages = [];
        close();
        if (S.page === "chat") renderSafely(); else renderChatWidget();
        await loadChatUsers();
        await loadChatMessages();
        toast("Grup oluşturuldu.");
      } catch (error) {
        const errorBox = $("#chatGroupError");
        if (errorBox) errorBox.textContent = error.message;
        submit.disabled = false;
      }
    };
  } catch (error) { toast(error.message); }
}
function bindChatPage() {
  const search = $("#chatSearchInput"), list = $("#chatUserList"), compose = $("#chatCompose");
  if (search) search.oninput = (event) => {
    S.chatQuery = event.target.value;
    clearTimeout(chatSearchTimer);
    chatSearchTimer = setTimeout(loadChatUsers, 180);
  };
  if (list) list.onclick = (event) => {
    const item = event.target.closest("[data-chat-user], [data-chat-group]");
    if (!item) return;
    if (item.dataset.chatGroup) {
      const group = S.chatGroups.find((entry) => String(entry.id) === item.dataset.chatGroup);
      if (!group) return;
      S.chatType = "group"; S.chatGroupId = group.id; S.chatGroupName = group.name; S.chatWith = "";
    } else { S.chatType = "direct"; S.chatWith = item.dataset.chatUser; S.chatGroupId = null; S.chatGroupName = ""; }
    S.chatMessages = [];
    renderSafely();
    loadChatMessages();
  };
  $("#chatCreateGroup")?.addEventListener("click", openChatGroupDialog);
  if (compose) compose.onsubmit = async (event) => {
    event.preventDefault();
    const input = $("#chatMessageInput"), button = compose.querySelector("button"), message = input.value.trim();
    if (!message) return;
    button.disabled = true;
    try {
      const endpoint = S.chatType === "group" ? `/chat/groups/${S.chatGroupId}/messages` : "/chat/messages";
      const payload = S.chatType === "group" ? { message } : { recipient_username: S.chatWith, message };
      await api(endpoint, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
      input.value = "";
      await loadChatMessages(true);
    } catch (error) { toast(error.message); }
    finally { button.disabled = false; input.focus(); }
  };
  $("#chatMessageInput")?.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) { event.preventDefault(); compose.requestSubmit(); }
  });
}
function updateChatUnread(count) {
  S.chatUnread = Number(count) || 0;
  const badge = $("#chatUnreadBadge");
  if (badge) {
    badge.textContent = S.chatUnread > 99 ? "99+" : String(S.chatUnread);
    badge.classList.toggle("hidden", S.chatUnread < 1);
  }
  const total = $("#chatTotalUnread");
  if (total) {
    total.textContent = `${S.chatUnread} okunmamış`;
    total.classList.toggle("hidden", S.chatUnread < 1);
  }
}
async function loadChatUsers() {
  const request = ++chatUsersRequest;
  try {
    const result = await api(`/chat/users?q=${encodeURIComponent(S.chatQuery)}`);
    if (request !== chatUsersRequest) return;
    S.chatUsers = result.users || [];
    const groups = await api("/chat/groups");
    if (request !== chatUsersRequest) return;
    S.chatGroups = groups.groups || [];
    updateChatUnread((result.total_unread || 0) + (groups.total_unread || 0));
    renderChatUsers();
  } catch (error) {
    const host = $("#chatUserList");
    const message = error.message === "Not Found"
      ? "Sohbet kullanıcı arama servisi bulunamadı. V3 sunucusunu yeniden başlatıp sayfayı yenileyin."
      : error.message;
    if (host) host.innerHTML = `<div class="chat-empty">${esc(message)}</div>`;
  }
}
function renderChatMessages() {
  const host = $("#chatMessages");
  if (!host) return;
  if (!S.chatMessages.length) {
    host.innerHTML = '<div class="chat-empty">Henüz mesaj yok. İlk mesajı siz gönderin.</div>';
    return;
  }
  host.innerHTML = S.chatMessages.map((message) => {
    const mine = message.sender_username === S.user?.username;
    return `<div class="chat-message-row ${mine ? "mine" : "theirs"}"><div class="chat-bubble">${S.chatType === "group" && !mine ? `<b class="chat-message-sender">${esc(message.sender_username)}</b>` : ""}<div>${esc(message.body).replace(/\n/g, "<br>")}</div><small>${esc(chatTime(message.created_at))}${S.chatType === "group" ? "" : mine ? (message.read_at ? " · Okundu" : " · Gönderildi") : ""}</small></div></div>`;
  }).join("");
  host.scrollTop = host.scrollHeight;
}
async function loadChatMessages(quiet = false) {
  const selected = S.chatType === "group" ? S.chatGroupId : S.chatWith;
  const onFullPage = S.page === "chat" && $("#chatRoom");
  if (!selected || (!onFullPage && (!$("#floatingChatPanel") || $("#floatingChatPanel").classList.contains("hidden"))) || chatPollBusy) return;
  chatPollBusy = true;
  try {
    const result = S.chatType === "group"
      ? await api(`/chat/groups/${S.chatGroupId}`)
      : await api(`/chat/conversations/${encodeURIComponent(S.chatWith)}`);
    if (!onFullPage && $("#floatingChatPanel").classList.contains("hidden")) return;
    if (S.chatType === "direct" && result.user.username !== S.chatWith) return;
    if (S.chatType === "group" && String(result.group.id) !== String(S.chatGroupId)) return;
    S.chatMessages = result.messages || [];
    renderChatMessages();
    await loadChatUsers();
  } catch (error) { if (!quiet) toast(error.message); }
  finally { chatPollBusy = false; }
}
async function refreshChatUnread() {
  if (!S.token) return;
  try { const result = await api("/chat/unread"); updateChatUnread(result.unread_count); }
  catch { /* Session or network errors use the normal app flow. */ }
}
let agentProfileData = null;
function headsetIcon(className, delay = "") {
  return `<svg class="${className}" style="--float-delay:${delay}" viewBox="0 0 120 120" aria-hidden="true" focusable="false"><path d="M29 61v-8a31 31 0 0 1 62 0v8"/><rect x="22" y="55" width="17" height="31" rx="8.5"/><rect x="81" y="55" width="17" height="31" rx="8.5"/><path d="M91 84v5a10 10 0 0 1-10 10H69"/><rect x="60" y="94" width="13" height="7" rx="3.5"/></svg>`;
}
function homePage() {
  return `<section class="home-hero"><div class="home-ambient ambient-one"></div><div class="home-ambient ambient-two"></div><div class="home-orbit orbit-one"></div><div class="home-orbit orbit-two"></div><div class="headset-field">${headsetIcon("headset-float headset-one", "0s")}${headsetIcon("headset-float headset-two", "-1.5s")}${headsetIcon("headset-float headset-three", "-3s")}${headsetIcon("headset-float headset-four", "-4.5s")}${headsetIcon("headset-float headset-five", "-2.2s")}</div><div class="home-wave" aria-hidden="true">${Array.from({ length: 35 }, (_, i) => `<i style="--bar:${(i * 17 + 29) % 38 + 8}px;--bar-delay:${i * -0.08}s"></i>`).join("")}</div><div class="home-center"><div class="home-logo-wrap"><span class="home-logo-orbit"></span><img class="home-logo-image" src="/assets/vy-callcenter-logo-white.png?v=silver-logo-20261123" alt="VY Call Center" /></div><div class="home-brand-kicker">CALL CENTER INTELLIGENCE</div><h2>VY SPEECH AI</h2><p>Çağrı kayıtlarını dinler, konuşmaları çözümler ve kalite sonuçlarını tek yerde toplar.</p><div class="home-actions"><button class="primary" data-page="overview">Kontrol paneline git <span>→</span></button><button class="secondary" id="homeUpload">＋ Ses kaydı yükle</button></div><div class="home-status"><span class="home-pulse"></span> AI analiz platformu hazır</div></div><div class="home-corner-note">GERÇEK KAYITLAR · SES ANALİZİ · QC KARARLARI</div></section>`;
}
function render() {
  const isHome = S.page === "home";
  $("#mainContent").classList.toggle("home-mode", isHome);
  $(".layout").classList.toggle("home-mode", isHome);
  let b = $("#pageBody");
  if (S.page === "home") b.innerHTML = homePage();
  else if (S.page === "overview") b.innerHTML = dash();
  else if (S.page === "agents") b.innerHTML = agentsPage();
  else if (S.page === "agentProfile")
    b.innerHTML = agentProfileData
      ? agentProfile(agentProfileData)
      : '<div class="empty-state">Agent yükleniyor…</div>';
  else if (["recordings", "analyses", "quality"].includes(S.page)) {
    let calls = S.calls.filter(
      (c) =>
        !S.search ||
        `${c.call_id} ${c.filename} ${c.agent_name || ""} ${c.agent_code || ""}`.toLocaleLowerCase("tr").includes(S.search.toLocaleLowerCase("tr")),
    );
    let visibleCalls = calls;
    if (S.page === "analyses") visibleCalls = calls.filter((c) => ["completed", "error"].includes(c.status));
    if (S.page === "quality") {
      visibleCalls = calls.filter((c) => c.analysis?.qc_decision || c.analysis?.quality_score != null);
      if (S.qcFilter) visibleCalls = visibleCalls.filter((c) => (c.analysis?.qc_decision || "uncertain") === S.qcFilter);
    }
    const totalPages = Math.max(1, Math.ceil(visibleCalls.length / S.callsPageSize));
    S.callsPage = Math.min(S.callsPage, totalPages);
    const start = (S.callsPage - 1) * S.callsPageSize;
    const pageCalls = visibleCalls.slice(start, start + S.callsPageSize);
    const pagination = visibleCalls.length > S.callsPageSize
      ? `<div class="calls-pagination"><span>${start + 1}–${Math.min(start + S.callsPageSize, visibleCalls.length)} / ${visibleCalls.length} kayıt</span><div><button class="call-page" data-page-step="-1" ${S.callsPage <= 1 ? "disabled" : ""}>← Önceki</button><span class="page-indicator">Sayfa ${S.callsPage} / ${totalPages}</span><button class="call-page" data-page-step="1" ${S.callsPage >= totalPages ? "disabled" : ""}>Sonraki →</button></div></div>`
      : `<div class="calls-pagination"><span>${visibleCalls.length} kayıt</span></div>`;
    b.innerHTML = `<div class="subtabs">${["recordings", "analyses", "quality"].map((p, i) => `<button data-page="${p}" class="${S.page === p ? "active" : ""}">${["Tüm kayıtlar", "AI analizleri", "QC kararları"][i]}</button>`).join("")}</div>${S.page === "quality" ? `<div class="notice"><span class="notice-icon">◈</span><div><b>AI QC kararları${S.qcFilter ? ` · ${({ approved: "Onaylandı", rejected: "Onaylanmadı", uncertain: "Belirsiz" })[S.qcFilter]}` : ""}</b><span>Sonuçlar AI tarafından verilir. Kartlardan birine tıklayarak ilgili görüşmeleri filtreleyebilirsin.</span></div></div>` : ""}${tableCalls(pageCalls, S.page !== "recordings")}${pagination}</div>`;
  } else if (S.page === "phrases") {
    b.innerHTML = phrasesPage();
    if (S.phrasesLoaded) renderPhraseRows(); else loadPhrases();
  }
  else if (S.page === "chat") b.innerHTML = chatPage();
  else if (S.page === "integrations") b.innerHTML = integrations();
  else if (S.page === "users") {
    b.innerHTML = usersPage();
    loadUsers();
  } else if (S.page === "settings") {
    b.innerHTML = settings();
    loadDataSettings();
    loadAudit();
  } else b.innerHTML = report();
  bindPage();
  enhanceThemeSelects();
  if (S.page === "chat") {
    bindChatPage();
    loadChatUsers();
    if (S.chatWith) loadChatMessages(true);
    else if (S.chatGroupId) loadChatMessages(true);
  }
  if (S.page === "overview") addDashboardCharts();
}
function enhanceThemeSelects() {
  if (!document._themeSelectHandlers) {
    document._themeSelectHandlers = true;
    document.addEventListener("click", (event) => {
      if (event.target.closest(".theme-select")) return;
      document.querySelectorAll(".theme-select-menu").forEach((menu) => menu.classList.add("hidden"));
      document.querySelectorAll(".theme-select-trigger").forEach((trigger) => trigger.setAttribute("aria-expanded", "false"));
    });
    document.addEventListener("submit", (event) => {
      const invalid = [...event.target.querySelectorAll("select[data-theme-required='true']")].find((select) => !select.value);
      if (!invalid) return;
      event.preventDefault();
      invalid.closest(".theme-select")?.querySelector(".theme-select-trigger")?.focus();
      toast("Lütfen listeden bir seçim yapın.");
    }, true);
  }
  $$("#pageBody select, #uploadModal select").forEach((select) => {
    if (!select.dataset.themeSelect) {
      select.dataset.themeSelect = "1";
      const wrap = document.createElement("div");
      wrap.className = "theme-select";
      select.parentNode.insertBefore(wrap, select);
      wrap.appendChild(select);
      select.classList.add("theme-select-native");
      if (select.required) {
        select.required = false;
        select.dataset.themeRequired = "true";
      }
      const trigger = document.createElement("button");
      trigger.type = "button";
      trigger.className = "theme-select-trigger";
      trigger.setAttribute("aria-haspopup", "listbox");
      const menu = document.createElement("div");
      menu.className = "theme-select-menu hidden";
      menu.setAttribute("role", "listbox");
      wrap.append(trigger, menu);
      const close = () => { menu.classList.add("hidden"); trigger.setAttribute("aria-expanded", "false"); };
      const sync = () => {
        const options = [...select.options];
        const selected = options[select.selectedIndex];
        trigger.textContent = selected?.textContent?.trim() || "Seçiniz";
        trigger.setAttribute("aria-label", select.getAttribute("aria-label") || select.name || "Seçim yapın");
        menu.innerHTML = options.map((option, index) => `<button type="button" role="option" class="theme-select-option ${index === select.selectedIndex ? "selected" : ""}" data-index="${index}" ${option.disabled ? "disabled" : ""} aria-selected="${index === select.selectedIndex}">${esc(option.textContent.trim())}</button>`).join("");
        menu.querySelectorAll(".theme-select-option").forEach((item) => item.onclick = (event) => {
          event.stopPropagation();
          select.selectedIndex = Number(item.dataset.index);
          select.dispatchEvent(new Event("change", { bubbles: true }));
          sync(); close(); trigger.focus();
        });
      };
      trigger.onclick = (event) => {
        event.stopPropagation();
        const opening = menu.classList.contains("hidden");
        document.querySelectorAll(".theme-select-menu").forEach((other) => other.classList.add("hidden"));
        menu.classList.toggle("hidden", !opening);
        trigger.setAttribute("aria-expanded", String(opening));
        if (opening) menu.querySelector(".theme-select-option:not(:disabled)")?.focus();
      };
      trigger.onkeydown = (event) => {
        if (event.key === "ArrowDown" || event.key === "ArrowUp") { event.preventDefault(); trigger.click(); }
        if (event.key === "Escape") close();
      };
      select.addEventListener("change", sync);
      new MutationObserver(sync).observe(select, { childList: true });
      wrap._sync = sync;
      sync();
    } else select.closest(".theme-select")?._sync?.();
  });
}
function addDashboardCharts() {
  let anchor = $(".lower-grid"),
    d = S.dashboard || {};
  if (!anchor) return;
  let box = document.createElement("div");
  box.className = "grid-2";
  box.style.marginTop = "14px";
  let agents = S.agents.slice(0, 6);
  let agentBars = agents.length
    ? agents
        .map(
          (x) =>
            `<div class="bar-row"><span>${esc(x.name)}</span><div class="bar-bg"><div class="bar-fill" style="width:${x.avg_quality == null ? 0 : Math.max(2, Math.min(100, x.avg_quality))}%"></div></div><b>${x.avg_quality == null ? "—" : Math.round(x.avg_quality)}</b></div>`,
        )
        .join("")
    : '<div class="empty-state" style="padding:20px">Agent puanları analiz geldikçe görünür.</div>';
  let cats = d.quality_distribution || {},
    total = Object.values(cats).reduce((a, b) => a + b, 0),
    qualityRows = Object.entries(cats)
      .map(
        ([name, count]) =>
          `<div class="bar-row"><span>${name}</span><div class="bar-bg"><div class="bar-fill" style="width:${total ? (count / total) * 100 : 0}%;background:${name === "İYİ" ? "#31ae84" : name === "ORTA" ? "#6885ed" : name === "KÖTÜ" ? "#e4a449" : "#de716d"}"></div></div><b>${count}</b></div>`,
      )
      .join("");
  let violations = d.violation_categories || [];
  let maxV = Math.max(1, ...violations.map((x) => x.count));
  let violationRows = violations.length
    ? violations
        .slice(0, 5)
        .map(
          (x) =>
            `<div class="bar-row"><span>${esc(x.category)}</span><div class="bar-bg"><div class="bar-fill" style="width:${(x.count / maxV) * 100}%;background:#e4a449"></div></div><b>${x.count}</b></div>`,
        )
        .join("")
    : '<div class="empty-chart">Henüz ihlal analizi yok.</div>';
  box.innerHTML = `<div class="panel"><div class="panel-head"><div><div class="panel-title">Agent kalite performansı</div><div class="panel-sub">100 üzerinden AI kalite puanı</div></div><span class="tag">TOP ${agents.length}</span></div>${agentBars}</div><div style="display:grid;gap:13px"><div class="panel"><div class="panel-head"><div><div class="panel-title">Kalite puanı dağılımı</div><div class="panel-sub">AI tarafından puanlanan görüşmeler</div></div></div>${total ? qualityRows : '<div class="empty-chart">AI kalite puanı henüz yok.</div>'}</div><div class="panel"><div class="panel-head"><div><div class="panel-title">İhlal kategorileri</div><div class="panel-sub">Bağlamsal tespit sayısı</div></div></div>${violationRows}</div></div>`;
  anchor.after(box);
}
async function openAgent(id, offset = 0) {
  if (S.user?.role === "analyst") {
    toast("Agent profili Analist rolünde kullanılamaz. Kayıt için agent seçimini yükleme ekranından yapabilirsiniz.");
    return;
  }
  try {
    agentProfileData = await api(`/agents/${id}?limit=10&offset=${Math.max(0, Number(offset) || 0)}`);
    S.page = "agentProfile";
    $$(".nav-item").forEach((a) =>
      a.classList.toggle("active", a.dataset.page === "agents"),
    );
    $("#pageTitle").textContent = "Agent Profili";
    $("#pageSubtitle").textContent =
      `${agentProfileData.agent_code} · Görüşme geçmişi ve performans`;
    renderSafely();
  } catch (e) {
    toast(e.message);
  }
}
function bindPage() {
  $$("#pageBody [data-page]").forEach(
    (el) => (el.onclick = () => setPage(el.dataset.page)),
  );
  $$(".call-open").forEach(
    (el) => (el.onclick = () => openCall(el.dataset.id)),
  );
  $$(".agent-call-page").forEach((button) => {
    button.onclick = () => openAgent(agentProfileData.id, Number(button.dataset.offset || 0));
  });
  $$(".call-page").forEach((button) => {
    button.onclick = () => {
      S.callsPage = Math.max(1, S.callsPage + Number(button.dataset.pageStep || 0));
      renderSafely();
    };
  });
  $("#homeUpload")?.addEventListener("click", openUpload);
  $("#activateAllProviders")?.addEventListener("click", async (event) => {
    if (S.user?.role !== "master") return;
    if (!confirm("Yapılandırılmış sağlayıcılar için bağlantı testi yapılacak. Bazı testler API kotası veya ücret kullanabilir. Yalnızca başarılı testler etkinleştirilir; görev yönlendirmesi değişmez. Devam edilsin mi?")) return;

    const button = event.currentTarget;
    button.disabled = true;
    const originalText = button.textContent;
    button.textContent = "Bağlantılar test ediliyor…";
    const report = { enabled: [], failed: [], skipped: [] };
    try {
      const data = await api("/ai/providers");
      const providers = Array.isArray(data.providers) ? data.providers : [];
      const configured = providers.filter((provider) => provider.configured);
      report.skipped = providers.filter((provider) => !provider.configured).map((provider) => provider.label || provider.provider);

      for (let index = 0; index < configured.length; index += 1) {
        const provider = configured[index];
        const label = provider.label || provider.provider;
        button.textContent = `Test ediliyor ${index + 1}/${configured.length}…`;
        if (provider.active && provider.test_status === "passed") {
          report.enabled.push(label);
          continue;
        }
        try {
          const path = `/ai/providers/${encodeURIComponent(provider.provider)}`;
          await api(`${path}/test`, { method: "POST" });
          await api(path, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ active: true }),
          });
          report.enabled.push(label);
        } catch (error) {
          report.failed.push({ label, reason: error.message });
        }
      }
      S.integrationActivationReport = report;
      try { S.health = await api("/health"); } catch {}
      renderSafely();
      toast(`Etkin: ${report.enabled.length} · başarısız: ${report.failed.length} · atlanan: ${report.skipped.length}`);
    } catch (error) {
      button.disabled = false;
      button.textContent = originalText;
      toast(error.message);
    }
  });
  $("#activateOpenRouter")?.addEventListener("click", async (event) => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      await api("/ai/providers/openrouter/test", { method: "POST" });
      await api("/ai/providers/openrouter", { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ active: true }) });
      await api("/ai/routing", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ routing: { analysis: { primary_provider: "openrouter" } } }),
      });
      toast("OpenRouter bağlantısı başarılı; yeni analizler OpenRouter ile çalışacak. OpenAI ayarların korundu.");
      await refresh();
    } catch (error) {
      button.disabled = false;
      toast(error.message);
    }
  });
  $("#activateGroq")?.addEventListener("click", async (event) => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      await api("/ai/providers/groq/test", { method: "POST" });
      await api("/ai/providers/groq", { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ active: true }) });
      await api("/ai/routing", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ routing: { analysis: { primary_provider: "groq" } } }),
      });
      toast("Groq bağlantısı başarılı; yeni analizler Groq ile çalışacak. Diğer AI ayarların korundu.");
      await refresh();
    } catch (error) {
      button.disabled = false;
      toast(error.message);
    }
  });
  $("#activateClaude")?.addEventListener("click", async (event) => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      await api("/ai/providers/anthropic/test", { method: "POST" });
      await api("/ai/providers/anthropic", { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ active: true }) });
      await api("/ai/routing", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ routing: { analysis: { primary_provider: "anthropic" } } }),
      });
      toast("Claude bağlantısı başarılı; yeni analizlerde ana sağlayıcı Claude oldu. OpenAI, Groq ve OpenRouter ayarların korundu.");
      await refresh();
    } catch (error) {
      button.disabled = false;
      toast(error.message);
    }
  });
  $("#activateGemini")?.addEventListener("click", async (event) => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      await api("/ai/providers/gemini/test", { method: "POST" });
      await api("/ai/providers/gemini", { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ active: true }) });
      await api("/ai/routing", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ routing: { analysis: { primary_provider: "gemini" } } }),
      });
      toast("Gemini bağlantısı doğrulandı; yeni görüşme analizleri Gemini ile çalışacak. Diğer sağlayıcı ayarların korundu.");
      await refresh();
    } catch (error) {
      button.disabled = false;
      toast(error.message);
    }
  });
  $("#activateXAI")?.addEventListener("click", async (event) => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      await api("/ai/providers/xai/test", { method: "POST" });
      await api("/ai/providers/xai", { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ active: true }) });
      await api("/ai/routing", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ routing: { analysis: { primary_provider: "xai", alternative_provider: "openrouter", compare_enabled: true, fallback_on_error: true } } }),
      });
      toast("Grok bağlantısı doğrulandı; yeni analizlerde Grok ana, OpenRouter yedek sağlayıcı oldu.");
      await refresh();
    } catch (error) {
      button.disabled = false;
      toast(error.message);
    }
  });
  $("#activateOpenAI")?.addEventListener("click", async (event) => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      await api("/ai/providers/openai/test", { method: "POST" });
      await api("/ai/providers/openai", { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ active: true }) });
      await api("/ai/routing", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ routing: { analysis: { primary_provider: "openai", alternative_provider: "openrouter", fallback_on_error: true } } }),
      });
      toast("OpenAI bağlantısı doğrulandı ve etkinleştirildi; OpenRouter yedek olarak kaldı.");
      await refresh();
    } catch (error) {
      button.disabled = false;
      toast(error.message);
    }
  });
  $("#activateGladia")?.addEventListener("click", async (event) => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      await api("/ai/providers/gladia/test", { method: "POST" });
      await api("/ai/providers/gladia", { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ active: true }) });
      toast("Gladia bağlantısı doğrulandı; ses tanımada yedek sağlayıcı olarak etkinleştirildi.");
      await refresh();
    } catch (error) {
      button.disabled = false;
      toast(error.message);
    }
  });
  $$(".call-delete").forEach(
    (el) =>
      (el.onclick = async () => {
        const id = el.dataset.id;
        if (!confirm(`${id} görüşmesinin ses dosyası ve analiz bilgileri kalıcı olarak silinsin mi?`)) return;
        try {
          await api("/calls/" + encodeURIComponent(id), { method: "DELETE" });
          toast("Görüşme ve ses dosyası silindi");
          await refresh();
        } catch (e) {
          toast(e.message);
        }
      }),
  );
  $$(".call-important").forEach((checkbox) => (checkbox.onchange = async () => {
    const important = checkbox.checked;
    checkbox.disabled = true;
    try {
      await api(`/calls/${encodeURIComponent(checkbox.dataset.id)}/important`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ important }),
      });
      S.callsPage = 1;
      toast(important ? "Önemli olarak işaretlendi ve listenin başına taşındı" : "Önemli işareti kaldırıldı");
      await refresh();
    } catch (error) {
      checkbox.checked = !important;
      checkbox.disabled = false;
      toast(error.message);
    }
  }));
  $$(".agent-open").forEach(
    (el) => (el.onclick = () => openAgent(el.dataset.id)),
  );
  $("#backAgents")?.addEventListener("click", () => setPage("agents"));
  $("#auditRefresh")?.addEventListener("click", loadAudit);
  $("#downloadBackup")?.addEventListener("click", async () => {
    const state = $("#backupState"); state.textContent = "Yedek hazırlanıyor…";
    try {
      const response = await fetch("/api/backups/download", { headers: auth() });
      if (!response.ok) throw Error("Yedek indirilemedi");
      const blob = await response.blob(); const url = URL.createObjectURL(blob);
      const a = document.createElement("a"); a.href = url; a.download = "vy-speech-ai-yedek.zip"; a.click();
      URL.revokeObjectURL(url); state.textContent = "Yedek indirildi.";
    } catch (error) { state.textContent = error.message; }
  });
  $$(".export-link").forEach(
    (btn) =>
      (btn.onclick = async () => {
        let format = btn.dataset.format;
        try {
          let r = await fetch("/api/reports/calls." + format, {
            headers: auth(),
          });
          if (!r.ok) throw Error("Rapor indirilemedi");
          let blob = await r.blob(),
            url = URL.createObjectURL(blob),
            a = document.createElement("a");
          a.href = url;
          a.download = "vy-speech-ai-calls." + format;
          a.click();
          URL.revokeObjectURL(url);
        } catch (x) {
          toast(x.message);
        }
      }),
  );
  let del = $("#deleteCall");
  if (del)
    del.onclick = async () => {
      if (
        !confirm(
          "Bu görüşmenin ses dosyası ve analiz bilgileri kalıcı olarak silinsin mi?",
        )
      )
        return;
      try {
        await api("/calls/" + encodeURIComponent(del.dataset.id), {
          method: "DELETE",
        });
        toast("Görüşme silindi");
        await refresh();
        setPage("recordings");
      } catch (x) {
        toast(x.message);
      }
    };
  let sf = $("#retentionForm");
  if (sf)
    sf.onsubmit = async (e) => {
      e.preventDefault();
      try {
        let d = await api("/settings/data", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            retention_days: Number(sf.elements.retention_days.value),
          }),
        });
        $("#retentionState").textContent = d.auto_delete
          ? "Otomatik silme açık"
          : "Otomatik silme kapalı";
        toast("Saklama politikası kaydedildi");
      } catch (x) {
        toast(x.message);
      }
    };
  const uploadLimitForm = $("#uploadLimitForm");
  if (uploadLimitForm)
    uploadLimitForm.onsubmit = async (e) => {
      e.preventDefault();
      const saveButton = uploadLimitForm.querySelector("button");
      saveButton.disabled = true;
      try {
        const policy = await api("/settings/upload-policy", {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ limit_enabled: uploadLimitForm.elements.limit_enabled.checked }),
        });
        S.uploadLimitEnabled = !!policy.limit_enabled;
        S.uploadMaxFiles = Number(policy.max_files) || 3;
        $("#uploadLimitState").textContent = S.uploadLimitEnabled
          ? `Sınır açık: bir seferde en fazla ${S.uploadMaxFiles} kayıt.`
          : "Sınır kapalı: çoklu seçim sınırlanmıyor.";
        updateUploadLimitHint();
        toast("Ses yükleme sınırı kaydedildi.");
      } catch (error) {
        toast(error.message);
      } finally {
        saveButton.disabled = false;
      }
    };
  let qgf = $("#qcGuideForm");
  if (qgf)
    qgf.onsubmit = async (e) => {
      e.preventDefault();
      try {
        let result = await api("/settings/qc-guideline", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text: qgf.elements.text.value }),
        });
        $("#qcGuideState").textContent = result.characters ? `${result.characters} karakter kaydedildi` : "Metin kaydedilmedi; kontrol belirsiz kalacak";
        toast("QC Leitfaden kaydedildi. Yeni analizlerde kullanılacak.");
      } catch (x) {
        toast(x.message);
      }
    };
  let weightsForm = $("#qualityWeightsForm");
  if (weightsForm)
    weightsForm.onsubmit = async (e) => {
      e.preventDefault();
      const weights = Object.fromEntries([...new FormData(weightsForm)].map(([key, value]) => [key, Number(value)]));
      if (Object.values(weights).reduce((sum, value) => sum + value, 0) !== 100) {
        $("#qualityWeightsState").textContent = "Toplam 100 olmalı.";
        return;
      }
      try {
        await api("/settings/quality-weights", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ weights }) });
        $("#qualityWeightsState").textContent = "Kaydedildi. Yeni analizlerde uygulanır.";
        toast("Kalite kriterleri güncellendi");
      } catch (x) { toast(x.message); }
    };
  let uf = $("#userForm");
  let adminPasswordForm = $("#adminPasswordForm");
  uf?.querySelectorAll("input[readonly]").forEach((input) => input.addEventListener("focus", () => input.removeAttribute("readonly"), { once: true }));
  if (adminPasswordForm) adminPasswordForm.onsubmit = async (e) => {
    e.preventDefault();
    const fields = Object.fromEntries(new FormData(adminPasswordForm));
    if (fields.new_password !== fields.confirm_password) {
      toast("Yeni parolalar aynı değil.");
      return;
    }
    if (fields.new_password.length < 12 || fields.new_password.length > 256) {
      toast("Yeni parola 12–256 karakter arasında olmalı.");
      return;
    }
    try {
      await api("/users/environment/password", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ current_password: fields.current_password, new_password: fields.new_password }),
      });
      adminPasswordForm.reset();
      toast("Yönetici parolası değiştirildi. Chrome'daki kayıtlı parolayı da güncelle.");
      await loadUsers();
    } catch (error) {
      toast(error.message);
    }
  };
  const newUserPassword = $("#newUserPassword"), toggleNewUserPassword = $("#toggleNewUserPassword");
  if (newUserPassword && toggleNewUserPassword) toggleNewUserPassword.onclick = () => {
    const reveal = newUserPassword.type === "password";
    newUserPassword.type = reveal ? "text" : "password";
    toggleNewUserPassword.textContent = reveal ? "Gizle" : "Göster";
  };
  if (uf)
    uf.onsubmit = async (e) => {
      e.preventDefault();
      try {
        await api("/users", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            username: new FormData(uf).get("new_account_username"),
            password: new FormData(uf).get("new_account_password"),
            role: new FormData(uf).get("role"),
          }),
        });
        uf.reset();
        loadUsers();
        toast("Kullanıcı oluşturuldu");
      } catch (x) {
        toast(x.message);
      }
    };
  let af = $("#agentForm");
  if (af) {
    const manualId = $("#manualAgentId"), codeInput = $("#agentCodeInput");
    manualId.onchange = () => { codeInput.disabled = !manualId.checked; codeInput.required = manualId.checked; if (!manualId.checked) codeInput.value = ""; };
    af.onsubmit = async (e) => {
      e.preventDefault();
      try {
        await api("/agents", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(Object.fromEntries(new FormData(af))),
        });
        toast("Agent eklendi");
        refresh();
      } catch (x) {
        toast(x.message);
      }
    };
  }
  $$(".agent-toggle").forEach((el) => el.onclick = async () => {
    const active = el.dataset.active === "true";
    if (!active && !confirm("Bu Agent devre dışı bırakılsın mı?")) return;
    try {
      await api(`/agents/${el.dataset.id}/active`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ active }) });
      toast(active ? "Agent etkinleştirildi" : "Agent devre dışı bırakıldı");
      refresh();
    } catch (x) { toast(x.message); }
  });
  $$(".agent-hard-delete").forEach((el) => el.onclick = async () => {
    const name = el.dataset.name;
    if (!confirm(`${name} kalıcı olarak silinsin mi? Eski görüşme ve ses kayıtları korunur, Agent bağlantısı kaldırılır.`)) return;
    try {
      await api(`/agents/${el.dataset.id}/permanent`, { method: "DELETE" });
      toast("Agent kalıcı olarak silindi; geçmiş görüşmeler korundu");
      refresh();
    } catch (x) { toast(x.message); }
  });
  const importButton = $("#phraseImportButton"), importFile = $("#phraseImportFile");
  if (importButton && importFile) {
    importButton.onclick = () => importFile.click();
    importFile.onchange = async () => {
      const file = importFile.files?.[0];
      if (!file) return;
      try {
        if (file.size > 1024 * 1024) throw Error("Metin dosyası en fazla 1 MB olabilir.");
        const text = (await file.text()).replace(/^\uFEFF/, "");
        const lines = text.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
        const phrases = [...new Map(lines.map((line) => [line.toLocaleLowerCase("de-DE"), line])).values()];
        if (!phrases.length) throw Error("Dosyada aktarılacak ifade yok.");
        if (phrases.length > 800) throw Error("Bir dosyada en fazla 800 benzersiz ifade olabilir.");
        if (phrases.some((phrase) => phrase.length > 450)) throw Error("Her ifade en fazla 450 karakter olabilir.");
        const severity = $("#phraseImportSeverity").value;
        if (!confirm(`${file.name} dosyasındaki ${phrases.length} benzersiz ifade ${severity} önemle eklensin mi? Zaten kayıtlı ifadeler atlanır.`)) return;
        const result = await api("/forbidden-phrases/import", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ phrases, severity }) });
        await loadPhrases(true);
        toast(`${result.inserted} ifade eklendi; ${result.skipped} tekrar atlandı.`);
      } catch (error) { toast(error.message); }
      finally { importFile.value = ""; }
    };
  }
  let pf = $("#phraseForm");
  if (pf)
    pf.onsubmit = async (e) => {
      e.preventDefault();
      try {
        await api("/forbidden-phrases", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(Object.fromEntries(new FormData(pf))),
        });
        pf.reset();
        await loadPhrases(true);
        toast("İfade eklendi");
      } catch (x) {
        toast(x.message);
      }
    };
  let translateTranscript = $("#translateTranscript");
  if (translateTranscript) translateTranscript.onclick = async () => {
    const id = detailCall?.call_id;
    if (!id) return;
    translateTranscript.disabled = true;
    translateTranscript.textContent = "Çevriliyor…";
    try {
      const result = await api(`/calls/${encodeURIComponent(id)}/translate`, { method: "POST" });
      toast(`${result.translated_segments} konuşma parçası Türkçeye çevrildi`);
      await openCall(id);
    } catch (error) {
      toast(error.message);
      translateTranscript.disabled = false;
      translateTranscript.textContent = "Yeniden dene";
    }
  };
  let externalSaleForm = $("#externalSaleForm");
  if (externalSaleForm) externalSaleForm.onsubmit = async (event) => {
    event.preventDefault();
    try {
      await api(`/calls/${encodeURIComponent(detailCall.call_id)}/external-sale`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(Object.fromEntries(new FormData(externalSaleForm))) });
      toast("Harici satış kaydı AI sonucu ile karşılaştırıldı"); await openCall(detailCall.call_id);
    } catch (error) { toast(error.message); }
  };
  let re = $("#reanalyze");
  if (re)
    re.onclick = async () => {
      try {
        let r = await api(
          `/calls/${encodeURIComponent(re.dataset.id)}/reanalyze`,
          { method: "POST" },
        );
        toast(r.message);
        refresh();
      } catch (x) {
        toast(x.message);
      }
    };
  let back = $("#backCalls");
  if (back)
    back.onclick = () => {
      detailCall = null;
      setPage("recordings");
    };
  $$(".seek").forEach((x) => (x.onclick = () => {
    const player = $("audio[data-call-id]");
    const time = Math.max(0, Number(x.dataset.time) || 0);
    if (player) {
      const jump = () => {
        player.currentTime = Math.min(time, Number.isFinite(player.duration) ? player.duration : time);
        player.play().catch(() => {});
      };
      if (player.readyState >= 1) jump();
      else player.addEventListener("loadedmetadata", jump, { once: true });
    }
    const segmentId = x.dataset.segmentId;
    if (segmentId) {
      const target = $$(".transcript [data-segment-id]").find((row) => row.dataset.segmentId === segmentId);
      if (target) {
        target.scrollIntoView({ behavior: "smooth", block: "center" });
        target.classList.add("transcript-segment-active");
        setTimeout(() => target.classList.remove("transcript-segment-active"), 1800);
      }
    }
  }));
  $("#logoutSettings")?.addEventListener("click", logout);
}
let detailCall = null,
  activeAudioObjectUrl = null,
  detailPollTimer = null;
async function loadCallAudio(restore = null) {
  let player = $("audio[data-call-id]");
  if (!player) return;
  try {
    let r = await fetch(
      "/api/calls/" + encodeURIComponent(player.dataset.callId) + "/audio",
      { headers: auth() },
    );
    if (!r.ok)
      throw Error(
        r.status === 401
          ? "Oturum sona ermiş. Yeniden giriş yapın."
          : "Ses kaydı açılamadı.",
      );
    let blob = await r.blob(),
      url = URL.createObjectURL(blob);
    if (activeAudioObjectUrl) URL.revokeObjectURL(activeAudioObjectUrl);
    activeAudioObjectUrl = url;
    player.src = url;
    player.load();
    if (restore) {
      player.addEventListener(
        "loadedmetadata",
        () => {
          player.currentTime = Math.min(
            restore.time || 0,
            player.duration || 0,
          );
          if (restore.playing) player.play().catch(() => {});
        },
        { once: true },
      );
    }
  } catch (e) {
    toast(e.message);
  }
}
function scheduleDetailPoll(id) {
  clearTimeout(detailPollTimer);
  if (
    !detailCall ||
    detailCall.call_id !== id ||
    !$("audio[data-call-id]") ||
    !["queued", "processing"].includes(detailCall.status)
  )
    return;
  detailPollTimer = setTimeout(async () => {
    if (!detailCall || detailCall.call_id !== id || !$("audio[data-call-id]"))
      return;
    try {
      let updated = await api("/calls/" + encodeURIComponent(id));
      if (updated.status !== detailCall.status) {
        let player = $("audio[data-call-id]"),
          restore = player
            ? { time: player.currentTime, playing: !player.paused }
            : null;
        await openCall(id, restore);
        refresh(false);
      } else {
        detailCall = updated;
        scheduleDetailPoll(id);
      }
    } catch (e) {
      if (S.token) toast(e.message);
    }
  }, 5000);
}
async function openCall(id, restore = null) {
  $("#mainContent").classList.remove("home-mode");
  $(".layout").classList.remove("home-mode");
  clearTimeout(detailPollTimer);
  try {
    detailCall = await api("/calls/" + encodeURIComponent(id));
    $("#pageBody").innerHTML = detail(detailCall);
    if (["admin", "master"].includes(S.user?.role)) {
      let del = document.createElement("button");
      del.id = "deleteCall";
      del.className = "secondary danger-outline";
      del.dataset.id = id;
      del.textContent = "Görüşmeyi sil";
      $("#reanalyze")?.insertAdjacentElement("afterend", del);
    }
    bindPage();
    loadCallAudio(restore);
    scheduleDetailPoll(id);
  } catch (e) {
    toast(e.message);
  }
}
async function openUpload() {
  if (!S.agents.length) refresh();
  try {
    const policy = await api("/upload-policy");
    S.uploadLimitEnabled = !!policy.limit_enabled;
    S.uploadMaxFiles = Number(policy.max_files) || 3;
    updateUploadLimitHint();
  } catch (error) {
    toast(error.message);
  }
  $("#uploadModal").classList.remove("hidden");
}
function updateUploadLimitHint() {
  const hint = $("#uploadLimitHint");
  if (!hint) return;
  hint.textContent = S.uploadLimitEnabled
    ? `Bir seferde en fazla ${S.uploadMaxFiles} ses kaydı · Dosya başına maks. 250 MB`
    : "Birden fazla MP3, WAV, M4A veya WMA · Dosya başına maks. 250 MB";
}
function logout() {
  api("/auth/logout", { method: "POST" }).catch(() => {});
  S.token = "";
  sessionStorage.clear();
  showLogin();
}
$$(".nav-item").forEach((a) => (a.onclick = () => setPage(a.dataset.page)));
$$(".notice-link").forEach((a) => (a.onclick = () => setPage(a.dataset.page)));
$("#brandHome").onclick = (e) => {
  e.preventDefault();
  $(".sidebar").classList.remove("open");
  setPage("home");
};
$("#refresh").onclick = refresh;
$("#uploadOpen").onclick = openUpload;
$("#noticeClose").onclick = () => $("#aiNotice").classList.add("hidden");
$("#mobileMenu").onclick = () => $(".sidebar").classList.toggle("open");
$("#logout").onclick = logout;
$("#floatingChatLauncher").onclick = () => {
  const panel = $("#floatingChatPanel");
  panel.classList.remove("hidden");
  $("#floatingChatRoot").classList.add("is-open");
  renderChatWidget();
  refreshChatUnread();
  if (S.chatWith || S.chatGroupId) loadChatMessages(true); else loadChatUsers();
};
$("#chatWidgetClose").onclick = () => {
  $("#floatingChatPanel").classList.add("hidden");
  $("#floatingChatRoot").classList.remove("is-open");
  S.chatWith = "";
  S.chatType = "direct";
  S.chatGroupId = null;
  S.chatGroupName = "";
  S.chatQuery = "";
  S.chatMessages = [];
};
$("#chatWidgetClose").onkeydown = (event) => {
  if (event.key === "Enter" || event.key === " ") {
    event.preventDefault();
    $("#chatWidgetClose").click();
  }
};
$("#floatingChatRoot").addEventListener("click", (event) => event.stopPropagation());
document.addEventListener("click", () => {
  const panel = $("#floatingChatPanel");
  if (!panel || panel.classList.contains("hidden")) return;
  panel.classList.add("hidden");
  $("#floatingChatRoot").classList.remove("is-open");
  S.chatWith = "";
  S.chatType = "direct";
  S.chatGroupId = null;
  S.chatGroupName = "";
  S.chatQuery = "";
  S.chatMessages = [];
});
$("#topAvatar").onclick = (event) => {
  event.stopPropagation();
  $("#avatarMenu").classList.toggle("hidden");
};
$("#avatarUploadAction").onclick = () => {
  $("#avatarMenu").classList.add("hidden");
  $("#avatarFileInput").click();
};
$("#avatarRemoveAction").onclick = () => {
  try { localStorage.removeItem(avatarKey()); } catch {}
  updateAvatarDisplay();
  $("#avatarMenu").classList.add("hidden");
  toast("Profil fotoğrafı kaldırıldı.");
};
$("#avatarFileInput").onchange = (event) => {
  installProfilePhoto(event.target.files?.[0]);
  event.target.value = "";
};
function updateGlobalSearch(query) {
  const box = $("#searchResults"), q = query.trim().toLocaleLowerCase("tr");
  if (!q) { box.classList.add("hidden"); box.innerHTML = ""; return; }
  const calls = S.calls.filter((c) => `${c.call_id} ${c.filename} ${c.agent_name || ""} ${c.agent_code || ""}`.toLocaleLowerCase("tr").includes(q)).slice(0, 6);
  const agents = S.agents.filter((a) => `${a.name} ${a.agent_code}`.toLocaleLowerCase("tr").includes(q)).slice(0, 4);
  box.innerHTML = [...calls.map((c) => `<button type="button" class="search-result" data-result="call" data-id="${esc(c.call_id)}"><span class="search-result-icon">♫</span><span><b>${esc(c.call_id)}</b><small>${esc(c.agent_name || "Agent atanmamış")} · ${esc(c.filename)}</small></span></button>`), ...agents.map((a) => `<button type="button" class="search-result" data-result="agent" data-id="${a.id}"><span class="search-result-icon">♙</span><span><b>${esc(a.name)}</b><small>Agent · ${esc(a.agent_code)}</small></span></button>`)].join("") || '<div class="search-empty">Eşleşen görüşme veya Agent bulunamadı.</div>';
  box.classList.remove("hidden");
}
document.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); $("#searchInput").focus(); }
});
$("#searchInput").oninput = (e) => {
  S.search = e.target.value;
  updateGlobalSearch(e.target.value);
  if (["recordings", "analyses", "quality"].includes(S.page)) renderSafely();
};
$("#searchResults").onclick = (e) => {
  const result = e.target.closest("[data-result]"); if (!result) return;
  $("#searchResults").classList.add("hidden");
  if (result.dataset.result === "call") openCall(result.dataset.id); else openAgent(result.dataset.id);
};
document.addEventListener("click", (e) => {
  if (!e.target.closest(".search")) $("#searchResults").classList.add("hidden");
  if (!e.target.closest(".notification-wrap")) $("#notificationPanel")?.classList.add("hidden");
  if (!e.target.closest(".avatar-picker")) $("#avatarMenu")?.classList.add("hidden");
});
$("#nav").onclick = (e) => {
  if (e.target.closest(".nav-item")) $(".sidebar").classList.remove("open");
};
$$(".close-modal").forEach(
  (b) => (b.onclick = () => $("#uploadModal").classList.add("hidden")),
);
$("#uploadForm").onsubmit = async (e) => {
  e.preventDefault();
  let form = e.currentTarget,
    files = [...$("#dropZone input").files],
    base = new FormData(form),
    button = form.querySelector("button.primary");
  if (!files.length) return;
  try {
    const policy = await api("/upload-policy");
    S.uploadLimitEnabled = !!policy.limit_enabled;
    S.uploadMaxFiles = Number(policy.max_files) || 3;
    updateUploadLimitHint();
  } catch (error) {
    $("#uploadError").textContent = error.message;
    return;
  }
  if (S.uploadLimitEnabled && files.length > S.uploadMaxFiles) {
    const message = `Bir seferde en fazla ${S.uploadMaxFiles} ses kaydı seçebilirsiniz. Bu sınırı Sistem Ayarları'ndan açıp kapatabilirsiniz.`;
    $("#dropZone input").value = "";
    $("#fileName").textContent = "";
    $("#uploadError").textContent = message;
    toast(message);
    return;
  }
  if (!base.get("agent_id")) {
    toast("Kuyruğa eklemeden önce Agent seçmelisiniz.");
    $("#uploadAgent").focus();
    return;
  }
  button.disabled = true;
  button.textContent = "Yükleniyor…";
  $("#uploadError").textContent = "";
  try {
    let occurred = base.get("occurred_at");
    for (let i = 0; i < files.length; i++) {
      let fd = new FormData();
      fd.append("file", files[i]);
      fd.append("consent_confirmed", "true");
      if (base.get("agent_id")) fd.append("agent_id", base.get("agent_id"));
      let manualId = base.get("call_id");
      if (manualId)
        fd.append(
          "call_id",
          files.length === 1 ? manualId : `${manualId}-${i + 1}`,
        );
      if (occurred) fd.append("occurred_at", new Date(occurred).toISOString());
      let r = await fetch("/api/calls/upload", {
          method: "POST",
          headers: auth(),
          body: fd,
        }),
        data = await r.json();
      if (!r.ok)
        throw Error(`${files[i].name}: ${data.detail || "Yükleme başarısız"}`);
    }
    $("#uploadModal").classList.add("hidden");
    form.reset();
    $("#fileName").textContent = "";
    toast(`${files.length} kayıt analiz kuyruğuna eklendi`);
    await refresh();
  } catch (x) {
    const message = x.message || "Yükleme başarısız";
    if (/daha önce yüklen|zaten yükl|duplicate|aynı ses/i.test(message)) {
      $("#uploadError").textContent = "";
      toast("Bu ses kaydı daha önce yüklendi.");
    } else {
      $("#uploadError").textContent = message;
    }
  } finally {
    button.disabled = false;
    button.innerHTML = "Kuyruğa ekle <span>→</span>";
  }
};
const dz = $("#dropZone"),
  fileInput = dz.querySelector("input");
fileInput.onchange = () => {
  const selected = [...fileInput.files];
  if (S.uploadLimitEnabled && selected.length > S.uploadMaxFiles) {
    fileInput.value = "";
    $("#fileName").textContent = "";
    const message = `Bir seferde en fazla ${S.uploadMaxFiles} ses kaydı seçebilirsiniz. Bu sınırı Sistem Ayarları'ndan değiştirebilirsiniz.`;
    $("#uploadError").textContent = message;
    toast(message);
    return;
  }
  $("#uploadError").textContent = "";
  $("#fileName").textContent = selected.length > 1
    ? `${selected.length} kayıt seçildi`
    : selected[0]?.name || "";
};
dz.ondragover = (e) => {
  e.preventDefault();
  dz.style.borderColor = "#6684f4";
  dz.style.background = "#f3f6ff";
};
dz.ondragleave = () => {
  dz.style.borderColor = "";
  dz.style.background = "";
};
dz.ondrop = (e) => {
  e.preventDefault();
  dz.style.borderColor = "";
  dz.style.background = "";
  if (e.dataTransfer.files.length) {
    fileInput.files = e.dataTransfer.files;
    fileInput.dispatchEvent(new Event("change"));
  }
};
const loginPassword = $("#loginPassword"), toggleLoginPassword = $("#toggleLoginPassword");
if (loginPassword && toggleLoginPassword) toggleLoginPassword.onclick = () => {
  const reveal = loginPassword.type === "password";
  loginPassword.type = reveal ? "text" : "password";
  toggleLoginPassword.textContent = reveal ? "Gizle" : "Göster";
};
$("#loginForm").onsubmit = async (e) => {
  e.preventDefault();
  let f = new FormData(e.currentTarget);
  try {
    let r = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(Object.fromEntries(f)),
      });
    const responseText = await r.text();
    let d;
    try {
      d = responseText ? JSON.parse(responseText) : {};
    } catch {
      if (r.status === 401 && /unauthorized/i.test(responseText)) {
        throw Error("Cloudflare erişim doğrulaması bu isteği engelledi. Tünel adresini açıp izinli e-posta ile gelen kodu doğrulayın, ardından yeniden giriş yapın.");
      }
      throw Error(`Sunucudan beklenmeyen yanıt geldi (HTTP ${r.status}).`);
    }
    if (!r.ok) throw Error(d.detail || "Giriş başarısız");
    S.token = d.token;
    S.user = d.user;
    sessionStorage.setItem("ys_token", S.token);
    sessionStorage.setItem("ys_user", JSON.stringify(S.user));
    $("#userName").textContent = S.user.username;
    applyRole();
    $("#login").classList.add("hidden");
    refreshChatUnread();
    refresh();
  } catch (x) {
    $("#loginError").textContent = x.message;
  }
};
async function boot() {
  let d = new Date();
  $("#dateLabel").textContent = new Intl.DateTimeFormat("tr-TR", {
    weekday: "long",
    day: "numeric",
    month: "long",
    year: "numeric",
  })
    .format(d)
    .toLocaleUpperCase("tr-TR");
  if (!S.token) {
    showLogin();
    fetch("/api/health").then((x) => x.json()).then((health) => {
      S.health = health;
      $("#aiNotice")?.classList.toggle("hidden", health.ai_configured === true || !["admin", "master"].includes(S.user?.role));
    }).catch(() => {});
    return;
  }
  $("#login").classList.add("hidden");
  if (S.user) {
    $("#userName").textContent = S.user.username;
    applyRole();
  }
  // Paint the shell and current page immediately. A slow API must not leave
  // the workspace looking like an empty page after refresh.
  renderSafely();
  fetch("/api/health").then((x) => x.json()).then((health) => {
    S.health = health;
    $("#aiNotice")?.classList.toggle("hidden", health.ai_configured === true || !["admin", "master"].includes(S.user?.role));
  }).catch(() => {});
  refreshChatUnread();
  refresh();
}
boot();
setInterval(() => {
  if (!S.token) return;
  if (!$("#floatingChatPanel").classList.contains("hidden")) {
    if (S.chatWith || S.chatGroupId) loadChatMessages(true);
    else loadChatUsers();
  } else refreshChatUnread();
}, 5000);
