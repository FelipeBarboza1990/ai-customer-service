async function ask(question) {
  const out = document.getElementById("answer");
  const button = document.querySelector("#ask-form button");
  button.disabled = true;
  out.hidden = false;
  out.textContent = "Consultando a base de conhecimento...";
  try {
    const res = await api("/api/assistant/ask", { method: "POST", body: { question } });
    out.textContent = res.text;
    document.getElementById("answer-sources").textContent =
      (res.sources.length ? "Fontes: " + res.sources.map((s) => s.title).join(" · ") + " · " : "") + "provedor: " + res.provider;
  } catch (err) {
    out.textContent = "";
    toast(err.message, true);
  } finally {
    button.disabled = false;
  }
}

document.addEventListener("DOMContentLoaded", () => {
  const form = document.getElementById("ask-form");
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    ask(form.question.value.trim());
  });
  document.querySelectorAll(".suggest").forEach((a) =>
    a.addEventListener("click", (e) => {
      e.preventDefault();
      form.question.value = a.textContent;
      ask(a.textContent);
    }),
  );
});
