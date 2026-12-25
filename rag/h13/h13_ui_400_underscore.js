#!/usr/bin/env node
/* Execute the shipped frontend's 400 catch branch with a minimal DOM harness. */

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const root = "/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论";
const html = fs.readFileSync(path.join(root, "rag/current/static/index.html"), "utf8");
const match = html.match(/<script>([\s\S]*?)<\/script>/);
if (!match) throw new Error("inline script not found");

class El {
  constructor(tag = "") {
    this.tag = tag;
    this.children = [];
    this.textContent = "";
    this.className = "";
    this.hidden = false;
    this.disabled = false;
    this.dataset = {};
    this.attrs = {};
    this.value = "";
    this.placeholder = "";
  }
  setAttribute(key, value) { this.attrs[key] = String(value); }
  getAttribute(key) { return this.attrs[key] ?? null; }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = [...nodes]; }
  addEventListener() {}
  focus() {}
  click() {}
  querySelectorAll() { return []; }
  querySelector() { return null; }
}

const selectors = [
  "#queryForm", "#queryInput", "#submitButton", "#status", "#pageTitle",
  "#pageSubtitle", "#answerPanel", "#answerHeading", "#answerMeta",
  "#answerLabel", "#answerText", "#answerSources", "#refusedSearch",
  "#resultsPanel", "#resultsHeading", "#resultsMeta", "#resultsList",
];
const elements = Object.fromEntries(selectors.map(selector => [selector, new El()]));
const modes = [new El(), new El()];
modes[0].dataset.mode = "search";
modes[1].dataset.mode = "ask";
elements["#queryInput"].value = "";

const fetches = [];
const document = {
  querySelector(selector) {
    if (!elements[selector]) elements[selector] = new El();
    return elements[selector];
  },
  querySelectorAll(selector) {
    return selector === ".mode" ? modes : [];
  },
  createElement(tag) { return new El(tag); },
};

async function fakeFetch(url) {
  fetches.push(String(url));
  return {
    ok: false,
    status: 400,
    async text() {
      return JSON.stringify({error: {code: "bad_request", message: "查询无有效词项"}});
    },
  };
}

const sandbox = {
  console,
  document,
  location: {search: "", href: "http://127.0.0.1:8765/"},
  history: {replaceState() {}},
  URL,
  URLSearchParams,
  AbortController,
  setTimeout,
  clearTimeout,
  fetch: fakeFetch,
};
sandbox.window = sandbox;
sandbox.globalThis = sandbox;

const source = match[1] +
  "\n;globalThis.__h5i = {runAsk, statusBox, answerPanel, answerHeading, answerText, resultsList};";
vm.createContext(sandbox);
vm.runInContext(source, sandbox, {filename: "index.inline.js"});

(async () => {
  await sandbox.__h5i.runAsk("___");
  const answerText = sandbox.__h5i.answerText;
  const result = {
    pass: (
      sandbox.__h5i.statusBox.textContent === "查询无有效词项，请换一种问法" &&
      sandbox.__h5i.statusBox.className.includes("warn") &&
      sandbox.__h5i.answerPanel.hidden === false &&
      sandbox.__h5i.answerHeading.textContent === "无法处理查询" &&
      answerText.children.length === 1 &&
      answerText.children[0].textContent === "查询无有效词项，请换一种问法" &&
      sandbox.__h5i.resultsList.children.length === 0 &&
      fetches.length === 1 && fetches[0].includes("/ask?q=___") &&
      !fetches.some(url => url.includes("/search?"))
    ),
    status_text: sandbox.__h5i.statusBox.textContent,
    status_class: sandbox.__h5i.statusBox.className,
    answer_heading: sandbox.__h5i.answerHeading.textContent,
    answer_panel_hidden: sandbox.__h5i.answerPanel.hidden,
    answer_text: answerText.children.map(node => node.textContent || ""),
    result_cards: sandbox.__h5i.resultsList.children.length,
    fetches,
    degraded_triggered: sandbox.__h5i.answerHeading.textContent === "生成服务不可用",
  };
  const out = path.join(root, "rag/h13/h13_ui_400_underscore.json");
  fs.writeFileSync(out + ".tmp", JSON.stringify(result, null, 2));
  fs.renameSync(out + ".tmp", out);
  process.stdout.write(JSON.stringify({pass: result.pass, fetches: result.fetches}) + "\n");
})().catch(error => {
  console.error(error);
  process.exit(1);
});
