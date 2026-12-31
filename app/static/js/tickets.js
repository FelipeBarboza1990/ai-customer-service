let page = 1;
const SIZE = 20;

function fillSelect(id, labels) {
  const select = document.getElementById(id);
  Object.entries(labels).forEach(([value, label]) => select.insertAdjacentHTML("beforeend", `<option value="${value}">${label}</option>`));
}

function buildQuery() {
  const f = document.getElementById("filters");
  const params = new URLSearchParams({ page, size: SIZE });
  const status = f.status.value;
  if (status === "") ["open", "in_progress", "waiting_customer"].forEach((s) => params.append("status", s));
  else if (status !== "all") params.append("status", status);
  if (f.q.value.trim()) params.set("q", f.q.value.trim());
  if (f.category.value) params.set("category", f.category.value);
  if (f.priority.value) params.set("priority", f.priority.value);
  if (f.needs_review.checked) params.set("needs_review", "true");
  return params.toString();
}

async function loadTickets() {
  try {
    const data = await api("/api/tickets?" + buildQuery());
    const rows = document.getElementById("rows");
    rows.innerHTML = data.items.length
      ? data.items.map((t) => `
        <tr class="clickable" data-id="${t.id}">
          <td>#${t.id}</td>
          <td>${esc(t.subject)} ${t.sla_breached ? '<span class="badge warn">SLA</span>' : ""}</td>
          <td class="hide-sm">${esc(t.customer_name)}</td>
          <td>${badge("category", t.category)} ${t.needs_review ? '<span class="badge review" title="Baixa confiança do modelo">revisar</span>' : ""}</td>
          <td>${badge("priority", t.priority)}</td>
          <td>${badge("status", t.status)}</td>
          <td class="hide-sm">${esc(t.assigned_to_name || "—")}</td>
          <td class="hide-sm">${fmtDate(t.created_at)}</td>
        </tr>`).join("")
      : `<tr><td colspan="8" class="empty">Nenhum chamado com esses filtros.</td></tr>`;
    const pages = Math.max(1, Math.ceil(data.total / SIZE));
    document.getElementById("count").textContent = `${data.total} chamado(s) · página ${page} de ${pages}`;
    document.getElementById("prev").disabled = page <= 1;
    document.getElementById("next").disabled = page >= pages;
  } catch (err) {
    toast(err.message, true);
  }
}

let searchTimer;
async function searchCustomers(q) {
  const data = await api("/api/customers?size=20&q=" + encodeURIComponent(q));
  document.getElementById("t-customer").innerHTML = data.items
    .map((c) => `<option value="${c.id}">${esc(c.name)} · ${esc(c.email)}</option>`).join("");
}

document.addEventListener("DOMContentLoaded", () => {
  fillSelect("f-category", LABELS.category);
  fillSelect("f-priority", LABELS.priority);
  const filters = document.getElementById("filters");
  filters.addEventListener("change", () => { page = 1; loadTickets(); });
  filters.addEventListener("submit", (e) => { e.preventDefault(); page = 1; loadTickets(); });
  filters.q.addEventListener("input", () => { clearTimeout(searchTimer); searchTimer = setTimeout(() => { page = 1; loadTickets(); }, 350); });
  document.getElementById("prev").addEventListener("click", () => { page--; loadTickets(); });
  document.getElementById("next").addEventListener("click", () => { page++; loadTickets(); });
  document.getElementById("rows").addEventListener("click", (e) => {
    const row = e.target.closest("tr[data-id]");
    if (row) location.href = "/tickets/" + row.dataset.id;
  });

  const dialog = document.getElementById("ticket-dialog");
  document.getElementById("new-ticket").addEventListener("click", () => { searchCustomers(""); dialog.showModal(); });
  document.getElementById("t-customer-search").addEventListener("input", (e) => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => searchCustomers(e.target.value), 300);
  });
  document.getElementById("ticket-form").addEventListener("submit", async (e) => {
    if (e.submitter && e.submitter.value === "cancel") return;
    e.preventDefault();
    const form = e.currentTarget;
    if (!form.customer_id.value) return toast("Escolha o cliente.", true);
    try {
      const res = await api("/api/tickets", {
        method: "POST",
        body: { customer_id: Number(form.customer_id.value), channel: form.channel.value, subject: form.subject.value, description: form.description.value },
      });
      dialog.close();
      form.reset();
      toast(`Chamado #${res.ticket.id}: ${LABELS.category[res.triage.category]} (${Math.round(res.triage.confidence * 100)}%), prioridade ${LABELS.priority[res.triage.priority]}`);
      setTimeout(() => (location.href = "/tickets/" + res.ticket.id), 900);
    } catch (err) {
      toast(err.message, true);
    }
  });
  loadTickets();
});
