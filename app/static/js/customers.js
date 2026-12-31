let cPage = 1;
const C_SIZE = 15;
let cTimer;

async function loadCustomers() {
  const q = document.getElementById("c-search").value.trim();
  try {
    const data = await api(`/api/customers?page=${cPage}&size=${C_SIZE}&q=${encodeURIComponent(q)}`);
    document.getElementById("c-rows").innerHTML = data.items.length
      ? data.items.map((c) => `<tr class="clickable" data-id="${c.id}"><td>${esc(c.name)}</td><td>${esc(c.email)}</td>
          <td class="hide-sm">${esc(c.company || "—")}</td><td class="hide-sm">${esc(c.phone || "—")}</td></tr>`).join("")
      : `<tr><td colspan="4" class="empty">Nenhum cliente encontrado.</td></tr>`;
    const pages = Math.max(1, Math.ceil(data.total / C_SIZE));
    document.getElementById("c-count").textContent = `${data.total} cliente(s) · página ${cPage} de ${pages}`;
    document.getElementById("c-prev").disabled = cPage <= 1;
    document.getElementById("c-next").disabled = cPage >= pages;
  } catch (err) {
    toast(err.message, true);
  }
}

async function showCustomer(id) {
  try {
    const [c, tickets] = await Promise.all([api("/api/customers/" + id), api(`/api/customers/${id}/tickets`)]);
    const box = document.getElementById("c-detail");
    box.hidden = false;
    box.innerHTML = `<h2>${esc(c.name)}</h2><p class="small muted">${esc(c.email)} · ${c.tickets_total} chamado(s), ${c.tickets_open} em aberto</p>
      <ul style="padding-left:18px;margin:0">${tickets.slice(0, 8).map((t) => `<li><a href="/tickets/${t.id}">#${t.id} ${esc(t.subject)}</a> ${badge("status", t.status)}</li>`).join("") || "<li class='muted'>Sem chamados.</li>"}</ul>`;
  } catch (err) {
    toast(err.message, true);
  }
}

document.addEventListener("DOMContentLoaded", () => {
  document.getElementById("c-search").addEventListener("input", () => {
    clearTimeout(cTimer);
    cTimer = setTimeout(() => { cPage = 1; loadCustomers(); }, 300);
  });
  document.getElementById("c-prev").addEventListener("click", () => { cPage--; loadCustomers(); });
  document.getElementById("c-next").addEventListener("click", () => { cPage++; loadCustomers(); });
  document.getElementById("c-rows").addEventListener("click", (e) => {
    const row = e.target.closest("tr[data-id]");
    if (row) showCustomer(row.dataset.id);
  });
  document.getElementById("c-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = e.currentTarget;
    const body = { name: f.name.value, email: f.email.value };
    if (f.phone.value.trim()) body.phone = f.phone.value.trim();
    if (f.company.value.trim()) body.company = f.company.value.trim();
    try {
      const c = await api("/api/customers", { method: "POST", body });
      f.reset();
      toast("Cliente cadastrado.");
      document.getElementById("c-search").value = c.email;
      cPage = 1;
      loadCustomers();
    } catch (err) {
      toast(err.message, true);
    }
  });
  loadCustomers();
});
