const charts = {};
const PALETTE = ["#4f46e5", "#06b6d4", "#f59e0b", "#ef4444", "#10b981", "#8b5cf6"];

function kpiCard(label, value, hint = "") {
  return `<div class="card kpi"><div class="label">${esc(label)}</div><div class="value">${esc(value)}</div><div class="hint">${esc(hint)}</div></div>`;
}

function pct(v) {
  return v === null || v === undefined ? "—" : String(v).replace(".", ",") + "%";
}

function draw(id, config) {
  if (charts[id]) charts[id].destroy();
  charts[id] = new Chart(document.getElementById(id), config);
}

async function load() {
  const days = document.getElementById("days").value;
  try {
    const d = await api("/api/dashboard?days=" + days);
    const k = d.kpis;
    document.getElementById("generated").textContent = "Atualizado em " + fmtDate(d.generated_at);
    document.getElementById("kpis").innerHTML = [
      kpiCard("Backlog", k.backlog, `${k.unassigned} sem atendente`),
      kpiCard("Abertos no período", k.opened, `${k.resolved} resolvidos`),
      kpiCard("1ª resposta (média)", fmtHours(k.avg_first_response_hours), `${pct(k.first_response_on_target_pct)} dentro da meta`),
      kpiCard("Resolução (média)", fmtHours(k.avg_resolution_hours), "da abertura à solução"),
      kpiCard("SLA cumprido", pct(k.sla_compliance_pct), `${k.backlog_sla_breached} abertos com SLA estourado`),
      kpiCard("Classificação revisada", pct(k.category_override_pct), `${k.needs_review} aguardando revisão`),
    ].join("");

    draw("daily", {
      type: "line",
      data: {
        labels: d.daily.map((x) => x.date.slice(8, 10) + "/" + x.date.slice(5, 7)),
        datasets: [
          { label: "Abertos", data: d.daily.map((x) => x.opened), borderColor: PALETTE[0], backgroundColor: "rgba(79,70,229,.12)", fill: true, tension: .3 },
          { label: "Resolvidos", data: d.daily.map((x) => x.resolved), borderColor: PALETTE[4], tension: .3 },
        ],
      },
      options: { maintainAspectRatio: false, plugins: { legend: { position: "bottom" } }, scales: { y: { beginAtZero: true, ticks: { precision: 0 } } } },
    });
    const cats = Object.keys(d.backlog_by_category);
    draw("category", {
      type: "doughnut",
      data: { labels: cats.map((c) => LABELS.category[c]), datasets: [{ data: cats.map((c) => d.backlog_by_category[c]), backgroundColor: PALETTE }] },
      options: { maintainAspectRatio: false, plugins: { legend: { position: "bottom" } } },
    });
    const prios = ["urgent", "high", "medium", "low"];
    draw("priority", {
      type: "bar",
      data: { labels: prios.map((p) => LABELS.priority[p]), datasets: [{ label: "Chamados", data: prios.map((p) => d.backlog_by_priority[p] || 0), backgroundColor: ["#ef4444", "#f59e0b", "#4f46e5", "#10b981"] }] },
      options: { maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { y: { beginAtZero: true, ticks: { precision: 0 } } } },
    });
    document.getElementById("agents").innerHTML = d.agents.length
      ? d.agents.map((a) => `<tr><td>${esc(a.agent)}</td><td>${a.open}</td><td>${a.resolved}</td><td>${fmtHours(a.avg_resolution_hours)}</td></tr>`).join("")
      : `<tr><td colspan="4" class="empty">Sem dados no período.</td></tr>`;
  } catch (err) {
    toast(err.message, true);
  }
}

document.addEventListener("DOMContentLoaded", () => {
  document.getElementById("days").addEventListener("change", load);
  load();
});
