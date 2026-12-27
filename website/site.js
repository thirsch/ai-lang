"use strict";
const $ = selector => document.querySelector(selector);
const de = document.documentElement.lang === "de";
const nav = $("nav"), menu = $("#menu"), theme = $("#theme");
function setMenu(open) {
  nav.classList.toggle("open", open);
  menu.setAttribute("aria-expanded", String(open));
}
menu.onclick = () => setMenu(!nav.classList.contains("open"));
nav.onclick = () => setMenu(false);
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && nav.classList.contains("open")) {
    setMenu(false);
    menu.focus();
  }
});
function setTheme(dark) {
  document.documentElement.classList.toggle("dark", dark);
  theme.setAttribute("aria-pressed", String(dark));
  $("#theme path").setAttribute("d", dark
    ? "M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0M12 1v2m0 18v2M1 12h2m18 0h2M4 4l2 2m12 12 2 2M4 20l2-2M18 6l2-2"
    : "M21 13A9 9 0 0 1 11 3a9 9 0 1 0 10 10Z");
}
try { setTheme(localStorage.getItem("theme") === "dark"); } catch {}
theme.onclick = () => {
  const dark = !document.documentElement.classList.contains("dark");
  setTheme(dark);
  try { localStorage.setItem("theme", dark ? "dark" : "light"); } catch {}
};

const samples = document.querySelectorAll(".sample");
const tabs = document.querySelectorAll(".tabs button");
const input = $("#values"), output = $("output"), submit = $("form button");
let sample, pending, feedback;
for (const code of document.querySelectorAll(".sample code")) {
  const lines = code.textContent.split("\n");
  code.replaceChildren();
  lines.forEach((text, index) => {
    const line = document.createElement("span");
    line.className = "line";
    for (const token of text.split(/(@\w+|#|\bI\b|-?\d+|\w+(?=\())/g)) {
      const span = document.createElement("span");
      span.className = token === "I" ? "type" : /^-?\d/.test(token) ? "num" :
        /^[@#]|^(fold|map|keep)$/.test(token) ? "kw" : /^\w+$/.test(token) ? "fn" : "";
      span.textContent = token;
      line.append(span);
    }
    if (index) code.append("\n");
    code.append(line);
  });
}
function clearResult() {
  pending?.abort();
  submit.disabled = false;
  output.classList.remove("error");
  output.value = "–";
}
function choose(tab) {
  clearResult();
  sample = document.getElementById(tab.dataset.for);
  for (const item of tabs) item.setAttribute("aria-pressed", String(item === tab));
  for (const item of samples) item.hidden = item !== sample;
  input.value = sample.dataset.default;
  output.value = sample.dataset.result;
}
for (const tab of tabs) tab.onclick = () => choose(tab);
choose(tabs[0]);
input.oninput = clearResult;
$("form").onsubmit = async event => {
  event.preventDefault();
  clearResult();
  const request = pending = new AbortController();
  submit.disabled = true;
  output.value = "…";
  try {
    const response = await fetch("/run/" + sample.id, {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: input.value, signal: request.signal
    });
    const text = await response.text();
    if (request.signal.aborted) return;
    output.classList.toggle("error", !response.ok);
    // Keep arbitrarily large integer results intact.
    output.value = response.ok ? text : de && response.status === 400
      ? "Gib eine Liste ganzer Zahlen ein, z. B. [1,2,3]." : JSON.parse(text);
  } catch {
    if (!request.signal.aborted) {
      output.classList.add("error");
      output.value = de ? "Anfrage fehlgeschlagen. Bitte erneut versuchen." : "Request failed. Please try again.";
    }
  } finally {
    if (!request.signal.aborted) submit.disabled = false;
  }
};
$("#copy").onclick = async () => {
  const code = sample.querySelector("code");
  try {
    await navigator.clipboard.writeText(code.textContent);
    $("#copy span").textContent = de ? "Kopiert" : "Copied";
  } catch {
    window.getSelection().selectAllChildren(code);
    $("#copy span").textContent = de ? "Markiert" : "Selected";
  }
  clearTimeout(feedback);
  feedback = setTimeout(() => { $("#copy span").textContent = de ? "Kopieren" : "Copy"; }, 1800);
};
