const confirmDialog = document.getElementById("confirm");
const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

const CONFETTI_COLOURS = [
  "#0b57d0",
  "#d93025",
  "#f6b8b3",
  "#1e8e3e",
  "#f9ab00",
];
const CONFETTI_PIECES = 18;
const ONLY_PAGE_SIZE = 10;
const TICKED_KEY = "pepa-ticked";
const FOCUS_KEY = "pepa-focus-next";
const STEPS_KEY = "pepa-run-steps";
const PAGE_SIZE_KEY = "pepa-page-size";
const PAGE_IMAGE_SIZES = {
  "": "200px",
  medium: "340px",
  large: "520px",
};

const STEP_WORDS = {
  running: "running",
  ok: "done",
  failed: "failed",
  cancelled: "stopped",
  waiting: "waiting",
  skipped: "skipped",
  paused: "paused",
};
const THEME_NAMES = {
  system: "Theme: follows the system",
  light: "Theme: light",
  dark: "Theme: dark",
};
const ADDRESS_GROUPS = {
  computer: "On this computer",
};
const MENU_STEPS = {
  ArrowDown: 1,
  ArrowUp: -1,
  Home: "first",
  End: "last",
};
const openedMenu = {menu: null, anchor: null, pick: null};
const ITEM_PREFIX = "pepa-item: ";
const STEP_HEADING = "── ";
const KEPT_PREFIX = "pepa-kept:";
const CONTINUE_NOTE = "This run did not finish. Continue runs the steps left for the same items; finished work is skipped.";
const RUNS_POLL_MS = 2000;
const COST_DELAY_MS = 500;
const runsState = {rows: [], watching: false};
const ITEM_NAMES = {};

const AFTER_SEND = {
  run: showRun,
  stop: function () {},
  answer: clearAnswer,
};

document.addEventListener("submit", function (event) {
  const form = event.target;
  if (event.submitter && event.submitter.hasAttribute("data-paper-find")) {
    return;
  }
  const startsRun = form.classList.contains("run-form") && form.method === "post";
  if (startsRun && form.dataset.sent === "yes") {
    event.preventDefault();
    return;
  }
  const unticked = missingTick(form);
  if (unticked) {
    event.preventDefault();
    showMessage(`${unticked.dataset.needOne}: tick at least one.`);
    unticked.querySelector("input").focus();
    return;
  }
  if (form.dataset.estimateUrl && costUnknown(form) && form.dataset.confirmed !== "yes") {
    event.preventDefault();
    askWithoutEstimate(form);
    return;
  }
  if (costNotShown(form) && form.dataset.confirmed !== "yes") {
    event.preventDefault();
    askWithoutCost(form);
    return;
  }
  if (form.dataset.confirm && form.dataset.confirmed !== "yes") {
    event.preventDefault();
    askFirst(form);
    return;
  }
  form.dataset.confirmed = "";
  if (form.dataset.estimateUrl) {
    approveFreeSteps(form);
  }
  if (startsRun && !form.dataset.fetch) {
    form.dataset.sent = "yes";
  }
  if (form.dataset.busy) {
    const button = form.querySelector("button.filled");
    button.dataset.label = button.textContent;
    button.textContent = form.dataset.busy;
    button.disabled = true;
  }
  const oneRow = event.submitter && event.submitter.hasAttribute("formaction");
  if (form.hasAttribute("data-collect-ticked") && form.dataset.skipCollect !== "yes" && !oneRow) {
    const onPage = [];
    for (const box of form.querySelectorAll('input[name="name"]:checked')) {
      onPage.push(box.value);
    }
    for (const name of tickedNames()) {
      if (onPage.includes(name)) {
        continue;
      }
      const input = document.createElement("input");
      input.type = "hidden";
      input.name = "name";
      input.value = name;
      form.append(input);
    }
    ticked.clear();
    saveTicks();
  }
  if (form.dataset.fetch) {
    event.preventDefault();
    sendForm(form);
  }
  if (form.method === "get" && form.closest("[data-swap]")) {
    event.preventDefault();
    const address = new URL(form.action);
    address.search = new URLSearchParams(new FormData(form)).toString();
    swapTo(address.href, true);
  }
});

window.addEventListener("pageshow", function (event) {
  if (!event.persisted) {
    return;
  }
  for (const button of document.querySelectorAll("form[data-busy] button.filled")) {
    button.disabled = false;
    button.textContent = button.dataset.label || button.textContent;
  }
  for (const form of document.querySelectorAll("form.run-form")) {
    form.dataset.sent = "";
  }
});

document.addEventListener("click", function (event) {
  if (event.target.tagName === "DIALOG") {
    event.target.close();
    return;
  }
  const opener = event.target.closest("[data-open]");
  if (opener) {
    const dialog = document.getElementById(opener.dataset.open);
    if (opener.dataset.open === "add-to-list") {
      pickForList(opener);
    }
    const menu = opener.closest("details.row-menu");
    if (menu) {
      menu.open = false;
      menu.querySelector("summary").focus();
    }
    openDialog(dialog);
  }
  const closer = event.target.closest("[data-close]");
  if (closer) {
    closer.closest("dialog").close();
  }
  const runClose = event.target.closest("[data-run-close]");
  if (runClose) {
    closeRun(runClose.closest(".run"));
  }
  const runHide = event.target.closest("[data-run-hide]");
  if (runHide) {
    runHide.closest("dialog").close();
  }
  const dismiss = event.target.closest("[data-dismiss]");
  if (dismiss) {
    dismiss.closest(".snackbar").remove();
  }
});

function openDialog(dialog) {
  dialog.showModal();
  for (const line of dialog.querySelectorAll("[data-status-url]")) {
    loadStatus(line);
  }
}

document.addEventListener("change", function (event) {
  if (event.target.matches("[data-paper-list] [data-select-all]")) {
    for (const box of event.target.form.querySelectorAll('input[name="name"]')) {
      box.checked = event.target.checked;
      keepTick(box);
    }
    showTickMatching();
  } else if (event.target.matches('[data-paper-list] input[name="name"]')) {
    keepTick(event.target);
    showTickMatching();
  }
  if (event.target.matches("[data-submit-on-change]")) {
    const changed = event.target;
    const value = changed.matches("select") ? "" : changed.value;
    sessionStorage.setItem(FOCUS_KEY, JSON.stringify({path: window.location.pathname, name: changed.name, value: value}));
    changed.form.requestSubmit();
  }
  if (event.target.closest("[data-marker]")) {
    countMarks(event.target.closest("[data-marker]"));
  }
  if (event.target.matches("[data-copy]")) {
    copyOneByOne(event.target, Array.from(event.target.files));
  }
  if (event.target.matches("[data-file-chosen]")) {
    const shown = event.target.closest(".file-pick").querySelector("[data-file-name]");
    shown.textContent = event.target.files.length ? event.target.files[0].name : "No file chosen";
  }
});

const runDialog = document.getElementById("run-dialog");
if (runDialog && runDialog.querySelector("[data-estimate-url]")) {
  const form = runDialog.querySelector("form");
  document.querySelector("[data-process-all]").addEventListener("click", function () {
    restoreSteps(form);
    const count = ticked.size;
    form.querySelector("[data-which-ticked]").textContent = `Ticked (${count.toLocaleString()})`;
    form.querySelector('input[name="which"][value="ticked"]').disabled = count === 0;
    chooseItems(form, count ? "ticked" : "all");
  });
  form.querySelector("[data-only-pager]").addEventListener("click", function (event) {
    const button = event.target.closest("[data-only-step]");
    if (button) {
      showOnlyPage(form, Number(form.dataset.onlyPage || 0) + Number(button.dataset.onlyStep));
    }
  });
  form.addEventListener("change", function (event) {
    if (event.target.name === "which") {
      chooseItems(form, event.target.value);
      return;
    }
    if (event.target.name === "which_list") {
      chooseItems(form, "list");
      return;
    }
    if (event.target.name === "step") {
      saveSteps(form);
    }
    if (event.target.name === "step" || event.target.name === "source" || event.target.name.startsWith("again ") || event.target.name.startsWith("run_model|")) {
      loadEstimate(form);
      return;
    }
    showEstimates(form);
  });
}

function saveSteps(form) {
  const chosen = [];
  for (const box of form.querySelectorAll('input[name="step"]:checked')) {
    chosen.push(box.value);
  }
  try {
    localStorage.setItem(STEPS_KEY, JSON.stringify(chosen));
  } catch (error) {
    return;
  }
}

function restoreSteps(form) {
  let chosen = null;
  try {
    chosen = JSON.parse(localStorage.getItem(STEPS_KEY));
  } catch (error) {
    return;
  }
  if (!Array.isArray(chosen)) {
    return;
  }
  for (const box of form.querySelectorAll('input[name="step"]')) {
    if (!box.disabled) {
      box.checked = chosen.includes(box.value);
    }
  }
}

const ticked = new Set(savedTicks());

function savedTicks() {
  try {
    return JSON.parse(sessionStorage.getItem(TICKED_KEY) || "[]");
  } catch (error) {
    return [];
  }
}

function saveTicks() {
  try {
    sessionStorage.setItem(TICKED_KEY, JSON.stringify(Array.from(ticked)));
  } catch (error) {
    return;
  }
}

function keepTick(box) {
  if (box.checked) {
    ticked.add(box.value);
  } else {
    ticked.delete(box.value);
  }
  saveTicks();
}

function clearTicks() {
  ticked.clear();
  saveTicks();
  for (const box of document.querySelectorAll('[data-paper-list] input[name="name"], [data-select-all]')) {
    box.checked = false;
  }
  showTickMatching();
  showTicked();
}

function showTickMatching() {
  const button = document.querySelector("[data-tick-matching]");
  if (!button) {
    return;
  }
  const total = Number(button.dataset.total);
  const boxes = document.querySelectorAll('[data-paper-list] input[name="name"]');
  const pageTicked = boxes.length > 0 && document.querySelectorAll('[data-paper-list] input[name="name"]:checked').length === boxes.length;
  const offPage = ticked.size - document.querySelectorAll('[data-paper-list] input[name="name"]:checked').length;
  const untick = offPage > 0 || (pageTicked && ticked.size >= total);
  button.hidden = !untick && (!pageTicked || total <= boxes.length);
  button.dataset.untick = untick ? "yes" : "";
  button.textContent = untick ? `Untick all ${ticked.size.toLocaleString()}` : `Tick all ${total.toLocaleString()} that match`;
}

document.addEventListener("click", async function (event) {
  const button = event.target.closest("[data-tick-matching]");
  if (!button) {
    return;
  }
  if (button.dataset.untick) {
    clearTicks();
    return;
  }
  let names;
  try {
    const response = await fetch(button.dataset.url);
    names = (await response.json()).names;
  } catch (error) {
    showMessage("The console did not answer, so nothing was ticked. Reload the page and try again.");
    return;
  }
  for (const name of names) {
    ticked.add(name);
  }
  saveTicks();
  showTickMatching();
  showTicked();
});

function tickedNames() {
  return Array.from(ticked);
}

function showTicked() {
  const count = ticked.size;
  const note = document.querySelector("[data-ticked-count]");
  if (!note) {
    return;
  }
  const onPage = document.querySelectorAll('[data-paper-list] input[name="name"]:checked').length;
  note.textContent = count > onPage ? `${count.toLocaleString()} ticked, ${(count - onPage).toLocaleString()} on other pages` : `${count.toLocaleString()} ticked`;
  const removeForm = document.getElementById("remove-copies");
  if (removeForm) {
    removeForm.dataset.confirm = count === 1 ? "Remove this PDF copy?" : `Remove ${count} PDF copies?`;
  }
  for (const button of document.querySelectorAll("[data-paper-list] .bulk-bar button:not([data-needs-ticks])")) {
    button.disabled = count === 0;
  }
  const skip = document.querySelector(".bulk-menu");
  if (skip) {
    skip.open = false;
    skip.toggleAttribute("data-off", count === 0);
    skip.querySelector("summary").setAttribute("aria-disabled", count === 0 ? "true" : "false");
  }
  document.querySelector("[data-process-label]").textContent = count ? `Process ${count} ticked` : "Process items";
  showSelection(document.querySelector("[data-paper-list]"));
}

document.addEventListener("change", function (event) {
  if (event.target.closest("[data-paper-list]")) {
    showTicked();
  }
});

function restoreTicks() {
  const paperList = document.querySelector("[data-paper-list]");
  if (!paperList) {
    return;
  }
  const boxes = paperList.querySelectorAll('input[name="name"]');
  for (const box of boxes) {
    box.checked = ticked.has(box.value);
  }
  const onPage = paperList.querySelectorAll('input[name="name"]:checked').length;
  paperList.querySelector("[data-select-all]").checked = boxes.length > 0 && onPage === boxes.length;
  showTickMatching();
  showTicked();
}

restoreTicks();

let newNames = [];

async function listNames(form) {
  const list = form.querySelector("[data-which-list]").value;
  const address = form.querySelector("[data-which-url]").dataset.whichUrl;
  try {
    const reply = await fetch(`${address}?list=${encodeURIComponent(list)}`);
    return {list: list, names: (await reply.json()).names};
  } catch (error) {
    return {list: list, names: null};
  }
}

async function chooseItems(form, which) {
  const error = form.querySelector("[data-which-error]");
  error.hidden = true;
  showRunAllowed(form);
  form.querySelector(`input[name="which"][value="${which}"]`).checked = true;
  let names = [];
  if (which === "ticked") {
    names = tickedNames();
  } else if (which === "new") {
    names = newNames;
  } else if (which === "list") {
    const found = await listNames(form);
    if (!found.names || found.names.length === 0) {
      error.textContent = found.names ? `No item in the list ${found.list} is in the Library.` : "The console did not answer, so the list could not be read. Try again.";
      error.hidden = false;
      showRunAllowed(form);
      setOnly(form, []);
      return;
    }
    names = found.names;
  }
  setOnly(form, names);
  loadEstimate(form);
}

function setOnly(form, names) {
  const holder = form.querySelector("[data-only-names]");
  holder.replaceChildren();
  for (const name of names) {
    const input = document.createElement("input");
    input.type = "hidden";
    input.name = "only";
    input.value = name;
    holder.append(input);
  }
  form.querySelector("[data-only-line]").hidden = names.length === 0;
  form.querySelector("[data-only-count]").textContent = names.length === 1 ? "See the item" : `See the ${names.length.toLocaleString()} items`;
  form.querySelector(".only-list").open = false;
  showOnlyPage(form, 0);
}

function showOnlyPage(form, page) {
  const names = [];
  for (const input of form.querySelectorAll('[data-only-names] input[name="only"]')) {
    names.push(input.value);
  }
  const last = Math.max(0, Math.ceil(names.length / ONLY_PAGE_SIZE) - 1);
  const shown = Math.min(Math.max(page, 0), last);
  const start = shown * ONLY_PAGE_SIZE;
  const list = form.querySelector("[data-only-page]");
  list.replaceChildren();
  list.start = start + 1;
  for (const name of names.slice(start, start + ONLY_PAGE_SIZE)) {
    const item = document.createElement("li");
    item.textContent = name;
    list.append(item);
  }
  form.dataset.onlyPage = String(shown);
  form.querySelector("[data-only-pager]").hidden = names.length <= ONLY_PAGE_SIZE;
  form.querySelector("[data-only-range]").textContent = `${start + 1} to ${Math.min(start + ONLY_PAGE_SIZE, names.length)} of ${names.length}`;
  form.querySelector('[data-only-step="-1"]').disabled = shown === 0;
  form.querySelector('[data-only-step="1"]').disabled = shown === last;
}

async function loadEstimate(form) {
  delete form.dataset.estimate;
  const asked = String(Number(form.dataset.asked || 0) + 1);
  form.dataset.asked = asked;
  for (const line of form.querySelectorAll("[data-estimate-line]")) {
    line.textContent = "Working out the cost…";
  }
  showEstimates(form);
  if (!form.querySelector("[data-estimate-step]:checked")) {
    return;
  }
  let text = "";
  try {
    const response = await fetch(form.dataset.estimateUrl, {method: "POST", body: new FormData(form)});
    const data = await response.json();
    if (form.dataset.asked !== asked) {
      return;
    }
    if (response.ok) {
      form.dataset.estimate = JSON.stringify(data);
    } else {
      text = `The cost could not be worked out: ${data.error}`;
    }
  } catch (error) {
    text = "The cost could not be worked out, because the console did not answer. Tick the step again to try once more.";
  }
  if (text) {
    for (const line of form.querySelectorAll("[data-estimate-line]")) {
      line.textContent = text;
    }
  }
  showEstimates(form);
}

const ESTIMATE_WORDS = {
  "pepa-sum summarize": {line: "to summarise", ask: "summarise", done: "nothing to summarise: every item is done or skipped", first: "prepared"},
};

const DESCRIBE_ESTIMATE = {
  "pepa-sum summarize": describeSummarise,
  "pepa-review index": describeWorded,
  "pepa-review biblio": describeWorded,
};

function showEstimates(form) {
  delete form.dataset.confirm;
  const data = form.dataset.estimate ? JSON.parse(form.dataset.estimate) : {};
  const asks = [];
  let total = 0;
  let priced = false;
  for (const box of form.querySelectorAll("[data-estimate-step]")) {
    const step = box.dataset.estimateStep;
    const options = form.querySelector(`[data-step-options="${step}"]`);
    if (!options) {
      continue;
    }
    options.hidden = !box.checked;
    options.querySelector("[data-limit]").value = "";
    if (!box.checked || !data[step]) {
      continue;
    }
    const shown = DESCRIBE_ESTIMATE[step](data[step], options);
    options.querySelector("[data-estimate-line]").textContent = shown.text;
    options.querySelector("[data-limit]").value = approveValue(shown.limit);
    if (!shown.ask) {
      continue;
    }
    asks.push(shown.ask);
    if (shown.cost !== null) {
      total += shown.cost;
      priced = true;
    }
  }
  showRunAllowed(form);
  if (asks.length === 0) {
    return;
  }
  const question = asks.join(" and ");
  form.dataset.confirm = question.charAt(0).toUpperCase() + question.slice(1) + "?";
  form.dataset.confirmDetail = priced ? `About $${total.toFixed(2)} at list price, billed to your key.` : "Billed to your key.";
  form.dataset.confirmButton = "Run";
}

function stepIsFree(form, box) {
  return box.value === "pepa-review biblio" && !form.querySelector('input[name="source"][value="paid_search"]:checked');
}

function approveFreeSteps(form) {
  for (const box of form.querySelectorAll("[data-estimate-step]:checked")) {
    const options = form.querySelector(`[data-step-options="${box.dataset.estimateStep}"]`);
    if (!options || !stepIsFree(form, box)) {
      continue;
    }
    const limit = options.querySelector("[data-limit]");
    if (!limit.value) {
      limit.value = "0.00";
    }
  }
}

function costUnknown(form) {
  if (form.dataset.estimate) {
    return false;
  }
  for (const box of form.querySelectorAll("[data-estimate-step]:checked")) {
    if (!stepIsFree(form, box)) {
      return true;
    }
  }
  return false;
}

function showRunAllowed(form) {
  const listMissing = !form.querySelector("[data-which-error]").hidden;
  form.querySelector(".actions .filled").disabled = listMissing;
  const why = form.querySelector("[data-run-why]");
  if (why) {
    why.textContent = listMissing ? "Choose which items first." : "";
  }
}

function unknownSteps(form) {
  const labels = [];
  for (const box of form.querySelectorAll("[data-estimate-step]:checked")) {
    if (!stepIsFree(form, box)) {
      labels.push(box.closest("label").querySelector(".grow").firstChild.textContent.trim());
    }
  }
  return labels;
}

function askRunUnpriced(form, detail, cancelLabel, markUnknown) {
  document.getElementById("confirm-text").textContent = "Run without a cost estimate?";
  document.getElementById("confirm-detail").textContent = detail;
  document.getElementById("confirm-button").textContent = "Run without cost estimate";
  document.getElementById("confirm-cancel").textContent = cancelLabel;
  confirmDialog.returnValue = "";
  confirmDialog.onclose = function () {
    document.getElementById("confirm-cancel").textContent = "Cancel";
    if (confirmDialog.returnValue !== "ok") {
      return;
    }
    markUnknown();
    form.dataset.confirmed = "yes";
    form.requestSubmit();
  };
  confirmDialog.showModal();
}

function costNotShown(form) {
  const approve = form.querySelector("[data-approve]");
  return Boolean(form.dataset.costUrl) && approve !== null && approve.value === "";
}

function askWithoutCost(form) {
  let detail = "The cost of this run could not be worked out; the line above the button says why. It is billed to your key at whatever it comes to.";
  let cancelLabel = "Cancel";
  if (form.dataset.costPending === "yes") {
    detail = "The cost of this run is not worked out yet. It is billed to your key at whatever it comes to. You can also wait for the estimate.";
    cancelLabel = "Wait for the estimate";
  }
  askRunUnpriced(form, detail, cancelLabel, function () {
    form.querySelector("[data-approve]").value = "unknown";
  });
}

function askWithoutEstimate(form) {
  const steps = unknownSteps(form).join(" and ");
  const detail = `The cost of ${steps} is not worked out yet. It is billed to your key at whatever it comes to. You can also wait for the estimate.`;
  askRunUnpriced(form, detail, "Wait for the estimate", function () {
    for (const box of form.querySelectorAll("[data-estimate-step]:checked")) {
      const options = form.querySelector(`[data-step-options="${box.dataset.estimateStep}"]`);
      if (options && !stepIsFree(form, box)) {
        options.querySelector("[data-limit]").value = "unknown";
      }
    }
  });
}

function askToStop(address) {
  document.getElementById("confirm-text").textContent = "Stop this run?";
  document.getElementById("confirm-detail").textContent = "The item in progress is lost. Finished work is skipped next time.";
  document.getElementById("confirm-button").textContent = "Stop";
  confirmDialog.returnValue = "";
  confirmDialog.onclose = async function () {
    if (confirmDialog.returnValue !== "ok") {
      return;
    }
    const body = new FormData();
    body.append("token", consoleToken());
    try {
      await fetch(address, {method: "POST", body: body});
    } catch (error) {
      showMessage("The console did not answer, so the run was not stopped. Reload the page and try again.");
      return;
    }
    showMessage("Stopped. Finished work is kept and skipped next time.");
    refreshRuns();
  };
  confirmDialog.showModal();
}

function describeSummarise(data, options) {
  const words = ESTIMATE_WORDS["pepa-sum summarize"];
  if (data.papers === 0) {
    const text = words.done.charAt(0).toUpperCase() + words.done.slice(1) + ".";
    return {text: text, ask: "", cost: 0, limit: 0};
  }
  const select = options.querySelector('select[name="PEPA_MODE"]');
  let mode = select ? select.value : "";
  if (select) {
    select.querySelector('option[value="batch"]').hidden = !("batch" in data.seconds);
  }
  if (mode === "" || mode === "auto" || !(mode in data.seconds)) {
    mode = data.auto;
  }
  const count = `${data.papers.toLocaleString()} item${data.papers === 1 ? "" : "s"}`;
  let text = `${count} ${words.line}`;
  if (data.more > 0) {
    text += ` (${data.more.toLocaleString()} of them ${words.first} first)`;
  }
  text += `, ${roughTime(data.seconds[mode])}`;
  const limit = data.cost[mode];
  if (limit === null || limit === undefined) {
    return {text: text + "; the price of this model is not known here.", ask: `${words.ask} ${count}`, cost: null, limit: null};
  }
  text += `, about $${limit.toFixed(2)} at list price`;
  return {text: text + ".", ask: `${words.ask} ${count}`, cost: limit, limit: limit};
}

function describeWorded(data) {
  return {text: data.words, ask: data.ask, cost: data.dollars, limit: data.limit};
}

function roughTime(seconds) {
  const minutes = Math.max(1, Math.round(seconds / 60));
  if (minutes < 90) {
    return `about ${minutes} min`;
  }
  return `about ${Math.round(minutes / 60)} h`;
}

function countMarks(form) {
  const ticked = form.querySelectorAll('input[name="start"]:checked').length;
  const left = form.querySelectorAll('input[name="skip"]:checked').length;
  let text = `${ticked} chapter start${ticked === 1 ? "" : "s"}`;
  if (ticked === 0) {
    text = "No chapter starts: the book is prepared as one file";
  }
  if (left > 0) {
    text += ` · ${left} page${left === 1 ? "" : "s"} left out`;
  }
  form.querySelector("[data-marker-count]").textContent = text;
}

function tickRange(container, box, shift, selector) {
  const boxes = Array.from(container.querySelectorAll(selector));
  const last = container.dataset.lastTicked;
  container.dataset.lastTicked = boxes.indexOf(box);
  if (!shift || last === undefined) {
    return [box];
  }
  const from = Math.min(Number(last), boxes.indexOf(box));
  const to = Math.max(Number(last), boxes.indexOf(box));
  const changed = [];
  for (let index = from; index <= to; index++) {
    boxes[index].checked = box.checked;
    changed.push(boxes[index]);
  }
  return changed;
}

function showKind(form, box) {
  const label = box.closest(".leave-out");
  const choice = form.querySelector("[data-kind-choice]");
  const kind = box.checked ? choice.value : "";
  label.querySelector('input[type="hidden"]').value = kind;
  label.querySelector("[data-kind-name]").textContent = kind ? choice.selectedOptions[0].textContent : "Leave out";
}

function showPageSize(form, size) {
  form.querySelector("[data-page-grid]").dataset.size = size;
  for (const image of form.querySelectorAll(".page-tile img")) {
    image.sizes = PAGE_IMAGE_SIZES[size];
  }
  try {
    localStorage.setItem(PAGE_SIZE_KEY, size);
  } catch (error) {
    return;
  }
}

function savedPageSize() {
  try {
    const size = localStorage.getItem(PAGE_SIZE_KEY) || "";
    return size in PAGE_IMAGE_SIZES ? size : "";
  } catch (error) {
    return "";
  }
}

const marker = document.querySelector("[data-marker]");
if (marker) {
  countMarks(marker);
  const sizeChoice = marker.querySelector("[data-page-size]");
  sizeChoice.value = savedPageSize();
  showPageSize(marker, sizeChoice.value);
  sizeChoice.addEventListener("change", function () {
    showPageSize(marker, sizeChoice.value);
  });
  marker.querySelector("[data-marker-clear]").addEventListener("click", function () {
    for (const box of marker.querySelectorAll('input[name="start"], input[name="skip"]')) {
      box.checked = false;
    }
    for (const box of marker.querySelectorAll('input[name="skip"]')) {
      showKind(marker, box);
    }
    countMarks(marker);
  });
  marker.addEventListener("click", function (event) {
    if (event.target.matches('input[name="skip"]')) {
      for (const box of tickRange(marker, event.target, event.shiftKey, 'input[name="skip"]')) {
        showKind(marker, box);
      }
      countMarks(marker);
    }
    const zoom = event.target.closest("[data-zoom]");
    if (zoom) {
      event.preventDefault();
      const dialog = document.getElementById("zoom");
      const image = dialog.querySelector("[data-zoom-image]");
      image.src = zoom.dataset.zoom;
      image.alt = "Page " + zoom.dataset.page;
      dialog.showModal();
    }
  });
}

async function copyOneByOne(input, files) {
  const form = input.form;
  const status = form.querySelector("[data-copy-status]");
  const count = status.querySelector(".copy-count");
  const name = status.querySelector(".copy-name");
  const bar = status.querySelector(".copy-bar span");
  input.disabled = true;
  status.hidden = false;
  for (let index = 0; index < files.length; index++) {
    const file = files[index];
    count.textContent = `Copying ${index + 1} of ${files.length}`;
    name.textContent = file.name;
    bar.style.width = `${(100 * index) / files.length}%`;
    const body = new FormData(form);
    body.append(input.name, file);
    body.append("file_number", index + 1);
    body.append("file_count", files.length);
    let reply;
    try {
      reply = await fetch(form.action, {method: "POST", body: body});
    } catch (error) {
      reply = {ok: false, status: 0};
    }
    if (!reply.ok) {
      let reason = `the console refused this file (${reply.status})`;
      if (reply.status === 0) {
        reason = "the console did not answer";
      }
      count.textContent = `Stopped at ${index + 1} of ${files.length}: ${reason}.`;
      input.disabled = false;
      input.value = "";
      return;
    }
  }
  bar.style.width = "100%";
  if (input.hasAttribute("data-process-after")) {
    rememberToProcess(files.map(function (file) { return file.name; }));
  }
  window.location.reload();
}

// ---- Opening the Process dialog on one step ----

if (runDialog && runDialog.dataset.openStep) {
  const form = runDialog.querySelector("form");
  for (const box of form.querySelectorAll('input[name="step"]')) {
    box.checked = !box.disabled && box.value === runDialog.dataset.openStep;
  }
  chooseItems(form, "all");
  openDialog(runDialog);
}

// ---- Library filters ----

document.addEventListener("click", function (event) {
  const bar = event.target.closest("[data-year-from]");
  if (bar) {
    const form = bar.closest("form");
    form.elements.from.value = bar.dataset.yearFrom;
    form.elements.to.value = bar.dataset.yearTo;
    form.requestSubmit();
  }
});

// ---- Dropping PDFs on the Library ----

const PROCESS_KEY = "pepa-process-next";

function rememberToProcess(names) {
  try {
    sessionStorage.setItem(PROCESS_KEY, JSON.stringify(names));
  } catch (error) {
    return;
  }
}

function takeNamesToProcess() {
  try {
    const names = JSON.parse(sessionStorage.getItem(PROCESS_KEY) || "[]");
    sessionStorage.removeItem(PROCESS_KEY);
    return names;
  } catch (error) {
    return [];
  }
}

const dropInput = document.querySelector("[data-process-after]");
if (dropInput) {
  document.addEventListener("dragover", function (event) {
    event.preventDefault();
    document.body.classList.add("dropping");
  });
  document.addEventListener("dragleave", function (event) {
    if (event.relatedTarget === null) {
      document.body.classList.remove("dropping");
    }
  });
  document.addEventListener("drop", function (event) {
    event.preventDefault();
    document.body.classList.remove("dropping");
    const pdfs = Array.from(event.dataTransfer.files).filter(function (file) {
      return file.name.toLowerCase().endsWith(".pdf");
    });
    if (pdfs.length === 0) {
      showMessage("Only PDFs can be added here.");
      return;
    }
    copyOneByOne(dropInput, pdfs);
  });
  const waiting = takeNamesToProcess();
  if (waiting.length > 0 && runDialog) {
    const form = runDialog.querySelector("form");
    newNames = waiting;
    form.querySelector("[data-which-new]").hidden = false;
    form.querySelector("[data-which-new-count]").textContent = `Just added (${waiting.length.toLocaleString()})`;
    chooseItems(form, "new");
    const summarise = form.querySelector('[data-estimate-step="pepa-sum summarize"]');
    if (summarise && !summarise.disabled) {
      summarise.checked = true;
    }
    openDialog(runDialog);
    loadEstimate(form);
  }
}

for (const panel of document.querySelectorAll(".run")) {
  followRun(panel);
}

showRunChip(JSON.parse(document.getElementById("runs-now").textContent));
watchRuns();
const runWindow = document.getElementById("run-window");
document.querySelector("[data-run-show]").addEventListener("click", openFromChip);
runWindow.querySelector("[data-run-list]").addEventListener("click", showRunList);
runWindow.addEventListener("close", function () {
  runWindow.querySelector("#run-window-panel").replaceChildren();
});
if (runWindow.hasAttribute("data-open-on-load")) {
  openRunPanel(runWindow.dataset.openPanel);
}

for (const form of document.querySelectorAll("form[data-cost-url]")) {
  loadCost(form);
}

for (const dialog of document.querySelectorAll("dialog.dialog[data-open-on-load]:not(.run-window)")) {
  dialog.showModal();
}

const liveRegion = document.querySelector("[data-live]");
if (liveRegion) {
  keepRegionFresh(liveRegion);
}

const pickDialog = document.getElementById("pick");
if (pickDialog) {
  document.addEventListener("click", handlePickClick);
}

for (const select of document.querySelectorAll("select")) {
  enhanceSelect(select);
}
document.addEventListener("click", handleMenuClick);
document.addEventListener("keydown", handleMenuKeys);
document.addEventListener("scroll", closeMenuOnScroll, true);
window.addEventListener("resize", closeMenu);
labelThemeButton();


function askFirst(form) {
  document.getElementById("confirm-text").textContent = form.dataset.confirm;
  document.getElementById("confirm-detail").textContent = form.dataset.confirmDetail || "";
  document.getElementById("confirm-button").textContent = form.dataset.confirmButton || "Run";
  confirmDialog.returnValue = "";
  confirmDialog.onclose = function () {
    if (confirmDialog.returnValue === "ok") {
      form.dataset.confirmed = "yes";
      form.requestSubmit();
    }
  };
  confirmDialog.showModal();
}

async function sendForm(form) {
  const button = form.querySelector('button:not([type="button"])');
  button.disabled = true;
  let data;
  try {
    const response = await fetch(form.action, {
      method: "POST",
      body: new FormData(form),
      headers: {Accept: "application/json"},
    });
    data = await response.json();
  } catch (error) {
    data = {error: "The console did not accept that. Reload the page and try again."};
  }
  if (data.error) {
    showMessage(data.error);
  } else {
    AFTER_SEND[form.dataset.fetch](form, data);
  }
  button.disabled = false;
  if (form.dataset.estimateUrl) {
    showRunAllowed(form);
  }
}

function showRun(form, data) {
  const slot = document.getElementById(form.dataset.slot);
  const holder = slot.closest("dialog");
  const dialog = form.closest("dialog");
  if (dialog && dialog !== holder) {
    dialog.close();
  }
  slot.innerHTML = data.panel;
  if (form.querySelector('[data-only-names] input[name="only"]')) {
    clearTicks();
  }
  if (holder === runWindow) {
    showRunHead(true);
  }
  if (holder && !holder.open) {
    holder.showModal();
  }
  followRun(slot.querySelector(".run"));
  refreshRuns();
}

function showRunHead(oneRun) {
  runWindow.querySelector("[data-run-rows]").hidden = oneRun;
  runWindow.querySelector("[data-run-list]").hidden = !oneRun;
  runWindow.querySelector("#run-window-title").textContent = oneRun ? "Run" : "Runs";
}

function clearAnswer(form) {
  form.elements.text.value = "";
  form.hidden = true;
}

function handlePickClick(event) {
  const opener = event.target.closest("[data-pick-folder]");
  if (opener) {
    openPicker(opener);
    return;
  }
  const up = event.target.closest("[data-pick-up]");
  if (up) {
    showFolder(up.dataset.parent || "");
    return;
  }
  const entry = event.target.closest("[data-folder]");
  if (entry) {
    showFolder(entry.dataset.folder);
  }
}

function openPicker(opener) {
  pickDialog.querySelector("[data-pick-app]").value = opener.dataset.app;
  pickDialog.querySelector("[data-pick-slot]").value = opener.dataset.slot;
  pickDialog.querySelector("[data-pick-title]").textContent = opener.dataset.label;
  pickDialog.querySelector("[data-pick-path]").value = opener.dataset.path;
  pickDialog.showModal();
  showFolder(opener.dataset.path);
}

async function showFolder(path) {
  let data;
  try {
    const response = await fetch(pickDialog.dataset.browse + "?path=" + encodeURIComponent(path));
    data = await response.json();
  } catch (error) {
    showMessage("The console did not answer. Reload the page and try again.");
    return;
  }
  pickDialog.querySelector("[data-pick-here]").textContent = data.path || "This computer";
  const up = pickDialog.querySelector("[data-pick-up]");
  up.hidden = data.parent === null;
  up.dataset.parent = data.parent || "";
  if (data.path) {
    pickDialog.querySelector("[data-pick-path]").value = data.path;
  }
  showFolderList(data.folders);
  pickDialog.querySelector("[data-pick-note]").textContent = pickNote(data);
}

function showFolderList(folders) {
  const list = pickDialog.querySelector("[data-pick-list]");
  list.replaceChildren();
  for (const folder of folders) {
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.folder = folder.path;
    button.textContent = folder.name;
    const item = document.createElement("li");
    item.append(button);
    list.append(item);
  }
}

function pickNote(data) {
  if (data.message) {
    return data.message;
  }
  if (data.folders.length === 0) {
    return "Nothing inside this one. Use it as it is, or go back up.";
  }
  return "";
}

function closeRun(panel) {
  const body = new FormData();
  body.append("token", panel.querySelector('input[name="token"]').value);
  fetch(panel.querySelector("[data-run-close]").dataset.runClose, {method: "POST", body: body}).catch(function () {
    showMessage("The console did not answer, so this run may show again after a reload.");
  });
  const holder = panel.closest(".run-window");
  panel.remove();
  if (holder) {
    holder.close();
  }
  refreshRuns();
}

function showMessage(text) {
  const old = document.querySelector(".snackbar");
  if (old) {
    old.remove();
  }
  const bar = document.createElement("div");
  bar.className = "snackbar";
  const words = document.createElement("span");
  words.textContent = text;
  const close = document.createElement("button");
  close.type = "button";
  close.className = "text";
  close.dataset.dismiss = "";
  close.textContent = "Close";
  bar.append(words, close);
  const openDialogs = document.querySelectorAll("dialog[open]");
  const holder = openDialogs.length ? openDialogs[openDialogs.length - 1] : document.body;
  holder.append(bar);
  const announce = document.querySelector("[data-announce]");
  if (announce) {
    announce.textContent = text;
  }
}

function wait(milliseconds) {
  return new Promise(function (resolve) {
    setTimeout(resolve, milliseconds);
  });
}

async function followRun(panel) {
  const log = panel.querySelector("[data-lines]");
  const pending = panel.querySelector("[data-pending]");
  const runHide = panel.querySelector("[data-run-hide]");
  runHide.hidden = runHide.hidden || !panel.closest("dialog");
  let next = 0;
  while (panel.isConnected) {
    let data;
    let stopped = "";
    try {
      const response = await fetch(panel.dataset.log + "?after=" + next);
      if (response.ok) {
        data = await response.json();
      } else {
        stopped = "This run is no longer known";
      }
    } catch (error) {
      stopped = "Console stopped";
    }
    if (stopped) {
      const status = panel.querySelector("[data-status]");
      status.textContent = stopped;
      status.className = "status status-failed";
      return;
    }

    const atBottom = log.scrollTop + log.clientHeight >= log.scrollHeight - 40;
    Object.assign(ITEM_NAMES, data.names || {});
    const shown = takeItemEvents(panel, data.lines);
    if (next === 0) {
      markPace(panel);
    }
    showNow(panel, data, shown);
    if (shown.length > 0) {
      const chunk = document.createElement("span");
      chunk.className = "fresh";
      chunk.textContent = shown.join("\n") + "\n";
      log.insertBefore(chunk, pending);
    }
    pending.textContent = data.partial;
    if (atBottom) {
      log.scrollTop = log.scrollHeight;
    }
    next = data.next;
    showState(panel, data);
    showBar(panel, data);

    if (data.status !== "running" && data.lines.length === 0) {
      return;
    }
    await wait(Number(panel.dataset.poll));
  }
}

function markPace(panel) {
  const box = panel.querySelector("[data-items]");
  box.dataset.markTime = Date.now();
  box.dataset.markFinished = box.dataset.finished || 0;
}

const LEADING_SYMBOLS = /^[\s▶✓✗⚠·─]+/;

function showNow(panel, data, shown) {
  const now = panel.querySelector("[data-now]");
  let latest = "";
  for (const line of shown.concat([data.partial])) {
    const plain = line.replace(LEADING_SYMBOLS, "").trim();
    if (plain && !line.startsWith(STEP_HEADING)) {
      latest = plain;
    }
  }
  const box = panel.querySelector("[data-items]");
  const ownItems = !box.hidden && box.dataset.stepLabel === (panel.dataset.heading || "");
  now.hidden = data.status !== "running" || ownItems;
  if (latest) {
    now.textContent = latest;
  }
}

function showBar(panel, data) {
  const items = panel.querySelector("[data-items]");
  const working = data.status === "running" && items.hidden;
  panel.querySelector("[data-run-bar]").hidden = !working;
  panel.querySelector("[data-stage]").hidden = !working || !panel.dataset.heading;
  if (data.status !== "running") {
    endUnfinishedItems(items, data.status);
  }
  if (data.status === "failed") {
    panel.querySelector("[data-log-details]").open = true;
  }
}

function endUnfinishedItems(box, status) {
  const finished = box.querySelector("[data-items-finished]");
  for (const row of box.querySelectorAll("[data-items-running] li")) {
    row.className = status === "cancelled" ? "item item-sent" : "item item-failed";
    row.querySelector(".item-detail").textContent = status === "cancelled" ? "Stopped" : "Not finished";
    finished.prepend(row);
  }
}

function takeItemEvents(panel, lines) {
  const shown = [];
  for (const line of lines) {
    if (line.startsWith(STEP_HEADING)) {
      panel.dataset.heading = line.slice(STEP_HEADING.length);
      panel.querySelector("[data-stage]").textContent = panel.dataset.heading;
    }
    if (line.startsWith(ITEM_PREFIX)) {
      const parts = line.slice(ITEM_PREFIX.length).split(" | ");
      showItem(panel, parts[0], parts[1], parts.slice(2).join(" | "));
    } else {
      shown.push(line);
    }
  }
  return shown;
}

function showItem(panel, state, name, detail) {
  const box = panel.querySelector("[data-items]");
  const running = box.querySelector("[data-items-running]");
  const finished = box.querySelector("[data-items-finished]");
  if (state === "total") {
    box.hidden = false;
    panel.querySelector("[data-log-details]").open = false;
    box.dataset.total = name;
    box.dataset.stepLabel = panel.dataset.heading || "";
    box.dataset.markTime = Date.now();
    box.dataset.markFinished = 0;
    box.dataset.finished = 0;
    box.dataset.failed = 0;
    box.dataset.sent = 0;
    running.replaceChildren();
    finished.replaceChildren();
    countItems(box);
    return;
  }
  let row = box.querySelector(`li[data-name="${CSS.escape(name)}"]`);
  if (state === "progress") {
    if (row) {
      row.querySelector(".item-detail").textContent = detail;
    }
    return;
  }
  if (!row) {
    row = document.createElement("li");
    row.dataset.name = name;
    row.innerHTML = '<span class="item-icon" aria-hidden="true"></span><span class="item-name"></span><span class="item-detail"></span>';
    row.title = ITEM_NAMES[name] || name;
    row.querySelector(".item-name").textContent = ITEM_NAMES[name] || name;
  }
  row.className = "item item-" + (state === "start" ? "running" : state);
  if (state === "start") {
    running.append(row);
    return;
  }
  row.querySelector(".item-detail").textContent = detail;
  addReadLink(panel, row, state, name);
  finished.prepend(row);
  if (state === "sent") {
    box.dataset.sent = Number(box.dataset.sent || 0) + 1;
    countItems(box);
    return;
  }
  box.dataset.finished = Number(box.dataset.finished) + 1;
  if (state === "failed") {
    box.dataset.failed = Number(box.dataset.failed) + 1;
  }
  countItems(box);
}

function addReadLink(panel, row, state, name) {
  const pattern = panel.dataset.readUrl;
  const isSummary = name.startsWith("text_") && name.endsWith(".md");
  if (!pattern || state !== "ok" || !isSummary || row.querySelector(".item-read")) {
    return;
  }
  const core = name.slice("text_".length, -".md".length);
  const link = document.createElement("a");
  link.className = "button text item-read";
  link.href = pattern.replace("sum_NAME.md", encodeURIComponent(`sum_${core}.md`));
  link.textContent = "Read";
  row.append(link);
}

function countItems(box) {
  const total = Number(box.dataset.total);
  const finished = Number(box.dataset.finished);
  const failed = Number(box.dataset.failed);
  let text = `${finished} of ${total} done`;
  if (box.dataset.stepLabel) {
    text = `${box.dataset.stepLabel}: ${text}`;
  }
  if (failed > 0) {
    text += ` · ${failed} failed`;
  }
  const sent = Number(box.dataset.sent || 0);
  if (sent > 0) {
    text += ` · ${sent} sent in a batch, waiting for the answers`;
  }
  const sinceMark = finished - Number(box.dataset.markFinished || 0);
  if (box.dataset.markTime && sinceMark > 0 && finished < total) {
    const perItem = (Date.now() - Number(box.dataset.markTime)) / 1000 / sinceMark;
    text += ` · ${roughTime(perItem * (total - finished))} left`;
  }
  box.querySelector("[data-items-count]").textContent = text;
  let share = 0;
  if (total > 0) {
    share = (100 * finished) / total;
  }
  box.querySelector("[data-items-bar]").style.width = `${share}%`;
}

function showState(panel, data) {
  const status = panel.querySelector("[data-status]");
  let statusText = data.label;
  if (data.status === "failed" && data.exit_code !== null) {
    statusText += " · exit " + data.exit_code;
  }
  if (status.textContent !== statusText) {
    status.textContent = statusText;
  }
  const before = panel.dataset.last;
  panel.dataset.last = data.status;
  status.className = "status status-" + data.status;
  if (before && before !== data.status) {
    popOnce(status);
  }
  if (before === undefined && data.status === "running") {
    buddyMood("running");
  }
  if (before === "running" && data.status !== "running") {
    buddyMood(data.status);
    if (data.status === "ok" && !calm) {
      throwConfetti(status);
    }
    if (data.status === "ok" && panel.hasAttribute("data-reload-when-done")) {
      window.setTimeout(function () { window.location.reload(); }, 800);
    }
  }
  panel.querySelector("[data-elapsed]").textContent = data.elapsed;

  let stepEnded = before === "running" && data.status !== "running";
  const stepDots = panel.querySelectorAll("[data-steps] .dot");
  for (let index = 0; index < stepDots.length; index++) {
    if (stepDots[index].dataset.status === "running" && data.steps[index].status !== "running") {
      stepEnded = true;
    }
    showDot(stepDots[index], data.steps[index].status);
  }
  if (stepEnded) {
    refreshCounts();
  }

  const row = panel.closest("details");
  if (row) {
    const rowDot = row.querySelector("[data-dot]");
    rowDot.className = "dot dot-" + data.status;
    rowDot.hidden = false;
  }

  const stop = panel.querySelector('[data-fetch="stop"]');
  stop.hidden = data.cancel_url === null;
  if (data.cancel_url) {
    stop.action = data.cancel_url;
  }
  panel.querySelector("[data-run-close]").hidden = data.status === "running";
  panel.querySelector("[data-run-hide]").hidden = data.status !== "running" || !panel.closest("dialog");
  showAsk(panel, data);
  if (before === "running" && data.status !== "running") {
    refreshRuns();
  }
  if (data.status === "cancelled" && before === "running" && !panel.closest(".run-page")) {
    closeRun(panel);
    showMessage("Stopped. Finished work is kept and skipped next time.");
    return;
  }

  const answer = panel.querySelector('[data-fetch="answer"]');
  const asking = data.input_url !== null && data.partial.trim() !== "";
  if (asking) {
    answer.action = data.input_url;
  }
  if (asking && answer.hidden) {
    answer.hidden = false;
    const typingElsewhere = document.activeElement.matches("input, textarea, select");
    if (!typingElsewhere) {
      answer.elements.text.focus({preventScroll: true});
    }
  }
  if (!asking) {
    answer.hidden = true;
  }

  document.body.classList.toggle("busy", data.running > 0);
  const badge = document.querySelector("[data-running]");
  if (badge.textContent !== String(data.running)) {
    popOnce(badge);
  }
  badge.textContent = data.running;
  badge.hidden = data.running === 0;
  const jobsLink = badge.closest("a");
  if (data.running > 0) {
    jobsLink.setAttribute("aria-label", "Jobs, " + data.running + " running");
  } else {
    jobsLink.setAttribute("aria-label", "Jobs");
  }
}

function showAsk(panel, data) {
  const ask = panel.querySelector("[data-ask]");
  if (!ask) {
    return;
  }
  ask.hidden = !data.can_continue;
  const paused = data.status === "paused";
  ask.querySelector("[data-ask-text]").textContent = paused ? data.question : CONTINUE_NOTE;
  ask.querySelector("[data-ask-approve]").value = paused ? "yes" : "";
  ask.querySelector("[data-ask-button]").textContent = paused ? "Approve and continue" : "Continue";
}

function showDot(dot, stepStatus) {
  const before = dot.dataset.status;
  dot.dataset.status = stepStatus;
  dot.className = "dot dot-" + stepStatus;
  const word = dot.parentElement.querySelector("[data-step-word]");
  if (word) {
    word.textContent = ` (${STEP_WORDS[stepStatus] || stepStatus})`;
  }
  if (before && before !== stepStatus) {
    popOnce(dot);
  }
}

function popOnce(element) {
  element.classList.add("pop");
  element.addEventListener("animationend", function () {
    element.classList.remove("pop");
  }, {once: true});
}

function throwConfetti(anchor) {
  const box = anchor.getBoundingClientRect();
  for (let index = 0; index < CONFETTI_PIECES; index++) {
    const angle = (index / CONFETTI_PIECES) * 2 * Math.PI;
    const distance = 36 + Math.random() * 44;
    const piece = document.createElement("span");
    piece.className = "confetti";
    piece.style.left = box.left + 16 + "px";
    piece.style.top = box.top + box.height / 2 + "px";
    piece.style.background = CONFETTI_COLOURS[index % CONFETTI_COLOURS.length];
    piece.style.setProperty("--dx", Math.cos(angle) * distance + "px");
    piece.style.setProperty("--dy", Math.sin(angle) * distance - 24 + "px");
    piece.addEventListener("animationend", function () {
      piece.remove();
    });
    document.body.append(piece);
  }
}

async function refreshCounts() {
  const flow = document.querySelector(".flow");
  if (!flow) {
    return;
  }
  try {
    const response = await fetch(window.location.href);
    const page = new DOMParser().parseFromString(await response.text(), "text/html");
    const fresh = page.querySelector(".flow");
    if (fresh) {
      flow.innerHTML = fresh.innerHTML;
    }
    const rows = document.querySelector("[data-paper-list] tbody");
    const freshRows = page.querySelector("[data-paper-list] tbody");
    if (rows && freshRows) {
      const ticked = tickedNames();
      rows.innerHTML = freshRows.innerHTML;
      for (const box of rows.querySelectorAll('input[name="name"]')) {
        box.checked = ticked.includes(box.value);
      }
    }
  } catch (error) {
    showMessage("The counts could not be brought up to date. Reload the page to see them.");
  }
}

async function keepRegionFresh(region) {
  let delay = Number(region.dataset.live);
  while (delay > 0) {
    await wait(delay);
    let page;
    try {
      const response = await fetch(window.location.href);
      page = new DOMParser().parseFromString(await response.text(), "text/html");
    } catch (error) {
      showMessage("This page stopped updating. Reload it to see the latest.");
      return;
    }
    const fresh = page.querySelector("[data-region]");
    if (!fresh) {
      return;
    }
    if (region.innerHTML !== fresh.innerHTML) {
      replaceKeepingFocus(region, fresh);
    }
    delay = Number(fresh.dataset.live || 0);
  }
}

function replaceKeepingFocus(region, fresh) {
  const focused = document.activeElement;
  let focusedLink = "";
  if (region.contains(focused) && focused.hasAttribute("href")) {
    focusedLink = focused.getAttribute("href");
  }
  region.innerHTML = fresh.innerHTML;
  if (!focusedLink) {
    return;
  }
  const same = region.querySelector(`[href="${CSS.escape(focusedLink)}"]`);
  if (same) {
    same.focus();
  }
}


// ---- A run form's cost and size line ----

document.addEventListener("input", costSoon);
document.addEventListener("change", costSoon);

function costAskedFor(form) {
  const parts = [];
  for (const [name, value] of new FormData(form)) {
    if (name !== "approve") {
      parts.push(`${name}=${value instanceof File ? value.name + value.size : value}`);
    }
  }
  return parts.join("\n");
}

function costSoon(event) {
  const form = event.target.form;
  if (!form || !form.dataset.costUrl) {
    return;
  }
  if (costAskedFor(form) === form.dataset.costFor) {
    return;
  }
  window.clearTimeout(Number(form.dataset.costTimer || 0));
  form.querySelector("[data-approve]").value = "";
  form.dataset.costPending = "yes";
  form.dataset.costTimer = window.setTimeout(function () { loadCost(form); }, COST_DELAY_MS);
}

function approveValue(dollars) {
  if (dollars === null) {
    return "unknown";
  }
  return (Math.ceil(dollars * 100) / 100).toFixed(2);
}

async function loadCost(form) {
  const line = form.querySelector("[data-cost]");
  const approve = form.querySelector("[data-approve]");
  approve.value = "";
  form.dataset.costFor = costAskedFor(form);
  form.dataset.costPending = "yes";
  line.textContent = "Working out the size and cost…";
  line.classList.remove("warn");
  const asked = String(Number(form.dataset.costAsked || 0) + 1);
  form.dataset.costAsked = asked;
  let data;
  try {
    const response = await fetch(form.dataset.costUrl, {method: "POST", body: new FormData(form)});
    data = await response.json();
  } catch (error) {
    data = {words: "The console did not answer, so the size and cost are not known. Reload the page to try again."};
  }
  if (form.dataset.costAsked !== asked) {
    return;
  }
  form.dataset.costPending = "no";
  line.textContent = data.words;
  line.classList.toggle("warn", Boolean(data.warn));
  if ("dollars" in data) {
    approve.value = approveValue(data.dollars);
  }
}


// ---- Every run, from every page: the run chip and the run window ----

function runsUrl() {
  return document.getElementById("runs-now").dataset.runsUrl;
}

function consoleToken() {
  return document.getElementById("runs-now").dataset.token;
}

function runningRows(rows) {
  const running = [];
  for (const row of rows) {
    if (row.status === "running") {
      running.push(row);
    }
  }
  return running;
}

function chipWords(row) {
  return `${row.label} · ${row.count || row.now || row.status_label}`;
}

function showRunChip(rows) {
  runsState.rows = rows;
  const pill = document.querySelector("[data-run-show]");
  const running = runningRows(rows);
  pill.hidden = rows.length === 0;
  if (rows.length === 0) {
    return;
  }
  let text = `${running.length} running`;
  let status = "running";
  if (running.length === 1) {
    text = chipWords(running[0]);
  }
  if (running.length === 0) {
    status = rows[0].status;
    const ended = rows[0].status === "ok" ? "Finished" : rows[0].status_label;
    text = `${ended}: ${rows[0].label}`;
    if (rows.length === 1 && rows[0].result_url && rows[0].status === "ok") {
      text += " · open the result";
    } else if (rows.length > 1) {
      text += ` and ${rows.length - 1} more`;
    }
  }
  pill.querySelector("[data-pill-text]").textContent = text;
  pill.querySelector("[data-pill-dot]").className = "dot dot-" + status;
  const list = document.querySelector("[data-run-rows]");
  if (!list.hidden) {
    fillRunList(list, rows);
  }
}

async function refreshRuns() {
  try {
    const response = await fetch(runsUrl());
    const data = await response.json();
    showRunChip(data.runs);
  } catch (error) {
    showMessage("Runs stopped updating. Reload the page to see them.");
    return;
  }
  watchRuns();
}

async function watchRuns() {
  if (runsState.watching) {
    return;
  }
  runsState.watching = true;
  while (runningRows(runsState.rows).length > 0) {
    await wait(RUNS_POLL_MS);
    try {
      const response = await fetch(runsUrl());
      const data = await response.json();
      showRunChip(data.runs);
      document.body.classList.toggle("busy", data.running > 0);
    } catch (error) {
      showMessage("Runs stopped updating. Reload the page to see them.");
      break;
    }
  }
  runsState.watching = false;
}

function openFromChip() {
  const rows = runsState.rows;
  const running = runningRows(rows);
  if (running.length === 1 && rows.length === 1) {
    openRunPanel(running[0].panel_url);
    return;
  }
  if (running.length === 0 && rows.length === 1 && rows[0].result_url && rows[0].status === "ok") {
    dismissRun(rows[0]);
    window.location.href = rows[0].result_url;
    return;
  }
  showRunList();
}

async function openRunPanel(address) {
  let data;
  try {
    const response = await fetch(address);
    data = await response.json();
  } catch (error) {
    showMessage("The console did not answer, so the run cannot be shown. Reload the page and try again.");
    return;
  }
  const slot = runWindow.querySelector("#run-window-panel");
  slot.innerHTML = data.panel;
  showRunHead(true);
  if (!runWindow.open) {
    runWindow.showModal();
  }
  followRun(slot.querySelector(".run"));
}

function showRunList() {
  const list = runWindow.querySelector("[data-run-rows]");
  runWindow.querySelector("#run-window-panel").replaceChildren();
  showRunHead(false);
  fillRunList(list, runsState.rows);
  if (!runWindow.open) {
    runWindow.showModal();
  }
}

function fillRunList(list, rows) {
  list.replaceChildren();
  if (rows.length === 0) {
    const empty = document.createElement("li");
    empty.className = "supporting";
    empty.textContent = "Nothing is running.";
    list.append(empty);
  }
  for (const row of rows) {
    list.append(runListRow(row));
  }
}

function runListRow(row) {
  const item = document.createElement("li");
  item.className = "run-row";
  item.innerHTML = '<span class="dot"></span><span class="run-row-text"><span class="run-row-label"></span><span class="meta"></span></span><span class="run-row-actions"></span>';
  item.querySelector(".dot").className = "dot dot-" + row.status;
  item.querySelector(".run-row-label").textContent = row.steps ? `${row.label}: ${row.steps}` : row.label;
  item.querySelector(".meta").textContent = [row.status_label, row.count, row.now].filter(Boolean).join(" · ");
  const actions = item.querySelector(".run-row-actions");
  const show = document.createElement("button");
  show.type = "button";
  show.className = "text";
  show.textContent = "Show progress";
  show.addEventListener("click", function () { openRunPanel(row.panel_url); });
  actions.append(show);
  if (row.stop_url) {
    const stop = document.createElement("button");
    stop.type = "button";
    stop.className = "outlined danger";
    stop.textContent = "Stop";
    stop.addEventListener("click", function () { askToStop(row.stop_url); });
    actions.append(stop);
  }
  if (row.result_url && row.status === "ok") {
    const open = document.createElement("a");
    open.className = "button tonal";
    open.href = row.result_url;
    open.textContent = "Open the result";
    actions.append(open);
  }
  if (row.status !== "running") {
    const close = document.createElement("button");
    close.type = "button";
    close.className = "text";
    close.textContent = "Close";
    close.addEventListener("click", function () { dismissRun(row); });
    actions.append(close);
  }
  return item;
}

async function dismissRun(row) {
  const body = new FormData();
  body.append("token", consoleToken());
  try {
    await fetch(row.close_url, {method: "POST", body: body});
  } catch (error) {
    showMessage("The console did not answer, so this run may show again after a reload.");
    return;
  }
  refreshRuns();
}


// ---- Ticking papers: one behaviour for every list with tick boxes ----

function pickSelector(container) {
  return container.matches("[data-paper-list]") ? 'input[name="name"]' : "[data-pick]";
}

function tickedIn(container) {
  if (container.matches("[data-paper-list]")) {
    return tickedNames();
  }
  const values = [];
  for (const box of container.querySelectorAll("[data-pick]:checked")) {
    values.push(box.value);
  }
  return values;
}

function showSelection(container) {
  const selector = pickSelector(container);
  const boxes = container.querySelectorAll(selector);
  const onPage = container.querySelectorAll(selector + ":checked").length;
  const all = container.querySelector("[data-select-all]");
  if (all) {
    all.checked = boxes.length > 0 && onPage === boxes.length;
    all.indeterminate = onPage > 0 && onPage < boxes.length;
  }
  const count = tickedIn(container).length;
  if (!container.matches("[data-paper-list]")) {
    container.querySelector("[data-ticked-count]").textContent = `${count.toLocaleString()} ticked`;
  }
  for (const button of container.querySelectorAll("[data-needs-ticks]")) {
    button.disabled = button.dataset.needsTicks === "one" ? count !== 1 : count === 0;
  }
}

document.addEventListener("click", function (event) {
  const box = event.target.closest('[data-pick], [data-paper-list] input[name="name"]');
  if (!box) {
    return;
  }
  const container = box.closest("[data-select], [data-paper-list]");
  for (const other of tickRange(container, box, event.shiftKey, pickSelector(container))) {
    if (other !== box) {
      other.dispatchEvent(new Event("change", {bubbles: true}));
    }
  }
  showSelection(container);
});

document.addEventListener("change", function (event) {
  if (!event.target.matches("[data-select] [data-select-all]")) {
    return;
  }
  const container = event.target.closest("[data-select]");
  for (const box of container.querySelectorAll("[data-pick]")) {
    box.checked = event.target.checked;
  }
  showSelection(container);
});

for (const container of document.querySelectorAll("[data-select]")) {
  showSelection(container);
}

document.addEventListener("click", function (event) {
  const button = event.target.closest("[data-ticked-to]");
  if (!button) {
    return;
  }
  const container = button.closest("[data-select], [data-paper-list]");
  const address = new URL(button.dataset.tickedTo, window.location.href);
  for (const value of tickedIn(container)) {
    const stem = value.toLowerCase().endsWith(".pdf") ? value.slice(0, -".pdf".length) : value;
    address.searchParams.append("stem", stem);
  }
  window.location.href = address.href;
});

document.addEventListener("click", function (event) {
  const button = event.target.closest("[data-ticked-post]");
  if (!button) {
    return;
  }
  const container = button.closest("[data-select], [data-paper-list]");
  const form = document.getElementById(button.dataset.tickedPost);
  for (const old of form.querySelectorAll('input[name="stem"]')) {
    old.remove();
  }
  for (const value of tickedIn(container)) {
    const input = document.createElement("input");
    input.type = "hidden";
    input.name = "stem";
    input.value = value.toLowerCase().endsWith(".pdf") ? value.slice(0, -".pdf".length) : value;
    form.appendChild(input);
  }
  form.requestSubmit();
});

function pickForList(opener) {
  const form = document.getElementById("add-to-list-form");
  if (!form) {
    return;
  }
  form.dataset.skipCollect = "";
  let stems = null;
  if (opener.dataset.onlyStem) {
    stems = [opener.dataset.onlyStem];
    form.dataset.skipCollect = "yes";
  } else if (opener.closest("[data-select]")) {
    stems = tickedIn(opener.closest("[data-select]"));
  } else if (opener.closest("[data-paper-list]")) {
    stems = [];
  }
  for (const old of form.querySelectorAll('input[name="stem"]:not([data-page-stem])')) {
    old.remove();
  }
  for (const pageStem of form.querySelectorAll("[data-page-stem]")) {
    pageStem.disabled = stems !== null;
  }
  if (stems === null) {
    return;
  }
  for (const stem of stems) {
    const input = document.createElement("input");
    input.type = "hidden";
    input.name = "stem";
    input.value = stem;
    form.append(input);
  }
}


// ---- Models page: the models a provider offers, as tick boxes ----

document.addEventListener("click", function (event) {
  const button = event.target.closest("[data-offer-list]");
  if (button) {
    showOffers(button);
  }
});

async function showOffers(button) {
  const card = button.closest("[data-offer-card]");
  const form = new FormData();
  form.append("token", consoleToken());
  form.append("app", "");
  form.append("route", card.dataset.route);
  const address = card.querySelector("[data-address]");
  form.append("base_url", address ? address.value : "");
  const keyField = card.querySelector("[data-model-key]");
  form.append("key", keyField ? keyField.value : "");
  const label = button.textContent;
  button.textContent = "Looking…";
  button.disabled = true;
  let data;
  try {
    const response = await fetch(button.dataset.listUrl, {method: "POST", body: form});
    data = await response.json();
  } catch (error) {
    data = {error: "The console did not answer. Reload the page and try again."};
  }
  button.textContent = label;
  button.disabled = false;
  if (data.error) {
    showMessage(data.error);
    return;
  }
  const box = card.querySelector("[data-offer-box]");
  for (const name of data.models) {
    const value = `${card.dataset.route}|${name}`;
    if (box.querySelector(`input[value="${CSS.escape(value)}"]`)) {
      continue;
    }
    const row = document.createElement("label");
    row.className = "check";
    row.innerHTML = '<input type="checkbox" name="offer"><span class="grow"></span>';
    row.querySelector("input").value = value;
    row.querySelector("span").textContent = name;
    box.append(row);
  }
  showMessage(`${data.models.length.toLocaleString()} models listed. Tick the ones to offer, then Save.`);
}


// ---- Small shared behaviours of forms ----

document.addEventListener("click", function (event) {
  for (const menu of document.querySelectorAll("details.row-menu[open]")) {
    if (!menu.contains(event.target)) {
      menu.open = false;
    }
  }
});

document.addEventListener("keydown", function (event) {
  const menu = event.target.closest("details.row-menu[open]");
  if (event.key === "Escape" && menu) {
    menu.open = false;
    menu.querySelector("summary").focus();
  }
});

document.addEventListener("click", function (event) {
  const mover = event.target.closest("[data-move]");
  if (!mover) {
    return;
  }
  const row = mover.closest("li");
  if (mover.dataset.move === "-1" && row.previousElementSibling) {
    row.previousElementSibling.before(row);
  }
  if (mover.dataset.move === "1" && row.nextElementSibling) {
    row.nextElementSibling.after(row);
  }
  mover.focus();
  costSoon({target: mover});
});

function findPapers(control) {
  const field = control.closest(".paper-field");
  const find = field.querySelector("[data-paper-find]");
  find.form.requestSubmit(find);
}

document.addEventListener("change", function (event) {
  if (event.target.matches("[data-paper-list-add]") && event.target.value) {
    findPapers(event.target);
  }
});

document.addEventListener("input", function (event) {
  const suggested = event.inputType === "insertReplacementText" || event.inputType === undefined;
  if (suggested && event.target.matches("[data-paper-search]") && event.target.value) {
    findPapers(event.target);
  }
});

document.addEventListener("keydown", function (event) {
  if (event.key === "Enter" && event.target.matches("[data-paper-search]")) {
    event.preventDefault();
    findPapers(event.target);
    return;
  }
  const sending = event.key === "Enter" && (event.ctrlKey || event.metaKey);
  if (sending && event.target.matches("textarea") && event.target.form) {
    event.preventDefault();
    event.target.form.requestSubmit();
  }
});

async function loadStatus(line) {
  line.textContent = "Checking…";
  try {
    const response = await fetch(line.dataset.statusUrl);
    line.textContent = (await response.json()).words;
  } catch (error) {
    line.textContent = "The console did not answer, so this could not be checked.";
  }
}

function missingTick(form) {
  for (const group of form.querySelectorAll("[data-need-one]")) {
    if (!group.querySelector("input:checked")) {
      return group;
    }
  }
  return null;
}

// ---- Swapping one part of a page ----

document.addEventListener("click", function (event) {
  const link = event.target.closest("a[data-swap-link]");
  if (!link || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey) {
    return;
  }
  event.preventDefault();
  swapTo(link.href, true);
});

window.addEventListener("popstate", function () {
  if (document.querySelector("[data-swap]")) {
    swapTo(window.location.href, false);
  }
});

function focusedName() {
  const active = document.activeElement;
  if (!active.closest("[data-swap]")) {
    return null;
  }
  if (active.matches(".select-button")) {
    return active.previousElementSibling.name;
  }
  return active.name || "";
}

function refocus(region, name) {
  const field = name ? region.querySelector(`[name="${name}"]`) : null;
  if (field && field.tagName === "SELECT") {
    field.nextElementSibling.focus();
  } else if (field) {
    field.focus();
  } else {
    region.querySelector("[data-swap-focus]").focus({preventScroll: true});
  }
}

async function swapTo(address, addToHistory) {
  const regions = Array.from(document.querySelectorAll("[data-swap]"));
  for (const region of regions) {
    region.setAttribute("aria-busy", "true");
  }
  let page;
  try {
    const response = await fetch(address);
    if (!response.ok) {
      throw new Error(response.statusText);
    }
    page = new DOMParser().parseFromString(await response.text(), "text/html");
  } catch (error) {
    window.location.href = address;
    return;
  }
  const freshRegions = regions.map(function (region) { return page.querySelector(`[data-swap="${region.dataset.swap}"]`); });
  if (freshRegions.includes(null)) {
    window.location.href = address;
    return;
  }
  const name = focusedName();
  const newPage = new URL(address, window.location.href).pathname !== window.location.pathname;
  regions.forEach(function (region, index) {
    region.replaceWith(freshRegions[index]);
  });
  for (const select of document.querySelectorAll("[data-swap] select")) {
    enhanceSelect(select);
  }
  document.title = page.title;
  if (addToHistory) {
    history.pushState(null, "", address);
  }
  if (newPage) {
    window.scrollTo(0, 0);
  }
  restoreTicks();
  if (name !== null) {
    refocus(freshRegions[0], name);
  }
}


// ---- Theme ----

function cycleTheme() {
  const now = savedTheme();
  const next = THEME_CHOICES[(THEME_CHOICES.indexOf(now) + 1) % THEME_CHOICES.length];
  saveTheme(next);
  applyTheme(next);
  labelThemeButton();
}

function labelThemeButton() {
  const button = document.querySelector("[data-theme-toggle]");
  button.setAttribute("aria-label", THEME_NAMES[savedTheme()]);
  button.title = THEME_NAMES[savedTheme()];
}


// ---- Dropdown menus ----

function handleMenuClick(event) {
  if (event.target.closest("[data-theme-toggle]")) {
    cycleTheme();
    return;
  }
  const option = event.target.closest(".menu-option");
  if (option) {
    chooseOption(option);
    return;
  }
  if (event.target.closest(".menu")) {
    return;
  }
  const opener = event.target.closest(".select-button, [data-pick-address], [data-list-models]");
  const sameOpener = opener !== null && opener === openedMenu.anchor;
  closeMenu();
  if (opener === null || sameOpener) {
    return;
  }
  if (opener.matches(".select-button")) {
    showSelectMenu(opener);
  } else if (opener.matches("[data-pick-address]")) {
    showAddressMenu(opener);
  } else {
    showModelMenu(opener);
  }
}

function handleMenuKeys(event) {
  if (openedMenu.menu === null) {
    if (event.key === "ArrowDown" && event.target.matches(".select-button")) {
      event.preventDefault();
      showSelectMenu(event.target);
    }
    return;
  }
  if (event.key === "Escape") {
    event.preventDefault();
    const anchor = openedMenu.anchor;
    closeMenu();
    anchor.focus();
    return;
  }
  if (event.key === "Tab") {
    const option = document.activeElement.closest(".menu-option");
    if (option) {
      chooseOption(option);
    } else {
      const anchor = openedMenu.anchor;
      closeMenu();
      anchor.focus();
    }
    return;
  }
  const step = MENU_STEPS[event.key];
  if (step) {
    event.preventDefault();
    moveFocus(step);
  }
}

function openMenu(anchor, groups, chosen, pick) {
  const menu = document.createElement("div");
  menu.className = "menu";
  menu.setAttribute("role", "listbox");
  menu.id = "open-menu";
  menu.setAttribute("aria-label", anchor.getAttribute("aria-label") || anchor.textContent.trim());
  for (const group of groups) {
    if (group.label) {
      const heading = document.createElement("div");
      heading.className = "menu-group";
      heading.setAttribute("role", "presentation");
      heading.textContent = group.label;
      menu.append(heading);
    }
    for (const item of group.items) {
      menu.append(menuOption(item, chosen));
    }
  }
  const box = (anchor.closest(".combo") || anchor).getBoundingClientRect();
  menu.style.minWidth = box.width + "px";
  menu.classList.add("menu-fixed");
  menu.style.left = box.left + "px";
  (anchor.closest("dialog") || document.body).append(menu);
  const roomBelow = window.innerHeight - box.bottom;
  if (menu.offsetHeight + 8 > roomBelow && box.top > roomBelow) {
    menu.style.bottom = window.innerHeight - box.top + 4 + "px";
  } else {
    menu.style.top = box.bottom + 4 + "px";
  }
  anchor.setAttribute("aria-expanded", "true");
  anchor.setAttribute("aria-controls", menu.id);
  openedMenu.menu = menu;
  openedMenu.anchor = anchor;
  openedMenu.pick = pick;
  const first = menu.querySelector('[aria-selected="true"]') || menu.querySelector(".menu-option");
  if (first) {
    first.focus({preventScroll: true});
    first.scrollIntoView({block: "nearest"});
  }
}

function menuOption(item, chosen) {
  const option = document.createElement("button");
  option.type = "button";
  option.className = "menu-option";
  option.setAttribute("role", "option");
  option.setAttribute("aria-selected", String(item.value === chosen));
  option.dataset.value = item.value;
  const label = document.createElement("span");
  label.textContent = item.label;
  option.append(label);
  if (item.detail) {
    const detail = document.createElement("span");
    detail.className = "menu-detail";
    detail.textContent = item.detail;
    option.append(detail);
  }
  return option;
}

function closeMenuOnScroll(event) {
  if (openedMenu.menu && !openedMenu.menu.contains(event.target)) {
    closeMenu();
  }
}

function closeMenu() {
  if (openedMenu.menu === null) {
    return;
  }
  openedMenu.menu.remove();
  openedMenu.anchor.setAttribute("aria-expanded", "false");
  openedMenu.anchor.removeAttribute("aria-controls");
  openedMenu.menu = null;
  openedMenu.anchor = null;
  openedMenu.pick = null;
}

function chooseOption(option) {
  const anchor = openedMenu.anchor;
  const pick = openedMenu.pick;
  closeMenu();
  pick(option.dataset.value);
  anchor.focus();
}

function moveFocus(step) {
  const options = Array.from(openedMenu.menu.querySelectorAll(".menu-option"));
  const now = options.indexOf(document.activeElement);
  let next;
  if (step === "first") {
    next = 0;
  } else if (step === "last") {
    next = options.length - 1;
  } else {
    next = Math.min(Math.max(now + step, 0), options.length - 1);
  }
  options[next].focus();
}

function enhanceSelect(select) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "select-button";
  button.setAttribute("aria-haspopup", "listbox");
  button.setAttribute("aria-expanded", "false");
  button.disabled = select.disabled;
  button.append(document.createElement("span"));
  select.classList.add("visually-hidden");
  select.tabIndex = -1;
  select.after(button);
  showChoice(select, button);
  select.addEventListener("change", function () {
    showChoice(select, button);
  });
}

function showChoice(select, button) {
  const option = select.options[select.selectedIndex];
  const choice = option ? option.textContent : "";
  button.firstChild.textContent = choice;
  const field = select.closest("label");
  const name = field && field.querySelector("span") ? field.querySelector("span").textContent : select.getAttribute("aria-label");
  button.setAttribute("aria-label", (name || "Choice") + ": " + choice);
}

function menuItem(option) {
  return {value: option.value, label: option.textContent, detail: option.dataset.detail || ""};
}

function showSelectMenu(button) {
  const select = button.previousElementSibling;
  const loose = {label: "", items: []};
  const groups = [loose];
  for (const child of select.children) {
    if (child.tagName !== "OPTGROUP") {
      loose.items.push(menuItem(child));
      continue;
    }
    const items = [];
    for (const option of child.children) {
      items.push(menuItem(option));
    }
    groups.push({label: child.label, items: items});
  }
  openMenu(button, groups, select.value, function (value) {
    select.value = value;
    select.dispatchEvent(new Event("change", {bubbles: true}));
  });
}

function showAddressMenu(button) {
  const addresses = JSON.parse(document.getElementById("addresses").textContent);
  const groups = [];
  for (const name in ADDRESS_GROUPS) {
    const items = [];
    for (const address of addresses[name]) {
      items.push({value: address.value, label: address.label, detail: address.value});
    }
    if (items.length > 0) {
      groups.push({label: ADDRESS_GROUPS[name], items: items});
    }
  }
  const input = button.closest(".combo").querySelector("input");
  openMenu(button, groups, input.value, function (value) {
    input.value = value;
  });
}

function chosenRoute(card) {
  const checked = card.querySelector('input[type="radio"]:checked');
  if (checked && checked.value) {
    return checked.value;
  }
  const provider = card.querySelector('select[name="embedding|provider"]');
  if (provider && provider.value === "openai") {
    return "openai";
  }
  if (provider) {
    return "computer";
  }
  const every = document.querySelector('input[name="all|route"]:checked');
  return every ? every.value : "";
}

async function showModelMenu(button) {
  const input = button.closest(".combo").querySelector("input");
  const form = new FormData();
  form.append("token", consoleToken());
  const card = button.closest(".model-card");
  form.append("app", button.dataset.app);
  form.append("route", chosenRoute(card));
  form.append("base_url", card.querySelector("[data-address]").value);
  const keyField = card.querySelector("[data-model-key]");
  form.append("key", keyField ? keyField.value : "");
  const label = button.textContent;
  button.textContent = "Looking…";
  button.disabled = true;
  let data;
  try {
    const response = await fetch(button.dataset.listUrl, {method: "POST", body: form});
    data = await response.json();
  } catch (error) {
    data = {error: "The console did not answer. Reload the page and try again."};
  }
  button.textContent = label;
  button.disabled = false;
  if (data.error) {
    showMessage(data.error);
    return;
  }
  const items = [];
  for (const name of data.models) {
    items.push({value: name, label: name, detail: ""});
  }
  openMenu(button, [{label: "", items: items}], input.value, function (value) {
    input.value = value;
  });
}


// ---- Reading: copy a part or the whole ----

function sectionText(heading) {
  const parts = [heading.dataset.title];
  let next = heading.nextElementSibling;
  while (next && next.tagName !== heading.tagName) {
    parts.push(next.innerText);
    next = next.nextElementSibling;
  }
  return parts.join("\n\n");
}

function addCopyButton(heading) {
  heading.dataset.title = heading.innerText;
  const button = document.createElement("button");
  button.type = "button";
  button.className = "text copy-part";
  button.textContent = "Copy";
  button.setAttribute("aria-label", "Copy the part " + heading.innerText);
  button.addEventListener("click", function () {
    copyText(sectionText(heading));
  });
  heading.append(button);
}

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    showMessage("Copied.");
  } catch (error) {
    showMessage("The browser did not allow copying.");
  }
}

for (const article of document.querySelectorAll("[data-copy-parts]")) {
  for (const heading of article.querySelectorAll("h2")) {
    addCopyButton(heading);
  }
}

document.addEventListener("click", function (event) {
  const button = event.target.closest("[data-copy-all]");
  if (button) {
    const article = document.getElementById(button.dataset.copyAll);
    const clone = article.cloneNode(true);
    for (const extra of clone.querySelectorAll(".copy-part")) {
      extra.remove();
    }
    copyText(clone.innerText);
  }
});


// ---- Unsent text: kept in this browser until its run has started ----

function keptKey(field) {
  return KEPT_PREFIX + field.dataset.keep;
}

for (const field of document.querySelectorAll("[data-keep]")) {
  try {
    const kept = window.localStorage.getItem(keptKey(field));
    if (kept && !field.value) {
      field.value = kept;
    }
  } catch (error) {
    break;
  }
  field.addEventListener("input", function () {
    try {
      window.localStorage.setItem(keptKey(field), field.value);
    } catch (error) {
      return;
    }
  });
}

for (const started of document.querySelectorAll("[data-forget-now]")) {
  try {
    window.localStorage.removeItem(KEPT_PREFIX + started.dataset.forgetNow);
  } catch (error) {
    break;
  }
}


// ---- The drawing of a map: every paper a dot, papers close in meaning lying close together ----

const MAP_EDGE = 32;
const MAP_NAME_LENGTH = 30;
const MAP_REACH = 10;
const MAP_ZOOM_STEP = 1.4;
const MAP_MOVE_STEP = 80;
const MAP_REGION_EDGE = 16;
const MAP_REGION_TINT = 0.12;
const MAP_REGION_LINE = 0.55;

function tokenColour(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

function shortName(name) {
  if (name.length <= MAP_NAME_LENGTH) {
    return name;
  }
  const cut = name.slice(0, MAP_NAME_LENGTH);
  return cut.slice(0, cut.lastIndexOf(" ")) + "…";
}

function middleOf(numbers) {
  const sorted = numbers.slice().sort(function (first, second) { return first - second; });
  return sorted[Math.floor(sorted.length / 2)];
}

function overlaps(box, others) {
  for (const other of others) {
    if (box.left < other.left + other.width && other.left < box.left + box.width && box.top < other.top + other.height && other.top < box.top + box.height) {
      return true;
    }
  }
  return false;
}

function mixColours(colour, ground, share) {
  let mixed = "#";
  for (const start of [1, 3, 5]) {
    const part = parseInt(colour.slice(start, start + 2), 16) * share + parseInt(ground.slice(start, start + 2), 16) * (1 - share);
    mixed += Math.round(part).toString(16).padStart(2, "0");
  }
  return mixed;
}

function turnOf(first, second, third) {
  return (second.x - first.x) * (third.y - first.y) - (second.y - first.y) * (third.x - first.x);
}

function halfHull(sorted) {
  const half = [];
  for (const dot of sorted) {
    while (half.length >= 2 && turnOf(half[half.length - 2], half[half.length - 1], dot) <= 0) {
      half.pop();
    }
    half.push(dot);
  }
  half.pop();
  return half;
}

function hullAround(dots) {
  const sorted = dots.slice().sort(function (first, second) { return first.x - second.x || first.y - second.y; });
  if (sorted.length < 3) {
    return sorted;
  }
  return halfHull(sorted).concat(halfHull(sorted.slice().reverse()));
}

function startPaperMap(canvas) {
  const data = JSON.parse(document.getElementById("map-data").textContent);
  const tip = canvas.parentElement.querySelector(".map-tip");
  const themes = new Map();
  for (const theme of data.themes) {
    themes.set(theme.id, theme);
  }
  const xs = data.points.map(function (point) { return point.x; });
  const ys = data.points.map(function (point) { return point.y; });
  const left = Math.min(...xs);
  const top = Math.min(...ys);
  const spanX = Math.max(...xs) - left || 1;
  const spanY = Math.max(...ys) - top || 1;
  const view = {zoom: 1, shiftX: 0, shiftY: 0, lit: 0, dots: [], labels: []};

  function placeDots(box) {
    const scale = Math.min((box.width - 2 * MAP_EDGE) / spanX, (box.height - 2 * MAP_EDGE) / spanY) * view.zoom;
    view.dots = [];
    for (const point of data.points) {
      view.dots.push({
        point: point,
        x: box.width / 2 + (point.x - left - spanX / 2) * scale + view.shiftX,
        y: box.height / 2 + (point.y - top - spanY / 2) * scale + view.shiftY,
      });
    }
  }

  function drawDot(pen, dot, faint) {
    const theme = themes.get(dot.point.theme);
    const colour = tokenColour(theme && theme.colour && !faint ? "--map-" + theme.colour : "--map-other");
    const radius = faint ? 3 : 4 + 4 * dot.point.size * dot.point.size;
    pen.globalAlpha = faint ? 0.3 : 0.9;
    pen.beginPath();
    pen.arc(dot.x, dot.y, radius, 0, 2 * Math.PI);
    if (theme) {
      pen.fillStyle = colour;
      pen.fill();
      pen.lineWidth = 1;
      pen.strokeStyle = tokenColour("--outline-strong");
    } else {
      pen.lineWidth = 2;
      pen.strokeStyle = colour;
    }
    pen.stroke();
  }

  function drawRegions(pen) {
    const ground = tokenColour("--surface");
    pen.globalAlpha = 1;
    pen.lineJoin = "round";
    pen.lineCap = "round";
    for (const theme of data.themes) {
      const own = view.dots.filter(function (dot) { return dot.point.theme === theme.id; });
      if (!own.length) {
        continue;
      }
      const colour = tokenColour(theme.colour ? "--map-" + theme.colour : "--map-other");
      const faint = view.lit && view.lit !== theme.id;
      const corners = hullAround(own);
      pen.beginPath();
      pen.moveTo(corners[0].x, corners[0].y);
      for (const corner of corners) {
        pen.lineTo(corner.x, corner.y);
      }
      pen.closePath();
      pen.strokeStyle = mixColours(colour, ground, faint ? MAP_REGION_TINT : MAP_REGION_LINE);
      pen.lineWidth = 2 * MAP_REGION_EDGE + 3;
      pen.stroke();
      pen.fillStyle = mixColours(colour, ground, faint ? MAP_REGION_TINT / 2 : MAP_REGION_TINT);
      pen.strokeStyle = pen.fillStyle;
      pen.lineWidth = 2 * MAP_REGION_EDGE;
      pen.stroke();
      pen.fill();
    }
  }

  function drawNames(pen) {
    view.labels = [];
    pen.globalAlpha = 1;
    pen.font = "500 12px " + tokenColour("--font");
    pen.textAlign = "center";
    pen.textBaseline = "middle";
    for (const theme of data.themes) {
      const own = view.dots.filter(function (dot) { return dot.point.theme === theme.id; });
      if (!own.length) {
        continue;
      }
      const words = shortName(theme.name);
      const width = pen.measureText(words).width + 20;
      const x = middleOf(own.map(function (dot) { return dot.x; }));
      const y = Math.min(...own.map(function (dot) { return dot.y; })) - MAP_REGION_EDGE;
      const box = {left: x - width / 2, top: y - 13, width: width, height: 26, theme: theme.id};
      if (overlaps(box, view.labels) && view.lit !== theme.id) {
        continue;
      }
      const lit = view.lit === theme.id;
      pen.fillStyle = tokenColour(lit ? "--primary-container" : "--surface");
      pen.strokeStyle = tokenColour(theme.colour ? "--map-" + theme.colour : "--map-other");
      pen.lineWidth = 2;
      pen.beginPath();
      pen.roundRect(box.left, box.top, box.width, box.height, 13);
      pen.fill();
      pen.stroke();
      pen.fillStyle = tokenColour(lit ? "--on-primary-container" : "--text");
      pen.fillText(words, x, y + 1);
      view.labels.push(box);
    }
  }

  function draw() {
    const box = canvas.getBoundingClientRect();
    const ratio = window.devicePixelRatio || 1;
    canvas.width = box.width * ratio;
    canvas.height = box.height * ratio;
    const pen = canvas.getContext("2d");
    pen.scale(ratio, ratio);
    placeDots(box);
    drawRegions(pen);
    for (const dot of view.dots) {
      if (view.lit && dot.point.theme !== view.lit) {
        drawDot(pen, dot, true);
      }
    }
    for (const dot of view.dots) {
      if (!view.lit || dot.point.theme === view.lit) {
        drawDot(pen, dot, false);
      }
    }
    drawNames(pen);
  }

  function under(event) {
    const box = canvas.getBoundingClientRect();
    const x = event.clientX - box.left;
    const y = event.clientY - box.top;
    for (const label of view.labels) {
      if (x >= label.left && x <= label.left + label.width && y >= label.top && y <= label.top + label.height) {
        return {theme: label.theme, x: x, y: y};
      }
    }
    let nearest = null;
    let reach = MAP_REACH * MAP_REACH;
    for (const dot of view.dots) {
      const distance = (dot.x - x) * (dot.x - x) + (dot.y - y) * (dot.y - y);
      if (distance < reach) {
        reach = distance;
        nearest = dot;
      }
    }
    return {dot: nearest, x: x, y: y, width: box.width};
  }

  function showTip(found) {
    canvas.classList.toggle("over", Boolean(found.dot || found.theme));
    if (!found.dot) {
      tip.hidden = true;
      return;
    }
    const theme = themes.get(found.dot.point.theme);
    tip.textContent = found.dot.point.name + " · " + (theme ? theme.name : "Fits no single theme");
    tip.hidden = false;
    tip.style.left = Math.max(8, Math.min(found.x + 14, found.width - 330)) + "px";
    tip.style.top = found.y + 14 + "px";
  }

  function open(found) {
    if (found.theme) {
      const address = new URL(canvas.dataset.themeUrl, window.location.href);
      address.searchParams.set("theme", found.theme);
      window.location.href = address.href;
    } else if (found.dot) {
      const address = new URL(canvas.dataset.paperUrl, window.location.href);
      address.searchParams.set("stem", found.dot.point.stem);
      window.location.href = address.href;
    }
  }

  function light(theme) {
    view.lit = theme;
    draw();
  }

  function zoomAt(event, step) {
    const box = canvas.getBoundingClientRect();
    const fromMiddleX = event.clientX - box.left - box.width / 2;
    const fromMiddleY = event.clientY - box.top - box.height / 2;
    view.zoom *= step;
    view.shiftX = (view.shiftX - fromMiddleX) * step + fromMiddleX;
    view.shiftY = (view.shiftY - fromMiddleY) * step + fromMiddleY;
    tip.hidden = true;
    draw();
  }

  canvas.addEventListener("pointerdown", function (down) {
    const from = {x: down.clientX, y: down.clientY, shiftX: view.shiftX, shiftY: view.shiftY};
    let moved = false;
    function move(event) {
      if (Math.abs(event.clientX - from.x) + Math.abs(event.clientY - from.y) > 4) {
        moved = true;
      }
      if (moved) {
        view.shiftX = from.shiftX + event.clientX - from.x;
        view.shiftY = from.shiftY + event.clientY - from.y;
        tip.hidden = true;
        draw();
      }
    }
    function up(event) {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      if (!moved) {
        open(under(event));
      }
    }
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  });
  canvas.addEventListener("pointermove", function (event) {
    const shown = tip.getBoundingClientRect();
    const onTip = !tip.hidden && event.clientX >= shown.left && event.clientX <= shown.right && event.clientY >= shown.top && event.clientY <= shown.bottom;
    if (!onTip) {
      showTip(under(event));
    }
  });
  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") {
      tip.hidden = true;
    }
  });
  canvas.addEventListener("pointerleave", function () {
    tip.hidden = true;
  });
  canvas.addEventListener("wheel", function (event) {
    if (!event.ctrlKey) {
      return;
    }
    event.preventDefault();
    zoomAt(event, event.deltaY < 0 ? MAP_ZOOM_STEP : 1 / MAP_ZOOM_STEP);
  }, {passive: false});
  canvas.addEventListener("dblclick", function (event) {
    const found = under(event);
    if (!found.dot && !found.theme) {
      zoomAt(event, MAP_ZOOM_STEP);
    }
  });

  for (const button of canvas.parentElement.querySelectorAll("[data-map-zoom]")) {
    button.addEventListener("click", function () {
      if (button.dataset.mapZoom === "whole") {
        view.zoom = 1;
        view.shiftX = 0;
        view.shiftY = 0;
      } else {
        const step = button.dataset.mapZoom === "in" ? MAP_ZOOM_STEP : 1 / MAP_ZOOM_STEP;
        view.zoom *= step;
        view.shiftX *= step;
        view.shiftY *= step;
      }
      draw();
    });
  }

  const moves = {left: [1, 0], right: [-1, 0], up: [0, 1], down: [0, -1]};
  for (const button of canvas.parentElement.querySelectorAll("[data-map-move]")) {
    button.addEventListener("click", function () {
      const move = moves[button.dataset.mapMove];
      view.shiftX += move[0] * MAP_MOVE_STEP;
      view.shiftY += move[1] * MAP_MOVE_STEP;
      draw();
    });
  }

  for (const card of document.querySelectorAll("[data-map-theme]")) {
    const theme = Number(card.dataset.mapTheme);
    card.addEventListener("mouseenter", function () { light(theme); });
    card.addEventListener("focusin", function () { light(theme); });
    card.addEventListener("mouseleave", function () { light(0); });
    card.addEventListener("focusout", function () { light(0); });
  }

  window.addEventListener("resize", draw);
  new MutationObserver(draw).observe(document.documentElement, {attributes: true, attributeFilter: ["data-theme"]});
  draw();
}

for (const canvas of document.querySelectorAll("[data-paper-map]")) {
  startPaperMap(canvas);
}

// ---- A chat opens at its newest answer ----

const chatEnd = document.querySelector("[data-chat-end]");
if (chatEnd && !location.hash) {
  const answers = document.querySelectorAll(".chat-answer");
  if (answers.length > 1) {
    answers[answers.length - 1].scrollIntoView({ block: "start" });
  }
}

// ---- A choice that reloads the page keeps the keyboard where it was ----

function focusChangedChoice() {
  const kept = JSON.parse(sessionStorage.getItem(FOCUS_KEY) || "null");
  sessionStorage.removeItem(FOCUS_KEY);
  if (!kept || kept.path !== window.location.pathname) {
    return;
  }
  for (const control of document.querySelectorAll("[data-submit-on-change]")) {
    if (control.name === kept.name && (kept.value === "" || control.value === kept.value)) {
      control.focus();
      return;
    }
  }
}

focusChangedChoice();
