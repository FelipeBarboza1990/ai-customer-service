// Utilitários do painel: chamadas à API com cookie de sessão + cabeçalho CSRF, rótulos e formatação.
const LABELS = {
  category: {
    billing: "Financeiro", technical: "Suporte técnico", account: "Acesso e conta",
    cancellation: "Cancelamento", sales: "Comercial", complaint: "Reclamação",
  },
  priority: { urgent: "Urgente", high: "Alta", medium: "Média", low: "Baixa" },
  status: {
    open: "Aberto", in_progress: "Em atendimento", waiting_customer: "Aguardando cliente",
    resolved: "Resolvido", closed: "Fechado",
  },
  channel: { web: "Site", email: "E-mail", chat: "Chat", phone: "Telefone" },
};

function getCookie(name) {
  const item = document.cookie.split("; ").find((c) => c.startsWith(name + "="));
  return item ? decodeURIComponent(item.split("=")[1]) : "";
}

async function api(path, { method = "GET", body, form } = {}) {
  const headers = { Accept: "application/json" };
  if (method !== "GET") headers["X-CSRF-Token"] = getCookie("csrf_token");
  let payload;
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  } else if (form) {
    payload = form;
  }
  const res = await fetch(path, { method, headers, body: payload, credentials: "same-origin" });
  if (res.status === 401 && !path.startsWith("/api/auth/login") && !path.startsWith("/api/public")) {
    window.location.href = "/login?next=" + encodeURIComponent(location.pathname);
    throw new Error("Sessão expirada.");
  }
  if (res.status === 204) return null;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    let msg = data.detail || "Erro " + res.status;
    if (Array.isArray(msg)) msg = msg.map((d) => (d.loc ? d.loc.slice(-1)[0] + ": " : "") + d.msg).join(" · ");
    throw new Error(msg);
  }
  return data;
}

function toast(message, isError = false) {
  let el = document.getElementById("toast");
  if (!el) {
    el = document.createElement("div");
    el.id = "toast";
    el.className = "toast";
    document.body.appendChild(el);
  }
  el.textContent = message;
  el.classList.toggle("error", isError);
  el.classList.add("show");
  clearTimeout(el._t);
  el._t = setTimeout(() => el.classList.remove("show"), 3800);
}

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

function fmtDate(iso, withTime = true) {
  if (!iso) return "—";
  const d = new Date(iso);
  const opts = withTime ? { dateStyle: "short", timeStyle: "short" } : { dateStyle: "short" };
  return d.toLocaleString("pt-BR", opts);
}

function fmtHours(h) {
  if (h === null || h === undefined) return "—";
  return h < 1 ? Math.round(h * 60) + " min" : h.toFixed(1).replace(".", ",") + " h";
}

function badge(kind, value) {
  return `<span class="badge ${esc(value)}">${esc(LABELS[kind][value] || value)}</span>`;
}

function markActiveNav() {
  const path = location.pathname === "/" ? "/" : "/" + location.pathname.split("/")[1];
  document.querySelectorAll(".nav a").forEach((a) => a.classList.toggle("active", a.getAttribute("href") === path));
}

document.addEventListener("DOMContentLoaded", () => {
  markActiveNav();
  const logout = document.getElementById("logout");
  if (logout) {
    logout.addEventListener("click", async (e) => {
      e.preventDefault();
      await api("/api/auth/logout", { method: "POST" }).catch(() => {});
      location.href = "/login";
    });
  }
});
