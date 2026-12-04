const element = (id) => document.getElementById(id);
const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
const number = (value) => value == null ? "—" : value.toFixed(2);
const pct = (value) => value == null ? "—" : `${number(value)}%`;
const probability = (value) => value == null ? "—" : pct(100 * value);
const money = (value) => value == null ? "—" : usd.format(value);
const price = (value) => value == null ? "—" : value.toLocaleString("en-US", { maximumFractionDigits: 5 });

function table(id, headings, rows, empty = "No records yet.") {
  const target = element(id);
  target.tHead.replaceChildren();
  const head = target.tHead.insertRow();
  for (const label of headings) {
    const cell = document.createElement("th");
    cell.scope = "col";
    cell.textContent = label;
    head.append(cell);
  }
  const body = target.tBodies[0];
  body.replaceChildren();
  if (!rows.length) {
    const cell = body.insertRow().insertCell();
    cell.colSpan = headings.length;
    cell.textContent = empty;
    return;
  }
  for (const values of rows) {
    const row = body.insertRow();
    for (const value of values) row.insertCell().textContent = value;
  }
}

async function load(url) {
  const response = await fetch(url, { cache: "no-cache" });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}

function renderStudy(study) {
  const { names } = study;
  function render() {
    const period = element("period").value;
    const mode = element("stress").checked ? "stress" : "standard";
    const scores = study.scores[mode];
    table("scorecard", ["Strategy", "Ending value", "Calendar CAGR", "Max drawdown", "Sharpe", "Sortino",
      "Calmar", "Daily PF", "Cycle PF", "HAC t", "Treynor", "DSR", "DSR sensitivity", "Direction",
      "Always long", "Coin-flip p"],
      Object.entries(names).map(([id, name]) => {
        const m = scores[id][period];
        const p = mode === "standard" && period === "evaluation" ? study.directional_null[id].rank_p : null;
        return [name, money(m.ending_equity), pct(m.calendar_cagr_pct), pct(m.max_dd_pct), number(m.sharpe),
          number(m.sortino), number(m.calendar_calmar), number(m.daily_profit_factor),
          number(m.closed_cycle_profit_factor), number(m.t_hac20), probability(m.treynor_es),
          probability(m.dsr_approx), probability(m.dsr_4572), pct(m.direction_accuracy_pct),
          pct(m.direction_always_long_pct), p == null ? "—" : p.toFixed(2)];
      }));
    const paths = study.monte_carlo[mode][element("block").value];
    table("monte-carlo", ["Strategy", "5th percentile", "Median ending value", "95th percentile",
      "95th-percentile drawdown", "Drawdown over 10%", "Ends below $100k", "Beats incumbent",
      "Paired difference · 95% range"],
      Object.entries(names).map(([id, name]) => {
        const m = paths[id];
        return [name, money(m.equity_p05), money(m.equity_median), money(m.equity_p95),
          pct(m.drawdown_p95_pct), pct(m.drawdown_over_10_pct_paths), pct(m.loss_pct_paths),
          pct(m.beats_incumbent_pct_paths), id === "kelly_brake" ? "—" :
            `${money(m.paired_equity_diff_p025)} to ${money(m.paired_equity_diff_p975)}`];
      }));
  }
  table("folds", ["Decision date", "Training data through", "Selected rule"], study.folds.map((fold) =>
    [fold.decision_start, fold.last_training_date, names[fold.selected]]));
  table("universe", ["Strategy", "CAGR with all markets", "CAGR excluding ES and MNQ", "Drawdown excluding ES and MNQ"],
    Object.entries(names).map(([id, name]) => [name, pct(study.scores.standard[id].evaluation.calendar_cagr_pct),
      pct(study.without_es_mnq[id].calendar_cagr_pct), pct(study.without_es_mnq[id].max_dd_pct)]));
  for (const id of ["period", "stress", "block"]) element(id).addEventListener("change", render);
  render();
  element("study-status").hidden = true;
  element("study").hidden = false;
}

function renderPaper({ generated_utc, policies, raw_quote_markets, names }, historicalNames) {
  const entries = Object.keys(policies).map(id => [id, names?.[id] ?? historicalNames[id] ?? id]);
  const labels = Object.fromEntries(entries);
  const select = element("paper-policy");
  for (const [id, name] of entries) select.add(new Option(name, id));
  table("paper-summary", ["Account", "First order", "Settled dates", "Open positions", "Marked equity", "Net P&L", "Closed-cycle P&L",
    "Latest daily P&L", "Direction", "Drawdown"],
    entries.map(([id, name]) => {
      const { metrics: m, days, open_inventory, first_order_utc } = policies[id];
      return [name, first_order_utc ? new Date(first_order_utc).toLocaleDateString() : "—", m.days,
        open_inventory.length, money(m.equity), money(m.net_pnl), money(m.realized_closed_cycles_pnl),
        money(days.at(-1)?.net_pnl), m.direction_total ? `${m.direction_correct}/${m.direction_total}` : "—",
        pct(m.max_dd_pct)];
    }));
  function showActivity() {
    const account = policies[select.value];
    const order = account.latest_order;
    element("order").textContent = order ? [
      `Recorded ${new Date(order.recorded_utc).toLocaleString()} using data through ${order.model_data_as_of} ET.`,
      `Eligible from ${order.eligible_date} ET.`,
      `Rule used is ${labels[order.candidate_policy]}.`,
      order.missing_or_stale_targets.length ? `Stale or missing targets for ${order.missing_or_stale_targets.join(", ")}.` : "",
      account.cooloff_sessions_left ? `Risk pause through ${account.cooloff_sessions_left} more settled dates.` : "",
    ].filter(Boolean).join(" ") : "Waiting for the first recorded target.";
    table("order-targets", ["Market", "Target exposure"],
      Object.entries(order?.targets ?? {}).map(([market, exposure]) => [market, pct(100 * exposure)]));
    table("paper-positions", ["Market", "Side", "Entry date (ET)", "Initial entry", "Proxy units", "Last mark", "Mark date (ET)", "Open P&L"],
      account.open_inventory.map(position => {
        const entry = account.days.find(day => day.date === position.entry_date)?.markets
          .find(market => market.market === position.market);
        return [position.market, position.units > 0 ? "Long" : "Short", position.entry_date, price(entry?.open),
          number(Math.abs(position.units)), price(position.last_close), position.mark_date, money(position.net_marked_pnl)];
      }),
      "No open positions.");
    const rows = account.days.slice(-7).reverse().flatMap((day) => day.markets.map((market) => [
      day.date, market.market, market.action, market.direction, price(market.open), price(market.close),
      money(market.fees), money(market.net_pnl),
      market.direction_correct == null ? "—" : market.direction_correct ? "Correct" : "Incorrect",
    ]));
    table("activity", ["ET date", "Market", "Action", "Held side", "Proxy open", "Close",
      "Fees", "Net P&L", "Direction"], rows, "Waiting for eligible market sessions to settle.");
    table("paper-closed", ["Market", "Side", "Entry date (ET)", "Initial entry", "Exit date (ET)", "Final exit", "Fees", "Net P&L"],
      account.closed_cycles.slice(-12).reverse().map(cycle => [cycle.market, cycle.side, cycle.entry_date,
        price(cycle.entry_price), cycle.exit_date, price(cycle.exit_price), money(cycle.cost), money(cycle.net_pnl)]),
      "No closed positions.");
  }
  select.addEventListener("change", showActivity);
  showActivity();
  const feeds = raw_quote_markets.length ? raw_quote_markets.join(", ") : "none";
  element("paper-status").textContent = `Updated ${new Date(generated_utc).toLocaleString()}. Raw quote feeds available on that run: ${feeds}.`;
  element("paper").hidden = false;
}

const study = load("forward-study.json");
study.then(renderStudy).catch(() => {
  element("study-status").textContent = "Historical results unavailable. Reload to retry.";
});
load("forward-paper.json").then(async (data) => {
  const names = data.names ?? (await study.catch(() => ({}))).names ?? {};
  renderPaper(data, names);
}).catch((error) => {
  element("paper-status").textContent = error.message === "HTTP 404" ?
    "Waiting for the first scheduled paper report." : "Paper ledger unavailable. Reload to retry.";
});
