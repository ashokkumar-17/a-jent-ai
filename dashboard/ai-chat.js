(() => {
  const byId = id => document.getElementById(id);
  const launcher = byId("ajent-ai-launcher");
  const panel = byId("ajent-ai-panel");
  if (!launcher || !panel) return;

  const messages = byId("ajent-ai-messages");
  const form = byId("ajent-ai-form");
  const input = byId("ajent-ai-input");
  const status = byId("ajent-ai-status");
  const send = form.querySelector("button");

  const cookie = name => document.cookie.split("; ")
    .find(value => value.startsWith(name + "="))
    ?.split("=").slice(1).join("=") || "";

  const add = (text, role) => {
    const node = document.createElement("div");
    node.className = "ajent-ai-message " + role;
    node.textContent = text;
    messages.appendChild(node);
    messages.scrollTop = messages.scrollHeight;
  };

  const providerLabel = data => data.provider === "transformers"
    ? "Local Transformers"
    : data.runtime === "local" ? "Local Ollama" : "Hosted AI";

  const addDiscoveryAction = () => {
    const action = document.createElement("button");
    action.type = "button";
    action.className = "ajent-ai-action";
    action.textContent = "Confirm job search (configured alerts may be sent)";
    action.addEventListener("click", async () => {
      action.disabled = true;
      status.textContent = "Starting your job search…";
      try {
        const response = await fetch("/api/ai/discover", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": decodeURIComponent(cookie("csrf_token"))
          },
          body: JSON.stringify({ confirm: true })
        });
        const data = await response.json();
        if (!response.ok || !data.success) {
          throw new Error(data.message || data.error || "Could not start job search");
        }
        add(data.message || "Job search started.", "assistant");
        status.textContent = data.status === "already_running"
          ? "A search is already running"
          : "Job search started · check Search Status for progress";
      } catch (error) {
        add("Job search was not started: " + error.message, "assistant");
        status.textContent = "Job search not started";
        action.disabled = false;
      }
    });
    messages.appendChild(action);
    messages.scrollTop = messages.scrollHeight;
  };

  launcher.addEventListener("click", () => {
    panel.hidden = false;
    input.focus();
  });
  byId("ajent-ai-close").addEventListener("click", () => {
    panel.hidden = true;
  });

  fetch("/api/ai/health")
    .then(response => response.json())
    .then(data => {
      const provider = providerLabel(data);
      status.textContent = data.llm_configured
        ? provider + " configured · Command mode · Controlled autonomy"
        : "AI provider not configured · Add provider settings";
    })
    .catch(() => {
      status.textContent = "AI service status unavailable";
    });

  form.addEventListener("submit", async event => {
    event.preventDefault();
    const message = input.value.trim();
    if (!message) return;

    add(message, "user");
    input.value = "";
    send.disabled = true;
    status.textContent = "Planner is routing your request…";

    try {
      const response = await fetch("/api/ai/chat", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": decodeURIComponent(cookie("csrf_token"))
        },
        body: JSON.stringify({ message })
      });
      const data = await response.json();

      if (response.status === 401) {
        add("Please sign in to use the AI assistant.", "assistant");
        status.textContent = "Sign-in required";
        return;
      }
      if (!response.ok || !data.success) {
        throw new Error(data.error || "Request failed");
      }

      add(data.answer, "assistant");
      const plan = data.plan || {};
      const routeLabel = "Routed to " + (data.agent || "orchestrator") + " agent";
      if (plan.task === "discover" && plan.requires_confirmation) {
        add(
          routeLabel + ". No search has started yet. Confirm below to run the " +
          "existing job-search pipeline using your primary resume.",
          "assistant"
        );
        addDiscoveryAction();
      }
      status.textContent = data.llm_configured
        ? providerLabel(data) + " · " + routeLabel
        : "Fallback mode · configure AI provider · " + routeLabel;
    } catch (error) {
      add("I couldn't complete that request: " + error.message, "assistant");
      status.textContent = "Request failed";
    } finally {
      send.disabled = false;
      input.focus();
    }
  });
})();
