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
const PAGE_SIZE_KEY = "pepa-page-size";
const PAGE_IMAGE_SIZES = {
  "": "200px",
  medium: "340px",
  large: "520px",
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
};
const openedMenu = {menu: null, anchor: null, pick: null};
const ITEM_PREFIX = "pepa-item: ";
const STEP_HEADING = "── ";
const KEPT_PREFIX = "pepa-kept:";
const CONTINUE_NOTE = "This run did not finish. Continue runs the steps left for the same items; finished work is skipped.";

const AFTER_SEND = {
  run: showRun,
  stop: function () {},
  answer: clearAnswer,
};

document.addEventListener("submit", function (event) {
  const form = event.target;
  if (form.dataset.confirm && form.dataset.confirmed !== "yes") {
    event.preventDefault();
    askFirst(form);
    return;
  }
  form.dataset.confirmed = "";
  if (form.dataset.busy) {
    const button = form.querySelector("button.filled");
    button.textContent = form.dataset.busy;
    button.disabled = true;
  }
  if (form.hasAttribute("data-collect-ticked")) {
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

document.addEventListener("click", function (event) {
  if (event.target.tagName === "DIALOG") {
    event.target.close();
    return;
  }
  const opener = event.target.closest("[data-open]");
  if (opener) {
    document.getElementById(opener.dataset.open).showModal();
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

document.addEventListener("change", function (event) {
  if (event.target.matches("[data-select-all]")) {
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
    event.target.form.requestSubmit();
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
    if (event.target.name === "step" || event.target.name === "again pepa-sum" || event.target.name.startsWith("run_model|")) {
      loadEstimate(form);
      return;
    }
    showEstimates(form);
  });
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
  for (const button of document.querySelectorAll("[data-paper-list] .bulk-bar button")) {
    button.disabled = count === 0;
  }
  document.querySelector("[data-process-label]").textContent = count ? `Process ${count} ticked` : "Process items";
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
  const run = form.querySelector(".actions .filled");
  error.hidden = true;
  run.disabled = false;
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
      run.disabled = true;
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
      text = data.error;
    }
  } catch (error) {
    text = "The cost could not be worked out.";
  }
  if (text) {
    for (const line of form.querySelectorAll("[data-estimate-line]")) {
      line.textContent = text;
    }
  }
  showEstimates(form);
}

const ESTIMATE_WORDS = {
  "pepa-sum": {line: "to summarise", ask: "summarise", done: "nothing to summarise: every item is done or skipped", first: "prepared"},
};

function showEstimates(form) {
  delete form.dataset.confirm;
  const data = form.dataset.estimate ? JSON.parse(form.dataset.estimate) : {};
  const asks = [];
  let total = 0;
  let priced = false;
  for (const box of form.querySelectorAll("[data-estimate-step]")) {
    const app = box.dataset.estimateStep;
    const options = form.querySelector(`[data-step-options="${app}"]`);
    if (!options) {
      continue;
    }
    options.hidden = !box.checked;
    options.querySelector("[data-limit]").value = "";
    if (!box.checked || !data[app]) {
      continue;
    }
    const shown = describeEstimate(app, data[app], options);
    options.querySelector("[data-estimate-line]").textContent = shown.text;
    if (shown.papers === 0) {
      continue;
    }
    asks.push(shown.ask);
    if (shown.limit !== null) {
      options.querySelector("[data-limit]").value = (Math.ceil(shown.limit * 100) / 100).toFixed(2);
      total += shown.cost;
      priced = true;
    }
  }
  if (asks.length === 0) {
    return;
  }
  const question = asks.join(" and ");
  form.dataset.confirm = question.charAt(0).toUpperCase() + question.slice(1) + "?";
  form.dataset.confirmDetail = priced ? `About $${total.toFixed(2)} at list price, billed to your key.` : "Billed to your key.";
  form.dataset.confirmButton = "Run";
}

function describeEstimate(app, data, options) {
  const words = ESTIMATE_WORDS[app];
  if (data.papers === 0) {
    const text = words.done.charAt(0).toUpperCase() + words.done.slice(1) + ".";
    return {text: text, papers: 0, ask: "", cost: 0, limit: null};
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
    return {text: text + "; the price of this model is not known here.", papers: data.papers, ask: `${words.ask} ${count}`, cost: 0, limit: null};
  }
  text += `, about $${limit.toFixed(2)} at list price`;
  return {text: text + ".", papers: data.papers, ask: `${words.ask} ${count}`, cost: limit, limit: limit};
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

function leaveOutRange(form, box, shift) {
  const boxes = Array.from(form.querySelectorAll('input[name="skip"]'));
  const last = form.dataset.lastSkip;
  form.dataset.lastSkip = boxes.indexOf(box);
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
      for (const box of leaveOutRange(marker, event.target, event.shiftKey)) {
        showKind(marker, box);
      }
      countMarks(marker);
    }
    const zoom = event.target.closest("[data-zoom]");
    if (zoom) {
      event.preventDefault();
      const dialog = document.getElementById("zoom");
      dialog.querySelector("[data-zoom-image]").src = zoom.dataset.zoom;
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
    const reply = await fetch(form.action, {method: "POST", body: body});
    if (!reply.ok) {
      count.textContent = `Stopped at ${index + 1} of ${files.length}: the console refused this file (${reply.status}).`;
      input.disabled = false;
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
  runDialog.showModal();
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
  for (const menu of document.querySelectorAll("details.row-menu[open]")) {
    if (!menu.contains(event.target)) {
      menu.open = false;
    }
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
    const summarise = form.querySelector('[data-estimate-step="pepa-sum"]');
    if (summarise && !summarise.disabled) {
      summarise.checked = true;
    }
    runDialog.showModal();
    loadEstimate(form);
  }
}

for (const panel of document.querySelectorAll(".run")) {
  followRun(panel);
}

const runWindow = document.querySelector(".run-window");
if (runWindow) {
  const runPill = document.querySelector("[data-run-show]");
  runWindow.addEventListener("close", function () {
    runPill.hidden = runWindow.querySelector(".run") === null;
  });
  runPill.addEventListener("click", function () {
    runPill.hidden = true;
    runWindow.showModal();
  });
  if (runWindow.hasAttribute("data-open-on-load")) {
    runWindow.showModal();
  } else {
    runPill.hidden = runWindow.querySelector(".run") === null;
  }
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
  let data;
  try {
    const response = await fetch(form.action, {
      method: "POST",
      body: new FormData(form),
      headers: {Accept: "application/json"},
    });
    data = await response.json();
  } catch (error) {
    showMessage("The console did not accept that. Reload the page and try again.");
    return;
  }
  if (data.error) {
    showMessage(data.error);
    return;
  }
  AFTER_SEND[form.dataset.fetch](form, data);
}

function showRun(form, data) {
  const slot = document.getElementById(form.dataset.slot);
  const dialog = form.closest("dialog");
  if (dialog && dialog !== slot) {
    dialog.close();
  }
  slot.innerHTML = data.panel;
  if (form.querySelector('[data-only-names] input[name="only"]')) {
    clearTicks();
  }
  if (slot.tagName === "DIALOG" && !slot.open) {
    document.querySelector("[data-run-show]").hidden = true;
    slot.showModal();
  }
  followRun(slot.querySelector(".run"));
}

function clearAnswer(form) {
  form.elements.text.value = "";
  form.hidden = true;
}

function handlePickClick(event) {
  const opener = event.target.closest("[data-pick]");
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
  const runWindow = panel.closest(".run-window");
  panel.remove();
  if (runWindow) {
    runWindow.close();
    document.querySelector("[data-run-show]").hidden = true;
  }
}

function showMessage(text) {
  const old = document.querySelector(".snackbar");
  if (old) {
    old.remove();
  }
  const bar = document.createElement("div");
  bar.className = "snackbar";
  bar.setAttribute("role", "status");
  bar.textContent = text;
  document.body.append(bar);
}

function wait(milliseconds) {
  return new Promise(function (resolve) {
    setTimeout(resolve, milliseconds);
  });
}

async function followRun(panel) {
  const log = panel.querySelector("[data-lines]");
  const pending = panel.querySelector("[data-pending]");
  let next = 0;
  while (panel.isConnected) {
    let data;
    try {
      const response = await fetch(panel.dataset.log + "?after=" + next);
      data = await response.json();
    } catch (error) {
      const status = panel.querySelector("[data-status]");
      status.textContent = "Console stopped";
      status.className = "status status-failed";
      return;
    }

    const atBottom = log.scrollTop + log.clientHeight >= log.scrollHeight - 40;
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
    row.title = name;
    row.innerHTML = '<span class="item-icon" aria-hidden="true"></span><span class="item-name"></span><span class="item-detail"></span>';
    row.querySelector(".item-name").textContent = name;
  }
  row.className = "item item-" + (state === "start" ? "running" : state);
  if (state === "start") {
    running.append(row);
    return;
  }
  row.querySelector(".item-detail").textContent = detail;
  addReadLink(panel, row, state, name);
  finished.prepend(row);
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
  status.textContent = statusText;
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
  showAsk(panel, data);
  showPill(panel, data);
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

function showPill(panel, data) {
  const pill = document.querySelector("[data-run-show]");
  if (!pill || !panel.closest(".run-window")) {
    return;
  }
  const box = panel.querySelector("[data-items]");
  let text = `Library run · ${data.label}`;
  if (data.status === "running" && !box.hidden && box.dataset.stepLabel === panel.dataset.heading) {
    text += " · " + box.querySelector("[data-items-count]").textContent;
  } else if (data.status === "running" && panel.dataset.heading) {
    text += " · " + panel.dataset.heading;
  }
  pill.querySelector("[data-pill-text]").textContent = text;
  pill.querySelector("[data-pill-dot]").className = "dot dot-" + data.status;
}

function showDot(dot, stepStatus) {
  const before = dot.dataset.status;
  dot.dataset.status = stepStatus;
  dot.className = "dot dot-" + stepStatus;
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
    region.dataset.refreshed = "yes";
    region.innerHTML = fresh.innerHTML;
    delay = Number(fresh.dataset.live || 0);
  }
}


// ---- A run's cost after a change of model or setting ----

document.addEventListener("change", function (event) {
  const field = event.target;
  if (!field.name || !field.closest(".run-models, .run-settings") || field.closest("#run-dialog")) {
    return;
  }
  refreshCost(field.form);
});

async function refreshCost(form) {
  const cost = document.querySelector("[data-cost]");
  if (!cost) {
    return;
  }
  const address = new URL(window.location.href);
  for (const field of form.querySelectorAll(".run-models [name], .run-settings [name]")) {
    address.searchParams.set(field.name, field.value);
  }
  cost.textContent = "Working out the cost…";
  try {
    const response = await fetch(address.href);
    const page = new DOMParser().parseFromString(await response.text(), "text/html");
    const fresh = page.querySelector("[data-cost]");
    cost.textContent = fresh ? fresh.textContent : "The cost could not be worked out for this model.";
    const freshButton = page.querySelector(".form-actions button.filled");
    form.querySelector(".form-actions button.filled").disabled = !freshButton || freshButton.disabled;
    history.replaceState(history.state, "", address.href);
  } catch (error) {
    cost.textContent = "The console did not answer, so the cost for this model is not known.";
  }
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
    closeMenu();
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
  for (const group of groups) {
    if (group.label) {
      const heading = document.createElement("div");
      heading.className = "menu-group";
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
  const next = Math.min(Math.max(now + step, 0), options.length - 1);
  options[next].focus();
}

function enhanceSelect(select) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "select-button";
  button.setAttribute("aria-haspopup", "listbox");
  button.setAttribute("aria-expanded", "false");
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

function showSelectMenu(button) {
  const select = button.previousElementSibling;
  const items = [];
  for (const option of select.options) {
    items.push({value: option.value, label: option.textContent, detail: option.dataset.detail || ""});
  }
  openMenu(button, [{label: "", items: items}], select.value, function (value) {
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
  form.append("token", document.querySelector('input[name="token"]').value);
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


// ---- Unsent text: kept in this browser until the run starts ----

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

document.addEventListener("submit", function (event) {
  const form = event.target.closest("[data-forget-kept]");
  if (!form) {
    return;
  }
  try {
    window.localStorage.removeItem(KEPT_PREFIX + form.dataset.forgetKept);
  } catch (error) {
    return;
  }
});
