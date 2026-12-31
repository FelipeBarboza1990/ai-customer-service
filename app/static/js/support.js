document.getElementById("support-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const form = e.currentTarget;
  const button = form.querySelector("button");
  const out = document.getElementById("support-result");
  button.disabled = true;
  try {
    const data = await api("/api/public/tickets", {
      method: "POST",
      body: {
        name: form.name.value, email: form.email.value,
        subject: form.subject.value, description: form.description.value,
      },
    });
    out.hidden = false;
    out.innerHTML =
      `<strong>Protocolo #${data.protocol}</strong><br>${esc(data.message)}<br><br>` +
      `Classificação automática: ${badge("category", data.category)} · prioridade ${badge("priority", data.priority)}`;
    form.reset();
  } catch (err) {
    toast(err.message, true);
  } finally {
    button.disabled = false;
  }
});
