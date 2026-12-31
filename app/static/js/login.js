document.getElementById("login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const form = e.currentTarget;
  const button = form.querySelector("button");
  button.disabled = true;
  try {
    await api("/api/auth/login", {
      method: "POST",
      body: { username: form.username.value.trim().toLowerCase(), password: form.password.value },
    });
    location.href = form.dataset.next || "/";
  } catch (err) {
    toast(err.message, true);
  } finally {
    button.disabled = false;
  }
});
