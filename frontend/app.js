(function () {
  const statusEl = document.getElementById("status");
  const updatedEl = document.getElementById("updated");
  const rowsEl = document.getElementById("rows");
  const chartEl = document.getElementById("chart");
  const latestTickerEl = document.getElementById("latestTicker");
  const latestMoveEl = document.getElementById("latestMove");
  const runHealthEl = document.getElementById("runHealth");

  const cfg = window.__CONFIG__ || {};
  const apiBase = cfg.apiBaseUrl;

  if (!apiBase) {
    statusEl.textContent = "Missing API config";
    updatedEl.textContent = "config.js was not loaded.";
    return;
  }

  function fmtPct(x) {
    const n = Number(x);
    const sign = n >= 0 ? "+" : "";
    return sign + n.toFixed(2) + "%";
  }

  function fmtMoney(x) {
    return "$" + Number(x).toFixed(2);
  }

  function renderSummary(items) {
    if (!items || items.length === 0) {
      latestTickerEl.textContent = "—";
      latestMoveEl.textContent = "—";
      runHealthEl.textContent = "No data";
      return;
    }

    const latest = items[items.length - 1];
    latestTickerEl.textContent = latest.ticker;
    latestMoveEl.textContent = fmtPct(latest.percent_change);

    if (Number(latest.error_count) > 0) {
      runHealthEl.innerHTML = `<span class="badge warn">Partial data (${latest.error_count} error)</span>`;
    } else {
      runHealthEl.innerHTML = `<span class="badge good">Healthy</span>`;
    }
  }

  function renderChart(items) {
    chartEl.innerHTML = "";

    if (!items || items.length === 0) {
      chartEl.innerHTML = `<div class="chart-label">No data yet</div>`;
      return;
    }

    const maxAbs = Math.max(...items.map((x) => Math.abs(Number(x.percent_change))), 1);

    items.forEach((item) => {
      const pct = Number(item.percent_change);
      const widthPct = Math.max((Math.abs(pct) / maxAbs) * 100, 6);
      const cls = pct >= 0 ? "pos" : "neg";

      const row = document.createElement("div");
      row.className = "chart-row";
      row.innerHTML = `
        <div class="chart-label">${item.date}</div>
        <div class="bar-track">
          <div class="bar-fill ${cls}" style="width:${widthPct}%"></div>
        </div>
        <div class="chart-value ${cls}">${fmtPct(pct)}</div>
      `;
      chartEl.appendChild(row);
    });
  }

  function renderTable(items) {
    rowsEl.innerHTML = "";

    if (!items || items.length === 0) {
      rowsEl.innerHTML = `<tr><td colspan="5">No data yet</td></tr>`;
      return;
    }

    items.forEach((it) => {
      const pct = Number(it.percent_change);
      const cls = pct >= 0 ? "pos" : "neg";
      const notes =
        Number(it.error_count) > 0
          ? `<span class="badge warn">${it.error_count} ticker error(s)</span>`
          : `<span class="badge good">OK</span>`;

      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td>${it.date}</td>
        <td><strong>${it.ticker}</strong></td>
        <td class="pct ${cls}">${fmtPct(pct)}</td>
        <td>${fmtMoney(it.closing_price)}</td>
        <td>${notes}</td>
      `;
      rowsEl.appendChild(tr);
    });
  }

  async function load() {
    try {
      statusEl.textContent = "Loading...";
      const res = await fetch(apiBase + "movers?limit=7");
      if (!res.ok) {
        const txt = await res.text();
        throw new Error(`HTTP ${res.status}: ${txt}`);
      }

      const data = await res.json();
      const items = data.items || [];

      renderSummary(items);
      renderChart(items);
      renderTable(items);

      statusEl.textContent = "Live";
      updatedEl.textContent = "API: " + apiBase;
    } catch (e) {
      console.error(e);
      statusEl.textContent = "Error";
      updatedEl.textContent = String(e);
    }
  }

  load();
})();