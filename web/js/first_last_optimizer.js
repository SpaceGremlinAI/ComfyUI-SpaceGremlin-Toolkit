import { app } from "/scripts/app.js";
import { api } from "/scripts/api.js";

const NODE = "FirstLastOptimizer";
const SUBFOLDER = "first_last"; // ComfyUI/input/first_last
const HEIGHT = 210;
const SLOTS = ["first", "last"];

const CSS = `
.sgfl{display:flex;gap:6px;width:100%;height:100%;min-height:${HEIGHT}px;box-sizing:border-box;padding:6px;border-radius:6px;
  background:#1b1c20;color:#d6d8de;font:12px system-ui,sans-serif}
.sgfl-slot{position:relative;flex:1;min-width:0;border:1px dashed #4a4d57;border-radius:5px;background:#101114;overflow:hidden;
  cursor:pointer;user-select:none;display:flex;align-items:center;justify-content:center;text-align:center;color:#9498a3}
.sgfl-slot:hover{border-color:#8a8f9c}
.sgfl-slot.filled{border:2px solid #6fb1ff}
.sgfl-slot.over{border-color:#ffb454}
.sgfl-slot.wired{opacity:.5;cursor:default}
.sgfl-slot img{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;pointer-events:none}
.sgfl-label{position:absolute;left:4px;top:4px;padding:0 7px;height:18px;border-radius:9px;background:#000b;color:#fff;font:600 11px/18px system-ui}
.sgfl-slot.filled .sgfl-label{background:#6fb1ff;color:#0b1420}
.sgfl-del{position:absolute;right:4px;top:4px;width:20px;height:20px;padding:0;border:0;border-radius:10px;background:#000b;color:#fff;
  font:14px/20px system-ui;cursor:pointer;opacity:0}
.sgfl-slot:hover .sgfl-del,.sgfl-del:focus-visible{opacity:1}
.sgfl-del:hover{background:#c33}
.sgfl-hint{padding:26px 6px 6px}
`;

function el(tag, className, text) {
  const e = document.createElement(tag);
  if (className) e.className = className;
  if (text !== undefined) e.textContent = text;
  return e;
}

function createSlots(node, inputName) {
  let state = { first: null, last: null }; // each: { name, subfolder }
  let dragged = null;
  let target = "first";
  let message = null; // { slot, text }

  const root = el("div", "sgfl");
  const picker = el("input");
  picker.type = "file";
  picker.accept = "image/*";
  picker.multiple = true;
  picker.style.display = "none";

  const wired = (slot) => node.inputs?.find((i) => i.name === slot + "_image")?.link != null;

  function changed() {
    render();
    node.graph?.setDirtyCanvas?.(true, true);
    app.extensionManager?.workflow?.activeWorkflow?.changeTracker?.checkState?.();
  }

  // One file goes to the chosen slot, a second one to the other slot.
  async function importFiles(fileList, slot) {
    const files = [...fileList].filter((f) => f.type.startsWith("image/")).slice(0, 2);
    const slots = files.length === 2 ? SLOTS : [slot];
    message = null;
    for (const [i, file] of files.entries()) {
      try {
        const body = new FormData();
        body.append("image", file);
        body.append("type", "input");
        body.append("subfolder", SUBFOLDER);
        const res = await api.fetchApi("/upload/image", { method: "POST", body });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const saved = await res.json();
        state[slots[i]] = { name: saved.name, subfolder: saved.subfolder };
      } catch (err) {
        console.error("[First Last Optimizer]", file.name, err);
        message = { slot: slots[i], text: "Import failed" };
      }
    }
    changed();
  }

  function buildSlot(slot) {
    const item = state[slot];
    const box = el("div", "sgfl-slot");
    if (wired(slot)) {
      box.classList.add("wired");
      box.append(el("div", "sgfl-hint", "From input"));
    } else if (item) {
      box.classList.add("filled");
      box.title = item.name;
      box.draggable = true;
      const img = el("img");
      img.src = api.apiURL("/view?" + new URLSearchParams({ filename: item.name, subfolder: item.subfolder ?? "", type: "input" }));
      img.alt = item.name;
      const del = el("button", "sgfl-del", "×");
      del.type = "button";
      del.title = "Remove";
      del.onclick = (e) => {
        e.stopPropagation();
        state[slot] = null;
        changed();
      };
      box.append(img, del);
    } else {
      const text = message?.slot === slot ? message.text : slot === "first" ? "Click or drop an image" : "Optional: click or drop an image";
      box.append(el("div", "sgfl-hint", text));
    }
    box.append(el("span", "sgfl-label", slot === "first" ? "First" : "Last"));

    box.onclick = () => {
      if (wired(slot)) return;
      target = slot;
      picker.click();
    };
    box.ondragstart = (e) => {
      dragged = slot;
      e.dataTransfer.effectAllowed = "move";
      e.dataTransfer.setData("text/plain", item?.name ?? "");
    };
    box.ondragend = () => {
      dragged = null;
    };
    box.ondragover = (e) => {
      const files = !dragged && [...(e.dataTransfer?.types ?? [])].includes("Files");
      if (wired(slot) || !(files || (dragged && dragged !== slot))) return;
      e.preventDefault();
      box.classList.add("over");
    };
    box.ondragleave = () => box.classList.remove("over");
    box.ondrop = (e) => {
      box.classList.remove("over");
      if (wired(slot)) return;
      e.preventDefault();
      if (dragged) {
        if (dragged !== slot) [state.first, state.last] = [state.last, state.first];
        dragged = null;
        changed();
      } else {
        importFiles(e.dataTransfer.files, slot);
      }
    };
    return box;
  }

  function render() {
    root.replaceChildren(...SLOTS.map(buildSlot), picker);
  }

  picker.onchange = () => {
    importFiles(picker.files, target);
    picker.value = "";
  };
  // Without this, ComfyUI would try to open the dropped image as a workflow.
  root.addEventListener("dragover", (e) => e.stopPropagation());
  root.addEventListener("drop", (e) => {
    e.preventDefault();
    e.stopPropagation();
  });

  const widget = node.addDOMWidget(inputName, "SPACEGREMLIN_FIRST_LAST", root, {
    getValue: () => JSON.stringify(state),
    setValue: (value) => {
      let saved = {};
      try {
        saved = (typeof value === "string" ? JSON.parse(value || "{}") : value) ?? {};
      } catch { /* unreadable: start empty */ }
      state = { first: saved.first?.name ? saved.first : null, last: saved.last?.name ? saved.last : null };
      render();
    },
    getMinHeight: () => HEIGHT,
    hideOnZoom: false,
  });
  widget.renderSlots = render;
  render();
  return widget;
}

app.registerExtension({
  name: "SpaceGremlin.FirstLastOptimizer",
  setup() {
    const style = el("style");
    style.textContent = CSS;
    document.head.append(style);
  },
  getCustomWidgets() {
    return {
      SPACEGREMLIN_FIRST_LAST: (node, inputName) => ({ widget: createSlots(node, inputName) }),
    };
  },
  nodeCreated(node) {
    if (node.comfyClass !== NODE) return;
    const widget = node.widgets.find((w) => w.name === "frames");
    for (const name of ["onConnectionsChange", "onConfigure"]) {
      const previous = node[name];
      node[name] = function (...args) {
        const result = previous?.apply(this, args);
        setTimeout(() => widget.renderSlots());
        return result;
      };
    }
    node.setSize([Math.max(node.size[0], 400), node.computeSize()[1]]);
  },
});
