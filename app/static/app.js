/* Client-side interactive renderer for Intervals.icu × Garmin Cantonese Dashboard.
   Supports both:
   1. Live API mode (`GET /api/dashboard` with one-click live refresh & anonymous toggle)
   2. Static GitHub Pages snapshot mode (`window.__PRELOADED_DATA__` or `./data.json`) */

(function () {
  "use strict";

  const state = {
    data: null,
    anon: new URLSearchParams(window.location.search).get("anon") === "1",
    token: new URLSearchParams(window.location.search).get("token") || "",
    bbDay: "today",
    trendMode: "load",
    selectedSplit: 0,
    isStaticOnly: false,
  };

  function esc(val) {
    if (val === null || val === undefined) return "";
    return String(val)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function showError(msg) {
    const el = document.getElementById("error-banner");
    if (!msg) {
      el.hidden = true;
      el.textContent = "";
    } else {
      el.hidden = false;
      el.textContent = msg;
    }
  }

  // Theme Toggle
  const savedTheme = localStorage.getItem("ig_dash_theme") || "dark";
  document.documentElement.setAttribute("data-theme", savedTheme);
  const btnTheme = document.getElementById("btn-theme");
  function syncThemeBtn() {
    const cur = document.documentElement.getAttribute("data-theme");
    btnTheme.textContent = cur === "dark" ? "淺色主題" : "深色主題";
  }
  syncThemeBtn();
  btnTheme.addEventListener("click", () => {
    const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem("ig_dash_theme", next);
    syncThemeBtn();
  });

  // Tabs
  const tabBtns = document.querySelectorAll(".tab-btn");
  tabBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.getAttribute("data-target");
      tabBtns.forEach((b) => b.setAttribute("aria-selected", String(b === btn)));
      document.querySelectorAll(".tab-panel").forEach((panel) => {
        panel.hidden = panel.id !== targetId;
      });
    });
  });

  // Segmented controls
  document.getElementById("seg-bb-today").addEventListener("click", () => {
    state.bbDay = "today";
    document.getElementById("seg-bb-today").dataset.active = "true";
    document.getElementById("seg-bb-yest").dataset.active = "false";
    renderBodyBattery();
  });
  document.getElementById("seg-bb-yest").addEventListener("click", () => {
    state.bbDay = "yesterday";
    document.getElementById("seg-bb-today").dataset.active = "false";
    document.getElementById("seg-bb-yest").dataset.active = "true";
    renderBodyBattery();
  });

  document.getElementById("seg-trend-load").addEventListener("click", () => {
    state.trendMode = "load";
    document.getElementById("seg-trend-load").dataset.active = "true";
    document.getElementById("seg-trend-rec").dataset.active = "false";
    renderTrendChart();
  });
  document.getElementById("seg-trend-rec").addEventListener("click", () => {
    state.trendMode = "recovery";
    document.getElementById("seg-trend-load").dataset.active = "false";
    document.getElementById("seg-trend-rec").dataset.active = "true";
    renderTrendChart();
  });

  // Anonymous Toggle
  const btnAnon = document.getElementById("btn-anon");
  function syncAnonBtn() {
    btnAnon.setAttribute("aria-pressed", String(state.anon));
    btnAnon.textContent = state.anon ? "匿名分享：開" : "匿名分享：關";
  }
  syncAnonBtn();
  btnAnon.addEventListener("click", () => {
    state.anon = !state.anon;
    syncAnonBtn();
    const url = new URL(window.location.href);
    if (state.anon) url.searchParams.set("anon", "1");
    else url.searchParams.delete("anon");
    window.history.replaceState({}, "", url);

    if (state.isStaticOnly && state.data) {
      renderAll();
    } else {
      loadDashboard(false);
    }
  });

  // Refresh Button
  const btnRefresh = document.getElementById("btn-refresh");
  btnRefresh.addEventListener("click", () => {
    loadDashboard(true);
  });

  async function loadDashboard(forceRefresh) {
    if (window.__PRELOADED_DATA__ && !forceRefresh) {
      state.data = window.__PRELOADED_DATA__;
      state.isStaticOnly = true;
      btnRefresh.hidden = true;
      renderAll();
      return;
    }

    btnRefresh.disabled = true;
    btnRefresh.textContent = forceRefresh ? "正在拉取最新 API…" : "載入中…";
    showError("");

    try {
      const params = new URLSearchParams();
      if (forceRefresh) params.set("refresh", "true");
      if (state.anon) params.set("anon", "true");
      if (state.token) params.set("token", state.token);

      const resp = await fetch(`./api/dashboard?${params.toString()}`, { cache: "no-store" });
      if (resp.status === 401) {
        const entered = window.prompt("此儀表板受通行碼保護，請輸入存取通行碼 (DASHBOARD_ACCESS_TOKEN)：");
        if (entered) {
          state.token = entered.trim();
          btnRefresh.disabled = false;
          return loadDashboard(forceRefresh);
        }
        throw new Error("未授權：需要有效存取通行碼。");
      }
      if (!resp.ok) {
        // Fallback to static ./data.json if hosted on GitHub Pages
        const staticResp = await fetch("./data.json", { cache: "no-store" });
        if (staticResp.ok) {
          state.data = await staticResp.json();
          state.isStaticOnly = true;
          btnRefresh.hidden = true;
          renderAll();
          return;
        }
        throw new Error(`API 請求失敗 (HTTP ${resp.status})`);
      }

      state.data = await resp.json();
      state.isStaticOnly = false;
      if (state.data.activity && state.data.activity.splits && state.data.activity.splits.length > 0) {
        state.selectedSplit = state.data.activity.splits.length - 1;
      }
      renderAll();
    } catch (err) {
      try {
        const staticResp = await fetch("./data.json", { cache: "no-store" });
        if (staticResp.ok) {
          state.data = await staticResp.json();
          state.isStaticOnly = true;
          btnRefresh.hidden = true;
          renderAll();
          return;
        }
      } catch (_) {}
      showError(`無法載入數據：${err.message || err}`);
    } finally {
      btnRefresh.disabled = false;
      btnRefresh.textContent = "即時刷新 API";
    }
  }

  function renderAll() {
    const d = state.data;
    if (!d) return;

    const meta = d.meta || {};
    const displayAthlete = state.anon ? "運動員（匿名分享）" : (meta.athlete_name || "Athlete");

    document.getElementById("header-meta").innerHTML =
      `運動員：<strong>${esc(displayAthlete)}</strong> · 裝置：${esc(meta.device || "Garmin")} · 時區：${esc(meta.timezone)} · ` +
      `窗口：${esc((meta.window || {}).yesterday)} 至 ${esc((meta.window || {}).today)} · 手錶同步：<strong>${esc(meta.last_watch_sync)}</strong>`;

    document.getElementById("footer-sync").textContent =
      `API 讀取時間：${meta.fetched_at_local || "—"}${meta.from_cache ? "（快取）" : "（即時直連）"}`;

    const ivOk = ((meta.sources || {}).intervals || {}).ok;
    const gmOk = ((meta.sources || {}).garmin || {}).ok;
    document.getElementById("dot-intervals").className = `dot ${ivOk ? "ok" : "err"}`;
    document.getElementById("dot-garmin").className = `dot ${gmOk ? "ok" : "err"}`;

    if (!ivOk || !gmOk) {
      const errs = [];
      if (!ivOk) errs.push(`Intervals.icu: ${((meta.sources || {}).intervals || {}).error || "未連線"}`);
      if (!gmOk) errs.push(`Garmin API: ${((meta.sources || {}).garmin || {}).error || "未連線"}`);
      showError(`部分資料源未能直連（${errs.join("；")}），以下顯示目前已取得嘅只讀數據。`);
    }

    renderVerdict(d.coaching || {});
    renderKPIs(d);
    renderBodyBattery();
    renderTrendChart();
    renderOverviewVitals(d);
    renderWorkoutPanel(d.activity);
    renderRecoveryPanel(d);
    renderAdvicePanel(d.coaching || {});
  }

  function renderVerdict(coaching) {
    const badgesEl = document.getElementById("verdict-badges");
    badgesEl.innerHTML = (coaching.badges || [])
      .map((b) => `<span class="tone-badge tone-${esc(b.tone || "good")}">${esc(b.text)}</span>`)
      .join("");

    document.getElementById("verdict-headline").textContent = coaching.headline || "";

    const score = coaching.readiness_score || 70;
    const circ = 2 * Math.PI * 35;
    const offset = circ * (1 - score / 100);
    const strokeColor = score >= 72 ? "var(--status-good)" : score >= 55 ? "var(--status-warn)" : "var(--status-bad)";

    document.getElementById("readiness-ring").innerHTML = `
      <svg width="88" height="88" viewBox="0 0 88 88" aria-label="準備度 ${score} 分">
        <circle cx="44" cy="44" r="35" fill="none" stroke="var(--border-subtle)" stroke-width="8" />
        <circle cx="44" cy="44" r="35" fill="none" stroke="${strokeColor}" stroke-width="8"
          stroke-linecap="round" stroke-dasharray="${circ.toFixed(1)}" stroke-dashoffset="${offset.toFixed(1)}"
          transform="rotate(-90 44 44)" />
        <text x="44" y="42" text-anchor="middle" fill="var(--text-primary)" font-size="20" font-weight="700">${score}</text>
        <text x="44" y="58" text-anchor="middle" fill="var(--text-muted)" font-size="12">準備度</text>
      </svg>
    `;
  }

  function renderKPIs(d) {
    const vitals = d.vitals || {};
    const latest = vitals.latest || {};
    const prev = vitals.previous || {};
    const hrvToday = (d.hrv || {}).today || {};
    const bbToday = (d.body_battery || {}).today || {};
    const sleepToday = (d.sleep || {}).today || {};

    // TSB
    const tsb = latest.tsb;
    document.getElementById("kpi-tsb").textContent = tsb !== undefined ? tsb.toFixed(1) : "—";
    if (tsb !== undefined && prev.tsb !== undefined) {
      const diff = tsb - prev.tsb;
      const el = document.getElementById("kpi-tsb-delta");
      el.textContent = `${diff >= 0 ? "+" : ""}${diff.toFixed(1)} 較尋日`;
      el.className = `kpi-delta tabular ${diff >= 0 ? "text-good" : "text-warn"}`;
    }
    document.getElementById("kpi-tsb-sub").textContent =
      `CTL ${latest.ctl ?? "—"} · ATL ${latest.atl ?? "—"} · 負荷比 ${latest.acwr ?? "—"}`;

    // HRV
    const hrvVal = hrvToday.last_night_avg ?? latest.hrv;
    document.getElementById("kpi-hrv").innerHTML = hrvVal
      ? `${esc(hrvVal)} <span class="kpi-unit">ms</span>`
      : "—";
    const st = hrvToday.status || "SYNCED";
    const stEl = document.getElementById("kpi-hrv-status");
    stEl.textContent = st;
    stEl.className = `kpi-delta tabular ${st === "BALANCED" ? "text-good" : st === "UNBALANCED" ? "text-warn" : ""}`;
    document.getElementById("kpi-hrv-sub").textContent = hrvToday.balanced_low
      ? `7日均 ${hrvToday.weekly_avg ?? "—"} · 平衡區 ${hrvToday.balanced_low}–${hrvToday.balanced_upper} ms`
      : `近期走勢已同步自 Intervals.icu`;

    // Body Battery
    if (bbToday && bbToday.max !== null && bbToday.max !== undefined) {
      document.getElementById("kpi-bb").innerHTML =
        `${esc(bbToday.max)} <span class="kpi-unit">→ ${esc(bbToday.latest ?? "—")}</span>`;
      document.getElementById("kpi-bb-charged").textContent =
        bbToday.charged ? `充電 +${bbToday.charged}` : "今日";
      document.getElementById("kpi-bb-sub").textContent =
        `峰值 ${bbToday.max} · 最新尚餘 ${bbToday.latest ?? "—"}`;
    } else {
      document.getElementById("kpi-bb").textContent = latest.bb_max ? `${latest.bb_max} → ${latest.bb_latest}` : "—";
      document.getElementById("kpi-bb-sub").textContent = "需直連 Garmin Personal API";
    }

    // Sleep
    const sScore = sleepToday.score ?? latest.sleep_score;
    document.getElementById("kpi-sleep").innerHTML = sScore
      ? `${esc(Math.round(sScore))} <span class="kpi-unit">分</span>`
      : "—";
    if (sScore && prev.sleep_score) {
      const sd = Math.round(sScore - prev.sleep_score);
      const sEl = document.getElementById("kpi-sleep-delta");
      sEl.textContent = `${sd >= 0 ? "+" : ""}${sd} 分`;
      sEl.className = `kpi-delta tabular ${sd >= 0 ? "text-good" : "text-warn"}`;
    }
    const dur = sleepToday.duration_hk || latest.sleep_hk || "—";
    const extra = sleepToday.deep_pct !== undefined ? ` · 深睡 ${sleepToday.deep_pct}% · REM ${sleepToday.rem_pct}%` : "";
    document.getElementById("kpi-sleep-sub").textContent = `${dur}${extra}`;

    // Tab label update
    if (d.activity) {
      document.getElementById("tab-workout").textContent =
        `最新訓練拆解（${d.activity.distance_km} km）`;
    }
  }

  function renderBodyBattery() {
    const d = state.data;
    if (!d) return;
    const bbObj = ((d.body_battery || {})[state.bbDay]) || null;
    const wrap = document.getElementById("bb-chart");
    const cap = document.getElementById("bb-caption");

    if (!bbObj || !bbObj.points || bbObj.points.length < 2) {
      wrap.innerHTML = `<p class="callout-note">此日期暫未有 Garmin Body Battery 時間序列數據。</p>`;
      cap.textContent = "請確認手錶已同步至 Garmin Connect 及已設定有效嘅 GARMIN_PERSONAL_API_KEY。";
      return;
    }

    const pts = bbObj.points;
    const W = 680, H = 215;
    const padL = 42, padR = 28, padT = 26, padB = 34;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;
    const xs = pts.map((_, i) => padL + (plotW * i) / (pts.length - 1));
    const yOf = (v) => padT + plotH * (1 - v / 100);

    const grid = [0, 25, 50, 75, 100].map((t) => {
      const y = yOf(t).toFixed(1);
      return `
        <line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="var(--border-subtle)" stroke-width="1" />
        <text x="${padL - 8}" y="${Number(y) + 4}" text-anchor="end" fill="var(--text-muted)" font-size="12">${t}</text>
      `;
    }).join("");

    const linePts = pts.map((p, i) => `${xs[i].toFixed(1)},${yOf(p.v).toFixed(1)}`).join(" ");
    const areaPts = `${xs[0].toFixed(1)},${(padT + plotH).toFixed(1)} ${linePts} ${xs[pts.length - 1].toFixed(1)},${(padT + plotH).toFixed(1)}`;

    const labelStep = Math.max(1, Math.ceil(pts.length / 8));
    const markers = pts.map((p, i) => {
      const cx = xs[i].toFixed(1);
      const cy = yOf(p.v).toFixed(1);
      const showLbl = i === 0 || i === pts.length - 1 || p.v === bbObj.max || i % labelStep === 0;
      return `
        <circle cx="${cx}" cy="${cy}" r="4.5" fill="var(--accent-brand)" stroke="var(--bg-surface)" stroke-width="2" />
        ${showLbl ? `<text x="${cx}" y="${(Number(cy) - 9).toFixed(1)}" text-anchor="middle" fill="var(--text-primary)" font-size="12" font-weight="700">${p.v}</text>` : ""}
        ${showLbl ? `<text x="${cx}" y="${H - 10}" text-anchor="middle" fill="var(--text-muted)" font-size="12">${esc(p.t)}</text>` : ""}
      `;
    }).join("");

    wrap.innerHTML = `
      <svg viewBox="0 0 ${W} ${H}" class="chart-svg" role="img" aria-label="Body Battery 曲線">
        ${grid}
        <polygon points="${areaPts}" fill="var(--accent-brand)" opacity="0.15" />
        <polyline fill="none" stroke="var(--accent-brand)" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round" points="${linePts}" />
        ${markers}
      </svg>
    `;

    const evDesc = (bbObj.events || [])
      .map((e) => `${e.type === "SLEEP" ? "睡眠" : "運動"} ${e.impact >= 0 ? "+" : ""}${e.impact}`)
      .join(" · ");
    cap.textContent =
      `${bbObj.date}｜充電 +${bbObj.charged ?? 0} · 消耗 -${bbObj.drained ?? 0} · 峰值 ${bbObj.max} · 最新 ${bbObj.latest}` +
      (evDesc ? `（事件影響：${evDesc}）` : "");
  }

  function renderTrendChart() {
    const d = state.data;
    if (!d || !d.timeline || d.timeline.length === 0) return;
    const rows = d.timeline;
    const wrap = document.getElementById("trend-chart");
    const legend = document.getElementById("trend-legend");

    const W = 680, H = 230;
    const padL = 44, padR = 34, padT = 24, padB = 34;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;
    const xs = rows.map((_, i) => padL + (plotW * (i + 0.5)) / rows.length);

    let series, minY, maxY, ticks, bandSvg = "";
    if (state.trendMode === "load") {
      const vals = rows.flatMap((r) => [r.ctl, r.atl, r.tsb]).filter((v) => v !== null && v !== undefined);
      minY = Math.min(-20, Math.floor((Math.min(...vals) - 5) / 10) * 10);
      maxY = Math.max(65, Math.ceil((Math.max(...vals) + 8) / 10) * 10);
      ticks = [minY, 0, Math.round(maxY * 0.33), Math.round(maxY * 0.66), maxY];
      series = [
        { key: "atl", label: "短期疲勞 ATL", color: "var(--status-warn)" },
        { key: "ctl", label: "長期體能 CTL", color: "var(--accent-blue)" },
        { key: "tsb", label: "狀態 Form (TSB)", color: "var(--status-good)" },
      ];
    } else {
      minY = 30; maxY = 95; ticks = [35, 50, 65, 80, 95];
      series = [
        { key: "sleep_score", label: "睡眠分數", color: "var(--accent-blue)" },
        { key: "hrv", label: "HRV (ms)", color: "var(--status-good)" },
        { key: "rhr", label: "靜息心率 (bpm)", color: "var(--chart-rhr)" },
      ];
    }

    const yOf = (v) => padT + plotH * (1 - (v - minY) / (maxY - minY));

    const hrvToday = ((d.hrv || {}).today) || {};
    if (state.trendMode === "recovery" && hrvToday.balanced_low && hrvToday.balanced_upper) {
      const yTop = yOf(hrvToday.balanced_upper).toFixed(1);
      const yBot = yOf(hrvToday.balanced_low).toFixed(1);
      bandSvg = `
        <rect x="${padL}" y="${yTop}" width="${plotW}" height="${(Number(yBot) - Number(yTop)).toFixed(1)}" fill="var(--status-good)" opacity="0.12" />
        <text x="${W - padR - 6}" y="${(Number(yTop) + 14).toFixed(1)}" text-anchor="end" fill="var(--status-good)" font-size="12" font-weight="600">
          HRV 平衡帶 ${hrvToday.balanced_low}–${hrvToday.balanced_upper}
        </text>
      `;
    }

    const gridSvg = [...new Set(ticks)].map((t) => {
      const y = yOf(t).toFixed(1);
      return `
        <line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="var(--border-subtle)" stroke-width="1" ${t === 0 ? 'stroke-dasharray="4 3"' : ""} />
        <text x="${padL - 8}" y="${Number(y) + 4}" text-anchor="end" fill="var(--text-muted)" font-size="12">${t}</text>
      `;
    }).join("");

    const xLabels = rows.map((r, i) =>
      `<text x="${xs[i].toFixed(1)}" y="${H - 10}" text-anchor="middle" fill="var(--text-muted)" font-size="12">${esc(r.short_date)}</text>`
    ).join("");

    const linesSvg = series.map((s) => {
      const valid = rows.map((r, i) => ({ val: r[s.key], x: xs[i] })).filter((p) => p.val !== null && p.val !== undefined);
      if (valid.length === 0) return "";
      const pts = valid.map((p) => `${p.x.toFixed(1)},${yOf(p.val).toFixed(1)}`).join(" ");
      const dots = valid.map((p) => {
        const cx = p.x.toFixed(1);
        const cy = yOf(p.val).toFixed(1);
        return `
          <circle cx="${cx}" cy="${cy}" r="5" fill="${s.color}" stroke="var(--bg-surface)" stroke-width="2" />
          <text x="${cx}" y="${(Number(cy) - 10).toFixed(1)}" text-anchor="middle" fill="var(--text-primary)" font-size="12" font-weight="700">${Math.round(p.val * 10) / 10}</text>
        `;
      }).join("");
      return `<polyline fill="none" stroke="${s.color}" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" points="${pts}" />${dots}`;
    }).join("");

    wrap.innerHTML = `
      <svg viewBox="0 0 ${W} ${H}" class="chart-svg" role="img" aria-label="近三日走勢圖">
        ${bandSvg}${gridSvg}${xLabels}${linesSvg}
      </svg>
    `;

    legend.innerHTML = series.map((s) =>
      `<span class="legend-item"><span class="swatch" style="background:${s.color}"></span><span>${esc(s.label)}</span></span>`
    ).join("");
  }

  function renderOverviewVitals(d) {
    const v = d.vitals || {};
    const latest = v.latest || {};
    const ageLine = (!state.anon && v.chronological_age && v.fitness_age)
      ? `比實際 ${v.chronological_age} 歲年輕 ${(v.chronological_age - v.fitness_age).toFixed(1)} 歲`
      : "Garmin 體能評估";

    document.getElementById("overview-vitals-strip").innerHTML = `
      <div class="stat-tile">
        <div class="stat-label">全天候壓力 Stress</div>
        <div class="stat-main tabular text-good">${v.stress_today ?? "—"}</div>
        <div class="stat-note">尋日 ${v.stress_yesterday ?? "—"} · 休息佔 ${v.stress_rest_pct ?? "—"}%</div>
      </div>
      <div class="stat-tile">
        <div class="stat-label">體能年齡（Garmin）</div>
        <div class="stat-main tabular">${v.fitness_age ? `${v.fitness_age} 歲` : "—"}</div>
        <div class="stat-note">${esc(ageLine)}</div>
      </div>
      <div class="stat-tile">
        <div class="stat-label">VO2 Max（最大攝氧量）</div>
        <div class="stat-main tabular">${v.vo2_max ?? "—"}</div>
        <div class="stat-note">有氧心肺能力指標</div>
      </div>
      <div class="stat-tile">
        <div class="stat-label">睡眠血氧 / 靜息心率</div>
        <div class="stat-main tabular">${v.spo2_sleep_avg ? `${v.spo2_sleep_avg}%` : "—"} · ${latest.rhr ?? "—"} bpm</div>
        <div class="stat-note">RHR 7日均 ${v.rhr_7d_avg ?? "—"} bpm</div>
      </div>
    `;
  }

  function renderWorkoutPanel(act) {
    const sumEl = document.getElementById("workout-summary-card");
    const splitEl = document.getElementById("workout-splits-card");
    const dynEl = document.getElementById("workout-dynamics-card");

    if (!act) {
      sumEl.innerHTML = `<p>過去 24–48 小時內未有記錄到新運動活動。</p>`;
      splitEl.hidden = true;
      dynEl.hidden = true;
      return;
    }
    splitEl.hidden = false;
    dynEl.hidden = false;

    const actTitle = state.anon ? "戶外有氧訓練" : act.name;
    const elevNote = (act.garmin_elev_m !== null && act.intervals_elev_m !== null && Math.abs(act.intervals_elev_m - act.garmin_elev_m) > 50)
      ? `<div class="callout-note"><strong>雙平台高程核對</strong>：手錶氣壓計實測爬升為 <strong>+${act.garmin_elev_m} m</strong>；Intervals.icu 地圖高程修正顯示 +${act.intervals_elev_m} m（高樓海濱地形容易令 DEM 高估），分析以氣壓計實測為準。</div>`
      : "";

    const zoneColors = ["var(--accent-blue)", "var(--status-good)", "var(--status-warn)", "var(--chart-rhr)", "var(--status-bad)"];
    const activeZones = (act.zones || []).filter((z) => z.pct > 0);
    const zoneBar = activeZones.map((z) =>
      `<div class="stacked-seg" style="width:${z.pct}%;background:${zoneColors[z.zone - 1] || "var(--accent-blue)"}" title="Z${z.zone} ${z.pct}%">${z.pct >= 8 ? `Z${z.zone} ${z.pct}%` : ""}</div>`
    ).join("");

    const zoneLegend = (act.zones || []).slice(0, 3).map((z) => `
      <div class="stat-tile" style="display:flex;justify-content:space-between;align-items:center;">
        <span class="legend-item"><span class="swatch" style="background:${zoneColors[z.zone - 1]}"></span>${esc(z.name)} (${esc(z.bounds)})</span>
        <strong class="tabular">${esc(z.duration)}（${z.pct}%）</strong>
      </div>
    `).join("");

    sumEl.innerHTML = `
      <div class="section-head">
        <div>
          <h2>${esc(actTitle)} · ${esc(act.start_local)}</h2>
          <p>${esc(act.device)} · 有氧 TE ${act.aerobic_te ?? "—"} / 無氧 TE ${act.anaerobic_te ?? "—"} ${act.te_label ? `(${esc(act.te_label)})` : ""}</p>
        </div>
        ${act.z1_z2_pct ? `<span class="tone-badge tone-good">${act.z1_z2_pct}% 穩守 Z1–Z2</span>` : ""}
      </div>
      <div class="mini-grid-4">
        <div class="stat-tile">
          <div class="stat-label">距離 / 移動時間</div>
          <div class="stat-main tabular">${act.distance_km} km · ${esc(act.duration_clock)}</div>
          <div class="stat-note">均速 ${esc(act.pace)}/km</div>
        </div>
        <div class="stat-tile">
          <div class="stat-label">爬升 / 下降</div>
          <div class="stat-main tabular">+${act.elev_gain_m ?? "—"} m / -${act.elev_loss_m ?? "—"} m</div>
          <div class="stat-note">平均心率 ${act.avg_hr ?? "—"} / 最高 ${act.max_hr ?? "—"}</div>
        </div>
        <div class="stat-tile">
          <div class="stat-label">功率（均 / NP）</div>
          <div class="stat-main tabular">${act.avg_power ? `${act.avg_power} W / ${act.norm_power ?? "—"} W` : "—"}</div>
          <div class="stat-note">最高功率 ${act.max_power ? `${act.max_power} W` : "—"}</div>
        </div>
        <div class="stat-tile">
          <div class="stat-label">訓練負荷 / 流汗估算</div>
          <div class="stat-main tabular">Load ${act.icu_load ?? act.garmin_load ?? "—"}</div>
          <div class="stat-note">${act.calories ?? "—"} kcal · 失水 ${act.water_ml ? `${act.water_ml} ml` : "—"}</div>
        </div>
      </div>
      ${elevNote}
      ${activeZones.length ? `
        <div style="margin-top:16px;">
          <div class="stacked-bar">${zoneBar}</div>
          <div class="advice-grid" style="margin-top:10px;">${zoneLegend}</div>
        </div>
      ` : ""}
    `;

    renderSplitsSection(act.splits || []);

    dynEl.innerHTML = `
      <div class="section-head">
        <div>
          <h2>跑姿動態同環境細節</h2>
          <p>手錶感測器實測步態同溫度數據</p>
        </div>
      </div>
      <div class="mini-grid-6">
        <div class="stat-tile">
          <div class="stat-label">步頻（均 / 最高）</div>
          <div class="stat-main tabular">${act.cadence_spm ?? "—"} / ${act.max_cadence_spm ?? "—"}</div>
          <div class="stat-note">spm</div>
        </div>
        <div class="stat-tile">
          <div class="stat-label">平均觸地時間</div>
          <div class="stat-main tabular">${act.gct_ms ? `${act.gct_ms} ms` : "—"}</div>
          <div class="stat-note">${act.gct_pct ? `步態佔比 ${act.gct_pct}%` : "GCT"}</div>
        </div>
        <div class="stat-tile">
          <div class="stat-label">平均步幅</div>
          <div class="stat-main tabular">${act.stride_cm ? `${act.stride_cm} cm` : "—"}</div>
          <div class="stat-note">Stride Length</div>
        </div>
        <div class="stat-tile">
          <div class="stat-label">垂直振幅</div>
          <div class="stat-main tabular">${act.vertical_osc_cm ? `${act.vertical_osc_cm} cm` : "—"}</div>
          <div class="stat-note">垂直比 ${act.vertical_ratio_pct ?? "—"}%</div>
        </div>
        <div class="stat-tile">
          <div class="stat-label">環境氣溫</div>
          <div class="stat-main tabular">${act.temp_min ?? "—"}–${act.temp_max ?? "—"}°C</div>
          <div class="stat-note">均溫 ${act.temp_avg ?? "—"}°C</div>
        </div>
        <div class="stat-tile">
          <div class="stat-label">主觀強度 RPE</div>
          <div class="stat-main tabular">${act.rpe ? `${act.rpe} / 10` : "—"}</div>
          <div class="stat-note">Feel ${act.feel ?? "—"}</div>
        </div>
      </div>
    `;
  }

  window.__selectSplit = function (idx) {
    state.selectedSplit = idx;
    if (state.data && state.data.activity) {
      renderSplitsSection(state.data.activity.splits || []);
    }
  };

  function renderSplitsSection(splits) {
    const splitEl = document.getElementById("workout-splits-card");
    if (!splits || splits.length === 0) {
      splitEl.hidden = true;
      return;
    }
    const sel = splits[state.selectedSplit] || splits[0];

    const W = 680, H = 215;
    const padL = 42, padR = 24, padT = 24, padB = 34;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;
    const hrs = splits.flatMap((s) => [s.avg_hr || 120, s.max_hr || 130]);
    const minHr = Math.max(80, Math.min(...hrs) - 15);
    const maxHr = Math.max(...hrs) + 10;
    const yOf = (v) => padT + plotH * (1 - (v - minHr) / (maxHr - minHr));
    const slotW = plotW / splits.length;
    const barW = Math.min(44, slotW * 0.56);

    const bars = splits.map((s, i) => {
      const cx = padL + slotW * (i + 0.5);
      const bx = cx - barW / 2;
      const topY = yOf(s.avg_hr || minHr);
      const barH = padT + plotH - topY;
      const fill = (s.zone || 1) <= 1 ? "var(--accent-blue)" : (s.zone === 2 ? "var(--status-good)" : "var(--status-warn)");
      const isSel = i === state.selectedSplit;
      return `
        <g style="cursor:pointer" onclick="window.__selectSplit(${i})">
          <rect x="${bx.toFixed(1)}" y="${topY.toFixed(1)}" width="${barW.toFixed(1)}" height="${barH.toFixed(1)}" rx="5"
            fill="${fill}" opacity="${isSel ? "1" : "0.7"}" stroke="${isSel ? "var(--text-primary)" : "none"}" stroke-width="2" />
          <text x="${cx.toFixed(1)}" y="${(topY - 7).toFixed(1)}" text-anchor="middle" fill="var(--text-primary)" font-size="12" font-weight="700">${s.avg_hr ?? ""}</text>
          <text x="${cx.toFixed(1)}" y="${H - 10}" text-anchor="middle" fill="${isSel ? "var(--text-primary)" : "var(--text-muted)"}" font-size="12" font-weight="${isSel ? "700" : "400"}">${esc(s.km)}</text>
        </g>
      `;
    }).join("");

    const rowsHtml = splits.map((s, i) => `
      <tr class="interactive-row ${i === state.selectedSplit ? "is-selected" : ""}" onclick="window.__selectSplit(${i})">
        <td><strong>${esc(s.km)}</strong></td>
        <td>${esc(s.dist_km)}</td>
        <td>${esc(s.pace)}/km</td>
        <td>${s.avg_hr ?? "—"} / ${s.max_hr ?? "—"} bpm</td>
        <td>${s.cadence_spm ? `${s.cadence_spm} spm` : "—"}</td>
        <td><span class="tone-badge ${(s.zone || 1) <= 2 ? "tone-good" : "tone-warn"}">Z${s.zone || 1}</span></td>
      </tr>
    `).join("");

    splitEl.innerHTML = `
      <div class="section-head">
        <div>
          <h2>每公里分段心率同配速（點擊柱狀圖或列表查看）</h2>
          <p>${esc(sel.km)}｜配速 ${esc(sel.pace)}/km · 均心 ${sel.avg_hr ?? "—"} / 最高 ${sel.max_hr ?? "—"} bpm · 步頻 ${sel.cadence_spm ?? "—"} spm</p>
        </div>
      </div>
      <div class="chart-box">
        <svg viewBox="0 0 ${W} ${H}" class="chart-svg" role="img" aria-label="每公里心率分段圖">${bars}</svg>
      </div>
      <div class="table-wrap" style="margin-top:12px;">
        <table class="data-table tabular">
          <thead>
            <tr><th>分段</th><th>距離</th><th>配速</th><th>均心 / 最高</th><th>步頻</th><th>區間</th></tr>
          </thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </div>
    `;
  }

  function renderRecoveryPanel(d) {
    const hrvEl = document.getElementById("hrv-detail-card");
    const sleepEl = document.getElementById("sleep-detail-card");
    const tableEl = document.getElementById("timeline-table-card");

    const hrvT = (d.hrv || {}).today;
    if (hrvT && hrvT.balanced_low) {
      const minScale = Math.min(40, (hrvT.low_upper || 56) - 14);
      const maxScale = Math.max(95, (hrvT.balanced_upper || 80) + 15);
      const span = maxScale - minScale;
      const wLow = Math.max(5, (((hrvT.low_upper || 56) - minScale) / span) * 100);
      const wUnbal = Math.max(3, ((hrvT.balanced_low - (hrvT.low_upper || 56)) / span) * 100);
      const wBal = Math.max(10, ((hrvT.balanced_upper - hrvT.balanced_low) / span) * 100);
      const wHigh = Math.max(5, 100 - wLow - wUnbal - wBal);
      const markerPct = Math.min(96, Math.max(4, ((hrvT.last_night_avg - minScale) / span) * 100));

      hrvEl.innerHTML = `
        <div class="section-head">
          <div>
            <h2>Garmin HRV 平衡狀態同個人基準區間</h2>
            <p>昨晚共 ${hrvT.readings_count} 個 5 分鐘讀數 · 5 分鐘最高峰值 ${hrvT.five_min_high ?? "—"} ms</p>
          </div>
          <span class="tone-badge ${hrvT.status === "BALANCED" ? "tone-good" : "tone-warn"}">${esc(hrvT.status)}</span>
        </div>
        <div class="range-track">
          <div style="width:${wLow}%;background:var(--status-bad);opacity:0.65"></div>
          <div style="width:${wUnbal}%;background:var(--status-warn);opacity:0.85"></div>
          <div style="width:${wBal}%;background:var(--status-good);opacity:0.85"></div>
          <div style="width:${wHigh}%;background:var(--accent-blue);opacity:0.65"></div>
        </div>
        <div class="range-marker-wrap tabular">
          <div class="range-marker" style="left:${markerPct.toFixed(1)}%">
            <strong>▲ 昨晚 ${hrvT.last_night_avg} ms</strong><br />
            <span style="color:var(--text-muted)">7日均 ${hrvT.weekly_avg} ms · 平衡區 ${hrvT.balanced_low}–${hrvT.balanced_upper} ms</span>
          </div>
        </div>
      `;
    } else {
      hrvEl.innerHTML = `<h2>HRV 恢復紀錄</h2><p class="callout-note">Garmin 個人基準帶需直連 Garmin Personal API 先可顯示。</p>`;
    }

    const sT = (d.sleep || {}).today;
    const sY = (d.sleep || {}).yesterday;
    if (sT) {
      const renderSleepBar = (label, s) => `
        <div style="margin-top:14px;">
          <div style="display:flex;justify-content:space-between;font-size:0.82rem;margin-bottom:6px;">
            <strong>${esc(label)}｜${s.score ?? "—"} 分 · ${esc(s.duration_hk)}（${esc(s.start_hm || "—")}–${esc(s.end_hm || "—")}）· 夜醒 ${s.awake_count} 次</strong>
            <span style="color:var(--text-secondary)">深睡 ${s.deep_pct}% · REM ${s.rem_pct}%</span>
          </div>
          <div class="stacked-bar">
            <div class="stacked-seg" style="width:${s.deep_pct}%;background:var(--chart-deep)">深 ${esc(s.deep_hk)}</div>
            <div class="stacked-seg" style="width:${s.light_pct}%;background:var(--chart-light)">淺 ${esc(s.light_hk)}</div>
            <div class="stacked-seg" style="width:${s.rem_pct}%;background:var(--chart-rem)">REM ${esc(s.rem_hk)}</div>
            ${s.awake_pct >= 2 ? `<div class="stacked-seg" style="width:${s.awake_pct}%;background:var(--status-warn)">醒 ${esc(s.awake_hk)}</div>` : ""}
          </div>
        </div>
      `;

      sleepEl.innerHTML = `
        <div class="section-head">
          <div>
            <h2>睡眠階段對比（深層 / 淺層 / REM）</h2>
            <p>睡眠平均心率 ${sT.avg_hr ?? "—"} bpm · 睡眠壓力 ${sT.avg_stress ?? "—"} · 呼吸 ${sT.avg_respiration ?? "—"} 次/分</p>
          </div>
          ${sT.recommended_need_hk ? `<span class="tone-badge tone-good">今晚建議睡足 ${esc(sT.recommended_need_hk)}</span>` : ""}
        </div>
        ${renderSleepBar(`昨晚 (${sT.date})`, sT)}
        ${sY ? renderSleepBar(`前晚 (${sY.date})`, sY) : ""}
      `;
    } else {
      sleepEl.innerHTML = `<h2>睡眠紀錄</h2><p class="callout-note">詳細深／淺／REM 睡眠階段需直連 Garmin Personal API。</p>`;
    }

    const tRows = (d.timeline || []).map((r) => `
      <tr>
        <td><strong>${esc(r.date)}</strong></td>
        <td>${r.ctl} / ${r.atl} / <strong class="${r.tsb >= -10 ? "text-good" : "text-warn"}">${r.tsb}</strong></td>
        <td>${r.hrv ? `${r.hrv} ms` : "—"}</td>
        <td>${r.rhr ? `${r.rhr} bpm` : "—"}</td>
        <td>${esc(r.sleep_hk)} ${r.sleep_score ? `(${Math.round(r.sleep_score)}分)` : ""}</td>
        <td>${r.bb_max ? `${r.bb_max} → ${r.bb_latest ?? "—"}` : "—"}</td>
        <td>${r.stress ?? "—"}</td>
        <td>${r.spo2_avg ? `${r.spo2_avg}%` : "—"}</td>
        <td>${r.steps ? r.steps.toLocaleString() : "—"} / ${r.floors ?? "—"}層</td>
      </tr>
    `).join("");

    tableEl.innerHTML = `
      <div class="section-head">
        <div>
          <h2>雙源恢復指標總表</h2>
          <p>整合 Intervals.icu 同 Garmin Connect Personal API 只讀數據</p>
        </div>
      </div>
      <div class="table-wrap">
        <table class="data-table tabular">
          <thead>
            <tr>
              <th>日期</th><th>CTL / ATL / TSB</th><th>HRV</th><th>靜息心率</th>
              <th>睡眠（分數）</th><th>Body Battery</th><th>壓力</th><th>SpO2</th><th>步數 / 樓層</th>
            </tr>
          </thead>
          <tbody>${tRows}</tbody>
        </table>
      </div>
    `;
  }

  function renderAdvicePanel(coaching) {
    const mkList = (items) => (items || []).map((x) => `<li>${esc(x)}</li>`).join("");
    document.getElementById("advice-cards-grid").innerHTML = `
      <article class="card">
        <span class="tone-badge tone-good">今日訓練策略</span>
        <h3 style="margin:10px 0 4px;font-size:1rem;">負荷同強度安排</h3>
        <ul class="advice-list">${mkList(coaching.training_tips)}</ul>
      </article>
      <article class="card">
        <span class="tone-badge tone-warn">休息同睡眠重點</span>
        <h3 style="margin:10px 0 4px;font-size:1rem;">針對性回血建議</h3>
        <ul class="advice-list">${mkList(coaching.recovery_tips)}</ul>
      </article>
      <article class="card">
        <span class="tone-badge tone-good">表現同技術觀察</span>
        <h3 style="margin:10px 0 4px;font-size:1rem;">補水・跑姿・長期趨勢</h3>
        <ul class="advice-list">${mkList(coaching.technique_tips)}</ul>
      </article>
    `;
  }

  loadDashboard(false);
})();
