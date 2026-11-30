"use strict";
(() => {
  const icons = {
    grid: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
    chart: '<path d="M3 4v16h18M7 15l4-5 4 3 5-7"/>',
    news: '<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 7h8m-8 5h8m-8 4h5"/>',
    book: '<path d="M12 6c-3-2-6-2-9-1v14c3-1 6-1 9 1 3-2 6-2 9-1V5c-3-1-6-1-9 1zm0 0v14"/>',
    shield: '<path d="M12 22s7-3 7-11V5l-7-3-7 3v6c0 8 7 11 7 11zM9 12l2 2 4-4"/>',
    download: '<path d="M12 3v12m-4-4 4 4 4-4M4 16v4h16v-4"/>',
    search: '<circle cx="10.5" cy="10.5" r="5.5"/><path d="m15 15 4 4"/>',
    chevron: '<path d="m6 9 6 6 6-6"/>',
    spark: '<path d="M12 3l2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5L12 3z"/>',
    pulse: '<path d="M3 13h4l3-7 4 12 3-7h4"/>',
    check: '<path d="m5 12 4 4L19 6"/>',
    up: '<path d="M3 17l6-6 4 3 7-8m-5 0h5v5"/>',
    down: '<path d="M3 7l6 6 4-3 7 8m-5 0h5v-5"/>',
    minus: '<path d="M5 12h14"/>',
  };
  function icon(name, target = document.createElement("span")) {
    target.classList.add("icon");
    target.setAttribute("aria-hidden", "true");
    target.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round">' + icons[name] + "</svg>";
    return target;
  }
  document.querySelectorAll("[data-icon]").forEach(node => icon(node.dataset.icon, node));

  const $ = id => document.getElementById(id);
  const samples = globalThis.AUTOANALYST_SAMPLES;
  const sampleNames = {
    RISE: "Positive momentum sample", FALL: "Negative momentum sample",
    FLAT: "Neutral sentiment sample", QUIET: "Missing headlines sample",
  };
  const routes = {
    overview: ["Overview", "Research dashboard", "Explore price momentum and headline sentiment in one place."],
    technicals: ["Technicals", "Technical analysis", "Inspect momentum indicators and daily trading activity."],
    news: ["News & sentiment", "News & sentiment", "See which headlines informed the sentiment signal."],
    methodology: ["Methodology", "How AutoAnalyst works", "Follow the evidence from data retrieval to report verification."],
  };
  const ranges = [["1W", 5], ["1M", 22], ["3M", 66], ["All", Infinity]];
  const priceChart = new DeskChart($("price-chart"), $("price-tooltip"));
  const studyChart = new DeskChart($("study-chart"), $("study-tooltip"));
  const dayFormat = new Intl.DateTimeFormat("en-US", {year: "numeric", month: "short", day: "numeric", timeZone: "UTC"});
  const formatDay = value => dayFormat.format(new Date(value.length === 10 ? value + "T12:00Z" : value));
  const formatMoney = new Intl.NumberFormat("en-US", {style: "currency", currency: "USD"}).format;
  const formatQuantity = new Intl.NumberFormat("en-US").format;
  const signed = value => (value > 0 ? "+" : "") + value.toFixed(4);
  const capitalize = value => value[0].toUpperCase() + value.slice(1);
  const isLocal = ["127.0.0.1", "localhost"].includes(location.hostname) && location.protocol === "http:";
  const sampleButtons = [...document.querySelectorAll("[data-sample]")];
  const statusMessages = {
    ready: "Headline evidence available", no_headlines: "No qualifying headlines",
    provider_error: "News provider unavailable", classifier_error: "Sentiment scoring unavailable",
  };
  let current = samples.RISE;
  let currentMode = "sample";
  let selectedMode = "sample";
  let section = "overview";
  let study = "rsi";
  let localReady = false;
  let pending = false;
  const activeRange = {price: "All", study: "All"};

  function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    return node;
  }

  function setStatus(value, isError = false) {
    $("status").textContent = value;
    $("status").classList.toggle("error", isError);
  }

  function syncControls() {
    $("sample-mode").setAttribute("aria-pressed", selectedMode === "sample");
    $("live-mode").setAttribute("aria-pressed", selectedMode === "live");
    $("sample-control").hidden = selectedMode !== "sample";
    $("ticker-control").hidden = selectedMode !== "live";
    $("run").disabled = pending || (selectedMode === "live" && !localReady);
    $("run").setAttribute("aria-busy", pending);
    $("run-label").textContent = pending ? "Analyzing…" : "Run analysis";
    $("sample-mode").disabled = pending;
    $("live-mode").disabled = pending;
    $("ticker").disabled = pending;
    sampleButtons.forEach(button => {
      button.disabled = pending;
      button.setAttribute("aria-pressed", currentMode === "sample" && current.symbol === button.dataset.sample);
    });
  }

  function changeMode(mode) {
    selectedMode = mode;
    if (mode === "sample") setStatus("Sample data uses fictional prices and headlines.");
    else setStatus(localReady ? "Uses recent headlines and completed daily price bars."
      : isLocal ? "Start the local dashboard with both server-side API keys to enable live research."
      : "Use the local dashboard for live research. This hosted demo uses samples.");
    syncControls();
    if (mode === "live" && localReady) $("ticker").focus();
  }

  function metric(label, value, note, iconName, color) {
    const card = element("div", undefined, "metric");
    const header = element("p", undefined, "label");
    header.append(icon(iconName), element("span", label));
    card.append(header, element("strong", value, color), element("small", note));
    return card;
  }

  function row(label, value) {
    const node = element("div");
    node.append(element("dt", label), element("dd", value));
    return node;
  }

  function renderNews(target, articles, status) {
    target.replaceChildren();
    if (!articles.length) {
      target.append(element("p", status === "provider_error" ? "The news source could not respond for this run."
        : "No qualifying headlines were available for this report.", "empty"));
      return;
    }
    const list = element("ul", undefined, "news-list");
    for (const article of articles) {
      const item = element("li");
      item.append(element("h3", article.headline), element("p", article.source + " · " + formatDay(article.published_at)));
      list.append(item);
    }
    target.append(list);
  }

  function render() {
    const report = current;
    const c = report.claims;
    const history = report.history;
    const previous = history.at(-2);
    const change = previous ? (c.close - previous.close) / previous.close * 100 : 0;
    const changeText = (change > 0 ? "+" : "") + change.toFixed(2) + "% vs previous close";
    const momentum = c.rsi >= 70 ? "At or above 70" : c.rsi <= 30 ? "At or below 30" : "Between 30 and 70";
    $("mode").replaceChildren(element("span"), document.createTextNode(currentMode === "sample" ? "Sample data" : "Live research"));
    $("mode").classList.toggle("is-live", currentMode === "live");
    $("overview-symbol").textContent = report.symbol;
    $("overview-name").textContent = currentMode === "sample" ? sampleNames[report.symbol] : "U.S. stock research";
    $("last-date").textContent = formatDay(report.last_candle);
    $("metrics").replaceChildren(
      metric("Adjusted close", formatMoney(c.close), changeText, "chart"),
      metric("RSI (14)", c.rsi.toFixed(2), momentum, "pulse"),
      metric("MACD histogram", signed(c.histogram), "MACD minus signal line", "chart"),
      metric("News sentiment", capitalize(c.sentiment), statusMessages[report.news_status], "news", c.sentiment)
    );
    $("technical-metrics").replaceChildren(
      metric("RSI (14)", c.rsi.toFixed(2), momentum, "pulse"),
      metric("MACD line", signed(c.macd), "12-day EMA minus 26-day EMA", "chart"),
      metric("Signal line", signed(c.signal), "9-day EMA of MACD", "chart"),
      metric("Histogram", signed(c.histogram), "MACD minus signal line", "chart")
    );

    const stance = element("div", undefined, "signal-result " + c.stance);
    stance.append(icon({bullish: "up", bearish: "down", watch: "minus"}[c.stance]), element("span", capitalize(c.stance)));
    const evidence = element("dl", undefined, "evidence");
    evidence.append(row("Market evidence", report.candle_count + " daily candles"),
      row("News evidence", c.evidence.includes("news") ? report.articles.length + (report.articles.length === 1 ? " headline" : " headlines") : "Unavailable"),
      row("Report check", "Verified against computed evidence"));
    $("signal").replaceChildren(stance, element("p", report.interpretation, "signal-description"), evidence);

    const note = statusMessages[report.news_status];
    $("overview-news-status").textContent = note;
    $("news-status").textContent = note + " · " + report.news_source;
    $("news-badge").textContent = c.sentiment;
    $("news-badge").className = "badge " + c.sentiment;
    renderNews($("recent-news"), report.articles.slice(0, 3), report.news_status);
    renderNews($("all-news"), report.articles, report.news_status);
    const steps = ["Fetch daily price bars", "Compute RSI and MACD",
      c.sentiment === "unavailable" ? "Record missing sentiment" : "Score headline sentiment",
      "Verify report claims"];
    $("pipeline").replaceChildren(...steps.map(label => {
      const node = element("li");
      node.append(icon("check"), element("span", label));
      return node;
    }));

    $("history").replaceChildren(...history.slice(-10).reverse().map(bar => {
      const node = element("tr");
      for (const value of [formatDay(bar.day), formatMoney(bar.open), formatMoney(bar.high),
        formatMoney(bar.low), formatMoney(bar.close), formatQuantity(bar.volume)]) node.append(element("td", value));
      return node;
    }));
    $("report-time").textContent = "Analyzed " + formatDay(report.as_of_utc) + " (UTC)";
    $("source-list").replaceChildren(row("Price data", report.price_source), row("News", report.news_source),
      row("Report mode", currentMode === "sample" ? "Synthetic sample, local writer" : "Live data, Gemini report writer"));
    syncControls();
    renderCharts();
  }

  function showSample(symbol) {
    if (!Object.hasOwn(samples, symbol)) return;
    current = samples[symbol];
    currentMode = "sample";
    $("sample-select").value = symbol;
    changeMode("sample");
    render();
  }

  function renderCharts() {
    if (section === "overview") priceChart.render(current.history.slice(-ranges.find(([label]) => label === activeRange.price)[1]), "price");
    if (section === "technicals") studyChart.render(current.history.slice(-ranges.find(([label]) => label === activeRange.study)[1]), study);
  }

  function navigate() {
    const hash = location.hash.slice(1);
    if (hash === "content") return;
    section = Object.hasOwn(routes, hash) ? hash : "overview";
    for (const link of document.querySelectorAll("[data-route]")) {
      if (link.dataset.route === section) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
    for (const view of document.querySelectorAll(".view")) view.hidden = view.id !== "view-" + section;
    const [trail, title, subtitle] = routes[section];
    $("breadcrumb").textContent = trail;
    $("page-title").textContent = title;
    $("page-description").textContent = subtitle;
    requestAnimationFrame(renderCharts);
  }

  async function run() {
    if (pending) return;
    if (selectedMode === "sample") {
      showSample($("sample-select").value);
      return;
    }
    if (!localReady) return;
    const symbol = $("ticker").value.trim().toUpperCase();
    if (!/^[A-Z]{1,5}([.-][A-Z])?$/.test(symbol)) {
      setStatus("Enter a U.S. stock ticker such as AAPL or BRK.B.", true);
      $("ticker").focus();
      return;
    }
    pending = true;
    setStatus("Retrieving daily prices and headlines for " + symbol + "…");
    syncControls();
    try {
      const response = await fetch("/api/research", {
        method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({symbol}),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error || "Research request failed.");
      current = payload;
      currentMode = "live";
      render();
      setStatus("Report ready for " + symbol + ".");
    } catch (error) {
      setStatus(error.message || "Research could not finish.", true);
    } finally {
      pending = false;
      syncControls();
    }
  }

  function saveReport() {
    const r = current;
    const c = r.claims;
    const content = ["AutoAnalyst research report · " + r.symbol, "Mode: " + currentMode,
      "Analyzed: " + r.as_of_utc, "Last daily candle: " + r.last_candle, "",
      "Research signal: " + capitalize(c.stance), r.interpretation, "",
      "Adjusted close: " + formatMoney(c.close), "RSI (14): " + c.rsi.toFixed(4),
      "MACD: " + signed(c.macd), "Signal: " + signed(c.signal), "Histogram: " + signed(c.histogram),
      "Headline sentiment: " + c.sentiment, "News status: " + statusMessages[r.news_status], "",
      "Price source: " + r.price_source, "News source: " + r.news_source,
      ...r.articles.map(article => article.published_at + " · " + article.source + " · " + article.headline),
    ].join("\n");
    const url = URL.createObjectURL(new Blob([content], {type: "text/plain;charset=utf-8"}));
    const link = document.createElement("a");
    link.href = url;
    link.download = "AutoAnalyst-" + r.symbol + ".txt";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  for (const rangeGroup of document.querySelectorAll("[data-range]")) {
    const key = rangeGroup.dataset.range;
    for (const [label] of ranges) {
      const button = element("button", label);
      button.type = "button";
      button.setAttribute("aria-pressed", label === activeRange[key]);
      button.addEventListener("click", () => {
        activeRange[key] = label;
        [...rangeGroup.children].forEach(item => item.setAttribute("aria-pressed", item === button));
        renderCharts();
      });
      rangeGroup.append(button);
    }
  }

  for (const button of document.querySelectorAll("[data-study]")) {
    button.addEventListener("click", () => {
      study = button.dataset.study;
      document.querySelectorAll("[data-study]").forEach(item => item.setAttribute("aria-pressed", item === button));
      $("study-title").textContent = study === "rsi" ? "Relative Strength Index" : "Moving Average Convergence Divergence";
      $("study-description").textContent = study === "rsi" ? "Momentum measured on a scale of 0 to 100."
        : "Compare the MACD line, signal line, and histogram.";
      $("study-legend").textContent = study === "rsi" ? "30 and 70 are reference levels." : "Purple: MACD · teal: signal line · bars: histogram";
      renderCharts();
    });
  }

  sampleButtons.forEach(button => button.addEventListener("click", () => showSample(button.dataset.sample)));
  $("sample-mode").addEventListener("click", () => changeMode("sample"));
  $("live-mode").addEventListener("click", () => changeMode("live"));
  $("run").addEventListener("click", run);
  $("ticker").addEventListener("keydown", event => { if (event.key === "Enter") run(); });
  $("export").addEventListener("click", saveReport);
  window.addEventListener("hashchange", navigate);
  if (isLocal) {
    fetch("/api/status", {cache: "no-store"}).then(response => response.json()).then(result => {
      localReady = result.live === true;
      if (selectedMode === "live") changeMode("live");
    }).catch(() => {});
  }
  render();
  navigate();
})();
