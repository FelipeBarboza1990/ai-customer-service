const IS_ADMIN = document.querySelector("main").dataset.userRole === "admin";

async function loadArticles() {
  try {
    const items = await api("/api/knowledge");
    document.getElementById("articles").innerHTML = items.map((a) => `
      <article class="card"><div class="row" style="align-items:center"><h2 style="margin:0">${esc(a.title)}</h2>
        <div style="flex:0;white-space:nowrap">${badge("category", a.category)}
        ${IS_ADMIN ? `<button class="btn ghost small" data-delete="${a.id}">Excluir</button>` : ""}</div></div>
        <p style="margin:10px 0 0">${esc(a.content)}</p></article>`).join("") || '<div class="card empty">Nenhum artigo.</div>';
  } catch (err) {
    toast(err.message, true);
  }
}

document.addEventListener("DOMContentLoaded", () => {
  const select = document.getElementById("a-category");
  if (select) Object.entries(LABELS.category).forEach(([v, l]) => select.insertAdjacentHTML("beforeend", `<option value="${v}">${l}</option>`));
  document.getElementById("articles").addEventListener("click", async (e) => {
    const id = e.target.dataset.delete;
    if (!id || !confirm("Excluir este artigo?")) return;
    try {
      await api("/api/knowledge/" + id, { method: "DELETE" });
      toast("Artigo excluído.");
      loadArticles();
    } catch (err) {
      toast(err.message, true);
    }
  });
  const form = document.getElementById("article-form");
  if (form) {
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await api("/api/knowledge", { method: "POST", body: { title: form.title.value, category: form.category.value, content: form.content.value } });
        form.reset();
        toast("Artigo publicado.");
        loadArticles();
      } catch (err) {
        toast(err.message, true);
      }
    });
  }
  loadArticles();
});
