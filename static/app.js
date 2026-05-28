const state = {
  token: localStorage.getItem("imperion_token"),
  user: null,
  workspaces: [],
  workspaceId: localStorage.getItem("imperion_workspace_id"),
  workspace: null,
  leads: [],
  workflows: [],
  queue: [],
  runs: [],
  integrations: [],
  triggers: [],
  audit: [],
};

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];

function toast(message) {
  const node = $("#toast");
  node.textContent = message;
  node.classList.remove("hidden");
  setTimeout(() => node.classList.add("hidden"), 3600);
}

async function api(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (state.token) headers.Authorization = `Bearer ${state.token}`;
  if (state.workspaceId) headers["X-Workspace-Id"] = state.workspaceId;
  if (options.body && !(options.body instanceof FormData)) headers["Content-Type"] = "application/json";
  const response = await fetch(`/api${path}`, { ...options, headers });
  if (!response.ok) {
    const detail = await response.json().catch(() => ({ detail: response.statusText }));
    throw new Error(detail.detail || "Request failed");
  }
  return response.json();
}

function showAuth(message = "") {
  $("#authView").classList.remove("hidden");
  $("#appView").classList.add("hidden");
  $("#authError").textContent = message;
}

function showApp() {
  $("#authView").classList.add("hidden");
  $("#appView").classList.remove("hidden");
}

function bindEvents() {
  $("#loginForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      const result = await api("/auth/login", {
        method: "POST",
        body: JSON.stringify({ email: $("#loginEmail").value, password: $("#loginPassword").value }),
      });
      state.token = result.access_token;
      state.user = result.user;
      localStorage.setItem("imperion_token", state.token);
      showApp();
      await refreshAll();
    } catch (error) {
      $("#authError").textContent = error.message;
    }
  });

  $("#logoutBtn").addEventListener("click", () => {
    state.token = null;
    state.user = null;
    localStorage.removeItem("imperion_token");
    showAuth();
  });

  $$(".nav-btn").forEach((button) => {
    button.addEventListener("click", () => {
      $$(".nav-btn").forEach((item) => item.classList.toggle("active", item === button));
      $$(".panel").forEach((panel) => panel.classList.toggle("active", panel.id === button.dataset.panel));
      $("#pageTitle").textContent = button.textContent;
    });
  });

  $("#workspaceSelect").addEventListener("change", async () => {
    state.workspaceId = $("#workspaceSelect").value;
    localStorage.setItem("imperion_workspace_id", state.workspaceId);
    await refreshAll();
  });

  $("#refreshBtn").addEventListener("click", refreshAll);
  $("#settingsForm").addEventListener("submit", saveSettings);
  $("#workflowForm").addEventListener("submit", createWorkflow);
  $("#aiWorkflowForm").addEventListener("submit", generateWorkflow);
  $("#leadForm").addEventListener("submit", createLead);
  $("#simulateWebhookBtn").addEventListener("click", simulateWebhookLead);
  $("#processQueueBtn").addEventListener("click", processQueue);
}

async function boot() {
  bindEvents();
  if (!state.token) {
    showAuth();
    return;
  }
  try {
    state.user = await api("/auth/me");
    showApp();
    await refreshAll();
  } catch (error) {
    localStorage.removeItem("imperion_token");
    state.token = null;
    showAuth("Session expired. Please sign in again.");
  }
}

async function refreshAll() {
  const health = await api("/health");
  state.workspaces = await api("/workspaces");
  if (!state.workspaceId && state.workspaces[0]) state.workspaceId = state.workspaces[0].id;
  if (!state.workspaces.some((workspace) => workspace.id === state.workspaceId) && state.workspaces[0]) {
    state.workspaceId = state.workspaces[0].id;
  }
  localStorage.setItem("imperion_workspace_id", state.workspaceId || "");
  renderWorkspaceSelect();

  const [workspace, analytics, leads, workflows, queue, runs, integrations, triggers, audit] = await Promise.all([
    api("/workspace"),
    api("/analytics/summary"),
    api("/leads"),
    api("/workflows"),
    api("/queue"),
    api("/runs"),
    api("/integrations/events"),
    api("/trigger-history"),
    api("/audit"),
  ]);
  state.workspace = workspace;
  state.leads = leads;
  state.workflows = workflows;
  state.queue = queue;
  state.runs = runs;
  state.integrations = integrations;
  state.triggers = triggers;
  state.audit = audit;

  $("#userLabel").textContent = `${state.user.name} - ${state.user.role}`;
  $("#healthLabel").textContent = `${health.status.toUpperCase()} - ${health.ai_provider} - ${health.model}`;
  renderOverview(analytics);
  renderWorkspace();
  renderWorkflows();
  renderLeads();
  renderIntegrations();
  renderQueue();
  renderRuns();
  renderAudit();
}

function renderWorkspaceSelect() {
  $("#workspaceSelect").innerHTML = state.workspaces
    .map((workspace) => `<option value="${workspace.id}" ${workspace.id === state.workspaceId ? "selected" : ""}>${escapeHtml(workspace.name)}</option>`)
    .join("");
}

function renderOverview(analytics) {
  const cards = [
    ["Leads", analytics.counts.leads],
    ["Workflows", analytics.counts.workflows],
    ["Runs", analytics.counts.runs],
    ["Failures", analytics.counts.failures],
    ["Queue", analytics.counts.queue],
    ["AI Tokens", analytics.ai.tokens],
  ];
  $("#metricGrid").innerHTML = cards
    .map(([label, value]) => `<article class="metric-card"><span>${label}</span><strong>${value || 0}</strong></article>`)
    .join("");
  $("#avgResponse").textContent = `avg ${analytics.avg_response_ms || 0} ms`;
  $("#aiUsage").textContent = `${analytics.ai.calls || 0} AI calls`;

  const total = analytics.lead_status.reduce((sum, row) => sum + row.count, 0) || 1;
  $("#leadChart").innerHTML = analytics.lead_status.length
    ? analytics.lead_status
        .map((row) => {
          const pct = Math.max(8, Math.round((row.count / total) * 100));
          return `<div class="bar-row"><strong>${row.status}</strong><div class="bar-track"><div class="bar-fill ${row.status}" style="width:${pct}%"></div></div><span>${row.count}</span></div>`;
        })
        .join("")
    : `<div class="list-item">No leads yet. Capture one from the Leads panel.</div>`;

  $("#integrationHealth").innerHTML = analytics.integrations.length
    ? analytics.integrations
        .map((item) => `<article class="list-item"><strong>${item.provider} <span class="status ${item.status}">${item.status}</span></strong><small>${item.count} events</small></article>`)
        .join("")
    : `<div class="list-item">Run an integration test or workflow to populate this.</div>`;

  renderRunsTable("#overviewRuns", state.runs.slice(0, 6));
}

function renderWorkspace() {
  const ws = state.workspace;
  if (!ws) return;
  $("#workspaceInfo").innerHTML = `
    <div class="list-item"><strong>Workspace</strong><span>${escapeHtml(ws.name)}</span></div>
    <div class="list-item"><strong>Webhook Endpoint</strong><span>/api/webhooks/${escapeHtml(ws.api_key)}/lead</span></div>
    <div class="list-item"><strong>Slug</strong><span>${escapeHtml(ws.slug)}</span></div>
    <div class="list-item"><strong>Member Role</strong><span>${escapeHtml(ws.member_role || "owner")}</span></div>`;
  $("#brandName").value = ws.settings.brand_name || ws.name || "";
  $("#notificationEmail").value = ws.settings.notification_email || "";
  $("#webhookUrl").value = ws.settings.integrations?.webhook?.url || "";
  $("#slackUrl").value = ws.settings.integrations?.slack?.webhook_url || "";
}

async function saveSettings(event) {
  event.preventDefault();
  const current = state.workspace.settings || {};
  const integrations = current.integrations || {};
  integrations.webhook = { ...(integrations.webhook || {}), url: $("#webhookUrl").value, mode: $("#webhookUrl").value ? "http" : "sandbox" };
  integrations.slack = { ...(integrations.slack || {}), webhook_url: $("#slackUrl").value, mode: $("#slackUrl").value ? "http" : "sandbox" };
  await api("/workspace/settings", {
    method: "PUT",
    body: JSON.stringify({
      settings: {
        brand_name: $("#brandName").value,
        notification_email: $("#notificationEmail").value,
        integrations,
      },
    }),
  });
  toast("Client settings saved");
  await refreshAll();
}

function actionName(type) {
  return {
    "crm.upsert_lead": "CRM sync",
    "sheets.append_row": "Sheets row",
    "gmail.send_email": "Gmail follow-up",
    "whatsapp.send_message": "WhatsApp alert",
    "calendar.create_event": "Calendar event",
    "slack.alert": "Slack alert",
    "webhook.post": "Webhook POST",
    "human_handoff.create_task": "Human handoff",
  }[type] || type;
}

async function createWorkflow(event) {
  event.preventDefault();
  const actions = $$(".check-grid input:checked").map((input) => ({
    type: input.value,
    name: actionName(input.value),
  }));
  const trigger = $("#workflowTrigger").value;
  const minimum = Number($("#minimumScore").value || 0);
  const body = {
    name: $("#workflowName").value,
    description: $("#workflowDescription").value,
    status: "active",
    trigger_type: trigger,
    definition: {
      trigger: { type: trigger },
      condition: { field: "lead.score", operator: "gte", value: minimum },
      actions,
      follow_up: {
        delay_minutes: 1,
        action: { type: "gmail.send_email", name: "Delayed follow-up", template: "Hi {lead.name}, checking in on your automation request." },
      },
    },
  };
  await api("/workflows", { method: "POST", body: JSON.stringify(body) });
  toast("Workflow created and activated");
  await refreshAll();
}

async function generateWorkflow(event) {
  event.preventDefault();
  const result = await api("/workflows/ai-generate", {
    method: "POST",
    body: JSON.stringify({ prompt: $("#aiPrompt").value }),
  });
  toast(`AI workflow drafted: ${result.workflow.name}`);
  await refreshAll();
}

function renderWorkflows() {
  $("#workflowList").innerHTML = state.workflows.length
    ? state.workflows
        .map(
          (workflow) => `
          <article class="list-item">
            <strong>${escapeHtml(workflow.name)} <span class="status ${workflow.status}">${workflow.status}</span></strong>
            <small>${workflow.trigger_type} - v${workflow.version} - ${workflow.definition.actions?.length || 0} actions</small>
            <div class="row-actions">
              <button class="secondary-btn" data-run-workflow="${workflow.id}">Run</button>
              <button class="secondary-btn" data-activate-workflow="${workflow.id}">${workflow.status === "active" ? "Pause" : "Activate"}</button>
            </div>
          </article>`
        )
        .join("")
    : `<div class="list-item">No workflows yet. Create one with the builder.</div>`;
  $$("[data-run-workflow]").forEach((button) => button.addEventListener("click", () => runWorkflow(button.dataset.runWorkflow)));
  $$("[data-activate-workflow]").forEach((button) => button.addEventListener("click", () => toggleWorkflow(button.dataset.activateWorkflow)));
}

async function toggleWorkflow(id) {
  const workflow = state.workflows.find((item) => item.id === id);
  await api(`/workflows/${id}`, {
    method: "PUT",
    body: JSON.stringify({ status: workflow.status === "active" ? "paused" : "active" }),
  });
  toast("Workflow status updated with rollback snapshot");
  await refreshAll();
}

async function runWorkflow(id) {
  const latestLead = state.leads[0];
  await api(`/workflows/${id}/run`, {
    method: "POST",
    body: JSON.stringify({ lead_id: latestLead?.id || null, payload: { manual: true } }),
  });
  await processQueue();
}

async function createLead(event) {
  event.preventDefault();
  const body = {
    name: $("#leadName").value,
    email: $("#leadEmail").value,
    phone: $("#leadPhone").value,
    company: $("#leadCompany").value,
    source: "manual",
    metadata: { budget: $("#leadBudget").value, timeline: $("#leadTimeline").value, intent: "demo request" },
  };
  const lead = await api("/leads", { method: "POST", body: JSON.stringify(body) });
  toast(`Lead captured: ${lead.status} score ${lead.score}`);
  await new Promise((resolve) => setTimeout(resolve, 1200));
  await refreshAll();
}

async function simulateWebhookLead() {
  const payload = {
    name: "Arjun Mehta",
    email: "arjun@example.com",
    phone: "+919999888877",
    company: "Metro Fitness",
    source: "website_webhook",
    budget: "₹1,20,000",
    timeline: "urgent demo this week",
  };
  const result = await fetch(`/api/webhooks/${state.workspace.api_key}/lead`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  }).then((response) => response.json());
  toast(`Webhook lead queued ${result.trigger.queued} workflow(s)`);
  await new Promise((resolve) => setTimeout(resolve, 1200));
  await refreshAll();
}

function renderLeads() {
  $("#leadTable").innerHTML = state.leads.length
    ? `<table><thead><tr><th>Name</th><th>Contact</th><th>Source</th><th>Status</th><th>Score</th><th>Handoff</th></tr></thead><tbody>
      ${state.leads
        .map(
          (lead) => `<tr>
            <td>${escapeHtml(lead.name || lead.company || "Unknown")}</td>
            <td>${escapeHtml(lead.email || lead.phone || "Missing")}</td>
            <td>${escapeHtml(lead.source)}</td>
            <td><span class="status ${lead.status}">${lead.status}</span></td>
            <td>${lead.score}</td>
            <td>${lead.human_handoff ? "Yes" : "No"}</td>
          </tr>`
        )
        .join("")}</tbody></table>`
    : `<div class="list-item">No leads yet.</div>`;
}

function renderIntegrations() {
  const providers = ["gmail", "sheets", "calendar", "crm", "whatsapp", "webhook", "slack"];
  $("#integrationGrid").innerHTML = providers
    .map((provider) => {
      const cfg = state.workspace?.settings?.integrations?.[provider] || {};
      return `<article class="integration-card">
        <strong>${provider.toUpperCase()}</strong>
        <span>Mode: ${escapeHtml(cfg.mode || "sandbox")}</span>
        <button class="secondary-btn" data-test-provider="${provider}">Test</button>
      </article>`;
    })
    .join("");
  $$("[data-test-provider]").forEach((button) =>
    button.addEventListener("click", async () => {
      await api(`/integrations/test/${button.dataset.testProvider}`, { method: "POST" });
      toast(`${button.dataset.testProvider} test event created`);
      await refreshAll();
    })
  );

  $("#integrationEvents").innerHTML = state.integrations.length
    ? `<table><thead><tr><th>Provider</th><th>Action</th><th>Status</th><th>Response</th><th>Created</th></tr></thead><tbody>
      ${state.integrations
        .map(
          (event) => `<tr>
            <td>${event.provider}</td>
            <td>${event.action}</td>
            <td><span class="status ${event.status}">${event.status}</span></td>
            <td>${escapeHtml(JSON.stringify(event.response || {}).slice(0, 120))}</td>
            <td>${formatDate(event.created_at)}</td>
          </tr>`
        )
        .join("")}</tbody></table>`
    : `<div class="list-item">No integration events yet.</div>`;
}

async function processQueue() {
  const results = await api("/queue/process", { method: "POST" });
  toast(`Processed ${results.length} due job(s)`);
  await refreshAll();
}

function renderQueue() {
  $("#queueTable").innerHTML = state.queue.length
    ? `<table><thead><tr><th>Job</th><th>Status</th><th>Attempts</th><th>Run After</th><th>Error</th></tr></thead><tbody>
      ${state.queue
        .map(
          (job) => `<tr>
            <td>${job.id}</td>
            <td><span class="status ${job.status}">${job.status}</span></td>
            <td>${job.attempts}/${job.max_attempts}</td>
            <td>${formatDate(job.run_after)}</td>
            <td>${escapeHtml(job.last_error || "")}</td>
          </tr>`
        )
        .join("")}</tbody></table>`
    : `<div class="list-item">Queue is empty.</div>`;
}

function renderRuns() {
  renderRunsTable("#runsTable", state.runs);
}

function renderRunsTable(selector, runs) {
  $(selector).innerHTML = runs.length
    ? `<table><thead><tr><th>Workflow</th><th>Lead</th><th>Status</th><th>Attempts</th><th>Duration</th><th>Started</th></tr></thead><tbody>
      ${runs
        .map(
          (run) => `<tr>
            <td>${escapeHtml(run.workflow_name || "Scheduled follow-up")}</td>
            <td>${escapeHtml(run.lead_name || "")}</td>
            <td><span class="status ${run.status}">${run.status}</span></td>
            <td>${run.attempts}</td>
            <td>${run.duration_ms || 0} ms</td>
            <td>${formatDate(run.started_at)}</td>
          </tr>`
        )
        .join("")}</tbody></table>`
    : `<div class="list-item">No workflow runs yet.</div>`;
}

function renderAudit() {
  $("#triggerHistory").innerHTML = state.triggers.length
    ? state.triggers
        .slice(0, 8)
        .map((trigger) => `<article class="list-item"><strong>${trigger.trigger_type}</strong><small>${trigger.matched_workflows} workflow(s) matched - ${formatDate(trigger.created_at)}</small></article>`)
        .join("")
    : `<div class="list-item">No triggers yet.</div>`;

  $("#auditLog").innerHTML = state.audit.length
    ? state.audit
        .slice(0, 40)
        .map((log) => `<article class="list-item"><strong>${escapeHtml(log.event)}</strong><span>${escapeHtml(log.message)}</span><br /><small>${formatDate(log.created_at)}</small></article>`)
        .join("")
    : `<div class="list-item">No audit entries yet.</div>`;
}

function formatDate(value) {
  if (!value) return "";
  return new Date(value).toLocaleString();
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

boot();

