(() => {
  const QUICK_PICKS = [
    "RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "INFY.NS",
    "ICICIBANK.NS", "SBIN.NS", "HAL.NS", "BEL.NS",
    "M&M.NS", "TRENT.NS", "ITC.NS", "SUNPHARMA.NS",
  ];

  const state = {
    symbol: "RELIANCE.NS",
    exchange: "NS",
    period: "1y",
    data: null,
    screener: [],
    screenerFilter: "all",
    sidebarTab: "screener",
    watchlist: JSON.parse(localStorage.getItem("pulsedesk_watchlist") || "[]"),
    overlays: {
      markers: true,
      sr: true,
      plan: true,
      ema20: true,
      sma50: true,
      sma200: true,
      bb: false,
      volume: true,
      rsi: true,
      macd: false,
    },
  };

  // Chart references
  let mainChart = null;
  let rsiChart = null;
  let macdChart = null;
  let candleSeries = null;
  let volSeries = null;
  let ema20Series = null;
  let sma50Series = null;
  let sma200Series = null;
  let bbUpperSeries = null;
  let bbLowerSeries = null;
  let rsiSeries = null;
  let macdLineSeries = null;
  let macdSigSeries = null;
  let macdHistSeries = null;
  let activePriceLines = [];

  const $ = (id) => document.getElementById(id);

  function fmtMoney(val, sym = "₹") {
    if (val === null || val === undefined || Number.isNaN(val)) return "—";
    return `${sym}${Number(val).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  }

  function fmtCap(val, sym = "₹") {
    if (val === null || val === undefined || Number.isNaN(val)) return "—";
    if (sym === "₹") {
      const cr = val / 1e7;
      if (cr >= 1e5) return `₹${(cr / 1e5).toFixed(2)}L Cr`;
      return `₹${cr.toLocaleString("en-IN", { maximumFractionDigits: 0 })} Cr`;
    }
    if (val >= 1e12) return `$${(val / 1e12).toFixed(2)}T`;
    if (val >= 1e9) return `$${(val / 1e9).toFixed(2)}B`;
    return `$${(val / 1e6).toFixed(0)}M`;
  }

  function fmtNum(val, suffix = "", digits = 2) {
    if (val === null || val === undefined || Number.isNaN(val)) return "—";
    return `${Number(val).toFixed(digits)}${suffix}`;
  }

  function buildCharts() {
    const commonOpts = {
      layout: {
        background: { color: "#0a0f1a" },
        textColor: "#94a3b8",
        fontFamily: "'JetBrains Mono', monospace",
        fontSize: 11,
      },
      grid: {
        vertLines: { color: "rgba(30, 41, 59, 0.55)" },
        horzLines: { color: "rgba(30, 41, 59, 0.55)" },
      },
      crosshair: {
        mode: LightweightCharts.CrosshairMode.Normal,
        vertLine: { color: "rgba(56, 189, 248, 0.5)", labelBackgroundColor: "#0f172a" },
        horzLine: { color: "rgba(56, 189, 248, 0.5)", labelBackgroundColor: "#0f172a" },
      },
      rightPriceScale: { borderColor: "#1e293b", scaleMargins: { top: 0.1, bottom: 0.2 } },
      timeScale: { borderColor: "#1e293b", timeVisible: true, secondsVisible: false, rightOffset: 10 },
    };

    const mainEl = $("mainChart");
    mainChart = LightweightCharts.createChart(mainEl, { ...commonOpts, width: mainEl.clientWidth, height: 410 });
    candleSeries = mainChart.addCandlestickSeries({
      upColor: "#10b981",
      downColor: "#ef4444",
      borderUpColor: "#10b981",
      borderDownColor: "#ef4444",
      wickUpColor: "#10b981",
      wickDownColor: "#ef4444",
    });

    volSeries = mainChart.addHistogramSeries({
      priceFormat: { type: "volume" },
      priceScaleId: "",
      scaleMargins: { top: 0.85, bottom: 0 },
      lastValueVisible: false,
    });

    ema20Series = mainChart.addLineSeries({ color: "#38bdf8", lineWidth: 1.5, priceLineVisible: false, lastValueVisible: false });
    sma50Series = mainChart.addLineSeries({ color: "#f59e0b", lineWidth: 1.6, priceLineVisible: false, lastValueVisible: false });
    sma200Series = mainChart.addLineSeries({ color: "#a78bfa", lineWidth: 2, priceLineVisible: false, lastValueVisible: false });
    bbUpperSeries = mainChart.addLineSeries({ color: "rgba(148, 163, 184, 0.45)", lineWidth: 1, lineStyle: 2, priceLineVisible: false, lastValueVisible: false });
    bbLowerSeries = mainChart.addLineSeries({ color: "rgba(148, 163, 184, 0.45)", lineWidth: 1, lineStyle: 2, priceLineVisible: false, lastValueVisible: false });

    // RSI sub-chart
    const rsiEl = $("rsiChart");
    rsiChart = LightweightCharts.createChart(rsiEl, { ...commonOpts, width: rsiEl.clientWidth, height: 125 });
    rsiSeries = rsiChart.addLineSeries({ color: "#38bdf8", lineWidth: 1.8, priceLineVisible: false });
    rsiSeries.createPriceLine({ price: 70, color: "rgba(239, 68, 68, 0.55)", lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: "OB" });
    rsiSeries.createPriceLine({ price: 30, color: "rgba(16, 185, 129, 0.55)", lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: "OS" });
    rsiSeries.createPriceLine({ price: 50, color: "rgba(100, 116, 139, 0.35)", lineWidth: 1, lineStyle: 1, axisLabelVisible: false });

    // MACD sub-chart
    const macdEl = $("macdChart");
    macdChart = LightweightCharts.createChart(macdEl, { ...commonOpts, width: macdEl.clientWidth, height: 125 });
    macdHistSeries = macdChart.addHistogramSeries({ priceLineVisible: false });
    macdLineSeries = macdChart.addLineSeries({ color: "#38bdf8", lineWidth: 1.6, priceLineVisible: false });
    macdSigSeries = macdChart.addLineSeries({ color: "#f97316", lineWidth: 1.4, priceLineVisible: false });

    // Sync time ranges across charts
    let syncing = false;
    const syncRange = (source, targets) => {
      source.timeScale().subscribeVisibleLogicalRangeChange((range) => {
        if (syncing || !range) return;
        syncing = true;
        targets.forEach((t) => {
          try { t.timeScale().setVisibleLogicalRange(range); } catch (_) {}
        });
        syncing = false;
      });
    };
    syncRange(mainChart, [rsiChart, macdChart]);
    syncRange(rsiChart, [mainChart, macdChart]);
    syncRange(macdChart, [mainChart, rsiChart]);

    // Hover OHLC legend
    mainChart.subscribeCrosshairMove((param) => {
      if (!param || !param.time || !state.data) return;
      const bar = param.seriesData.get(candleSeries);
      if (!bar) return;
      const sym = state.data.currencySymbol || "₹";
      const up = bar.close >= bar.open;
      const col = up ? "#10b981" : "#ef4444";
      $("ohlcLegend").innerHTML =
        `O <span style="color:${col}">${fmtMoney(bar.open, sym)}</span> · ` +
        `H <span style="color:${col}">${fmtMoney(bar.high, sym)}</span> · ` +
        `L <span style="color:${col}">${fmtMoney(bar.low, sym)}</span> · ` +
        `C <span style="color:${col};font-weight:700">${fmtMoney(bar.close, sym)}</span>`;
    });

    // Resize observer
    const handleResize = () => {
      const w = mainEl.clientWidth;
      if (w > 50) {
        mainChart.applyOptions({ width: w });
        rsiChart.applyOptions({ width: rsiEl.clientWidth || w });
        macdChart.applyOptions({ width: macdEl.clientWidth || w });
      }
    };
    window.addEventListener("resize", handleResize);
  }

  function clearPriceLines() {
    activePriceLines.forEach((line) => {
      try { candleSeries.removePriceLine(line); } catch (_) {}
    });
    activePriceLines = [];
  }

  function applyOverlays() {
    if (!state.data) return;
    const d = state.data;
    const ov = state.overlays;

    // Toggle series visibility
    ema20Series.applyOptions({ visible: ov.ema20 });
    sma50Series.applyOptions({ visible: ov.sma50 });
    sma200Series.applyOptions({ visible: ov.sma200 });
    bbUpperSeries.applyOptions({ visible: ov.bb });
    bbLowerSeries.applyOptions({ visible: ov.bb });
    volSeries.applyOptions({ visible: ov.volume });

    // Auto markers (▲ BUY / ▼ SELL / BREAKOUT / GOLDEN X)
    candleSeries.setMarkers(ov.markers ? d.markers : []);

    // Price lines (Support, Resistance, Stop-Loss, Targets)
    clearPriceLines();
    if (ov.sr) {
      (d.levels.supports || []).forEach((lvl, idx) => {
        activePriceLines.push(candleSeries.createPriceLine({
          price: lvl,
          color: "#38bdf8",
          lineWidth: idx === 0 ? 1.5 : 1,
          lineStyle: 2,
          axisLabelVisible: idx === 0,
          title: `S${idx + 1}`,
        }));
      });
      (d.levels.resistances || []).forEach((lvl, idx) => {
        activePriceLines.push(candleSeries.createPriceLine({
          price: lvl,
          color: "#fb923c",
          lineWidth: idx === 0 ? 1.5 : 1,
          lineStyle: 2,
          axisLabelVisible: idx === 0,
          title: `R${idx + 1}`,
        }));
      });
    }

    if (ov.plan) {
      activePriceLines.push(candleSeries.createPriceLine({
        price: d.tradePlan.stopLoss,
        color: "#ef4444",
        lineWidth: 2,
        lineStyle: 3,
        axisLabelVisible: true,
        title: "SL",
      }));
      activePriceLines.push(candleSeries.createPriceLine({
        price: d.tradePlan.target1,
        color: "#10b981",
        lineWidth: 1.8,
        lineStyle: 3,
        axisLabelVisible: true,
        title: "T1",
      }));
      activePriceLines.push(candleSeries.createPriceLine({
        price: d.tradePlan.target2,
        color: "#34d399",
        lineWidth: 1.4,
        lineStyle: 3,
        axisLabelVisible: true,
        title: "T2",
      }));
    }

    // Sub-charts visibility
    $("rsiWrap").classList.toggle("hidden", !ov.rsi);
    $("macdWrap").classList.toggle("hidden", !ov.macd);
    if (ov.rsi) {
      rsiChart.applyOptions({ width: $("rsiChart").clientWidth || $("mainChart").clientWidth });
    }
    if (ov.macd) {
      macdChart.applyOptions({ width: $("macdChart").clientWidth || $("mainChart").clientWidth });
    }
  }

  function updateCalculator() {
    if (!state.data) return;
    const d = state.data;
    const sym = d.currencySymbol;
    const capital = Number($("capitalInput").value) || 0;
    const cmp = d.quote.price;
    const qty = cmp > 0 ? Math.floor(capital / cmp) : 0;
    const riskPerShare = Math.max(0, cmp - d.tradePlan.stopLoss);
    const gain1PerShare = Math.max(0, d.tradePlan.target1 - cmp);
    const gain2PerShare = Math.max(0, d.tradePlan.target2 - cmp);

    $("calcQty").textContent = `${qty}`;
    $("calcLoss").textContent = `-${fmtMoney(qty * riskPerShare, sym)}`;
    $("calcGain1").textContent = `+${fmtMoney(qty * gain1PerShare, sym)}`;
    $("calcGain2").textContent = `+${fmtMoney(qty * gain2PerShare, sym)}`;
  }

  function renderAnalysis(d) {
    state.data = d;
    state.symbol = d.symbol;
    const sym = d.currencySymbol;

    // Header
    $("stockTitle").textContent = d.name;
    $("symBadge").textContent = d.symbol;
    $("exchBadge").textContent = d.exchange;
    $("sectorText").textContent = `${d.sector} · ${d.industry}`;
    $("livePrice").textContent = fmtMoney(d.quote.price, sym);
    $("updatedAtText").textContent = `Updated: ${d.updatedAt}`;

    const chgEl = $("priceChange");
    const up = d.quote.change >= 0;
    chgEl.textContent = `${up ? "+" : ""}${fmtMoney(d.quote.change, sym)} (${up ? "+" : ""}${d.quote.changePct.toFixed(2)}%)`;
    chgEl.className = `change-pill ${up ? "up" : "down"}`;
    $("dayHigh").textContent = fmtMoney(d.quote.dayHigh, sym);
    $("dayLow").textContent = fmtMoney(d.quote.dayLow, sym);

    updateWatchStar();
    renderQuickChips();
    highlightActiveScreener();

    // Score Dial
    const total = d.score.total;
    const tier = d.score.verdict.tier;
    const colorMap = { buy: "#10b981", watch: "#f59e0b", neutral: "#94a3b8", avoid: "#ef4444" };
    const ring = $("scoreRingFill");
    const circ = 2 * Math.PI * 42;
    ring.style.strokeDashoffset = `${circ * (1 - total / 100)}`;
    ring.style.stroke = colorMap[tier] || "#38bdf8";
    $("scoreTotal").textContent = total;

    const vp = $("verdictPill");
    vp.textContent = d.score.verdict.label;
    vp.className = `verdict-pill ${tier}`;
    const hasFund = d.score.fundamentalsAvailable !== false;
    $("techMini").textContent = `${d.score.technical}/50`;
    $("fundMini").textContent = hasFund ? `${d.score.fundamental}/50` : "N/A";

    // Score bars
    $("techScoreText").textContent = `${d.score.technical} / 50`;
    $("fundScoreText").textContent = hasFund ? `${d.score.fundamental} / 50` : "Limited (Cloud)";
    $("techBar").style.width = `${(d.score.technical / 50) * 100}%`;
    $("fundBar").style.width = hasFund ? `${(d.score.fundamental / 50) * 100}%` : "0%";

    // Chart Series
    const s = d.series;
    candleSeries.setData(s.candles);
    volSeries.setData(s.volumes);
    ema20Series.setData(s.ema20);
    sma50Series.setData(s.sma50);
    sma200Series.setData(s.sma200);
    bbUpperSeries.setData(s.bbUpper);
    bbLowerSeries.setData(s.bbLower);
    rsiSeries.setData(s.rsi);
    macdLineSeries.setData(s.macd);
    macdSigSeries.setData(s.macdSignal);
    macdHistSeries.setData(s.macdHist);

    applyOverlays();
    mainChart.timeScale().fitContent();
    rsiChart.timeScale().fitContent();
    macdChart.timeScale().fitContent();

    $("rsiNow").textContent = d.technicals.rsi.toFixed(1);
    $("macdNow").textContent = `${d.technicals.macd.toFixed(2)} (Sig ${d.technicals.macdSignal.toFixed(2)})`;
    $("ohlcLegend").textContent = `${d.displaySymbol} · CMP ${fmtMoney(d.quote.price, sym)} · ${d.markers.length} pointers marked on chart`;

    // Trade Plan
    $("planEntry").textContent = `${fmtMoney(d.tradePlan.entryLow, sym)} – ${fmtMoney(d.tradePlan.entryHigh, sym)}`;
    $("planSL").textContent = fmtMoney(d.tradePlan.stopLoss, sym);
    $("planSLPct").textContent = `${d.tradePlan.stopLossPct.toFixed(2)}% risk`;
    $("planT1").textContent = fmtMoney(d.tradePlan.target1, sym);
    $("planT1Pct").textContent = `+${d.tradePlan.target1Pct.toFixed(2)}% upside`;
    $("planT2").textContent = fmtMoney(d.tradePlan.target2, sym);
    $("planT2Pct").textContent = `+${d.tradePlan.target2Pct.toFixed(2)}% upside`;
    $("rrRatio").textContent = `1 : ${d.tradePlan.riskReward}`;
    $("atrVal").textContent = fmtMoney(d.tradePlan.atr, sym);
    updateCalculator();

    // Reasons
    $("reasonsList").innerHTML = d.reasons.map((r) => `
      <div class="reason-item ${r.tone}">
        <div class="reason-title">
          <span>${r.tone === "bull" ? "✓" : (r.tone === "bear" ? "!" : "•")} ${r.title}</span>
          <span style="font-size:9.5px;color:#64748b;text-transform:uppercase">${r.cat}</span>
        </div>
        <div class="reason-detail">${r.detail}</div>
      </div>
    `).join("");

    // Signals Timeline
    $("signalsList").innerHTML = d.signalsTimeline.length
      ? d.signalsTimeline.map((sig) => `
          <div class="sig-row">
            <div>
              <div class="sig-tag ${sig.type}">${sig.type === "bullish" ? "▲" : "▼"} ${sig.tag}</div>
              <div class="sig-reason">${sig.reason}</div>
            </div>
            <div class="sig-meta">
              <div class="sig-price">${fmtMoney(sig.price, sym)}</div>
              <div class="sig-date">${sig.date}</div>
            </div>
          </div>
        `).join("")
      : `<div class="list-loading">No major pointer events in this timeframe.</div>`;

    // 52W Range
    const low52 = d.quote.week52Low;
    const high52 = d.quote.week52High;
    $("w52Low").textContent = fmtMoney(low52, sym);
    $("w52High").textContent = fmtMoney(high52, sym);
    const pct52 = high52 > low52 ? Math.max(0, Math.min(100, ((d.quote.price - low52) / (high52 - low52)) * 100)) : 50;
    $("w52Pin").style.left = `${pct52}%`;

    // Fundamentals Grid
    const f = d.fundamentals;
    const items = [
      ["Market Cap", fmtCap(f.marketCap, sym)],
      ["P/E Ratio", fmtNum(f.pe)],
      ["P/B Ratio", fmtNum(f.pb)],
      ["ROE", fmtNum(f.roePct, "%")],
      ["Debt / Equity", fmtNum(f.debtToEquity)],
      ["Rev Growth", fmtNum(f.revenueGrowthPct, "%")],
      ["Profit Margin", fmtNum(f.profitMarginPct, "%")],
      ["Dividend Yield", fmtNum(f.dividendYieldPct, "%")],
      ["EPS (TTM)", fmtMoney(f.eps, sym)],
      ["Beta", fmtNum(f.beta)],
    ];
    $("fundGrid").innerHTML = items.map(([k, v]) => `
      <div class="fund-cell">
        <div class="fund-k">${k}</div>
        <div class="fund-v">${v}</div>
      </div>
    `).join("");
  }

  async function loadStock(symbol, force = false) {
    $("chartLoading").classList.remove("hidden");
    $("chartError").classList.add("hidden");
    try {
      const url = `/api/analyze?symbol=${encodeURIComponent(symbol)}&period=${encodeURIComponent(state.period)}&exchange=${encodeURIComponent(state.exchange)}${force ? "&force=true" : ""}`;
      const res = await fetch(url);
      const json = await res.json();
      if (!res.ok) throw new Error(json.detail || "Failed to fetch live data");
      renderAnalysis(json);
    } catch (err) {
      $("chartError").textContent = `⚠ ${err.message}`;
      $("chartError").classList.remove("hidden");
    } finally {
      $("chartLoading").classList.add("hidden");
    }
  }

  function renderScreener() {
    const list = $("screenerList");
    let rows = state.screener;
    if (state.screenerFilter !== "all") {
      rows = rows.filter((r) => r.verdict.tier === state.screenerFilter);
    }
    if (!rows.length) {
      list.innerHTML = `<div class="list-loading">No stocks match this filter yet.</div>`;
      return;
    }
    list.innerHTML = rows.map((r) => `
      <div class="sc-item ${r.symbol === state.symbol ? "active" : ""}" data-sym="${r.symbol}">
        <div>
          <div class="sc-sym">${r.displaySymbol}</div>
          <div class="sc-name">${r.name}</div>
        </div>
        <div class="sc-right">
          <div class="sc-price">${fmtMoney(r.price, r.currencySymbol)}</div>
          <div class="sc-chg ${r.changePct >= 0 ? "txt-buy" : "txt-sell"}">${r.changePct >= 0 ? "+" : ""}${r.changePct.toFixed(2)}%</div>
          <div class="sc-score ${r.verdict.tier}">${r.score} · ${r.verdict.short}</div>
        </div>
      </div>
    `).join("");

    list.querySelectorAll(".sc-item").forEach((el) => {
      el.addEventListener("click", () => loadStock(el.dataset.sym));
    });
  }

  function highlightActiveScreener() {
    document.querySelectorAll(".sc-item").forEach((el) => {
      el.classList.toggle("active", el.dataset.sym === state.symbol);
    });
  }

  async function loadScreener(force = false) {
    $("screenerList").innerHTML = `<div class="list-loading">Scanning top NSE stocks live…</div>`;
    try {
      const res = await fetch(`/api/screener${force ? "?force=true" : ""}`);
      const json = await res.json();
      if (!res.ok) throw new Error(json.detail || "Screener error");
      state.screener = json.stocks || [];
      renderScreener();
    } catch (err) {
      $("screenerList").innerHTML = `<div class="list-loading txt-sell">Failed: ${err.message}</div>`;
    }
  }

  function updateWatchStar() {
    const saved = state.watchlist.some((w) => w.symbol === state.symbol);
    const btn = $("watchToggleBtn");
    btn.textContent = saved ? "★" : "☆";
    btn.classList.toggle("saved", saved);
    $("watchCount").textContent = state.watchlist.length;
  }

  function renderWatchlist() {
    $("watchCount").textContent = state.watchlist.length;
    const panel = $("watchlistPanel");
    if (!state.watchlist.length) {
      panel.innerHTML = `<div class="list-loading">No saved stocks yet. Click ☆ next to any stock name to pin it here.</div>`;
      return;
    }
    panel.innerHTML = state.watchlist.map((w) => `
      <div class="sc-item ${w.symbol === state.symbol ? "active" : ""}" data-sym="${w.symbol}">
        <div>
          <div class="sc-sym">${w.symbol.replace(".NS", "").replace(".BO", "")}</div>
          <div class="sc-name">${w.name}</div>
        </div>
        <div class="sc-right">
          <button class="fpill-icon rm-watch" data-rm="${w.symbol}" title="Remove">×</button>
        </div>
      </div>
    `).join("");

    panel.querySelectorAll(".sc-item").forEach((el) => {
      el.addEventListener("click", (e) => {
        if (e.target.classList.contains("rm-watch")) return;
        loadStock(el.dataset.sym);
      });
    });
    panel.querySelectorAll(".rm-watch").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        state.watchlist = state.watchlist.filter((x) => x.symbol !== btn.dataset.rm);
        localStorage.setItem("pulsedesk_watchlist", JSON.stringify(state.watchlist));
        renderWatchlist();
        updateWatchStar();
      });
    });
  }

  function renderQuickChips() {
    $("quickChips").innerHTML = QUICK_PICKS.map((sym) => `
      <button class="qchip ${sym === state.symbol ? "active" : ""}" data-sym="${sym}">
        ${sym.replace(".NS", "")}
      </button>
    `).join("");
    $("quickChips").querySelectorAll(".qchip").forEach((btn) => {
      btn.addEventListener("click", () => loadStock(btn.dataset.sym));
    });
  }

  function bindEvents() {
    // Search input + debounce autocomplete
    let timer = null;
    const input = $("searchInput");
    const dd = $("searchDropdown");

    input.addEventListener("input", () => {
      clearTimeout(timer);
      const q = input.value.trim();
      if (!q) { dd.classList.add("hidden"); return; }
      timer = setTimeout(async () => {
        try {
          const res = await fetch(`/api/search?q=${encodeURIComponent(q)}`);
          const json = await res.json();
          const hits = json.results || [];
          if (!hits.length) { dd.classList.add("hidden"); return; }
          dd.innerHTML = hits.map((h) => `
            <div class="dd-item" data-sym="${h.symbol}">
              <div><span class="dd-sym">${h.symbol}</span><span class="dd-name">${h.name}</span></div>
              <span class="dd-sec">${h.sector}</span>
            </div>
          `).join("");
          dd.classList.remove("hidden");
          dd.querySelectorAll(".dd-item").forEach((item) => {
            item.addEventListener("click", () => {
              dd.classList.add("hidden");
              input.value = item.dataset.sym;
              loadStock(item.dataset.sym);
            });
          });
        } catch (_) {}
      }, 220);
    });

    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        dd.classList.add("hidden");
        if (input.value.trim()) loadStock(input.value.trim());
      }
    });

    document.addEventListener("click", (e) => {
      if (!e.target.closest(".search-wrap")) dd.classList.add("hidden");
    });

    $("searchBtn").addEventListener("click", () => {
      dd.classList.add("hidden");
      if (input.value.trim()) loadStock(input.value.trim());
    });

    $("exchangeSelect").addEventListener("change", (e) => {
      state.exchange = e.target.value;
    });

    $("refreshBtn").addEventListener("click", () => loadStock(state.symbol, true));
    $("rescanBtn").addEventListener("click", () => loadScreener(true));

    // Timeframes
    $("tfGroup").querySelectorAll(".tf-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        $("tfGroup").querySelectorAll(".tf-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.period = btn.dataset.period;
        loadStock(state.symbol);
      });
    });

    // Overlays
    $("overlayGroup").querySelectorAll(".ov-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const key = btn.dataset.ov;
        state.overlays[key] = !state.overlays[key];
        btn.classList.toggle("active", state.overlays[key]);
        applyOverlays();
      });
    });

    // Sidebar tabs
    document.querySelectorAll(".stab").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".stab").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.sidebarTab = btn.dataset.tab;
        const isSc = state.sidebarTab === "screener";
        $("screenerControls").classList.toggle("hidden", !isSc);
        $("screenerList").classList.toggle("hidden", !isSc);
        $("watchlistPanel").classList.toggle("hidden", isSc);
        if (!isSc) renderWatchlist();
      });
    });

    // Screener filters
    $("screenerControls").querySelectorAll(".fpill").forEach((btn) => {
      btn.addEventListener("click", () => {
        $("screenerControls").querySelectorAll(".fpill").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.screenerFilter = btn.dataset.filter;
        renderScreener();
      });
    });

    // Watchlist star toggle
    $("watchToggleBtn").addEventListener("click", () => {
      if (!state.data) return;
      const idx = state.watchlist.findIndex((w) => w.symbol === state.data.symbol);
      if (idx >= 0) {
        state.watchlist.splice(idx, 1);
      } else {
        state.watchlist.unshift({ symbol: state.data.symbol, name: state.data.name });
      }
      localStorage.setItem("pulsedesk_watchlist", JSON.stringify(state.watchlist));
      updateWatchStar();
      renderWatchlist();
    });

    $("capitalInput").addEventListener("input", updateCalculator);
  }

  function init() {
    buildCharts();
    renderQuickChips();
    renderWatchlist();
    bindEvents();
    loadStock(state.symbol);
    loadScreener();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
