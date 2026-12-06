/* dream_* ETF dashboard (profile-driven: D.meta.ui) */
(function () {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const H_LABEL = { 6: "6개월", 12: "1년", 24: "2년", 36: "3년", 60: "5년" };
  const pct = (v, d = 1, sign = true) => (v == null || !isFinite(v) ? "–" : (sign && v > 0 ? "+" : "") + (v * 100).toFixed(d) + "%");
  const num = (v, d = 2) => (v == null || !isFinite(v) ? "–" : Number(v).toLocaleString("ko-KR", { maximumFractionDigits: d, minimumFractionDigits: d }));
  const usd = (v) => (v == null ? "–" : "$" + num(v, 2));
  const cls = (v) => (v == null ? "" : v > 0 ? "up" : v < 0 ? "down" : "");
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  const charts = {};
  let D = null;
  let range = "20";

  // theme
  try { const t = localStorage.getItem("dd-theme"); if (t) document.documentElement.dataset.theme = t; } catch (e) {}
  $("#theme").addEventListener("click", () => {
    const cur = document.documentElement.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
    const nx = cur === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = nx;
    try { localStorage.setItem("dd-theme", nx); } catch (e) {}
    if (D) renderCharts();
  });

  fetch("data/latest.json?" + Date.now()).then((r) => r.json()).then((d) => { D = d; render(); }).catch((e) => {
    $("#headline").textContent = "데이터를 불러오지 못했습니다";
    $("#summary").textContent = String(e);
  });

  function decYear(s) { const d = new Date(s + "T00:00:00Z"); const y = d.getUTCFullYear(); return y + (d - Date.UTC(y, 0, 1)) / (Date.UTC(y + 1, 0, 1) - Date.UTC(y, 0, 1)); }

  function applyUI() {
    const U = (D.meta && D.meta.ui) || {};
    document.querySelectorAll("[data-ui]").forEach((e) => { const v = U[e.dataset.ui]; if (v != null && v !== "") e.innerHTML = v; });
    if (U.title) document.title = U.title;
  }
  const ETF_LABEL = () => D.meta.etf;

  function render() {
    applyUI();
    const m = D.meta, A = D.analysis || {};
    $("#etfname").textContent = m.etf_name;
    $("#etftk").textContent = m.etf;
    $("#upd").textContent = "갱신 " + m.generated_at.replace("T", " ");
    const fr = $("#fresh");
    if (m.analysis_fresh) { fr.textContent = "오늘 분석 반영"; } else { fr.textContent = m.analysis_date ? "분석 " + m.analysis_date + " 기준" : "정량 모델만"; fr.classList.add("stale"); }
    const h12 = D.horizons.find((x) => x.h === 12), h60 = D.horizons.find((x) => x.h === 60), h36 = D.horizons.find((x) => x.h === 36);
    $("#headline").textContent = A.headline || ("1년 중앙 전망 " + usd(h12.p50) + " (" + pct(h12.p50 / m.price - 1) + "), 5년 연 " + pct(h60.cagr, 1, false));
    $("#summary").textContent = A.summary || "클로드 일별 분석이 아직 없어 정량 모델 결과만 표시합니다.";
    const cyc = D.basket.cycle || {};
    $("#kpis").innerHTML = [
      kpi("현재가 (" + m.price_date + ")", usd(m.price), (m.nav ? "NAV " + usd(m.nav) + " · " : "") + (m.net_assets ? "순자산 $" + num(m.net_assets / 1e9, 1) + "B" : "") + (m.leverage ? " · 노출 " + num(m.leverage * 100, 0) + "%" : "")),
      kpi("1년 중앙 전망", usd(h12.p50), '<span class="' + cls(h12.p50 / m.price - 1) + '">' + pct(h12.p50 / m.price - 1) + "</span> · 80% 범위 " + usd(h12.p10) + "–" + usd(h12.p90)),
      kpi("3년 · 5년 기대 연수익", pct(h36.cagr) + " · " + pct(h60.cagr), "상승확률 3년 " + pct(h36.prob_up, 0, false) + " · 5년 " + pct(h60.prob_up, 0, false)),
      kpi("사이클 국면", esc(cyc.phase || "–"), (cyc.months != null ? cyc.months + "개월째 · " : "") + "고점 대비 " + pct(cyc.from_cycle_high, 0)),
    ].join("");
    $("#pxnow").textContent = "기준가 " + usd(m.price);
    $("#holdAsOf").textContent = "보유 기준 " + (m.holdings_as_of || "") + (m.kind === "gold" ? " · 금 현물 100% (COMEX 근월물 가격)" : m.kind === "btc" ? " · 비트코인 100% (BTC-USD 가격)" : m.kind === "lev_bond" ? " · TLT 노출 " + num(m.equity_exposure_pct, 0) + "%" : " · " + (m.n_members || D.constituents.length) + "종목 · 주식 노출 " + num(m.equity_exposure_pct, 1) + "%");
    const t = D.tracking || {};
    $("#trackNote").innerHTML = "재구성 바스켓 ↔ 실제 ETF 주간 수익률 상관 <b>" + num(t.corr, 2) + "</b> (" + t.weeks + "주, ETF " + pct(t.etf_return, 0) + " vs 바스켓 " + pct(t.basket_return, 0) + ")";
    renderHorizon();
    renderAnalysis();
    renderCycle();
    renderCons();
    renderAnalogs();
    renderMacro();
    renderNews();
    renderModel();
    renderTrack();
    renderResearch();
    renderTargets();
    renderBacktest();
    renderCharts();
    document.querySelectorAll("#rangeSeg button").forEach((b) => b.addEventListener("click", () => {
      document.querySelectorAll("#rangeSeg button").forEach((x) => x.classList.toggle("on", x === b));
      range = b.dataset.y; drawMain();
    }));
  }

  $("#moreBtn").addEventListener("click", () => { const e = $("#summary"); e.classList.toggle("open"); $("#moreBtn").textContent = e.classList.contains("open") ? "접기 ▴" : "전체 보기 ▾"; });
  $("#summary").addEventListener("click", () => $("#moreBtn").click());

  function kpi(k, v, s) { return '<div class="kpi"><div class="k">' + k + '</div><div class="v">' + v + '</div><div class="s">' + s + "</div></div>"; }

  function renderHorizon() {
    const px = D.meta.price;
    let h = "<thead><tr><th>기간</th><th>중앙 가격</th><th>중앙 수익</th><th>기대수익(평균)</th><th>연환산</th><th>10%</th><th>25%</th><th>75%</th><th>90%</th><th>상승 확률</th><th>−30% 이하</th><th>경로 중 −50%</th></tr></thead><tbody>";
    D.horizons.forEach((x) => {
      const med = x.p50 / px - 1;
      h += "<tr><td><b>" + H_LABEL[x.h] + "</b></td><td>" + usd(x.p50) + '</td><td class="' + cls(med) + '">' + pct(med) + '</td><td class="' + cls(x.exp_return) + '">' + pct(x.exp_return) + "</td><td>" + pct(x.cagr) +
        "</td><td>" + usd(x.p10) + "</td><td>" + usd(x.p25) + "</td><td>" + usd(x.p75) + "</td><td>" + usd(x.p90) + "</td><td>" + pct(x.prob_up, 0, false) + '</td><td class="down">' + pct(x.prob_loss_30, 0, false) + '</td><td class="down">' + pct(x.prob_dd_50, 0, false) + "</td></tr>";
    });
    $("#horizonTbl").innerHTML = h + "</tbody>";
    $("#horizonNote").textContent = "중앙 수익은 분포의 가운데, 기대수익은 확률가중 평균(큰 상승 꼬리 때문에 중앙보다 높음). 변동성이 큰 업종이라 5년 범위가 넓습니다.";
  }

  const PAL = ["#4f46e5", "#0ea5e9", "#f59e0b", "#10b981", "#ef4444", "#8b5cf6", "#14b8a6", "#ec4899", "#64748b"];
  const ppColor = (s, i) => s.color || PAL[i % PAL.length];
  let ppRange = "all", ppGroup = null;
  const fmtV = (v, u) => (v == null ? "–" : u === "%" ? num(v, 2) + "%" : u ? num(v, Math.abs(v) >= 100 ? 0 : 1) + " " + u : num(v, Math.abs(v) >= 100 ? 0 : 2));

  function drvItem(x) {
    const t = String(x), i = t.search(/[:：]/);
    return "<li>" + (i > 0 && i < 40 ? "<b>" + esc(t.slice(0, i)) + "</b>" + esc(t.slice(i)) : esc(t)) + "</li>";
  }

  function renderAnalysis() {
    const A = D.analysis || {};
    const reg = A.regime || (D.basket.cycle || {}).phase || "";
    const rp = $("#regime"); rp.textContent = reg;
    if (/하락|고점|둔화|down/i.test(reg)) rp.classList.add("down"); else if (/상승|회복|저점|up/i.test(reg)) rp.classList.add("up");
    const ind = A.indicators || [];
    $("#indicators").innerHTML = ind.length ? ind.map((i) => {
      const arrow = i.trend === "up" ? '<span class="up">▲</span>' : i.trend === "down" ? '<span class="down">▼</span>' : '<span class="muted">■</span>';
      const src = i.url ? ' <a class="muted" href="' + esc(i.url) + '" target="_blank" rel="noopener">' + esc(i.source || "출처") + "</a>" : i.source ? " · " + esc(i.source) : "";
      return '<div class="ind"><div class="n">' + esc(i.name) + '</div><div class="val">' + arrow + " " + esc(i.value) + '</div><div class="c">' + esc(i.note || "") + src + "</div></div>";
    }).join("") : '<p class="note">클로드 일별 분석이 생성되면 핵심 업황 지표가 여기에 표시됩니다.</p>';
    const bull = A.drivers_bull || [], bear = A.drivers_bear || [];
    $("#bull").innerHTML = bull.map(drvItem).join("") || "<li class='muted'>–</li>";
    $("#bear").innerHTML = bear.map(drvItem).join("") || "<li class='muted'>–</li>";
    $("#watch").innerHTML = (A.watch || []).map(drvItem).join("") || "<li class='muted'>–</li>";
    const sc = Number(A.industry_score || 0), share = Math.max(0, Math.min(1, (sc + 2) / 4));
    $("#balance").outerHTML = '<div class="balance"><i style="width:' + share * 100 + '%;background:var(--up)"></i><i style="width:' + (1 - share) * 100 + '%;background:var(--down)"></i></div>' +
      '<div class="balance-lab"><span>상승 ' + bull.length + "개</span><span>업황 점수 <b class='" + cls(sc) + "'>" + (sc > 0 ? "+" : "") + sc + "</b> (−2 ~ +2)</span><span>하락 " + bear.length + "개</span></div>";
    const P = D.product_prices;
    const G = (P && P.groups) || [];
    ppGroup = G.length ? G[0].id : null;
    $("#ppGrp").innerHTML = G.length > 1 ? G.map((g, i) => '<button data-g="' + esc(g.id) + '"' + (i ? "" : ' class="on"') + ">" + esc(g.name) + "</button>").join("") : "";
    document.querySelectorAll("#ppGrp button").forEach((b) => b.addEventListener("click", () => {
      document.querySelectorAll("#ppGrp button").forEach((x) => x.classList.toggle("on", x === b)); ppGroup = b.dataset.g; renderPPSummary(); drawPP();
    }));
    renderPPSummary();
    document.querySelectorAll("#ppSeg button").forEach((b) => b.addEventListener("click", () => {
      document.querySelectorAll("#ppSeg button").forEach((x) => x.classList.toggle("on", x === b)); ppRange = b.dataset.r; drawPP();
    }));
  }

  function renderPPSummary() {
    const P = D.product_prices;
    if (!P || !P.series.length) { $("#ppSum").innerHTML = '<p class="note">업황 지표 이력(data/industry_series.json)이 아직 없습니다.</p>'; return; }
    $("#ppSum").innerHTML = P.series.map((s, i) => [s, i]).filter(([s]) => !ppGroup || s.group === ppGroup).map(([s, i]) => {
      const l = s.last, f = s.fc_end, lv = s.mode === "level";
      const chg = l && f ? (s.unit === "%" ? null : f.v / l.v - 1) : null;
      const lastTxt = lv ? fmtV(l.v, s.unit) + (l.chg != null && s.unit !== "%" ? " (" + pct(l.chg, 0) + ")" : "") : pct(l.qoq, 1) + (s.freq === "Y" ? " YoY" : " QoQ");
      const fcTxt = f ? (lv ? fmtV(f.v, s.unit) + (chg != null ? " (" + pct(chg, 0) + ")" : "") : "누적 " + pct(chg, 0)) : "";
      return '<div class="pps" style="--c:' + ppColor(s, i) + '"><div class="n">' + esc(s.name) + "</div>" +
        (l ? '<div class="r"><span>' + esc(l.p) + (l.type === "estimate" ? " 추정" : "") + '</span><span class="' + cls(lv ? l.chg : l.qoq) + '">' + lastTxt + "</span></div>" : "") +
        (f ? '<div class="r"><span>~' + esc(f.p) + ' 전망</span><span class="' + cls(chg) + '">' + fcTxt + "</span></div>" : "") + "</div>";
    }).join("");
  }

  function renderCycle() {
    const c = D.basket.cycle || {};
    const pp = $("#phasePill"); pp.textContent = c.phase || ""; pp.classList.add(c.pivot === "peak" ? "down" : "up");
    const mat = c.maturity != null ? Math.min(c.maturity, 2) : null;
    $("#cycleGauge").innerHTML = [
      ["전환점", (c.pivot === "peak" ? "고점 " : "저점 ") + (c.pivot_date || "").slice(0, 7)],
      ["경과", (c.months ?? "–") + "개월 <span class='muted' style='font-size:12px'>/ 중앙 " + (c.median_months ?? "–") + "</span>"],
      ["전환점 대비", "<span class='" + cls(c.change_since_pivot) + "'>" + pct(c.change_since_pivot, 0) + "</span> <span class='muted' style='font-size:12px'>/ 중앙 " + pct(c.median_change, 0) + "</span>"],
      ["진행도", mat == null ? "–" : Math.round(mat * 100) + "%"],
    ].map((x) => '<div class="cg"><div class="k">' + x[0] + '</div><div class="v">' + x[1] + "</div></div>").join("");
    const heat = (D.cycle_heat || {}).flags || [];
    $("#heat").innerHTML = heat.map((x) => "<li>" + esc(x) + "</li>").join("") || "<li>과열 신호 없음</li>";
  }

  function renderCons() {
    const rows = D.constituents.slice().sort((a, b) => b.weight - a.weight);
    let h = "<thead><tr><th>종목</th><th>비중</th><th>부문</th><th>1년</th><th>10년 연</th><th>최대낙폭</th><th>5년선 괴리</th><th>사이클</th><th>선행PER</th><th>영업이익률</th><th>목표가 괴리</th><th>뉴스</th><th>1년 기대</th><th>5년 기대</th><th>1년 기여</th></tr></thead><tbody>";
    rows.forEach((c) => {
      const f = c.fund || {}, sc = c.score_news;
      const cy = c.cycle ? (c.cycle.pivot === "peak" ? "↘ " : "↗ ") + c.cycle.months + "개월" : "–";
      const fp = c.f1_pct;
      h += '<tr data-id="' + c.id + '"><td class="nm"><b>' + esc(c.name) + "</b><span>" + esc(c.yahoo || "비상장") + "</span></td>" +
        '<td><span class="bar" style="width:' + Math.max(2, c.weight * 160) + 'px"></span>' + pct(c.weight, 1, false) + "</td>" +
        "<td>" + esc(c.segment) + '</td><td class="' + cls(c.ret_1y) + '">' + pct(c.ret_1y, 0) + "</td><td>" + pct(c.cagr_10y, 0) + '</td><td class="down">' + pct(c.max_dd, 0) + "</td>" +
        "<td>" + (fp == null ? "–" : '<span class="pct-cell"><span class="meter"><i style="width:' + fp * 100 + '%"></i></span>' + Math.round(fp * 100) + "%</span>") + "</td>" +
        "<td>" + cy + "</td><td>" + (f.pe_fwd ? num(f.pe_fwd, 1) : "–") + "</td><td>" + pct(f.op_margin, 0, false) + '</td><td class="' + cls(f.target_upside) + '">' + pct(f.target_upside, 0) + "</td>" +
        '<td class="' + cls(sc) + '">' + (sc ? (sc > 0 ? "+" : "") + sc : "0") + '</td><td class="' + cls(c.exp_return[12]) + '">' + pct(c.exp_return[12], 0) + '</td><td class="' + cls(c.exp_return[60]) + '">' + pct(c.exp_return[60], 0) + "</td>" +
        '<td class="' + cls(c.exp_return[12]) + '">' + pct(c.weight * c.exp_return[12], 1) + "</td></tr>";
    });
    $("#consTbl").innerHTML = h + "</tbody>";
    document.querySelectorAll("#consTbl tbody tr").forEach((tr) => tr.addEventListener("click", () => openDrawer(tr.dataset.id)));
  }

  function openDrawer(id) {
    const c = D.constituents.find((x) => x.id === id); if (!c) return;
    const f = c.fund || {}, sc = c.scenarios, p12 = (c.exp_parts || {})[12] || {};
    const news = (D.news || []).filter((n) => n.company === id).slice(0, 6);
    let h = "<h2>" + esc(c.name) + ' <span class="muted" style="font-size:13px">' + esc(c.name_en) + " · " + esc(c.segment) + "</span></h2>";
    if (c.proxy) h += '<p class="note">' + esc(c.proxy) + "</p>";
    if (c.comment) h += '<p class="lead" style="margin-top:8px">' + esc(c.comment) + "</p>";
    if (sc) {
      h += "<h3>" + (D.meta.kind === "lev_bond" ? "금리 시나리오 → 수익 환산" : D.meta.kind === "gold" ? "가격 시나리오 (달러/온스 → 수익)" : D.meta.kind === "btc" ? "가격 시나리오 (달러/BTC → 수익)" : "펀더멘털 시나리오 (USD 총수익)") + "</h3><div class='scen'>" + ["bull", "base", "bear"].filter((k) => sc[k]).map((k) => {
        const s = sc[k], lab = { bull: "강세", base: "기본", bear: "약세" }[k];
        const gl = s.p12 != null ? '<div class="p">1년 $' + num(s.p12, 0) + " · 3년 $" + num(s.p36, 0) + "</div>" : "";
        const yl = s.y12 != null ? '<div class="p">30년물 1년 ' + num(s.y12, 2) + "% · 3년 " + num(s.y36, 2) + "%" + (s.rf12 != null ? " / 단기 " + num(s.rf12, 2) + "%" : "") + "</div>" : "";
        const tl = s.tlt_r12 != null ? '<div class="p">TLT 1년 ' + pct(s.tlt_r12, 0) + " · 3년 " + pct(s.tlt_r36, 0) + "</div>" : "";
        return '<div><div class="k ' + (k === "bull" ? "up" : k === "bear" ? "down" : "") + '">' + lab + ' <span class="p">' + pct(s.p, 0, false) + "</span></div>" + gl + yl + "<div>" + (s.y12 != null ? D.meta.etf + " " : "") + "1년 " + pct(s.r12, 0) + "</div><div>3년 " + pct(s.r36, 0) + "</div>" + tl + (s.why ? '<div class="p">' + esc(s.why) + "</div>" : "") + "</div>";
      }).join("") + "</div>";
    }
    if (D.meta.kind === "lev_bond" && D.rates) h += "<h3>금리 상태</h3>" + rateBox();
    if (D.meta.kind === "gold" && D.gold) h += "<h3>금 상태</h3>" + goldBox();
    if (D.meta.kind === "btc" && D.btc) h += "<h3>비트코인 상태</h3>" + btcBox();
    h += "<h3>1년 기대수익 분해</h3><div class='kv'>" + [
      ["정량 앙상블", pct(p12.total)], ["시나리오(" + Math.round((p12.w_scenario || 0) * 100) + "%)", pct(p12.scenario)], ["뉴스 보정", pct(p12.tilt)]].concat(p12.signal != null ? [[(D.meta.ui || {}).signal_label || "선행 신호", pct(p12.signal)]] : []).concat([
      ["사전값", pct(p12.prior)], ["추세회귀", pct(p12.reg)], ["유사국면", pct(p12.knn)],
    ]).map((x) => '<div><div class="k">' + x[0] + '</div><div class="v">' + x[1] + "</div></div>").join("") + "</div>";
    h += "<h3>기간별 기대수익</h3><div class='kv'>" + Object.keys(c.exp_return).map((k) => '<div><div class="k">' + H_LABEL[k] + '</div><div class="v ' + cls(c.exp_return[k]) + '">' + pct(c.exp_return[k], 0) + "</div></div>").join("") + "</div>";
    if (c.fund) h += "<h3>밸류에이션·실적 (" + esc(f.ccy || c.ccy) + ")</h3><div class='kv'>" + [
      ["현재가", num(f.price, 2)], ["목표가 평균", num(f.target, 2) + (f.n_analysts ? " (" + f.n_analysts + ")" : "")], ["목표가 괴리", pct(f.target_upside, 0)],
      ["PER(ttm)", num(f.pe_ttm, 1)], ["선행 PER", num(f.pe_fwd, 1)], ["PBR", num(f.pb, 2)],
      ["영업이익률", pct(f.op_margin, 0, false)], ["매출성장", pct(f.rev_growth, 0)], ["ROE", pct(f.roe, 0, false)],
    ].map((x) => '<div><div class="k">' + x[0] + '</div><div class="v">' + x[1] + "</div></div>").join("") + "</div>";
    if ((f.q_op_margin || []).length) {
      h += "<h3>분기 영업이익률</h3><div class='kv'>" + f.q_op_margin.map((q) => '<div><div class="k">' + q.q.slice(0, 7) + '</div><div class="v">' + pct(q.v, 0, false) + "</div></div>").join("") + "</div>";
    }
    h += "<h3>장기 통계</h3><div class='kv'>" + [
      ["이력", c.history_years + "년"], ["연변동성", pct(c.vol_ann, 0, false)], ["최대낙폭", pct(c.max_dd, 0)],
      ["5년 연", pct(c.cagr_5y, 0)], ["10년 연", pct(c.cagr_10y, 0)], ["20년 연", pct(c.cagr_20y, 0)],
    ].map((x) => '<div><div class="k">' + x[0] + '</div><div class="v">' + x[1] + "</div></div>").join("") + "</div>";
    if (news.length) h += "<h3>관련 뉴스</h3>" + news.map(newsRow).join("");
    $("#drawerContent").innerHTML = h;
    $("#drawer").hidden = false;
  }
  $("#drawerClose").addEventListener("click", () => ($("#drawer").hidden = true));
  $("#drawer").addEventListener("click", (e) => { if (e.target.id === "drawer") $("#drawer").hidden = true; });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") $("#drawer").hidden = true; });

  function renderAnalogs() {
    const a = D.basket.analogs || {};
    $("#analogNote").innerHTML = "현재 바스켓의 5년 평균 대비 괴리는 역사적 <b>" + Math.round((a.percentile || 0) * 100) + "백분위</b>입니다. 비슷한 괴리(±7백분위)였던 과거 " + (a.n_months || 0) + "개월의 이후 수익:";
    let h = "<thead><tr><th>이후</th><th>중앙</th><th>25%</th><th>75%</th><th>상승 비율</th><th>표본</th></tr></thead><tbody>";
    Object.entries(a.by_h || {}).forEach(([k, v]) => {
      h += "<tr><td>" + H_LABEL[k] + '</td><td class="' + cls(v.median) + '">' + pct(v.median, 0) + "</td><td>" + pct(v.p25, 0) + "</td><td>" + pct(v.p75, 0) + "</td><td>" + pct(v.prob_up, 0, false) + "</td><td>" + v.n + "</td></tr>";
    });
    $("#analogTbl").innerHTML = h + "</tbody>";
    const r = Array.isArray(D.relative) ? D.relative : [];
    $("#rs").innerHTML = r.map((v) => [v.name, v]).map(([n, v]) => v ? '<div class="mc"><div class="n">' + n + "</div>" + spark(v.spark) + '<div class="row"><span>3개월 <b class="' + cls(v.chg_3m) + '">' + pct(v.chg_3m, 0) + '</b></span><span>12개월 <b class="' + cls(v.chg_12m) + '">' + pct(v.chg_12m, 0) + "</b></span></div></div>" : "").join("");
  }

  function spark(vals, colorVar) {
    if (!vals || vals.length < 2) return "";
    const mn = Math.min(...vals), mx = Math.max(...vals), w = 160, h = 34;
    const pts = vals.map((v, i) => (i / (vals.length - 1)) * w + "," + (h - 2 - ((v - mn) / (mx - mn || 1)) * (h - 4))).join(" ");
    const col = vals[vals.length - 1] >= vals[0] ? "var(--up)" : "var(--down)";
    return '<svg viewBox="0 0 ' + w + " " + h + '" preserveAspectRatio="none"><polyline fill="none" stroke="' + (colorVar || col) + '" stroke-width="1.6" points="' + pts + '"/></svg>';
  }

  function renderMacro() {
    $("#macro").innerHTML = (D.macro || []).map((m) => {
      const s = m.signal, sc = s > 0.5 ? "up" : s < -0.5 ? "down" : "muted";
      const lab = s > 0.5 ? "우호" : s < -0.5 ? "부담" : "중립";
      const isPct = m.unit === "%";
      const val = isPct ? num(m.value, 2) + "%" : m.value > 1000 ? num(m.value, 0) : num(m.value, 2);
      const c12 = isPct ? (m.chg_12m >= 0 ? "+" : "") + num(m.chg_12m, 2) + "%p" : pct(m.chg_12m, 0);
      return '<div class="mc"><div class="n">' + esc(m.name) + '</div><div class="v">' + val + "</div>" + spark(m.spark) +
        '<div class="row"><span>12개월 ' + c12 + '</span><span class="sig ' + sc + '">' + lab + " " + (s > 0 ? "+" : "") + num(s, 1) + "</span></div>" +
        '<div class="row"><span class="muted">선행상관</span><span>' + num(m.lead_corr_12m, 2) + "</span></div></div>";
    }).join("");
  }

  function newsRow(n) {
    const imp = Number(n.impact || 0), tg = imp > 0 ? "pos" : imp < 0 ? "neg" : "";
    const who = n.company === "INDUSTRY" || !n.company ? "업황" : (D.names[n.company] || n.company);
    return '<div class="nw"><div class="tag ' + tg + '">' + esc(who) + (imp ? "<br>" + (imp > 0 ? "+" : "") + imp : "") + '</div><div><a href="' + esc(n.url || "#") + '" target="_blank" rel="noopener">' + esc(n.title) + '</a><div class="meta">' + esc(n.source || "") + " · " + esc((n.date || n.published || "").slice(0, 16)) + "</div>" + (n.summary ? '<div class="sm">' + esc(n.summary) + "</div>" : "") + "</div></div>";
  }

  function renderNews() {
    let list = (D.news || []).slice();
    const curated = list.length > 0;
    if (!curated) list = (D.news_raw || []).map((n) => ({ ...n, company: n.key }));
    const keys = ["all"].concat([...new Set(list.map((n) => n.company || "INDUSTRY"))]);
    $("#newsSeg").innerHTML = keys.map((k) => '<button data-k="' + k + '"' + (k === "all" ? ' class="on"' : "") + ">" + (k === "all" ? "전체" : k === "INDUSTRY" ? "업황" : esc(D.names[k] || k)) + "</button>").join("");
    const draw = (k) => {
      const L = list.filter((n) => k === "all" || (n.company || "INDUSTRY") === k).slice(0, k === "all" ? 30 : 20);
      $("#news").innerHTML = (curated ? "" : '<p class="note">클로드 분석 전 — RSS 헤드라인을 그대로 표시합니다.</p>') + (L.map(newsRow).join("") || '<p class="note">뉴스 없음</p>');
    };
    document.querySelectorAll("#newsSeg button").forEach((b) => b.addEventListener("click", () => {
      document.querySelectorAll("#newsSeg button").forEach((x) => x.classList.toggle("on", x === b)); draw(b.dataset.k);
    }));
    draw("all");
  }

  function renderModel() {
    const E = D.model.ensemble || {};
    let h = "<thead><tr><th>기간</th><th>사전값 가중</th><th>회귀 IC</th><th>kNN IC</th><th>회귀 가중</th><th>kNN 가중</th><th>사전 연기대</th><th>표본외 n</th></tr></thead><tbody>";
    Object.entries(E).forEach(([k, v]) => {
      h += "<tr><td>" + H_LABEL[k] + "</td><td>" + pct(v.w_prior, 0, false) + '</td><td class="' + cls(v.ic_reg) + '">' + num(v.ic_reg, 3) + '</td><td class="' + cls(v.ic_knn) + '">' + num(v.ic_knn, 3) + "</td><td>" + pct(v.w_reg, 0, false) + "</td><td>" + pct(v.w_knn, 0, false) + "</td><td>" + pct(Math.expm1(v.prior * 12 / k)) + "</td><td>" + v.n_oos + "</td></tr>";
    });
    $("#ensTbl").innerHTML = h + "</tbody>";
  }

  // ------------------------------------------------------------------ charts
  function baseOpts() {
    const ink2 = css("--ink2"), line = css("--line");
    Chart.defaults.color = ink2; Chart.defaults.font.family = getComputedStyle(document.body).fontFamily; Chart.defaults.font.size = 11;
    return { line, ink2 };
  }

  function renderCharts() { baseOpts(); drawMain(); drawPP(); drawCycle(); drawContrib(); drawLog(); drawTrack(); drawBacktest(); drawTargets(); }

  function drawMain() {
    const { line } = baseOpts();
    const now = decYear(D.meta.price_date);
    const minX = range === "all" ? -Infinity : now - Number(range);
    const hb = D.history_basket.map((p) => ({ x: decYear(p.d), y: p.v })).filter((p) => p.x >= minX);
    const he = D.history_etf.map((p) => ({ x: decYear(p.d), y: p.v }));
    const f = [{ m: 0, p10: D.meta.price, p25: D.meta.price, p50: D.meta.price, p75: D.meta.price, p90: D.meta.price }].concat(D.fan);
    const fx = (q) => f.map((p) => ({ x: now + p.m / 12, y: p[q] }));
    const acc = css("--accent");
    const ds = [
      { label: "재구성 바스켓", data: hb, borderColor: css("--hist"), borderWidth: 1.2, pointRadius: 0, tension: 0 },
      { label: ETF_LABEL(), data: he, borderColor: acc, borderWidth: 2.4, pointRadius: 0 },
      { label: "90%", data: fx("p90"), borderColor: "transparent", pointRadius: 0, fill: false },
      { label: "10–90%", data: fx("p10"), borderColor: "transparent", backgroundColor: css("--fan1"), pointRadius: 0, fill: "-1" },
      { label: "75%", data: fx("p75"), borderColor: "transparent", pointRadius: 0, fill: false },
      { label: "25–75%", data: fx("p25"), borderColor: "transparent", backgroundColor: css("--fan2"), pointRadius: 0, fill: "-1" },
      { label: "중앙 전망", data: fx("p50"), borderColor: acc, borderDash: [5, 4], borderWidth: 1.8, pointRadius: 0 },
    ];
    const ys = hb.map((p) => p.y).concat(fx("p10").map((p) => p.y), fx("p90").map((p) => p.y));
    const cfg = {
      type: "line", data: { datasets: ds },
      options: {
        responsive: true, maintainAspectRatio: false, animation: false, parsing: false, normalized: true,
        interaction: { mode: "nearest", axis: "x", intersect: false },
        plugins: {
          legend: { labels: { filter: (i) => ["재구성 바스켓", ETF_LABEL(), "중앙 전망", "25–75%", "10–90%"].includes(i.text), boxWidth: 14 } },
          tooltip: { callbacks: { title: (it) => yearLabel(it[0].parsed.x), label: (c) => c.dataset.label + ": $" + num(c.parsed.y, 2) } },
        },
        scales: {
          x: { type: "linear", min: range === "all" ? undefined : minX, max: now + 5.05, grid: { color: line }, ticks: { callback: (v) => Math.round(v), maxTicksLimit: 12 } },
          y: { type: "logarithmic", min: Math.max(Math.min(...ys) * 0.85, 0.01), grid: { color: line }, ticks: { autoSkip: false, callback: (v) => { const e = Math.pow(10, Math.floor(Math.log10(v))); const m = Math.round((v / e) * 100) / 100; return [1, 2, 5].includes(m) ? "$" + (v < 1 ? v.toFixed(2) : num(v, 0)) : ""; } } },
        },
      },
      plugins: [{ id: "nowline", afterDraw(ch) { const x = ch.scales.x.getPixelForValue(now), a = ch.chartArea; const c = ch.ctx; c.save(); c.strokeStyle = css("--muted"); c.setLineDash([3, 3]); c.beginPath(); c.moveTo(x, a.top); c.lineTo(x, a.bottom); c.stroke(); c.fillStyle = css("--muted"); c.fillText("오늘", x + 4, a.top + 12); c.restore(); } }],
    };
    if (charts.main) charts.main.destroy();
    charts.main = new Chart($("#mainChart"), cfg);
  }
  function yearLabel(x) { const y = Math.floor(x), m = Math.min(12, Math.floor((x - y) * 12) + 1); return y + "-" + String(m).padStart(2, "0"); }

  function drawPP() {
    const P = D.product_prices;
    if (!P || !P.series.length) return;
    const { line } = baseOpts();
    const now = decYear(D.meta.date);
    const minX = ppRange === "all" ? undefined : now - Number(ppRange);
    const grp = ((P.groups || []).find((g) => g.id === ppGroup)) || {};
    const SS = P.series.map((s, i) => [s, i]).filter(([s]) => !ppGroup || s.group === ppGroup);
    const isLog = grp.log != null ? grp.log : SS.every(([s]) => s.mode === "qoq");
    const unit = grp.unit != null ? grp.unit : (SS[0] && SS[0][0].unit) || "";
    const ds = SS.map(([s, i]) => {
      const col = ppColor(s, i);
      return {
        label: s.name + (s.freq === "Y" ? " (연간)" : ""), _id: s.id, hidden: s.default === false,
        data: s.points.filter((p) => minX == null || p.x >= minX - 0.3).map((p) => ({ x: p.x, y: p.v, f: p.type === "forecast", p: p.p, q: s.mode === "qoq" ? p.qoq : p.chg, t: p.type, lo: p.lo, hi: p.hi, m: s.mode, u: s.unit })),
        borderColor: col, backgroundColor: col, borderWidth: i === SS[0][1] ? 2.6 : 1.8, pointRadius: (c) => (c.raw && c.raw.f ? 2.5 : 0), pointHoverRadius: 4, tension: 0.15,
        segment: { borderDash: (c) => (c.p1.raw.f ? [6, 4] : undefined) },
        stepped: s.id === "fedfunds" ? "before" : false,
      };
    });
    const ys = [].concat(...ds.filter((d) => !d.hidden).map((d) => d.data.map((p) => p.y))).filter((v) => v != null && (!isLog || v > 0));
    const yFmt = (v) => (unit === "%" ? num(v, 1) + "%" : num(v, Math.abs(v) >= 100 ? 0 : 1));
    const cfg = {
      type: "line", data: { datasets: ds },
      options: {
        responsive: true, maintainAspectRatio: false, animation: false, parsing: false,
        interaction: { mode: "nearest", intersect: false },
        plugins: {
          legend: { labels: { boxWidth: 14, usePointStyle: false } },
          tooltip: { callbacks: {
            title: (it) => it[0].raw.p,
            label: (c) => { const r = c.raw; const tl = r.t === "forecast" ? "전망" : r.t === "estimate" ? "추정" : "실적";
              const v = r.m === "qoq" ? "지수 " + num(r.y, 0) + " (" + pct(r.q, 1) + ")" : fmtV(r.y, r.u) + (r.q != null && r.u !== "%" ? " (" + pct(r.q, 0) + ")" : "");
              return c.dataset.label + ": " + v + " · " + tl + (r.lo != null ? " 범위 " + fmtV(r.lo, r.m === "qoq" ? "" : r.u) + "–" + fmtV(r.hi, r.m === "qoq" ? "" : r.u) : ""); },
          } },
        },
        scales: {
          x: { type: "linear", min: minX, grid: { color: line }, ticks: { stepSize: 1, callback: (v) => (Number.isInteger(v) ? v : "") } },
          y: isLog
            ? { type: "logarithmic", min: Math.min(...ys) * 0.8, grid: { color: line }, ticks: { autoSkip: false, callback: (v) => { const e = Math.pow(10, Math.floor(Math.log10(v))); const m = Math.round((v / e) * 100) / 100; return [1, 2, 3, 5].includes(m) ? yFmt(v) : ""; } } }
            : { type: "linear", grid: { color: line }, title: { display: !!unit, text: unit }, ticks: { callback: yFmt } },
        },
      },
      plugins: [{ id: "ppnow", afterDraw(ch) { const x = ch.scales.x.getPixelForValue(now), a = ch.chartArea; if (x < a.left || x > a.right) return; const c = ch.ctx; c.save(); c.strokeStyle = css("--muted"); c.setLineDash([3, 3]); c.beginPath(); c.moveTo(x, a.top); c.lineTo(x, a.bottom); c.stroke(); c.fillStyle = css("--muted"); c.textAlign = "right"; c.fillText("← 실적 · 전망 →", x - 4, a.bottom - 6); c.restore(); } }],
    };
    if (charts.pp) charts.pp.destroy();
    charts.pp = new Chart($("#ppChart"), cfg);
  }

  // ------------------------------------------------------------------ 예측 성적표
  let trM = "1";
  function renderTrack() {
    const T = D.track_record; if (!T) return;
    const by = T.by_horizon || [];
    const all = by.filter((b) => b.n > 0);
    const wavg = (k) => { const n = all.reduce((a, b) => a + (b[k] != null ? b.n : 0), 0); return n ? all.reduce((a, b) => a + (b[k] != null ? b[k] * b.n : 0), 0) / n : null; };
    const nextDue = by.map((b) => b.next_due).filter(Boolean).sort()[0];
    $("#trNote").innerHTML = "기록 시작 <b>" + esc(T.first_snapshot || "–") + "</b> · 저장된 일별 예측 <b>" + T.n_snapshots + "</b>개 · 채점 완료 <b>" + T.n_evaluated + "</b>건" + (T.n_evaluated ? "" : " — 첫 채점 예정일 <b>" + esc(nextDue || "–") + "</b> (1개월 예측)");
    const k = (lab, v, tgt, good) => kpi(lab, v == null ? "대기" : pct(v, 0, false), tgt + (v == null ? "" : good(v) ? ' · <span class="up">양호</span>' : ' · <span class="warn">점검</span>'));
    $("#trKpis").innerHTML = [
      k("80% 구간 적중률", wavg("cover80"), "목표 80%", (v) => Math.abs(v - 0.8) <= 0.12),
      k("50% 구간 적중률", wavg("cover50"), "목표 50%", (v) => Math.abs(v - 0.5) <= 0.12),
      k("방향 적중률", wavg("dir_hit"), "기준 50%", (v) => v > 0.5),
      kpi("중앙값 평균오차", wavg("mae_med") == null ? "대기" : pct(wavg("mae_med"), 0, false), "편향 " + (wavg("bias") == null ? "–" : pct(wavg("bias"), 0)) + " (＋ = 실제가 예측보다 높음)"),
    ].join("");
    const H = { 1: "1개월", 3: "3개월", 6: "6개월", 12: "1년", 24: "2년", 36: "3년", 60: "5년" };
    let h = "<thead><tr><th>예측 기간</th><th>채점</th><th>대기</th><th>다음 채점일</th><th>50% 적중</th><th>80% 적중</th><th>방향</th><th>평균오차</th><th>편향</th><th>평균 분위</th></tr></thead><tbody>";
    by.forEach((b) => {
      h += "<tr><td><b>" + H[b.m] + "</b></td><td>" + b.n + "</td><td>" + b.pending + "</td><td>" + esc(b.next_due || "–") + "</td><td>" + (b.n ? pct(b.cover50, 0, false) : "–") + "</td><td>" + (b.n ? pct(b.cover80, 0, false) : "–") +
        "</td><td>" + (b.dir_hit != null ? pct(b.dir_hit, 0, false) : "–") + "</td><td>" + (b.n ? pct(b.mae_med, 0, false) : "–") + '</td><td class="' + cls(b.bias) + '">' + (b.n ? pct(b.bias, 0) : "–") + "</td><td>" + (b.n ? num(b.mean_pit, 2) : "–") + "</td></tr>";
    });
    $("#trTbl").innerHTML = h + "</tbody>";
    const xs = T.cross_section_mean || {}, pr = T.products || [];
    let ex = "";
    if (xs[6] != null || xs[12] != null) ex += '<p class="note">종목 순위 적중(예측 기대수익 순위 vs 실제 수익 순위, 스피어만): 6개월 <b>' + num(xs[6], 2) + "</b> · 1년 <b>" + num(xs[12], 2) + "</b> (0 = 무작위, 1 = 완벽)</p>";
    if (pr.length) {
      const fv = (r, v) => (r.level ? num(v, 2) : pct(v, 1));
      ex += "<h3>업황 지표 전망 vs 확정치</h3><div class='table-wrap'><table class='tbl'><thead><tr><th>지표</th><th>기간</th><th>최초 예측</th><th>마지막 예측</th><th>확정</th><th>오차</th></tr></thead><tbody>" +
        pr.slice(-12).reverse().map((r) => "<tr><td>" + esc(r.id) + "</td><td>" + esc(r.p) + "</td><td>" + fv(r, r.first_pred) + "</td><td>" + fv(r, r.last_pred) + "</td><td>" + fv(r, r.actual) + '</td><td class="' + cls(r.err_last) + '">' + pct(r.err_last, 1) + "</td></tr>").join("") + "</tbody></table></div>";
    }
    $("#trExtra").innerHTML = ex;
    document.querySelectorAll("#trSeg button").forEach((b) => b.addEventListener("click", () => {
      document.querySelectorAll("#trSeg button").forEach((x) => x.classList.toggle("on", x === b)); trM = b.dataset.m; drawTrack();
    }));
  }

  function drawTrack() {
    const T = D.track_record; if (!T) return;
    const { line } = baseOpts();
    const pts = ((T.chart || {})[trM] || []).slice().sort((a, b) => a.target.localeCompare(b.target));
    const xy = (k) => pts.map((p) => ({ x: decYear(p.target), y: p[k] }));
    const act = (T.actual_series || []).map((p) => ({ x: decYear(p.d), y: p.v }));
    const acc = css("--accent");
    const one = pts.length < 3;
    const ds = [
      { label: "10–90%", data: xy("p90"), borderColor: "transparent", pointRadius: 0, fill: false },
      { label: "10–90%", data: xy("p10"), borderColor: "transparent", backgroundColor: css("--fan1"), pointRadius: 0, fill: "-1" },
      { label: "25–75%", data: xy("p75"), borderColor: "transparent", pointRadius: 0, fill: false },
      { label: "25–75%", data: xy("p25"), borderColor: "transparent", backgroundColor: css("--fan2"), pointRadius: 0, fill: "-1" },
      { label: "예측 중앙값", data: xy("p50"), borderColor: acc, borderDash: [5, 4], borderWidth: 1.8, pointRadius: one ? 4 : 0, pointBackgroundColor: acc },
      { label: "실제 가격", data: act, borderColor: css("--ink"), borderWidth: 1.8, pointRadius: 0 },
    ];
    if (one) pts.forEach((p) => { ds.push({ label: "범위", data: [{ x: decYear(p.target), y: p.p10 }, { x: decYear(p.target), y: p.p90 }], borderColor: css("--fan2"), borderWidth: 10, pointRadius: 0 }); });
    const cfg = {
      type: "line", data: { datasets: ds },
      options: {
        responsive: true, maintainAspectRatio: false, animation: false, parsing: false,
        interaction: { mode: "nearest", intersect: false },
        plugins: {
          legend: { labels: { boxWidth: 12, filter: (i, d) => d.datasets.findIndex((x) => x.label === i.text) === i.datasetIndex && i.text !== "범위" } },
          tooltip: { callbacks: { title: (it) => yearLabel(it[0].parsed.x), label: (c) => c.dataset.label + ": $" + num(c.parsed.y, 2) } },
        },
        scales: { x: { type: "linear", grid: { color: line }, ticks: { callback: (v) => yearLabel(v) } }, y: { grid: { color: line }, ticks: { callback: (v) => "$" + v } } },
      },
    };
    if (charts.tr) charts.tr.destroy();
    charts.tr = new Chart($("#trChart"), cfg);
  }

  // ------------------------------------------------------------------ 증권사·전문가
  const STANCE = { "2": ["매우 낙관", "s2"], "1": ["낙관", "s1"], "0": ["중립", "s0"], "-1": ["비관", "sm1"], "-2": ["매우 비관", "sm2"] };
  const stChip = (v) => { const k = String(Math.max(-2, Math.min(2, Math.round(Number(v) || 0)))); return '<span class="chip ' + STANCE[k][1] + '">' + STANCE[k][0] + "</span>"; };
  const tgtFmt = (v, c) => (v ? (c === "KRW" ? num(v, 0) + "원" : (c === "USD" || !c ? "$" : c + " ") + num(v, v >= 100 ? 0 : 2)) : "");
  let rsKey = "all";

  function goldBox() {
    const g = D.gold || {};
    return '<div class="kv">' + [
      ["금 가격", "$" + num(g.price, 0)], ["10년 실질금리", g.real_yield == null ? "–" : num(g.real_yield * 100, 2) + "%"],
      ["실질금리 1년 변화", g.real_yield_chg_1y == null ? "–" : (g.real_yield_chg_1y > 0 ? "+" : "") + num(g.real_yield_chg_1y * 100, 2) + "%p"],
      ["10년 기대인플레", g.breakeven == null ? "–" : num(g.breakeven * 100, 2) + "%"], ["달러인덱스", num(g.dxy, 1)],
      ["금은비", num(g.gold_silver, 0)], ["5년 평균 대비", pct(g.dev_5y, 0)], ["20년 중 백분위", g.pct_20y == null ? "–" : num(g.pct_20y * 100, 0)],
    ].map((x) => '<div><div class="k">' + x[0] + '</div><div class="v">' + x[1] + "</div></div>").join("") + "</div>" +
      '<p class="note">사전 기대(연) = 10년 기대인플레 ' + pct(Math.expm1(g.prior_log_ann || 0), 1) + ". 금은 이자가 없어 실질금리가 높을수록 보유 기회비용이 큽니다.</p>";
  }

  function btcBox() {
    const g = D.btc || {};
    const hv = g.halving || {};
    const sg = (v, d) => (v == null ? "–" : (v > 0 ? "+" : "") + num(v, d));
    const peaks = (g.halving_peaks || []).map((x) => x.halving.slice(0, 4) + "년 반감기 → " + x.months_to_peak + "개월 뒤 고점(" + pct(x.gain_to_peak, 0) + (x.complete ? "" : ", 진행 중") + ")").join(" · ");
    return '<div class="kv">' + [
      ["비트코인", "$" + num(g.price, 0)], ["사상 최고가 대비", pct(g.drawdown, 0)],
      ["200주 이동평균", g.ma200w == null ? "–" : "$" + num(g.ma200w, 0) + " (" + num(g.mult_200w, 2) + "배)"],
      ["200일 이동평균", g.ma200d == null ? "–" : "$" + num(g.ma200d, 0)],
      ["직전 반감기", (hv.last || "–") + (hv.months_since != null ? " (" + num(hv.months_since, 0) + "개월 전)" : "")],
      ["다음 반감기(예상)", (hv.next || "–") + (hv.months_to_next != null ? " (" + num(hv.months_to_next, 0) + "개월 뒤)" : "")],
      ["3개월 변동성(연)", g.vol_3m == null ? "–" : pct(g.vol_3m, 0, false)],
      ["나스닥 상관(1년 주간)", sg(g.corr_ndx_1y, 2)], ["금 상관(1년 주간)", sg(g.corr_gold_1y, 2)],
      ["10년 실질금리", g.real_yield == null ? "–" : num(g.real_yield * 100, 2) + "%"],
    ].map((x) => '<div><div class="k">' + x[0] + '</div><div class="v">' + x[1] + "</div></div>").join("") + "</div>" +
      '<p class="note">사전 기대(연) = 10년 기대인플레 + 위험 프리미엄 7% = ' + pct(Math.expm1(g.prior_log_ann || 0), 1) + ". " + (peaks ? "과거 사이클: " + peaks + ". 표본 3번뿐이라 참고만 합니다." : "") + "</p>";
  }

  function rateBox() {
    const r = D.rates || {};
    return '<div class="kv">' + [
      ["30년물", num(r.y30 * 100, 2) + "%"], ["10년물", num(r.y10 * 100, 2) + "%"], ["3개월물", num(r.rf * 100, 2) + "%"],
      ["TLT 듀레이션", num(r.D, 1)], ["연 캐리(3배)", pct(r.carry_ann, 1)], ["연 변동성 손실", pct(-r.decay_ann, 1)],
    ].map((x) => '<div><div class="k">' + x[0] + '</div><div class="v">' + x[1] + "</div></div>").join("") + "</div>" +
      '<p class="note">금리가 1년간 제자리일 때 TMF 기대 ≈ 캐리 − 변동성 손실 = ' + pct(r.carry_ann - r.decay_ann, 1) + ". 30년물이 1%p 내리면 TLT 약 +" + num(r.D, 0) + "%, TMF 약 +" + num(r.D * 3, 0) + "% (볼록성 제외).</p>";
  }

  function renderResearch() {
    const R = D.research || {}, A = D.analysis || {};
    $("#rsUpd").textContent = R.updated ? "목록 갱신 " + R.updated : "";
    const ex = A.experts || {};
    $("#rsSummary").textContent = ex.summary || (R.outlooks && R.outlooks.length ? "최근 리포트·전망 " + R.outlooks.length + "건을 모았습니다." : "리포트·전문가 전망 목록이 아직 없습니다.");
    const hst = R.stance_hist || {}, tot = Object.values(hst).reduce((a, b) => a + b, 0);
    const colors = { "-2": "var(--down)", "-1": "color-mix(in srgb, var(--down) 60%, var(--card))", "0": "var(--muted)", "1": "color-mix(in srgb, var(--up) 60%, var(--card))", "2": "var(--up)" };
    $("#stanceBar").outerHTML = tot ? '<div class="stance-bar">' + ["-2", "-1", "0", "1", "2"].filter((k) => hst[k]).map((k) => '<div style="width:' + (hst[k] / tot) * 100 + "%;background:" + colors[k] + '" title="' + STANCE[k][0] + " " + hst[k] + '건">' + hst[k] + "</div>").join("") + '</div><div class="stance-lab"><span>비관</span><span>' + tot + "건</span><span>낙관</span></div>" : '<p class="note">데이터 없음</p>';
    const bt = R.stance_by_type || {};
    $("#stanceTypes").innerHTML = Object.entries(bt).sort((a, b) => b[1].n - a[1].n).map(([k, v]) => {
      const x = ((v.mean + 2) / 4) * 100, c = v.mean > 0.25 ? "var(--up)" : v.mean < -0.25 ? "var(--down)" : "var(--muted)";
      return '<div class="st-row"><span>' + esc(k) + '</span><span class="st-track"><i style="left:' + x + "%;background:" + c + '"></i></span><span class="' + cls(v.mean) + '">' + (v.mean > 0 ? "+" : "") + num(v.mean, 1) + "</span></div>";
    }).join("");
    const AC = R.actions || {};
    $("#anGrid").innerHTML = Object.entries(AC).map(([k, v]) => {
      const tone = v.pt_raise - v.pt_lower;
      return '<div class="an"><div class="n">' + esc(D.names[k] || k) + ' <span class="muted" style="font-weight:400">' + v.n_firms + "개 기관</span></div>" +
        '<div class="r"><span>목표가 상향 <b class="up">' + v.pt_raise + '</b> · 하향 <b class="down">' + v.pt_lower + '</b></span><span class="' + cls(tone) + '">' + (tone > 0 ? "상향 우세" : tone < 0 ? "하향 우세" : "균형") + "</span></div>" +
        '<div class="r"><span>등급 상향 ' + v.up + " · 하향 " + v.down + "</span><span>중간 목표가 " + (v.median_target ? "$" + num(v.median_target, 0) : "–") + ' <span class="' + cls(v.median_upside) + '">(' + pct(v.median_upside, 0) + ")</span></span></div></div>";
    }).join("") || (D.meta.kind === "lev_bond" ? rateBox() : D.meta.kind === "gold" && D.gold ? goldBox() : D.meta.kind === "btc" && D.btc ? btcBox() : '<p class="note">데이터 없음</p>');
    const L = R.outlooks || [];
    const keys = ["all"].concat([...new Set(L.map((x) => x.subject || "INDUSTRY"))]);
    $("#rsSeg").innerHTML = keys.map((k) => '<button data-k="' + k + '"' + (k === rsKey ? ' class="on"' : "") + ">" + (k === "all" ? "전체" : k === "INDUSTRY" ? "업황" : esc(D.names[k] || k)) + "</button>").join("");
    const draw = () => {
      const rows = L.filter((x) => rsKey === "all" || (x.subject || "INDUSTRY") === rsKey).slice(0, 40);
      $("#rsList").innerHTML = rows.map((x) => {
        const tg = x.target_price ? (x.prior_target && x.prior_target !== x.target_price ? tgtFmt(x.prior_target, x.currency) + " → " : "") + tgtFmt(x.target_price, x.currency) : "";
        const who = x.subject && x.subject !== "INDUSTRY" ? (D.names[x.subject] || x.subject) : "업황";
        return '<div class="rsi"><div><div class="org">' + esc(x.org) + '</div><div class="ty">' + esc(x.org_type || "") + "<br>" + esc(x.date || "") + "</div></div>" +
          '<div><div class="tt">' + (x.url ? '<a href="' + esc(x.url) + '" target="_blank" rel="noopener">' + esc(x.title) + "</a>" : esc(x.title)) + "</div>" +
          '<div class="th">' + esc(x.thesis || "") + "</div>" +
          '<div class="meta">' + esc(who) + (x.rating ? " · " + esc(x.rating) : "") + (tg ? " · 목표가 " + esc(tg) : "") + (x.key_numbers ? " · " + esc(x.key_numbers) : "") + (x.analyst ? " · " + esc(x.analyst) : "") + "</div></div>" +
          "<div>" + stChip(x.stance) + "</div></div>";
      }).join("") || '<p class="note">해당 항목 없음</p>';
    };
    document.querySelectorAll("#rsSeg button").forEach((b) => b.addEventListener("click", () => {
      document.querySelectorAll("#rsSeg button").forEach((y) => y.classList.toggle("on", y === b)); rsKey = b.dataset.k; draw();
    }));
    draw();
  }

  // ------------------------------------------------------------------ 과거 모의 성적
  let btM = "6", btV = "origin", btU = "price";
  function renderBacktest() {
    const B = D.backtest; if (!B) { document.querySelector(".bt").style.display = "none"; return; }
    $("#btNote").innerHTML = String(B.start || "2005").slice(0, 4) + "년부터 매월 그 시점까지의 정보만으로 정량 모델을 다시 돌린 " + B.n_origins + "개 예측을 실제 바스켓 수준으로 채점했습니다. " + esc(B.note || "");
    const H = { 1: "1개월", 3: "3개월", 6: "6개월", 12: "1년", 24: "2년", 36: "3년", 60: "5년" };
    const c = (v, d) => (v == null ? "–" : pct(v, d == null ? 0 : d, false));
    let h = "<thead><tr><th>기간</th><th>표본</th><th>80% 적중</th><th>50% 적중</th><th>방향 적중</th><th>평균오차</th><th>편향(중앙)</th><th>예측력 IC</th><th>기준선 80%</th><th>기준선 편향</th></tr></thead><tbody>";
    B.by_horizon.forEach((b) => {
      const m = b.model, n = b.naive;
      if (!m.n) return;
      h += "<tr><td><b>" + H[b.m] + "</b></td><td>" + m.n + "</td><td>" + c(m.cover80) + "</td><td>" + c(m.cover50) + "</td><td>" + c(m.dir_hit) + "</td><td>" + c(m.mae_med) + '</td><td class="' + cls(m.bias) + '">' + pct(m.bias, 0) + "</td><td class='" + cls(m.ic) + "'>" + num(m.ic, 2) + "</td><td class='muted'>" + c(n.cover80) + "</td><td class='muted'>" + pct(n.bias, 0) + "</td></tr>";
    });
    $("#btTbl").innerHTML = h + "</tbody>";
    $("#btTbl").insertAdjacentHTML("afterend", '<p class="note">예측력 IC = 시점별 예측 수익률과 실제 수익률의 상관. 0 이하면 예측의 변화가 실제 변화를 설명하지 못함(장기 평균 위주의 예측).</p>');
    document.querySelectorAll("#btSeg button").forEach((b) => b.addEventListener("click", () => {
      document.querySelectorAll("#btSeg button").forEach((x) => x.classList.toggle("on", x === b)); btM = b.dataset.m; drawBacktest();
    }));
    document.querySelectorAll("#btView button").forEach((b) => b.addEventListener("click", () => {
      document.querySelectorAll("#btView button").forEach((x) => x.classList.toggle("on", x === b)); btV = b.dataset.v; drawBacktest();
    }));
    document.querySelectorAll("#btUnit button").forEach((b) => b.addEventListener("click", () => {
      document.querySelectorAll("#btUnit button").forEach((x) => x.classList.toggle("on", x === b)); btU = b.dataset.u; drawBacktest();
    }));
  }

  function drawBacktest() {
    const B = D.backtest; if (!B) return;
    const { line } = baseOpts();
    const acc = css("--accent");
    let cfg;
    $("#btUnit").style.display = btV === "origin" ? "" : "none";
    const logTicks = { autoSkip: false, callback: (v) => { const e = Math.pow(10, Math.floor(Math.log10(v))); const m = Math.round((v / e) * 100) / 100; return [1, 2, 5].includes(m) ? num(v, v < 1 ? 2 : 0) : ""; } };
    if (btV === "origin" && btU === "price") {
      const pts = ((B.chart || {})[btM] || []).slice().sort((a, b) => a.from.localeCompare(b.from));
      const H = { 3: "3개월", 6: "6개월", 12: "1년", 36: "3년", 60: "5년" }[btM];
      $("#btViewNote").textContent = "x축 = 예측한 날. 그날 실제 가격(회색), 그날 예측한 " + H + " 뒤 가격(점선·음영), 실제 " + H + " 뒤 가격(실선)을 같은 날짜에 찍습니다. 실선이 음영 안에 있으면 범위 적중, 점선이 실선의 오르내림을 미리 따라가면 방향 적중입니다.";
      const xy = (k) => pts.map((p) => ({ x: decYear(p.from), y: p[k] }));
      const now = (B.basket || []).filter((p) => p.d >= "2004-06-01").map((p) => ({ x: decYear(p.d), y: p.v }));
      cfg = {
        type: "line",
        data: { datasets: [
          { label: "10–90%", data: xy("p90"), borderColor: "transparent", pointRadius: 0, fill: false },
          { label: "10–90%", data: xy("p10"), borderColor: "transparent", backgroundColor: css("--fan1"), pointRadius: 0, fill: "-1" },
          { label: "25–75%", data: xy("p75"), borderColor: "transparent", pointRadius: 0, fill: false },
          { label: "25–75%", data: xy("p25"), borderColor: "transparent", backgroundColor: css("--fan2"), pointRadius: 0, fill: "-1" },
          { label: "예측한 " + H + " 뒤 가격", data: xy("p50"), borderColor: acc, borderDash: [5, 4], borderWidth: 1.8, pointRadius: 0 },
          { label: "실제 " + H + " 뒤 가격", data: xy("realized"), borderColor: css("--ink"), borderWidth: 1.8, pointRadius: 0 },
          { label: "예측 시점 가격", data: now, borderColor: css("--hist"), borderWidth: 1, pointRadius: 0 },
        ] },
        options: {
          responsive: true, maintainAspectRatio: false, animation: false, parsing: false, interaction: { mode: "nearest", axis: "x", intersect: false },
          plugins: { legend: { labels: { boxWidth: 12, filter: (i, d) => d.datasets.findIndex((x) => x.label === i.text) === i.datasetIndex } },
            tooltip: { callbacks: { title: (it) => yearLabel(it[0].parsed.x) + " 시점", label: (c) => c.dataset.label + ": " + num(c.parsed.y, 2) } } },
          scales: { x: { type: "linear", min: 2005, grid: { color: line }, ticks: { callback: (v) => Math.round(v) } }, y: { type: "logarithmic", grid: { color: line }, ticks: logTicks } },
        },
      };
    } else if (btV === "origin") {
      const O = ((B.origin || {})[btM] || []).slice().sort((a, b) => a.t.localeCompare(b.t));
      $("#btViewNote").textContent = "x축 = 예측한 날. 각 시점에 모델이 예측한 향후 수익률(점선)과 실제로 이후에 난 수익률(실선). 예측선이 실제선의 오르내림을 미리 따라가야 좋은 모델입니다.";
      const pt = (k) => O.map((r) => ({ x: decYear(r.t), y: r[k] * 100 }));
      cfg = {
        type: "line",
        data: { datasets: [
          { label: "실제 이후 수익률", data: pt("real"), borderColor: css("--ink"), borderWidth: 1.4, pointRadius: 0 },
          { label: "예측 (최종 모델)", data: pt("pred"), borderColor: acc, borderWidth: 2, pointRadius: 0, borderDash: [5, 3] },
          ...(pts.length && pts[0].pred_base != null ? [{ label: "예측 (신호 전)", data: pt("pred_base"), borderColor: css("--muted"), borderWidth: 1.2, pointRadius: 0, borderDash: [2, 3] }] : []),
        ] },
        options: {
          responsive: true, maintainAspectRatio: false, animation: false, parsing: false, interaction: { mode: "nearest", axis: "x", intersect: false },
          plugins: { legend: { labels: { boxWidth: 12 } }, tooltip: { callbacks: { title: (it) => yearLabel(it[0].parsed.x) + " 시점", label: (c) => c.dataset.label + ": " + (c.parsed.y > 0 ? "+" : "") + num(c.parsed.y, 1) + "%" } } },
          scales: { x: { type: "linear", min: 2005, grid: { color: line }, ticks: { callback: (v) => Math.round(v) } }, y: { grid: { color: line }, ticks: { callback: (v) => v + "%" } } },
        },
      };
    } else {
      const pts = (B.chart || {})[btM] || [];
      $("#btViewNote").textContent = "x축 = 예측 대상일. 그 날짜를 겨냥해 미리 낸 예측 범위와 실제 바스켓. 예측이 '그때 가격 + 일정 수익'에 묶여 있어 실제선을 예측 기간만큼 늦게 따라가는 것처럼 보입니다.";
      const xy = (k) => pts.map((p) => ({ x: decYear(p.target), y: p[k] }));
      const act = (B.basket || []).map((p) => ({ x: decYear(p.d), y: p.v }));
      cfg = {
        type: "line",
        data: { datasets: [
          { label: "10–90%", data: xy("p90"), borderColor: "transparent", pointRadius: 0, fill: false },
          { label: "10–90%", data: xy("p10"), borderColor: "transparent", backgroundColor: css("--fan1"), pointRadius: 0, fill: "-1" },
          { label: "25–75%", data: xy("p75"), borderColor: "transparent", pointRadius: 0, fill: false },
          { label: "25–75%", data: xy("p25"), borderColor: "transparent", backgroundColor: css("--fan2"), pointRadius: 0, fill: "-1" },
          { label: "예측 중앙값", data: xy("p50"), borderColor: acc, borderDash: [5, 4], borderWidth: 1.6, pointRadius: 0 },
          { label: "실제 바스켓", data: act, borderColor: css("--ink"), borderWidth: 1.6, pointRadius: 0 },
        ] },
        options: {
          responsive: true, maintainAspectRatio: false, animation: false, parsing: false, interaction: { mode: "nearest", axis: "x", intersect: false },
          plugins: { legend: { labels: { boxWidth: 12, filter: (i, d) => d.datasets.findIndex((x) => x.label === i.text) === i.datasetIndex } },
            tooltip: { callbacks: { title: (it) => yearLabel(it[0].parsed.x), label: (c) => c.dataset.label + ": " + num(c.parsed.y, 2) } } },
          scales: { x: { type: "linear", min: 2005, grid: { color: line }, ticks: { callback: (v) => Math.round(v) } }, y: { type: "logarithmic", grid: { color: line }, ticks: { autoSkip: false, callback: (v) => { const e = Math.pow(10, Math.floor(Math.log10(v))); const m = Math.round((v / e) * 100) / 100; return [1, 2, 5].includes(m) ? num(v, v < 1 ? 2 : 0) : ""; } } } },
        },
      };
    }
    if (charts.bt) charts.bt.destroy();
    charts.bt = new Chart($("#btChart"), cfg);
  }

  // ------------------------------------------------------------------ 기관별 목표주가
  let tbKey = null;
  const ORDER_OF = () => D.constituents.slice().sort((a, b) => b.weight - a.weight).map((c) => c.id);
  function renderTargets() {
    const T = D.targets || {};
    const keys = ORDER_OF().filter((k) => T[k]).slice(0, 15);
    if (!keys.length) { $("#tbNote").textContent = "목표주가 데이터가 아직 없습니다."; $("#tbBox").style.display = "none"; if (D.meta.kind === "lev_bond" || D.meta.kind === "gold" || D.meta.kind === "btc") $("#tbSeg").closest(".card-head").style.display = "none"; return; }
    tbKey = tbKey || keys[0];
    $("#tbSeg").innerHTML = keys.map((k) => '<button data-k="' + k + '"' + (k === tbKey ? ' class="on"' : "") + ">" + esc(D.names[k] || k) + " " + T[k].n + "</button>").join("");
    document.querySelectorAll("#tbSeg button").forEach((b) => b.addEventListener("click", () => {
      document.querySelectorAll("#tbSeg button").forEach((x) => x.classList.toggle("on", x === b)); tbKey = b.dataset.k; drawTargets();
    }));
  }
  function tFmt(v, c) { return v == null ? "–" : c === "KRW" ? num(v, 0) + "원" : c === "USD" ? "$" + num(v, v >= 100 ? 0 : 2) : num(v, 2) + " " + (c || ""); }

  function drawTargets() {
    const T = (D.targets || {})[tbKey]; if (!T) return;
    const { line } = baseOpts();
    const F = T.firms;
    $("#tbNote").innerHTML = "최근 180일, 기관별 최신 목표가 " + T.n + "개 · 현재가 <b>" + tFmt(T.price, T.ccy) + "</b> · 중간값 <b>" + tFmt(T.median, T.ccy) + '</b> (<span class="' + cls(T.median_upside) + '">' + pct(T.median_upside, 0) + "</span>) · 범위 " + tFmt(T.low, T.ccy) + " ~ " + tFmt(T.high, T.ccy) +
      ' · 직전 대비 상향 <b class="up">' + T.n_raise + '</b> / 하향 <b class="down">' + T.n_lower + "</b>";
    $("#tbBox").style.height = Math.max(220, F.length * 26 + 70) + "px";
    const col = (r) => (r.prior && r.target > r.prior ? css("--up") : r.prior && r.target < r.prior ? css("--down") : css("--muted"));
    const labels = F.map((r) => r.org + " · " + (r.date || "").slice(5));
    const ref = (val, color, text) => ({ id: "ref" + text, afterDatasetsDraw(ch) { if (val == null) return; const x = ch.scales.x.getPixelForValue(val), a = ch.chartArea; const c = ch.ctx; c.save(); c.strokeStyle = color; c.setLineDash(text === "현재가" ? [] : [4, 3]); c.lineWidth = 1.5; c.beginPath(); c.moveTo(x, a.top); c.lineTo(x, a.bottom); c.stroke(); c.fillStyle = color; c.font = "11px sans-serif"; c.textAlign = "center"; c.fillText(text, x, a.top - 4); c.restore(); } });
    const cfg = {
      type: "bar",
      data: { labels, datasets: [
        { type: "bar", label: "목표가", data: F.map((r) => r.target), backgroundColor: F.map(col), borderRadius: 3, barPercentage: 0.7, categoryPercentage: 0.9, order: 2 },
        { type: "scatter", label: "이전 목표가", data: F.map((r, i) => (r.prior && r.prior !== r.target ? { x: r.prior, y: labels[i] } : null)).filter(Boolean),
          pointStyle: "circle", pointRadius: 4.5, borderColor: css("--ink"), backgroundColor: css("--card"), borderWidth: 1.5, order: 1 },
      ] },
      options: {
        indexAxis: "y", responsive: true, maintainAspectRatio: false, animation: false,
        layout: { padding: { top: 14 } },
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: { label: (c) => { const r = F[c.dataIndex] || F[labels.indexOf(c.raw && c.raw.y)]; if (c.dataset.type === "scatter") return "이전 목표가 " + tFmt(c.raw.x, T.ccy);
            return [tFmt(r.target, T.ccy) + " (현재가 대비 " + pct(T.price ? r.target / T.price - 1 : null, 0) + ")", (r.prior ? "이전 " + tFmt(r.prior, T.ccy) + " → " + pct(r.target / r.prior - 1, 0) : "신규/이전값 없음"), (r.rating ? "의견 " + r.rating : ""), "출처 " + r.src + " · " + r.date].filter(Boolean); } } },
        },
        scales: {
          x: { beginAtZero: true, grid: { color: line }, ticks: { callback: (v) => (T.ccy === "KRW" ? num(v / 10000, 0) + "만" : "$" + num(v, 0)) } },
          y: { type: "category", grid: { display: false }, ticks: { font: { size: 11 } } },
        },
        onClick: (e, els) => { if (!els.length) return; const r = F[els[0].index]; if (r && r.url) window.open(r.url, "_blank", "noopener"); },
      },
      plugins: [ref(T.price, css("--ink"), "현재가"), ref(T.median, css("--accent"), "중간값")],
    };
    if (charts.tb) charts.tb.destroy();
    charts.tb = new Chart($("#tbChart"), cfg);
  }

  function drawCycle() {
    const { line } = baseOpts();
    const c = D.basket.cycle || {};
    const seg = (c.ups || []).map((u) => ({ ...u, t: "up" })).concat((c.downs || []).map((u) => ({ ...u, t: "down" }))).sort((a, b) => a.from.localeCompare(b.from)).filter((s) => s.from >= "1995");
    const cur = { from: c.pivot_date, months: c.months, change: c.change_since_pivot, t: c.pivot === "peak" ? "down" : "up", cur: true };
    seg.push(cur);
    const lab = seg.map((s) => s.from.slice(0, 7) + (s.cur ? " (현재)" : ""));
    const vals = seg.map((s) => Math.sign(s.change) * Math.log1p(Math.abs(s.change)) );
    const cfg = {
      type: "bar",
      data: { labels: lab, datasets: [{ data: vals, backgroundColor: seg.map((s) => (s.cur ? css("--warn") : s.t === "up" ? css("--up") : css("--down"))), borderRadius: 3 }] },
      options: {
        responsive: true, maintainAspectRatio: false, animation: false,
        plugins: { legend: { display: false }, tooltip: { callbacks: { label: (it) => { const s = seg[it.dataIndex]; return (s.t === "up" ? "상승 " : "하락 ") + pct(s.change, 0) + " · " + s.months + "개월"; } } } },
        scales: { x: { grid: { display: false }, ticks: { maxRotation: 60, autoSkip: true, font: { size: 10 } } }, y: { grid: { color: line }, ticks: { callback: (v) => pct(Math.sign(v) * Math.expm1(Math.abs(v)), 0) } } },
      },
    };
    if (charts.cycle) charts.cycle.destroy();
    charts.cycle = new Chart($("#cycleChart"), cfg);
  }

  function drawContrib() {
    const { line } = baseOpts();
    let rows = D.constituents.slice().sort((a, b) => Math.abs(b.weight * b.exp_return[12]) - Math.abs(a.weight * a.exp_return[12]));
    if (rows.length > 20) {
      const rest = rows.slice(19), w = rest.reduce((s, c) => s + c.weight, 0), cv = rest.reduce((s, c) => s + c.weight * c.exp_return[12], 0);
      rows = rows.slice(0, 19).concat([{ name: "기타 " + rest.length + "종목", weight: w, exp_return: { 12: w ? cv / w : 0 } }]);
    }
    const vals = rows.map((c) => c.weight * c.exp_return[12]);
    const cfg = {
      type: "bar",
      data: { labels: rows.map((c) => c.name), datasets: [{ data: vals, backgroundColor: vals.map((v) => (v >= 0 ? css("--up") : css("--down"))), borderRadius: 3 }] },
      options: {
        indexAxis: "y", responsive: true, maintainAspectRatio: false, animation: false,
        plugins: { legend: { display: false }, tooltip: { callbacks: { label: (it) => { const c = rows[it.dataIndex]; return "비중 " + pct(c.weight, 1, false) + " × 기대 " + pct(c.exp_return[12], 0) + " = " + pct(it.parsed.x, 2); } } } },
        scales: { x: { grid: { color: line }, ticks: { callback: (v) => pct(v, 1) } }, y: { grid: { display: false } } },
      },
    };
    if (charts.contrib) charts.contrib.destroy();
    charts.contrib = new Chart($("#contribChart"), cfg);
  }

  function drawLog() {
    const { line } = baseOpts();
    const L = D.forecast_log || [];
    const cfg = {
      type: "line",
      data: { labels: L.map((r) => r.date.slice(5)), datasets: [
        { label: "현재가", data: L.map((r) => +r.price), borderColor: css("--ink2"), borderWidth: 1.5, pointRadius: L.length < 3 ? 3 : 0 },
        { label: "1년 중앙", data: L.map((r) => +r.p50_12), borderColor: css("--accent"), borderWidth: 1.8, pointRadius: L.length < 3 ? 3 : 0 },
        { label: "5년 중앙", data: L.map((r) => +r.p50_60), borderColor: css("--up"), borderWidth: 1.5, borderDash: [4, 3], pointRadius: L.length < 3 ? 3 : 0 },
      ] },
      options: { responsive: true, maintainAspectRatio: false, animation: false, plugins: { legend: { labels: { boxWidth: 12 } } }, scales: { x: { grid: { display: false } }, y: { grid: { color: line }, ticks: { callback: (v) => "$" + v } } } },
    };
    if (charts.log) charts.log.destroy();
    charts.log = new Chart($("#logChart"), cfg);
  }
})();
