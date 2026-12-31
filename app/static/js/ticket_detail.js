const TICKET_ID = document.getElementById("ticket").dataset.ticketId;
let ticket = null;

const EVENT_TEXT = {
  created: () => "abriu o chamado",
  comment: (e) => (e.is_internal ? "nota interna" : e.author_name ? "respondeu ao cliente" : "mensagem do cliente"),
  status_change: (e) => `status: ${LABELS.status[e.from_value] || e.from_value} → ${LABELS.status[e.to_value] || e.to_value}`,
  assignment: (e) => e.message || "atribuição alterada",
  classification: (e) => (e.author_name ? `categoria revisada: ${LABELS.category[e.from_value]} → ${LABELS.category[e.to_value]}` : "classificação automática"),
  priority_change: (e) => `prioridade: ${LABELS.priority[e.from_value]} → ${LABELS.priority[e.to_value]}`,
  ai_suggestion: () => "pediu sugestão ao assistente",
};

function options(labels, selected) {
  return Object.entries(labels).map(([v, l]) => `<option value="${v}" ${v === selected ? "selected" : ""}>${l}</option>`).join("");
}

function render(t) {
  ticket = t;
  document.getElementById("t-title").textContent = `#${t.id} · ${t.subject}`;
  document.getElementById("t-badges").innerHTML =
    `${badge("status", t.status)} ${badge("priority", t.priority)} ${badge("category", t.category)} ` +
    (t.needs_review ? '<span class="badge review">classificação a revisar</span> ' : "") +
    (t.sla_breached ? '<span class="badge warn">SLA estourado</span>' : "");
  document.getElementById("t-description").textContent = t.description;
  const conf = t.category_confidence !== null ? Math.round(t.category_confidence * 100) + "%" : "—";
  document.getElementById("t-meta").innerHTML = `
    <dt>Cliente</dt><dd>${esc(t.customer_name)}<br><span class="small muted">${esc(t.customer_email)}</span></dd>
    <dt>Canal</dt><dd>${LABELS.channel[t.channel]}</dd>
    <dt>Classificação</dt><dd>${t.category_source === "manual" ? "revisada pelo atendente" : "modelo (" + conf + ")"}</dd>
    <dt>Aberto em</dt><dd>${fmtDate(t.created_at)}</dd>
    <dt>1ª resposta</dt><dd>${fmtDate(t.first_response_at)}</dd>
    <dt>Prazo (SLA)</dt><dd>${fmtDate(t.sla_due_at)}</dd>
    <dt>Resolvido em</dt><dd>${fmtDate(t.resolved_at)}</dd>`;
  document.getElementById("u-status").innerHTML = options(LABELS.status, t.status);
  document.getElementById("u-priority").innerHTML = options(LABELS.priority, t.priority);
  document.getElementById("u-category").innerHTML = options(LABELS.category, t.category);
  const agentSelect = document.getElementById("u-agent");
  agentSelect.value = t.assigned_to_id ? String(t.assigned_to_id) : "";
  document.getElementById("t-events").innerHTML = t.events.slice().reverse().map((e) => {
    const cls = e.is_internal ? "internal" : e.type === "comment" && !e.author_name ? "customer" : "";
    const who = e.author_name || (e.type === "comment" || e.type === "created" ? "Cliente" : "Sistema");
    const showMsg = e.message && ["created", "comment", "classification"].includes(e.type);
    return `<li class="${cls}"><div class="meta"><strong>${esc(who)}</strong> ${esc(EVENT_TEXT[e.type] ? EVENT_TEXT[e.type](e) : e.type)} · ${fmtDate(e.created_at)}</div>
      ${showMsg ? `<div class="msg">${esc(e.message)}</div>` : ""}</li>`;
  }).join("");
  const closed = t.status === "closed";
  document.querySelectorAll("#comment-form textarea, #comment-form button").forEach((el) => (el.disabled = closed));
}

async function load() {
  try {
    render(await api("/api/tickets/" + TICKET_ID));
  } catch (err) {
    toast(err.message, true);
  }
}

async function loadAgents() {
  const users = await api("/api/users");
  document.getElementById("u-agent").innerHTML = '<option value="">— sem atendente —</option>' +
    users.filter((u) => u.is_active).map((u) => `<option value="${u.id}">${esc(u.full_name)}</option>`).join("");
}

async function runAssistant(kind, button) {
  const out = document.getElementById("ai-output");
  button.disabled = true;
  out.hidden = false;
  out.textContent = "Gerando...";
  try {
    const res = await api(`/api/tickets/${TICKET_ID}/assistant/${kind}`, { method: "POST" });
    out.textContent = res.text;
    document.getElementById("ai-provider").textContent = res.provider;
    document.getElementById("ai-sources").textContent = res.sources.length
      ? "Base de conhecimento usada: " + res.sources.map((s) => s.title).join(" · ") : "";
    if (kind === "reply") {
      document.getElementById("c-message").value = res.text;
      toast("Sugestão copiada para o campo de resposta. Revise antes de enviar.");
      load();
    }
  } catch (err) {
    out.textContent = "";
    toast(err.message, true);
  } finally {
    button.disabled = false;
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  await loadAgents().catch((err) => toast(err.message, true));
  load();
  document.getElementById("ai-reply").addEventListener("click", (e) => runAssistant("reply", e.currentTarget));
  document.getElementById("ai-summary").addEventListener("click", (e) => runAssistant("summary", e.currentTarget));

  document.getElementById("comment-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const form = e.currentTarget;
    const mode = form.mode.value;
    try {
      render(await api(`/api/tickets/${TICKET_ID}/comments`, {
        method: "POST",
        body: { message: form.message.value, is_internal: mode === "internal", from_customer: mode === "customer" },
      }));
      form.reset();
      toast("Mensagem registrada.");
    } catch (err) {
      toast(err.message, true);
    }
  });

  document.getElementById("update-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = e.currentTarget;
    const body = {};
    if (f.status.value !== ticket.status) body.status = f.status.value;
    if (f.priority.value !== ticket.priority) body.priority = f.priority.value;
    if (f.category.value !== ticket.category) body.category = f.category.value;
    const agent = f.agent.value ? Number(f.agent.value) : null;
    if (agent !== ticket.assigned_to_id) {
      if (agent) body.assigned_to_id = agent;
      else body.unassign = true;
    }
    if (!Object.keys(body).length) return toast("Nada para salvar.");
    try {
      render(await api("/api/tickets/" + TICKET_ID, { method: "PATCH", body }));
      toast("Chamado atualizado.");
    } catch (err) {
      toast(err.message, true);
      load();
    }
  });
});
