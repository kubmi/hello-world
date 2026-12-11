(function () {
  const result = document.getElementById("result");
  const message = document.getElementById("result-message");
  const traceId = document.getElementById("trace-id");

  function show(text, id) {
    result.hidden = false;
    message.textContent = text;
    traceId.textContent = id || "(no trace id — check the terminal)";
  }

  async function post(url, body) {
    const response = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: body ? JSON.stringify(body) : "{}",
    });
    const data = await response.json().catch(function () {
      return { ok: false, error: "The server did not return JSON." };
    });
    const text = data.message || data.error || "No message from server.";
    show(text, data.trace_id);
  }

  document.querySelectorAll("[data-drink]").forEach(function (button) {
    button.addEventListener("click", function () {
      post("/api/order", { drink: button.getAttribute("data-drink") });
    });
  });

  const failBtn = document.getElementById("fail-btn");
  failBtn.addEventListener("click", function () {
    post("/api/fail");
  });
})();
