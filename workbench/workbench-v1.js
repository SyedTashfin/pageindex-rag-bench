const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const node = (tag, cls, text) => {
  const element = document.createElement(tag);
  if (cls) element.className = cls;
  if (text !== undefined && text !== null) element.textContent = String(text);
  return element;
};
const add = (parent, ...children) => { parent.append(...children.filter(Boolean)); return parent; };
const clear = parent => parent.replaceChildren();
const button = (text, cls, fn) => {
  const b = node("button", cls, text); b.type = "button"; b.addEventListener("click", fn); return b;
};
const link = (text, url, cls = "") => {
  const a = node("a", cls, text); a.href = url; a.target = "_blank"; a.rel = "noopener noreferrer"; return a;
};
const sourceRoot = "https://github.com/SyedTashfin/pageindex-rag-bench/blob/e04c48cd7e7085359081f61488e9b59712e882dc/";
const newSourceRoot = "https://github.com/SyedTashfin/pageindex-rag-bench/blob/be2a835ca943e195a3c5a268128d60a974ef81b6/";
const shapeLabels = {
  substantive: "Final answer", turn_budget: "Turn limit reached", tool_envelope: "Tool output, not an answer",
  tool_error_envelope: "Tool error output", empty_envelope: "Empty output", unavailable: "Unavailable", error: "Run error",
};
const judgeLabels = {
  correct_factual: "Correct answer", correct_abstention: "Correct abstention", wrong_factual: "Incorrect answer",
  ambiguous_abstention: "Ambiguous abstention", turn_budget: "No final answer", tool_envelope: "Tool output only",
  tool_error_envelope: "Tool error output", empty_envelope: "Empty output",
};
const mobile = () => matchMedia("(max-width:900px)").matches;
const state = { question: "Q02", left: "pageindex-handoff-0.8.13", right: "pageindex-0.8.13", inspect: "right", tab: "overview", page: null, filter: "all", search: "", pane: "compare" };
let data;
function group(id) { return data.groups.find(g => g.id === id); }
function question() { return data.questions.find(q => q.id === state.question); }
function observation(groupId, qid = state.question) { return data.observations.find(o => o.group_id === groupId && o.question_id === qid); }
function oracle() { return observation("pageindex-oracle-0.8.13"); }
function handoff() { return observation("pageindex-handoff-0.8.13"); }
const goldState = (o,g) => o.gold_page_hit===null?"Not applicable":o.gold_page_hit?(g.mode==="oracle"?"Supplied":g.mode==="handoff"?"Inherited":"Encountered"):"Not encountered";
const sourceHref = path => (path.includes("/diagnosis/")?newSourceRoot:sourceRoot)+path;
function groupLabel(g) {
  if (!g) return "Unavailable";
  if (g.mode === "oracle") return "Known-page control";
  if (g.mode === "handoff") return "Bounded handoff";
  return g.system === "pgvector" ? "pgvector baseline" : "PageIndex agent";
}
function groupVersion(g) {
  if (!g) return "—";
  return g.system === "pgvector" ? `Stack ${g.version}` : g.mode==="handoff" ? `pages from SDK ${g.version}` : `SDK ${g.version}`;
}
function groupOption(g) { return `${groupLabel(g)} · ${groupVersion(g)}`; }
function optionLabel(g){return mobile()?`${groupLabel(g)} · ${g.mode==="handoff"?"from ":""}${g.version}`:groupOption(g);}
function inspected() {
  const id = state.inspect === "oracle" ? "pageindex-oracle-0.8.13" : state.inspect === "handoff" ? "pageindex-handoff-0.8.13" : state[state.inspect];
  return { g: group(id), o: observation(id) };
}
function verdict(o) { return !o ? "Not recorded" : judgeLabels[o.adjudication] || o.adjudication.replaceAll("_", " "); }
function statusClass(o) { return !o ? "warn" : o.correct ? "good" : "bad"; }
function seconds(num) { return typeof num === "number" && Number.isFinite(num) ? `${num.toFixed(2)} s` : "Not recorded"; }
function timed(o,g){if(!o||o.elapsed_s===null)return "Not recorded";return `${seconds(o.elapsed_s)} · ${g.mode==="handoff"?"synthesis only":g.mode==="oracle"?"known page + synthesis":g.system==="pageindex"?"agent loop":"recorded run"}`;}
function pageList(pages) { return pages?.length ? pages.map(n => `p.${n}`).join(", ") : "None recorded"; }
function ann(text) { $("#announcement").textContent = text; }
function fact(label, value) { return add(node("div", "fact-row"), node("span", "", label), node("b", "", value)); }
function status(o) { return add(node("div", `verdict ${statusClass(o)}`), node("span",`status-dot ${statusClass(o)}`), node("span","",verdict(o))); }
function selectedTab() {
  $$("[data-tab]").forEach(b=>b.setAttribute("aria-pressed", String(b.dataset.tab===state.tab)));
}
function mobilePane(pane) {
  if(pane==="return") pane=state.tab==="overview"?"compare":"inspector";
  if(pane==="compare" && state.tab!=="overview"){state.tab="overview";renderInspector();}
  if(pane==="inspector" && state.tab==="overview"){state.tab="evidence";renderInspector();}
  const returnFocus=document.activeElement?.dataset.paneButton==="return";
  state.pane = pane;
  $(".workbench").dataset.mobilePane = pane;
  if(mobile()){if(pane==="queue") $("#queue-heading")?.focus({preventScroll:true});
    else if(returnFocus) $("[data-pane-button=queue]")?.focus({preventScroll:true});}
}
function selectQuestion(id, goToComparison = false) {
  state.question = id; state.page=null;state.tab="overview";
  if (state.inspect === "oracle" && !oracle()) state.inspect="right";
  render();
  $(".review").scrollTop=0; $(".activity").scrollTop=0;
  if (goToComparison) {
    mobilePane("compare");
    if (mobile()) $(".question-head h1")?.focus();
    else $("[data-question='"+id+"']")?.focus();
  }
  ann(`Selected ${id}: ${question().question}`);
}
function queue() {
  const all = data.questions;
  const query = state.search.trim().toLowerCase();
  const shown = all.filter(q => {
    const o=observation(state.right,q.id);
    return (!query || `${q.id} ${q.question}`.toLowerCase().includes(query))
      && (state.filter==="all" || (state.filter==="correct" ? o?.correct===true : o?.correct===false));
  });
  $("#queue-count").textContent = String(all.length);
  $("#queue-meta").textContent = `${shown.length} of ${all.length} questions`;
  $$("[data-filter]").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.filter===state.filter)));
  const list=$("#question-list"); clear(list);
  if(!shown.length) add(list,node("p","loading","No matching questions."));
  for(const q of shown) {
    const o=observation(state.right,q.id);
    const b=button("", "question-row",()=>selectQuestion(q.id,true));
    b.setAttribute("aria-current",String(q.id===state.question));
    b.setAttribute("aria-label",`${q.id}: ${q.question} · ${verdict(o)}`);
    b.dataset.question=q.id;
    add(b,node("span",`status-dot ${statusClass(o)}`),add(node("span"),node("span","q-code",q.id),node("span","q-title",q.question)));
    list.append(b);
  }
  const i=all.findIndex(q=>q.id===state.question);
  $("#prev-question").disabled=i<=0; $("#next-question").disabled=i>=all.length-1;
}
function finding(q, right) {
  const g=group(state.right);
  let title = "Inspect the recorded outcome.", detail = "Compare the answer and evidence to see where the recorded run diverged from the reference.";
  if (!right) { title="No observation for this selection."; detail="This configuration was not run for the selected question. Choose another recorded configuration."; }
  else if(state.left==="pageindex-handoff-0.8.13" && state.right==="pageindex-0.8.13" && right.gold_page_hit===true && right.correct===false && right.answer_shape!=="substantive" && handoff()?.correct){
    title="It found the right page but never answered.";
    detail=`One separate synthesis call used the same returned text and produced the correct answer. This is a post-hoc comparison, not a causal result.`;
  }
  else if(g.mode==="handoff"){
    title=right.correct?"Bounded handoff produced a correct answer.":"Bounded handoff did not produce an accepted answer.";
    detail="This separate post-hoc trial passed only the original agent’s returned text to one synthesis call. No new retrieval. The measured result does not establish a causal or general improvement.";
  }else if(g.mode==="oracle"){
    title=right.correct?"Known-page control produced a correct answer.":"Known-page control was not accepted.";
    detail="The annotated page was supplied directly. This checks answering with known evidence, not the agent’s autonomous retrieval.";
  }
  else if (right.gold_page_hit===true && right.correct===false && right.answer_shape!=="substantive") {
    title="Annotated page encountered. No final answer.";
    detail="The relevant page was returned, but the run did not deliver a substantive answer. Inspect the trace and compare the known-page control; a page hit is not proof of grounding.";
  } else if (right.correct === true) {
    title=q.answerable?"Answer matches the strict reference.":"Correct abstention.";
    detail=q.answerable?"The existing manual rubric marked this answer correct. Inspect the evidence; this is not a claim of grounded reasoning.":"No gold page is annotated for this question. The existing rubric accepted the recorded abstention.";
  } else if (right.gold_page_hit===false) {
    title="Annotated page not encountered.";
    detail="The recorded pages do not include the gold page. This flags a retrieval problem to inspect; it does not prove a single cause.";
  } else if (!q.answerable) {
    title="Unanswerable question. Compare abstention.";
    detail="The fixture contains no annotated answer. The strict rubric distinguishes a clear abstention from a wrong or incomplete output.";
  } else if (right.answer_shape==="substantive") {
    title="Final answer does not match the reference.";
    detail="A substantive output was recorded but the manual rubric marked it incorrect. Inspect the source and answer rather than treating availability as correctness.";
  }
  return add(node("section","finding"),add(node("div"),node("h2","",title),node("p","",detail)));
}
function groupSelect(side) {
  const select=node("select","answer-select");
  select.setAttribute("aria-label",side==="left"?"Reference comparison configuration":"Investigated configuration");
  select.dataset.groupSelect=side;
  for(const g of data.groups){const option=node("option","",optionLabel(g));option.value=g.id;option.selected=g.id===state[side];select.append(option);}
  select.addEventListener("change",()=>{state[side]=select.value;state.inspect=side;state.page=null;render();$("[data-group-select='"+side+"']").focus();ann(`Selected ${groupOption(group(state[side]))}`);});
  return select;
}
function textOutput(o) {
  if (!o) return node("p","answer-empty","No recorded observation for this question and configuration.");
  if (o.response===null || o.response===undefined || o.response==="") return node("p","answer-empty",o.error || "No final answer was recorded.");
  const output=typeof o.response==="string"?o.response:JSON.stringify(o.response,null,2);
  if (o.answer_shape!=="substantive") return node("pre","answer-output is-raw",output);
  return node("p","answer-output",output);
}
function openInspector(mode,g) {
  state.inspect=mode;state.page=null;state.tab="evidence";renderComparison();renderInspector();renderActivity();
  $(".review").scrollTop=0;mobilePane("inspector");
  $("[data-tab=evidence]")?.focus();
  ann(`Inspecting ${groupOption(g)}`);
}
function compactAnswer(o){
  if(!o)return "No recorded observation";
  if(o.response===null||o.response===undefined||o.response==="")return shapeLabels[o.answer_shape]||"No final output";
  if(o.answer_shape!=="substantive")return shapeLabels[o.answer_shape]||"Non-answer output";
  const output=typeof o.response==="string"?o.response:JSON.stringify(o.response);
  return output.length>125?output.slice(0,122)+"…":output;
}
function panel(side) {
  const g=group(state[side]), o=observation(state[side]), current=state.inspect===side;
  const box=node("article",`answer-panel${current?" is-inspected":""}`);
  const head=add(node("div","answer-head"),node("span","comparison-label",side==="left"?"A":"B"),groupSelect(side));
  const body=node("div","answer-body");
  const verdictRow=add(node("div","verdict-row"),status(o),node("span","mobile-only compact-time",timed(o,g)));
  const details=add(node("div","run-details"),add(node("div","answer-meta"),node("span","",timed(o,g)),node("span","",o?shapeLabels[o.answer_shape]||o.answer_shape.replaceAll("_"," "):"No record"),node("span","attempt-count",o?"1 recorded attempt":"No attempt")),textOutput(o));
  details.id="run-details-"+side;
  if(o){
    const gold = goldState(o,g);
    add(details,add(node("div","fact-lines"),fact(g.mode==="handoff"?"Inherited pages":g.mode==="oracle"?"Supplied pages":"Recorded pages",pageList(o.retrieved_pages)),fact("Gold page",gold),fact("Recorded tool calls",String(o.tool_events.length))));
  }
  const preview=node("p","mobile-only compact-answer",compactAnswer(o));
  if(o?.answer_shape!=="substantive")preview.classList.add("compact-nonanswer");
  add(body,verdictRow,preview,details);
  const inspect=button("", "inspect-button",()=>openInspector(side,g));
  inspect.setAttribute("aria-pressed",String(current)); inspect.dataset.inspect=side;
  add(inspect,node("span","desktop-inspect-label",current?"Inspecting evidence":"Inspect evidence"),
    node("span","mobile-only","Evidence"),node("span","inspect-arrow","→"));
  const toggle=button("Run details","mobile-only run-toggle",()=>{
    const expanded=box.classList.toggle("expanded");
    toggle.setAttribute("aria-expanded",String(expanded));
    toggle.textContent=expanded?"Hide details":"Run details";
  });
  toggle.setAttribute("aria-expanded","false");toggle.setAttribute("aria-controls",details.id);
  toggle.dataset.details=side;
  return add(box,head,body,add(node("div","answer-actions"),inspect,toggle));
}
function renderComparison() {
  const q=question(), right=observation(state.right), container=$("#comparison");clear(container);
  $("#question-breadcrumb").textContent=`${q.id} · ${q.answerable?"Factual":"Unanswerable"}`;
  const reference=add(node("div","reference"),node("span","reference-label","Expected answer"),node("b","",q.reference??"No answer in the fixture"),node("span","desktop-reference",q.evidence_pages.length?`· ${pageList(q.evidence_pages)}`:"· Abstention expected"));
  if(q.evidence_pages.length){
    const source=button(`Source · ${pageList(q.evidence_pages)} ›`,"mobile-only reference-source",()=>openInspector("right",group(state.right)));
    add(reference,source);
  }
  const header=add(node("header","question-head"),add(node("div","question-label"),node("span","q-code",q.id),node("span","",q.answerable?"Factual question":"Unanswerable question")),node("h1","",q.question),reference);
  $("h1",header).tabIndex=-1;
  add(container,header,finding(q,right),add(node("div","compare-section-title"),node("h2","","Recorded answers"),node("span","",state.left==="pageindex-handoff-0.8.13"||state.right==="pageindex-handoff-0.8.13"?"Post-hoc comparison":"Manual adjudication")),add(node("div","answers-grid"),panel("left"),panel("right")));
  const control=oracle();
  if(control){
    const card=add(node("section","control"),node("span","control-mark","◎"),add(node("div","control-content"),node("h3","","Known-page control"),node("p","",`Gold page supplied directly to the same local model; answer: ${typeof control.response==="string"?control.response:JSON.stringify(control.response)}.`),node("p","control-answer",`${verdict(control)} · ${timed(control,group(control.group_id))} · ${pageList(control.retrieved_pages)}`)));
    const b=button("Inspect control","",()=>openInspector("oracle", group("pageindex-oracle-0.8.13")));b.setAttribute("aria-pressed",String(state.inspect==="oracle"));b.dataset.inspect="oracle";add(card,b);add(container,card);
  }else{
    add(container,add(node("section","control"),node("span","control-mark","◎"),add(node("div","control-content"),node("h3","","Known-page control"),node("p","","Not run for the two unanswerable questions; there is no gold page to supply."))));
  }
  const intervention=handoff();
  if(intervention && state.left!=="pageindex-handoff-0.8.13" && state.right!=="pageindex-handoff-0.8.13"){
    const summary=node("div","control-content");
    add(summary,node("h3","","Post-hoc bounded handoff"),node("p","","One synthesis call using only the newer agent’s returned page text; no new retrieval. Separate measured trial."),node("p",intervention.correct?"control-answer":"",`${verdict(intervention)} · answer: ${intervention.response??"No final output"} · ${timed(intervention,group(intervention.group_id))}`));
    const b=button("Inspect handoff","",()=>openInspector("handoff", group("pageindex-handoff-0.8.13")));
    b.setAttribute("aria-pressed",String(state.inspect==="handoff"));b.dataset.inspect="handoff";
    add(container,add(node("section","control"),node("span","control-mark","↳"),summary,b));
  }
  const comparison=data.comparisons.find(c=>c.question_id===q.id);
  if(comparison?.changes?.length){
    const ul=node("ul");comparison.changes.forEach(change=>ul.append(node("li","",change)));
    add(container,add(node("section","version-changes"),node("h3","","PageIndex 0.2.10 → 0.8.13"),ul));
  }
}
function recordSource(o) {
  const wrap=node("div","inspector-section");
  add(wrap,node("h3","","Provenance"),link("Original run JSON ↗",sourceHref(o.source.path),"metadata-link"),node("p","record-path",o.source.path),node("p","record-path",`SHA-256 ${o.source.sha256}`),
    link("Manual adjudication ↗",sourceHref(o.judgment_source.path),"metadata-link"),node("p","record-path",o.judgment_source.path),node("p","record-path",`SHA-256 ${o.judgment_source.sha256}`));
  return wrap;
}
function evidence(o,g) {
  const frag=document.createDocumentFragment(),q=question();
  const gold = goldState(o,g);
  add(frag,add(node("section","inspector-section retrieval-record"),node("h3","",g.mode==="handoff"?"Inherited evidence":"Retrieval record"),add(node("div","inspector-facts"),fact("Gold page",pageList(q.evidence_pages)),fact(g.mode==="handoff"?"Inherited pages":g.mode==="oracle"?"Supplied pages":"Recorded pages",pageList(o.retrieved_pages)),fact("Gold-page result",gold),fact("Final output",shapeLabels[o.answer_shape]||o.answer_shape.replaceAll("_"," ")))));
  const section=add(node("section","inspector-section document-pages"),node("h3","","Document pages"));
  const grid=node("div","page-list");
  const pageNumber=state.page??q.evidence_pages[0]??o.retrieved_pages[0]??1;
  for(const page of data.pages){
    const isGold=q.evidence_pages.includes(page.number), retrieved=o.retrieved_pages.includes(page.number);
    const b=button(String(page.number),`page-button${isGold?" gold":""}${retrieved?" retrieved":""}`,()=>{state.page=page.number;renderInspector();$("[data-page-number='"+page.number+"']").focus();});
    b.dataset.pageNumber=page.number;b.setAttribute("aria-pressed",String(page.number===pageNumber));b.setAttribute("aria-label",`Page ${page.number}${isGold?", annotated gold page":""}${retrieved?", recorded page":""}`);grid.append(b);
  }
  const page=data.pages.find(p=>p.number===pageNumber);
  add(section,grid,node("p","page-legend","Outline = reference · shade = recorded page"));
  if(page){
    const label=q.evidence_pages.includes(page.number)?"Gold page":o.retrieved_pages.includes(page.number)?"Recorded page":"Other source page";
    const documentBox=add(node("article","page-document"),add(node("header"),node("h4","",`Page ${page.number}`),node("span","",label)));
    const lines=page.text.split("\n"), title=lines.shift();
    const pageText=node("p","page-text");
    const text=lines.filter(x=>x&&!/^Fictional benchmark fixture|^\d+$/.test(x)).join(" ");
    const needle=q.id==="Q02"?"seven minutes":q.reference;
    const idx=typeof needle==="string"&&needle.length?text.toLowerCase().indexOf(needle.toLowerCase()):-1;
    if(idx>=0&&isNaN(Number(needle)))pageText.append(document.createTextNode(text.slice(0,idx)),node("mark","",text.slice(idx,idx+needle.length)),document.createTextNode(text.slice(idx+needle.length)));
    else pageText.textContent=text;
    add(documentBox,node("h5","page-text-title",title),pageText,node("p","page-note","Original page text from the known-page control. This is the source reference, not necessarily every passage from the selected run."));
    add(section,documentBox);
  }
  add(frag,section);
  if(o.preflight){
    add(frag,add(node("section","inspector-section"),node("h3","","Structural preflight (post-hoc)"),node("p","",o.preflight.message),node("p","page-note","This policy was evaluated separately; it does not change the measured answer or score.")));
  }
  if(o.retrieval_sources?.length){
    const sec=add(node("section","inspector-section"),node("h3","","Retrieved chunks"));
    for(const chunk of o.retrieval_sources){
      add(sec,add(node("details","trace-event"),node("summary","",`Page ${chunk.page} · similarity ${chunk.similarity}`),node("pre","",chunk.preview)));
    }
    add(frag,sec);
  }
  const flagSection=add(node("section","inspector-section"),node("h3","","Diagnostic flags"));
  if(o.flags.length)for(const flag of o.flags)add(flagSection,node("p","flag-text",flag.message));
  else add(flagSection,node("p","","No rule-based flag in this record."));
  add(frag,flagSection);
  return frag;
}
function trace(o) {
  const section=add(node("section","inspector-section"),node("h3","","Recorded tool events"),node("p","",o.tool_events.length?`${o.tool_events.length} recorded calls in order. Expand any call for its original arguments and output.`:"No tool-call events were recorded for this configuration. Inspect the retrieved chunks under Evidence."));
  for(const event of o.tool_events){
    const details=node("details","trace-event");const summary=add(node("summary"),node("span","trace-index",String(event.index).padStart(2,"0")),node("span","",event.name),node("span","trace-pages",event.is_error?"Error":event.returned_pages?.length?pageList(event.returned_pages):"OK"));
    add(details,summary,node("p","","Arguments"),node("pre","",JSON.stringify(event.arguments,null,2)),node("p","","Raw tool output"),node("pre","",JSON.stringify(event.output,null,2)));
    section.append(details);
  }
  return section;
}
function raw(o,g) {
  const section=add(node("section","inspector-section"),node("h3","","Recorded output"),node("p","",`Raw status: ${o.raw_status} · Adjudication: ${o.adjudication}`),node("pre","",JSON.stringify({response:o.response,error:o.error,answer_shape:o.answer_shape,elapsed_s:o.elapsed_s,correct:o.correct},null,2)));
  if(o.judgment_reason)add(section,node("p","",o.judgment_reason));
  add(section,recordSource(o));
  if(o.source_agent)add(section,link("Original agent trace ↗",sourceHref(o.source_agent.path),"metadata-link"),node("p","record-path",`SHA-256 ${o.source_agent.sha256}`));
  if(g.requirements_source)add(section,link("Pinned environment requirements ↗",sourceHref(g.requirements_source.path),"metadata-link"));
  return section;
}
function renderInspector(){
  selectedTab();const overview=state.tab==="overview";
  $("#comparison").hidden=!overview;
  $("#inspector-content").hidden=overview;
  const {g,o}=inspected();$("#inspector-run").textContent=g?`${groupLabel(g)} · ${g.version}`:"No selection";$("#trace-count").textContent=o?`(${o.tool_events.length})`:"";
  const content=$("#inspector-content");content.dataset.view=state.tab;clear(content);
  if(overview)return;
  const runSelect=node("select","inspector-select");
  runSelect.id="mobile-inspector-select";
  runSelect.setAttribute("aria-label","Inspect recorded configuration");
  for(const [side,label] of [["left","A"],["right","B"],...(oracle()?[["oracle","Control"]]:[]),...(handoff()&&state.left!=="pageindex-handoff-0.8.13"&&state.right!=="pageindex-handoff-0.8.13"?[["handoff","Handoff"]]:[])]){
    const id=side==="oracle"?"pageindex-oracle-0.8.13":side==="handoff"?"pageindex-handoff-0.8.13":state[side];
    const option=node("option","",`${label} · ${optionLabel(group(id))}`);option.value=side;option.selected=state.inspect===side;runSelect.append(option);
  }
  runSelect.addEventListener("change",()=>{state.inspect=runSelect.value;state.page=null;renderInspector();$("#mobile-inspector-select")?.focus({preventScroll:true});});
  add(content,add(node("label","mobile-only inspector-selector"),node("span","","Inspect"),runSelect));
  if(!o){add(content,node("p","loading","This question was not run in the selected configuration."));return;}
  if(state.tab==="evidence")add(content,evidence(o,g));else if(state.tab==="trace")add(content,trace(o));else add(content,raw(o,g));
}
function study(){
  const section=$("#study-content");clear(section);
  add(section,node("p","",`${data.observations.length} recorded attempts on one fictional eight-page document. This workbench explains failure modes; it is not a general ranking of retrieval frameworks. The 40 standard trials, eight known-page controls and ten post-hoc handoff trials are distinct groups. No live inference, model provider, or credential is needed.`),node("h3","","Observed results"));
  const table=node("table","study-table");
  const columns=["Configuration","Trials","Correct","Gold-page hits","Final outputs","Median elapsed (scope)"];
  add(table,add(node("thead"),add(node("tr"),...columns.map(x=>{const cell=node("th","",x);cell.scope="col";return cell;}))));
  const tbody=node("tbody");
  for(const g of data.groups){const s=g.summary;add(tbody,add(node("tr"),...[`${groupLabel(g)} · ${groupVersion(g)}`,s.trials,`${s.correct}/${s.trials}`,`${s.gold_page_hits}/${s.gold_page_total}`,s.final_outputs,`${seconds(s.median_elapsed_s)} · ${g.mode==="handoff"?"synthesis only":g.mode==="oracle"?"known page + synthesis":g.system==="pageindex"?"agent loop":"recorded run"}`].map((x,i)=>{const cell=node("td","",x);cell.dataset.label=columns[i];return cell;})));}
  add(table,tbody);add(section,add(node("div","table-wrap"),table),node("p","","PageIndex version labels identify the package stack; the baseline labels do not claim a pgvector version. Handoff page hits are inherited, not new retrieval."),node("p","","On this synthetic fixture, the newer autonomous agent had 1/10 strict correct answers; the separate bounded handoff had 6/10 (6/8 factual, 0/2 explicit abstentions). These are observed results, not a causal or general accuracy claim."),node("h3","","Limits and reproducibility"));
  const ul=node("ul");data.limitations.forEach(x=>ul.append(node("li","",x)));add(section,ul,link("Read the experimental protocol and raw data ↗","https://github.com/SyedTashfin/pageindex-rag-bench/tree/main/experiments/orchid9"),node("h3","","Local full benchmark"),node("p","","The repository also includes the local inference application. The larger corpus has not been scored; this hosted workbench does not run the local API."));
}
function renderActivity(){
  const q=question(),o=observation(state.right),g=group(state.right);
  $("#activity-title").textContent="Source document";
  const content=$("#activity-content");clear(content);
  const selected = q.evidence_pages[0] ?? o?.retrieved_pages[0] ?? 1;
  add(content,add(node("div","source-title"),node("span","file-symbol","▤"),add(node("div"),node("strong","",q.doc_id),node("small","",`Page ${selected} of ${data.pages.length} · synthetic fixture`))));
  if(!q.evidence_pages.length){add(content,node("p","source-empty","No annotated answer page for this question."));}
  else {
    const text=data.pages.find(p=>p.number===selected)?.text;
    if(text){
      const page=node("article","source-paper");
      const lines=text.split("\n");
      add(page,node("p","paper-docname","ORCHID-9 • EXTRACTED PAGE TEXT"),node("h3","paper-title",lines.shift()));
      const body=lines.filter(x=>x && !/^Fictional benchmark fixture|^\d+$/.test(x)).join(" ");
      const paragraph=node("p","paper-text");
      const needle=q.id==="Q02"?"seven minutes":q.reference;
      const idx=typeof needle==="string"&&needle.length?body.toLowerCase().indexOf(needle.toLowerCase()):-1;
      if(idx>=0) paragraph.append(document.createTextNode(body.slice(0,idx)),node("mark","",body.slice(idx,idx+needle.length)),document.createTextNode(body.slice(idx+needle.length)));
      else paragraph.textContent=body;
      add(page,paragraph,node("div","paper-footer",`Synthetic benchmark reference · ${selected}`));
      add(content,page);
    }
  }
  const linkButton=button("Inspect all pages", "source-open",()=>openInspector("right",g));
  add(content,linkButton);
  const traceHead=add(node("div","side-section-title"),node("h3","","Agent trace"),node("span","",`${o?.tool_events.length??0} calls`));
  add(content,traceHead);
  if(o?.tool_events.length){
    const steps=node("div","activity-steps");
    for(const event of o.tool_events){
      const b=button("","activity-step",()=>{
        state.inspect="right";state.page=null;state.tab="trace";renderComparison();renderInspector();mobilePane("inspector");
        const detail=$$(".trace-event")?.[event.index-1];if(detail){detail.open=true;detail.scrollIntoView({block:"start"});$("summary",detail)?.focus();}
      });
      add(b,node("span","step-number",String(event.index).padStart(2,"0")),node("code","",event.name),node("span","step-result",event.is_error?"Error":event.returned_pages?.length?pageList(event.returned_pages):"OK"));steps.append(b);
    }
    add(content,steps);
  }else add(content,node("p","activity-footnote","No tool calls recorded for this configuration."));
  if(o) add(content,add(node("div","trace-end"),status(o),node("span","",seconds(o.elapsed_s))));
}
function render(){queue();renderComparison();renderInspector();renderActivity();}
async function initialize() {
  try {
    const response=await fetch("./evidence-v1.json",{cache:"no-cache"});if(!response.ok)throw Error(`Evidence file HTTP ${response.status}`);
    data=await response.json();if(data.schema_version!==1)throw Error("Unsupported evidence schema");
    $("#dataset-summary").textContent=`${data.dataset.page_count} pages · ${data.questions.length} questions · ${data.observations.length} trials`;
    $("#footer-summary").textContent=`${data.observations.length} recorded trials · No live inference`;
    $("#question-search").addEventListener("input",e=>{state.search=e.target.value;queue();});
    $$("[data-filter]").forEach(b=>b.addEventListener("click",()=>{state.filter=b.dataset.filter;queue();}));
    $$("[data-tab]").forEach(b=>b.addEventListener("click",()=>{state.tab=b.dataset.tab;renderInspector();$(".review").scrollTop=0;if(mobile()){state.pane=state.tab==="overview"?"compare":"inspector";$(".workbench").dataset.mobilePane=state.pane;}}));
    $$("[data-rail]").forEach(b=>b.addEventListener("click",()=>{
      if(b.dataset.rail==="study"){$("#show-study").click();return;}
      if(b.dataset.rail==="queue"){mobilePane("queue");$("#question-search").focus();return;}
      state.tab="overview";renderInspector();mobilePane("compare");$("[data-tab=overview]").focus();
    }));
    $$("[data-pane-button]").forEach(b=>b.addEventListener("click",()=>mobilePane(b.dataset.paneButton)));
    $("#prev-question").addEventListener("click",()=>{const i=data.questions.findIndex(q=>q.id===state.question);if(i>0)selectQuestion(data.questions[i-1].id);});
    $("#next-question").addEventListener("click",()=>{const i=data.questions.findIndex(q=>q.id===state.question);if(i<data.questions.length-1)selectQuestion(data.questions[i+1].id);});
    $("#show-study").addEventListener("click",()=>{study();$("#study-dialog").showModal();});$("#close-study").addEventListener("click",()=>$("#study-dialog").close());
    matchMedia("(max-width:900px)").addEventListener("change",()=>{render();});
    render();
  } catch(error) {
    $("#comparison").textContent=`Unable to read recorded evidence: ${error.message}. Open the source repository to inspect the raw study.`;
    $("#inspector-content").textContent="No evidence loaded.";
    $("#dataset-summary").textContent="Evidence unavailable.";
  }
}
initialize();
