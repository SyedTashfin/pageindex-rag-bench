const root = document.querySelector(".demo");
const tabs = Array.from(root.querySelectorAll("[role=tab]"));
function activate(stage, focus = false) {
  for (const tab of tabs) {
    const active = tab.dataset.stage === stage;
    tab.setAttribute("aria-selected", String(active));
    tab.tabIndex = active ? 0 : -1;
    document.getElementById(tab.getAttribute("aria-controls")).hidden = !active;
    if (active && focus) tab.focus();
  }
}
tabs.forEach((tab, index) => {
  tab.addEventListener("click", () => activate(tab.dataset.stage));
  tab.addEventListener("keydown", (event) => {
    const next = {
      ArrowRight: (index + 1) % tabs.length,
      ArrowLeft: (index + tabs.length - 1) % tabs.length,
      Home: 0,
      End: tabs.length - 1
    }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    activate(tabs[next].dataset.stage, true);
  });
});

const put = (selector, value) => document.querySelector(selector).textContent = value;
function node(tag, className, value) {
  const element = document.createElement(tag);
  element.className = className;
  element.textContent = value;
  return element;
}

async function loadStudy() {
  const response = await fetch("../evidence-v1.json", {cache: "force-cache"});
  if (!response.ok) throw new Error("Recorded bundle unavailable");
  const data = await response.json();
  if (data.schema_version !== 1) throw new Error("Unknown evidence format");
  const question = data.questions.find(q => q.id === "Q02");
  const observation = id => data.observations.find(o => o.question_id === question.id && o.group_id === id);
  const original = observation("pageindex-0.8.13");
  const handoff = observation("pageindex-handoff-0.8.13");
  const source = data.pages.find(page => page.number === question.evidence_pages[0]);
  const normalized = source.text.replace(/\s+/g, " ");
  const excerpt = normalized.match(/If a P1 is not acknowledged.*?secondary on-call engineer\./)?.[0];
  if (!excerpt || !original || !handoff) throw new Error("Orchid-9 recorded example unavailable");
  put("[data-question]", question.question);
  put("[data-handoff-answer]", handoff.response === "7" ? question.reference : handoff.response);
  put("[data-original-time]", `${original.elapsed_s.toFixed(2)} s · agent loop`);
  put("[data-handoff-time]", `${handoff.elapsed_s.toFixed(2)} s · synthesis only`);
  put("[data-call-count]", `${original.tool_events.length} calls`);
  put("[data-reference]", question.reference);
  const traceList = document.querySelector("[data-trace-list]");
  traceList.replaceChildren(...original.tool_events.map(event => {
    const item = document.createElement("li");
    if (event.returned_pages.includes(source.number)) item.className = "trace-hit";
    const detail = event.is_error ? "Error" : event.returned_pages.length
      ? `p. ${event.returned_pages.join(", ")}` : "OK";
    item.append(node("span", "trace-number", String(event.index).padStart(2, "0")),
      node("code", "trace-tool", event.name), node("span", "trace-detail", detail));
    return item;
  }));
  const paragraph = document.querySelector("[data-excerpt]");
  const parts = excerpt.split("seven minutes");
  if (parts.length !== 2) throw new Error("Expected source excerpt unavailable");
  paragraph.replaceChildren(document.createTextNode(parts[0]), node("mark", "", "seven minutes"), document.createTextNode(parts[1]));
  put("[data-total]", data.observations.length);
  const groups = {agent:"pageindex-0.8.13", handoff:"pageindex-handoff-0.8.13", baseline:"pgvector-0.8.13"};
  for (const [label,id] of Object.entries(groups)) {
    const stats = data.groups.find(g => g.id === id).summary;
    put(`[data-result="${label}"]`, `${stats.correct}/${stats.trials}`);
    document.querySelector(`[data-bar="${label}"]`).style.width = `${100*stats.correct/stats.trials}%`;
  }
  root.dataset.loaded = "true";
}
loadStudy().catch(() => { root.querySelector(".load-error").hidden = false; });
