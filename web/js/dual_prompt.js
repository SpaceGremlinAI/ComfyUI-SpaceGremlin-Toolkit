import { app } from "/scripts/app.js";

const NODE = "SpaceGremlinDualPrompt";
const MIN_HEIGHT = 300;
const PROMPTS = [
  { key: "fl2va", title: "FL2VA", hint: "First / Last" },
  { key: "ref2va", title: "REF2VA", hint: "References" },
];

const CSS = `
.sgdual{display:flex;flex-direction:column;gap:8px;width:100%;height:100%;min-height:${MIN_HEIGHT}px;box-sizing:border-box;font-family:system-ui,sans-serif}
.sgdual-part{flex:1;min-height:0;display:flex;flex-direction:column;border-radius:6px;overflow:hidden;border:2px solid var(--sgdual)}
.sgdual-part.fl2va{--sgdual:#ffb454}
.sgdual-part.ref2va{--sgdual:#6fb1ff}
.sgdual-title{flex:none;display:flex;align-items:baseline;gap:10px;padding:4px 10px;background:var(--sgdual);color:#10131a;font-size:20px;font-weight:800;line-height:1.3;letter-spacing:.5px}
.sgdual-title small{font-size:12px;font-weight:600;letter-spacing:0}
.sgdual textarea{flex:1;min-height:0;width:100%;box-sizing:border-box;resize:none;border:0;outline:0;padding:8px 10px;
  background:#101114;color:#d6d8de;font:12px/1.45 ui-monospace,monospace}
`;

function el(tag, className, text) {
  const e = document.createElement(tag);
  if (className) e.className = className;
  if (text !== undefined) e.textContent = text;
  return e;
}

function createPrompts(node, inputName) {
  const root = el("div", "sgdual");
  const areas = {};
  for (const { key, title, hint } of PROMPTS) {
    const part = el("div", "sgdual-part " + key);
    const head = el("div", "sgdual-title", title);
    head.append(el("small", "", hint));
    const area = el("textarea");
    area.placeholder = `${title} prompt`;
    area.spellcheck = false;
    area.setAttribute("aria-label", `${title} prompt`);
    area.addEventListener("change", () => {
      node.graph?.setDirtyCanvas?.(true, true);
      app.extensionManager?.workflow?.activeWorkflow?.changeTracker?.checkState?.();
    });
    // The wheel scrolls a long prompt, otherwise it zooms the canvas.
    area.addEventListener("wheel", (e) => {
      if (!e.ctrlKey && area.scrollHeight > area.clientHeight) e.stopPropagation();
    }, { passive: true });
    areas[key] = area;
    part.append(head, area);
    root.append(part);
  }
  // Typing must not trigger canvas shortcuts, nor selecting text drag the node. Ctrl+Enter still runs the workflow.
  for (const type of ["keydown", "keyup", "copy", "paste", "cut", "pointerdown"]) {
    root.addEventListener(type, (e) => {
      if (e.target.tagName === "TEXTAREA" && !((e.ctrlKey || e.metaKey) && e.key === "Enter")) e.stopPropagation();
    });
  }

  return node.addDOMWidget(inputName, "SPACEGREMLIN_DUAL_PROMPT", root, {
    getValue: () => JSON.stringify(Object.fromEntries(PROMPTS.map(({ key }) => [key, areas[key].value]))),
    setValue: (value) => {
      let saved = {};
      try {
        saved = (typeof value === "string" ? JSON.parse(value || "{}") : value) ?? {};
      } catch { /* unreadable: start empty */ }
      for (const { key } of PROMPTS) {
        const text = typeof saved[key] === "string" ? saved[key] : "";
        if (areas[key].value !== text) areas[key].value = text;
      }
    },
    getMinHeight: () => MIN_HEIGHT,
    hideOnZoom: false,
  });
}

app.registerExtension({
  name: "SpaceGremlin.DualPrompt",
  setup() {
    const style = el("style");
    style.textContent = CSS;
    document.head.append(style);
  },
  getCustomWidgets() {
    return {
      SPACEGREMLIN_DUAL_PROMPT: (node, inputName) => ({ widget: createPrompts(node, inputName) }),
    };
  },
  nodeCreated(node) {
    if (node.comfyClass === NODE) node.setSize([Math.max(node.size[0], 480), Math.max(node.size[1], 620)]);
  },
});
