// Reads the static files in data/ and renders them. No backend — see README.md
// for the data contract and how this swaps over to live Cloud Agents data later.

const STALE_AFTER_MS = 30 * 60 * 1000;
const DAILY_ORDER_LIMIT = 200;

const finiteNumber = (value) =>
  typeof value === "number" && Number.isFinite(value) ? value : null;
const isRecord = (value) =>
  value !== null && typeof value === "object" && !Array.isArray(value);
const fmtUsd = (value) => {
  const n = finiteNumber(value);
  return n == null ? "—" : n.toLocaleString("en-US", { style: "currency", currency: "USD" });
};
const fmtPct = (value) => {
  const n = finiteNumber(value);
  return n == null ? "—" : `${n.toFixed(2)}%`;
};
const fmtNumber = (value) => {
  const n = finiteNumber(value);
  return n == null
    ? "—"
    : n.toLocaleString("en-US", { maximumFractionDigits: 4 });
};
const fmtRatio = (value) => {
  const n = finiteNumber(value);
  return n == null ? "—" : `${fmtNumber(n)}:1`;
};
const signClass = (value) => {
  const n = finiteNumber(value);
  return n > 0 ? "positive" : n < 0 ? "negative" : "";
};
const escapeHtml = (value) =>
  String(value ?? "—").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);

function setText(id, value) {
  document.getElementById(id).textContent = value;
}

async function fetchJSON(path, fallback, validate) {
  try {
    const res = await fetch(path, { cache: "no-store" });
    if (!res.ok) throw new Error("Request failed");
    const data = await res.json();
    if (!validate(data)) throw new Error("Unexpected data shape");
    return { data, error: null, partial: false };
  } catch {
    return {
      data: fallback,
      error: `${path} could not be loaded or had an unexpected format`,
      partial: false,
    };
  }
}

async function fetchJSONL(path) {
  try {
    const res = await fetch(path, { cache: "no-store" });
    if (!res.ok) throw new Error("Request failed");
    const text = await res.text();
    let malformed = 0;
    const rows = text
      .split("\n")
      .map((line) => line.trim())
      .filter(Boolean)
      .map((line) => {
        try {
          const parsed = JSON.parse(line);
          return isRecord(parsed) ? parsed : null;
        } catch {
          return null;
        }
      })
      .filter((row) => {
        if (row) return true;
        malformed += 1;
        return false;
      });
    return {
      data: rows,
      error: malformed
        ? `${path} contained ${malformed} malformed or non-object line${malformed === 1 ? "" : "s"}; those lines were skipped`
        : null,
      partial: malformed > 0,
    };
  } catch {
    return { data: [], error: `${path} could not be loaded`, partial: false };
  }
}

function renderDataWarnings(results) {
  const warning = document.getElementById("data-warning");
  const errors = results.map((result) => result.error).filter(Boolean);
  warning.hidden = !errors.length;
  warning.textContent = errors.length
    ? `Data warning: ${errors.join("; ")}. Do not treat unavailable values as current.`
    : "";
}

function renderHeader(config, account) {
  setText("competition-name", config.competition_name || "Trading Dashboard");
  setText(
    "account-label",
    account.last_updated == null
      ? `${config.account_label || "No account wired yet"} (placeholder data)`
      : config.account_label || "—"
  );

  const start = config.start_date ? new Date(config.start_date) : null;
  const end = config.end_date ? new Date(config.end_date) : null;
  const validRange = start && end && !Number.isNaN(start.getTime()) && !Number.isNaN(end.getTime());
  if (validRange) {
    const today = new Date();
    const totalDays = Math.max(1, Math.ceil((end - start) / 86400000) + 1);
    const dayNum = Math.max(
      1,
      Math.min(Math.ceil((today - start) / 86400000) + 1, totalDays)
    );
    setText("day-pill", `Day ${dayNum} of ${totalDays}`);
  } else {
    setText("day-pill", "Day — of —");
  }
}

function formatAge(ageMs) {
  if (ageMs < 60000) return "less than 1 minute old";
  const totalMinutes = Math.floor(ageMs / 60000);
  const days = Math.floor(totalMinutes / 1440);
  const hours = Math.floor((totalMinutes % 1440) / 60);
  const minutes = totalMinutes % 60;
  const parts = [];
  if (days) parts.push(`${days}d`);
  if (hours) parts.push(`${hours}h`);
  if (minutes || !parts.length) parts.push(`${minutes}m`);
  return `${parts.join(" ")} old`;
}

function renderFreshness(account, accountResult) {
  const banner = document.getElementById("freshness-banner");
  if (accountResult.error) {
    banner.className = "freshness-banner unknown";
    banner.textContent = "Last successful refresh: unavailable. The account snapshot could not be loaded; freshness is unknown.";
    return;
  }

  const rawTimestamp = account.last_updated;
  const timestamp = typeof rawTimestamp === "string" ? new Date(rawTimestamp) : null;
  if (!timestamp || Number.isNaN(timestamp.getTime())) {
    banner.className = "freshness-banner unknown";
    banner.innerHTML = `
      Last successful refresh: <strong>unknown or malformed</strong>
      <span class="freshness-age">Stale-data status cannot be determined without a valid account.last_updated timestamp.</span>
      <span class="freshness-note">Staleness uses snapshot age only; no market session or calendar is inferred.</span>`;
    return;
  }

  const ageMs = Date.now() - timestamp.getTime();
  const future = ageMs < -60000;
  const stale = !future && ageMs >= STALE_AFTER_MS;
  banner.className = `freshness-banner ${future || stale ? "stale" : "fresh"}`;
  banner.innerHTML = `
    Last successful refresh: <time datetime="${escapeHtml(rawTimestamp)}">${escapeHtml(rawTimestamp)}</time>
    <span class="freshness-age">${
      future
        ? "Warning: snapshot timestamp is in the future; verify the data source clock."
        : `${stale ? "STALE DATA · " : ""}${escapeHtml(formatAge(Math.max(0, ageMs)))} (stale at 30 minutes).`
    }</span>
    <span class="freshness-note">Staleness uses snapshot age only; no market session or calendar is inferred.</span>`;
}

function investedValue(account, positions, positionsFailed) {
  const recorded = finiteNumber(account.long_market_value);
  if (recorded != null) return recorded;
  if (positionsFailed) return null;
  if (!positions.length) return 0;
  const values = positions.map((position) => finiteNumber(position.market_value));
  return values.every((value) => value != null)
    ? values.reduce((total, value) => total + value, 0)
    : null;
}

function exposureText(value, netAssets) {
  return value != null && netAssets != null && netAssets > 0
    ? `${fmtPct((value / netAssets) * 100)} of net assets`
    : "— of net assets";
}

function renderCards(account, positions, positionsFailed) {
  const netAssets = finiteNumber(account.net_assets);
  const cash = finiteNumber(account.cash);
  const invested = investedValue(account, positions, positionsFailed);
  setText("card-net-assets", fmtUsd(netAssets));
  setText("card-cash", fmtUsd(cash));
  setText("card-cash-exposure", exposureText(cash, netAssets));
  setText("card-invested", fmtUsd(invested));
  setText("card-invested-exposure", exposureText(invested, netAssets));

  const realized = document.getElementById("card-realized");
  realized.textContent = fmtUsd(account.realized_pnl);
  realized.className = `card-value ${signClass(account.realized_pnl)}`;

  const unrealized = document.getElementById("card-unrealized");
  unrealized.textContent = fmtUsd(account.unrealized_pnl);
  unrealized.className = `card-value ${signClass(account.unrealized_pnl)}`;

  const drawdown = finiteNumber(account.max_drawdown_pct);
  setText("card-drawdown", fmtPct(drawdown == null ? null : -Math.abs(drawdown)));
}

function positionMetrics(position, tradeState) {
  const state = isRecord(tradeState[position.ticker]) ? tradeState[position.ticker] : {};
  const shares = finiteNumber(position.shares);
  const current = finiteNumber(position.current_price);
  const positionStop = finiteNumber(position.stop_loss);
  const stateStop = finiteNumber(state.stop);
  const stop = positionStop != null ? positionStop : stateStop;
  const target = finiteNumber(state.target);
  const remainingRisk = shares != null && shares >= 0 && current != null && stop != null
    ? Math.max(0, current - stop) * shares
    : null;
  return { shares, current, stop, target, remainingRisk };
}

function renderRiskSummary(account, positions, tradeState, positionsFailed) {
  const valueEl = document.getElementById("total-stop-risk");
  const noteEl = document.getElementById("stop-risk-note");
  const card = document.getElementById("risk-card");
  card.className = "status-card";

  if (positionsFailed) {
    valueEl.textContent = "—";
    noteEl.textContent = "Position snapshot unavailable; stop risk cannot be calculated.";
    card.classList.add("attention");
    return;
  }
  if (!positions.length) {
    valueEl.textContent = fmtUsd(0);
    noteEl.textContent = "No open positions in the current snapshot.";
    return;
  }

  const risks = positions.map((position) => positionMetrics(position, tradeState).remainingRisk);
  const knownRisks = risks.filter((risk) => risk != null);
  if (!knownRisks.length) {
    valueEl.textContent = "—";
    noteEl.textContent = `No calculable stop risk across ${positions.length} position${positions.length === 1 ? "" : "s"}; required data is missing.`;
    card.classList.add("attention");
    return;
  }

  const total = knownRisks.reduce((sum, risk) => sum + risk, 0);
  const netAssets = finiteNumber(account.net_assets);
  const equityShare = netAssets != null && netAssets > 0
    ? ` · ${fmtPct((total / netAssets) * 100)} of net assets`
    : "";
  valueEl.textContent = fmtUsd(total);
  noteEl.textContent = `${knownRisks.length} of ${positions.length} positions included${equityShare}${knownRisks.length < positions.length ? " · incomplete total" : ""}.`;
  if (knownRisks.length < positions.length) card.classList.add("attention");
}

function renderGuardrails(account, positions, config, positionsFailed) {
  const breaker = document.getElementById("breaker-pill");
  const breakerCard = document.getElementById("breaker-card");
  const active = typeof account.circuit_breaker_active === "boolean"
    ? account.circuit_breaker_active
    : null;
  breaker.textContent = active == null ? "Unknown" : active ? "ACTIVE" : "Clear";
  breaker.className = `breaker-pill ${active == null ? "unknown" : active ? "active" : "inactive"}`;
  breakerCard.className = `status-card ${active ? "breach" : ""}`;

  const executed = finiteNumber(account.executed_orders_today);
  setText("orders-today", `${executed == null ? "—" : fmtNumber(executed)} / ${DAILY_ORDER_LIMIT}`);
  const ordersCard = document.getElementById("orders-card");
  ordersCard.className = "status-card";
  let orderNote = `Daily execution cap: ${DAILY_ORDER_LIMIT}.`;
  if (executed != null && executed >= DAILY_ORDER_LIMIT) {
    orderNote = "Daily execution cap reached.";
    ordersCard.classList.add("breach");
  } else if (executed != null && executed >= DAILY_ORDER_LIMIT * 0.9) {
    orderNote = "At least 90% of the daily execution cap used.";
    ordersCard.classList.add("attention");
  }
  setText("orders-note", orderNote);

  const container = document.getElementById("rule-findings");
  const findings = [];
  let incomplete = false;
  if (active == null) incomplete = true;
  if (active) findings.push({ severity: "critical", text: "Circuit breaker is active." });
  if (executed == null) incomplete = true;
  if (executed != null && executed >= DAILY_ORDER_LIMIT) {
    findings.push({ severity: "critical", text: "Executed-order daily cap has been reached." });
  } else if (executed != null && executed >= DAILY_ORDER_LIMIT * 0.9) {
    findings.push({ severity: "warning", text: "Executed orders are at or above 90% of the daily cap." });
  }

  if (positionsFailed) {
    incomplete = true;
  } else {
    const netAssets = finiteNumber(account.net_assets);
    if (netAssets == null || netAssets <= 0) {
      incomplete = true;
    } else {
      positions.forEach((position) => {
        const marketValue = finiteNumber(position.market_value);
        if (marketValue == null) incomplete = true;
        if (marketValue != null && marketValue / netAssets > 0.4) {
          findings.push({
            severity: "critical",
            text: `${position.ticker || "A position"} exceeds 40% of net assets in this snapshot.`,
          });
        }
      });
    }
    const distinctTickers = new Set(positions.map((position) => position.ticker).filter(Boolean));
    if (distinctTickers.size > 0 && distinctTickers.size < 3) {
      findings.push({ severity: "critical", text: "Invested snapshot holds fewer than three distinct positions." });
    }
    if (distinctTickers.size >= 3) {
      if (!Array.isArray(config.ballast)) {
        incomplete = true;
      } else if (!positions.some((position) => config.ballast.includes(position.ticker))) {
        findings.push({ severity: "critical", text: "Invested snapshot has no configured ballast position." });
      }
    }
  }

  container.className = `rule-findings ${findings.length ? "has-findings" : ""}`;
  container.replaceChildren();
  const title = document.createElement("strong");
  title.textContent = findings.length
    ? "Snapshot rule checks — active findings:"
    : "Snapshot rule checks: no active findings in available fields.";
  container.appendChild(title);
  if (findings.length) {
    const list = document.createElement("ul");
    findings.forEach((finding) => {
      const item = document.createElement("li");
      item.className = `finding-${finding.severity}`;
      item.textContent = finding.text;
      list.appendChild(item);
    });
    container.appendChild(list);
  }
  if (incomplete) {
    const note = document.createElement("p");
    note.className = "checks-incomplete";
    note.textContent = "Some checks are unavailable because required snapshot fields are missing.";
    container.appendChild(note);
  }
}

function renderBasket(config) {
  const wrap = document.getElementById("basket-chips");
  wrap.innerHTML = "";
  (config.basket || []).forEach((basketEntry) => {
    const chip = document.createElement("span");
    chip.className = "chip";
    chip.innerHTML = `${escapeHtml(basketEntry.ticker)}<span class="chip-sector">· ${escapeHtml(basketEntry.sector)}</span>`;
    wrap.appendChild(chip);
  });
}

function fmtDistance(current, level) {
  if (current == null || level == null) return "—";
  const difference = level - current;
  const sign = difference > 0 ? "+" : difference < 0 ? "-" : "";
  const pct = current !== 0 ? ` (${sign}${Math.abs((difference / current) * 100).toFixed(2)}%)` : "";
  return `${sign}${fmtUsd(Math.abs(difference))}${pct}`;
}

function renderPositions(positions, tradeState, failed) {
  const tbody = document.querySelector("#positions-table tbody");
  const empty = document.getElementById("positions-empty");
  tbody.innerHTML = "";
  if (!positions.length) {
    empty.style.display = "block";
    empty.textContent = failed ? "Position data unavailable — the snapshot could not be loaded." : "No open positions.";
    return;
  }
  empty.style.display = "none";
  positions.forEach((position) => {
    const metrics = positionMetrics(position, tradeState);
    const atOrBelowStop = metrics.current != null && metrics.stop != null && metrics.current <= metrics.stop;
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${escapeHtml(position.ticker)}</td>
      <td>${fmtNumber(position.shares)}</td>
      <td>${fmtUsd(position.avg_entry)}</td>
      <td>${fmtUsd(position.current_price)}</td>
      <td>${fmtUsd(position.market_value)}</td>
      <td class="${signClass(position.unrealized_pnl)}">${fmtUsd(position.unrealized_pnl)}</td>
      <td><span>${fmtUsd(metrics.stop)}</span><span class="cell-note">monitored</span></td>
      <td>${fmtUsd(metrics.remainingRisk)}${atOrBelowStop ? '<span class="cell-note negative">At/below stop</span>' : ""}</td>
      <td>${fmtDistance(metrics.current, metrics.stop)}</td>
      <td>${fmtUsd(metrics.target)}</td>
      <td>${fmtDistance(metrics.current, metrics.target)}</td>
      <td>${escapeHtml(position.rating)}</td>`;
    tbody.appendChild(tr);
  });
}

function renderOrders(orders, failed) {
  const tbody = document.querySelector("#orders-table tbody");
  const empty = document.getElementById("orders-empty");
  tbody.innerHTML = "";
  if (!orders.length) {
    empty.style.display = "block";
    empty.textContent = failed ? "Open-order data unavailable — the snapshot could not be loaded." : "No open orders.";
    return;
  }
  empty.style.display = "none";
  orders.forEach((order) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${escapeHtml(order.ticker)}</td>
      <td>${escapeHtml(order.side)}</td>
      <td>${escapeHtml(order.order_type)}</td>
      <td>${fmtNumber(order.qty)}</td>
      <td>${fmtUsd(order.limit_price)}</td>
      <td>${escapeHtml(order.status)}</td>
      <td>${escapeHtml(order.placed_at)}</td>`;
    tbody.appendChild(tr);
  });
}

function badgeClass(value) {
  return (value || "").toLowerCase().replace(/[^a-z0-9-]/g, "-");
}

let fullLog = [];
let brokerEvidence = new Map();

function replaceSelectOptions(select, values, labelForValue) {
  const selected = select.value;
  select.replaceChildren();
  const all = document.createElement("option");
  all.value = "";
  all.textContent = "All";
  select.appendChild(all);
  values.forEach((value) => {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = labelForValue(value);
    select.appendChild(option);
  });
  if (values.includes(selected)) select.value = selected;
}

function populateLogFilters(log) {
  const tickers = [...new Set(log.map((entry) => entry.ticker).filter((ticker) => typeof ticker === "string" && ticker))].sort();
  replaceSelectOptions(document.getElementById("filter-ticker"), tickers, (ticker) => ticker);

  const verdicts = [...new Set(log.map((entry) => entry.auditor_verdict?.status).filter((status) => typeof status === "string" && status))].sort();
  replaceSelectOptions(
    document.getElementById("filter-verdict"),
    verdicts,
    (verdict) => verdict.replace(/_/g, " ").replace(/^./, (letter) => letter.toUpperCase())
  );
}

function renderLog() {
  const tickerFilter = document.getElementById("filter-ticker").value;
  const verdictFilter = document.getElementById("filter-verdict").value;

  const rows = fullLog.filter((entry) => {
    if (tickerFilter && entry.ticker !== tickerFilter) return false;
    if (verdictFilter && entry.auditor_verdict?.status !== verdictFilter) return false;
    return true;
  });

  const tbody = document.querySelector("#log-table tbody");
  const empty = document.getElementById("log-empty");
  tbody.innerHTML = "";
  setText("log-count", `${rows.length} of ${fullLog.length} decisions`);

  if (!rows.length) {
    empty.style.display = "block";
    empty.textContent = fullLog.length ? "No decisions match this filter." : "No decisions logged yet.";
    return;
  }
  empty.style.display = "none";

  [...rows]
    .sort((a, b) => {
      const bTime = new Date(b.timestamp).getTime();
      const aTime = new Date(a.timestamp).getTime();
      return (Number.isNaN(bTime) ? 0 : bTime) - (Number.isNaN(aTime) ? 0 : aTime);
    })
    .forEach((entry) => {
      const tr = document.createElement("tr");
      const verdict = entry.auditor_verdict?.status || "—";
      const verdictClass = ["approved", "vetoed", "fixture_valid"].includes(verdict)
        ? badgeClass(verdict)
        : "";
      const outcomeClass = entry.outcome ? `outcome-${badgeClass(entry.outcome)}` : "";
      const broker = brokerEvidence.get(`${entry.timestamp}|${entry.ticker}`);
      const brokerSummary = broker
        ? `<span class="badge broker-filled">${escapeHtml(broker.order_status)}</span><span class="cell-note">Broker #${escapeHtml(broker.broker_order_id)}<br>${fmtNumber(broker.filled_qty)} filled @ ${fmtUsd(broker.avg_fill_price)}</span>`
        : "";
      const brokerDetails = broker
        ? `<p><strong>Broker evidence:</strong> ${escapeHtml(broker.source)} · Order #${escapeHtml(broker.broker_order_id)} · ${escapeHtml(broker.side)} ${fmtNumber(broker.filled_qty)} of ${fmtNumber(broker.requested_qty)} · Limit ${fmtUsd(broker.limit_price)} · Average fill ${fmtUsd(broker.avg_fill_price)} · Observed ${escapeHtml(broker.observed_at)}</p>`
        : "";
      tr.innerHTML = `
        <td><div class="cell-stack"><time datetime="${escapeHtml(entry.timestamp)}">${escapeHtml(entry.timestamp)}</time><strong>${escapeHtml(entry.ticker)}</strong></div></td>
        <td><div class="cell-stack"><div><span class="badge ${badgeClass(entry.researcher_rating)}">${escapeHtml(entry.researcher_rating)}</span> ${escapeHtml(entry.regime)}</div><span class="research-metrics">Score ${fmtNumber(entry.scorecard_score)} · R:R ${fmtRatio(entry.risk_reward)}</span></div></td>
        <td><span class="badge ${verdictClass}">${escapeHtml(verdict)}</span></td>
        <td>${escapeHtml(entry.action_taken)}<span class="cell-note">As recorded</span></td>
        <td><div class="cell-stack"><span class="badge ${outcomeClass}">${escapeHtml(entry.outcome)}</span><span class="cell-note">Recorded</span>${brokerSummary}</div></td>
        <td class="thesis-cell"><details><summary>Expand rationale & evidence</summary><p><strong>Research thesis:</strong> ${escapeHtml(entry.thesis_summary)}</p><p><strong>Auditor reason:</strong> ${escapeHtml(entry.auditor_verdict?.reason)}</p>${brokerDetails}</details></td>`;
      tbody.appendChild(tr);
    });
}

function renderEquityChart(points, failed) {
  const emptyEl = document.getElementById("equity-empty");
  const canvas = document.getElementById("equity-chart");
  if (!points.length) {
    emptyEl.style.display = "block";
    emptyEl.textContent = failed
      ? "Equity data unavailable — the snapshot could not be loaded."
      : "No equity snapshots yet — populated once the EOD schedule runs.";
    canvas.style.display = "none";
    return;
  }
  emptyEl.style.display = "none";
  canvas.style.display = "block";
  new Chart(canvas, {
    type: "line",
    data: {
      labels: points.map((point) => point.date),
      datasets: [
        {
          label: "Equity ($)",
          data: points.map((point) => point.equity),
          borderColor: "#2563eb",
          backgroundColor: "rgba(37,99,235,0.1)",
          fill: true,
          tension: 0.2,
        },
      ],
    },
    options: { responsive: true, maintainAspectRatio: false },
  });
}

function renderDrawdownChart(points, failed) {
  const emptyEl = document.getElementById("drawdown-empty");
  const canvas = document.getElementById("drawdown-chart");
  if (!points.length) {
    emptyEl.style.display = "block";
    emptyEl.textContent = failed ? "Drawdown data unavailable — the snapshot could not be loaded." : "No drawdown data yet.";
    canvas.style.display = "none";
    return;
  }
  emptyEl.style.display = "none";
  canvas.style.display = "block";
  new Chart(canvas, {
    type: "line",
    data: {
      labels: points.map((point) => point.date),
      datasets: [
        {
          label: "Drawdown (%)",
          data: points.map((point) => -Math.abs(point.drawdown_pct || 0)),
          borderColor: "#dc2626",
          backgroundColor: "rgba(220,38,38,0.1)",
          fill: true,
          tension: 0.2,
        },
      ],
    },
    options: { responsive: true, maintainAspectRatio: false },
  });
}

function setupPrintControl() {
  let detailsOpenedForPrint = [];
  window.addEventListener("beforeprint", () => {
    detailsOpenedForPrint = [...document.querySelectorAll("details:not([open])")];
    detailsOpenedForPrint.forEach((details) => { details.open = true; });
  });
  window.addEventListener("afterprint", () => {
    detailsOpenedForPrint.forEach((details) => { details.open = false; });
    detailsOpenedForPrint = [];
  });
  document.getElementById("print-report").addEventListener("click", () => window.print());
}

let latestAccount = {};
let latestAccountResult = { error: null };

async function init() {
  const [configResult, accountResult, positionsResult, ordersResult, equityResult, tradeStateResult, logResult, brokerOutcomeResult] = await Promise.all([
    fetchJSON("data/config.json", {}, isRecord),
    fetchJSON("data/account.json", { _placeholder: true }, isRecord),
    fetchJSON("data/positions.json", [], Array.isArray),
    fetchJSON("data/open_orders.json", [], Array.isArray),
    fetchJSON("data/equity_curve.json", [], Array.isArray),
    fetchJSON("data/trade_state.json", {}, isRecord),
    fetchJSONL("data/decision_log.jsonl"),
    fetchJSONL("data/broker_outcomes.jsonl"),
  ]);

  const config = configResult.data;
  const account = accountResult.data;
  const positions = positionsResult.data;
  const orders = ordersResult.data;
  const equity = equityResult.data;
  const tradeState = tradeStateResult.data;
  const positionsFailed = !!positionsResult.error;

  latestAccount = account;
  latestAccountResult = accountResult;
  renderDataWarnings([configResult, accountResult, positionsResult, ordersResult, equityResult, tradeStateResult, logResult, brokerOutcomeResult]);
  renderHeader(config, account);
  renderFreshness(account, accountResult);
  renderCards(account, positions, positionsFailed);
  renderRiskSummary(account, positions, tradeState, positionsFailed);
  renderGuardrails(account, positions, config, positionsFailed);
  renderBasket(config);
  renderPositions(positions, tradeState, positionsFailed);
  renderOrders(orders, !!ordersResult.error);
  renderEquityChart(equity, !!equityResult.error);
  renderDrawdownChart(equity, !!equityResult.error);

  fullLog = logResult.data;
  brokerEvidence = new Map();
  brokerOutcomeResult.data.forEach((event) => {
    if (event.decision_timestamp && event.broker_order_id) {
      brokerEvidence.set(`${event.decision_timestamp}|${event.ticker}`, event);
    }
  });
  populateLogFilters(fullLog);
  renderLog();
  if (!fullLog.length && logResult.error) {
    const empty = document.getElementById("log-empty");
    empty.textContent = "Decision data unavailable — the log could not be loaded.";
  }
  document.getElementById("filter-ticker").addEventListener("change", renderLog);
  document.getElementById("filter-verdict").addEventListener("change", renderLog);
  setupPrintControl();
  window.setInterval(() => renderFreshness(latestAccount, latestAccountResult), 60000);
}

init();
