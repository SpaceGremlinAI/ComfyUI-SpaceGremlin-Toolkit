import { app } from "/scripts/app.js";
import { api } from "/scripts/api.js";

const SUBFOLDER = "ref_rack"; // ComfyUI/input/ref_rack
const MIN_HEIGHT = 360; // three visible rows of thumbnails
const IMAGE_FILE = /\.(png|jpe?g|webp|bmp|gif|tiff?)$/i;

const CSS = `
.refrack{display:flex;flex-direction:column;gap:6px;width:100%;height:100%;min-height:${MIN_HEIGHT}px;box-sizing:border-box;
  padding:6px;border-radius:6px;background:#1b1c20;color:#d6d8de;font:12px system-ui,sans-serif}
.refrack.drop{outline:2px dashed #6fb1ff;outline-offset:-2px}
.refrack-bar{display:flex;align-items:center;gap:8px;flex:none}
.refrack-bar button{padding:4px 10px;border:1px solid #4a4d57;border-radius:4px;background:#2b2d34;color:inherit;font:inherit;cursor:pointer}
.refrack-bar button:hover{background:#383b44}
.refrack-count{margin-left:auto;font-variant-numeric:tabular-nums}
.refrack-count.full{color:#ffb454}
.refrack-view{position:relative;flex:1;min-height:0}
.refrack-grid{position:absolute;inset:0;overflow-y:auto;display:grid;gap:6px;align-content:start;grid-auto-rows:max-content;
  grid-template-columns:repeat(auto-fill,minmax(92px,1fr))}
.refrack-empty{grid-column:1/-1;padding:24px 8px;text-align:center;color:#9498a3}
.refrack-item{position:relative;aspect-ratio:1;border:2px solid transparent;border-radius:5px;background:#101114;
  cursor:pointer;overflow:hidden;user-select:none}
.refrack-item img{width:100%;height:100%;object-fit:contain;display:block;opacity:.4;pointer-events:none}
.refrack-item.on{border-color:#6fb1ff}
.refrack-item.on img{opacity:1}
.refrack-item.before{box-shadow:-4px 0 0 #ffb454}
.refrack-item.after{box-shadow:4px 0 0 #ffb454}
.refrack-item.dragging{opacity:.35}
.refrack-num{position:absolute;left:3px;top:3px;min-width:18px;height:18px;line-height:18px;border-radius:9px;
  background:#6fb1ff;color:#0b1420;font-weight:700;text-align:center}
.refrack-type{position:absolute;left:3px;bottom:3px;padding:0 6px;height:18px;border:0;border-radius:9px;
  background:#000b;color:#fff;font:600 11px/18px system-ui;cursor:pointer}
.refrack-type.decor{background:#4fae7b;color:#06150d}
.refrack-type:hover{outline:1px solid #fff}
.refrack-del{position:absolute;right:3px;top:3px;width:20px;height:20px;padding:0;border:0;border-radius:10px;
  background:#000b;color:#fff;font:14px/20px system-ui;cursor:pointer;opacity:0}
.refrack-item:hover .refrack-del,.refrack-del:focus-visible{opacity:1}
.refrack-del:hover{background:#c33}
`;

function el(tag, className, text) {
  const e = document.createElement(tag);
  if (className) e.className = className;
  if (text !== undefined) e.textContent = text;
  return e;
}

function parse(value) {
  try {
    const items = typeof value === "string" ? JSON.parse(value || "[]") : value;
    return Array.isArray(items) ? items.filter((i) => i && i.name) : [];
  } catch {
    return [];
  }
}

function createRack(node, inputName) {
  let items = []; // { name, subfolder, on, decor }
  let dragged = null;
  let messageTimer;

  const root = el("div", "refrack");
  const bar = el("div", "refrack-bar");
  const add = el("button", "", "Import");
  add.type = "button";
  const count = el("span", "refrack-count");
  const grid = el("div", "refrack-grid");
  const picker = el("input");
  picker.type = "file";
  picker.accept = "image/*";
  picker.multiple = true;
  picker.style.display = "none";
  bar.append(add, count);
  const view = el("div", "refrack-view"); // node height does not depend on the number of images
  view.append(grid);
  root.append(bar, view, picker);

  const limit = () => node.widgets?.find((w) => w.name === "max_refs")?.value ?? 9;
  const active = () => items.filter((i) => i.on).length;

  function showCount() {
    count.textContent = `${active()} / ${limit()}`;
    count.classList.toggle("full", active() >= limit());
  }
  function say(text) {
    clearTimeout(messageTimer);
    count.textContent = text;
    count.classList.add("full");
    messageTimer = setTimeout(showCount, 3000);
  }
  function changed() {
    render();
    node.graph?.setDirtyCanvas?.(true, true);
    app.extensionManager?.workflow?.activeWorkflow?.changeTracker?.checkState?.();
  }

  function clearMarks() {
    for (const c of grid.children) c.classList.remove("before", "after", "dragging");
  }
  function isAfter(e, card) {
    const r = card.getBoundingClientRect();
    return e.clientX > r.left + r.width / 2;
  }

  function render() {
    grid.replaceChildren();
    if (!items.length) grid.append(el("div", "refrack-empty", "Import images or drop them here"));
    let n = 0;
    for (const item of items) {
      const card = el("div", "refrack-item" + (item.on ? " on" : ""));
      card.title = item.name;
      card.draggable = true;
      const img = el("img");
      const q = new URLSearchParams({ filename: item.name, subfolder: item.subfolder ?? "", type: "input" });
      img.src = api.apiURL("/view?" + q);
      img.alt = item.name;
      img.loading = "lazy";
      card.append(img);
      if (item.on) card.append(el("span", "refrack-num", String(++n)));
      const del = el("button", "refrack-del", "×");
      del.type = "button";
      del.title = "Remove from rack";
      del.onclick = (e) => {
        e.stopPropagation();
        items = items.filter((i) => i !== item);
        changed();
      };
      card.append(del);
      const type = el("button", "refrack-type" + (item.decor ? " decor" : ""), item.decor ? "Scene" : "Subject");
      type.type = "button";
      type.title = item.decor
        ? "Scene: keeps its background, trimmed to the multiple. Click to switch to Subject."
        : "Subject (character / object): cut out on white. Click to switch to Scene.";
      type.onclick = (e) => {
        e.stopPropagation();
        item.decor = !item.decor;
        changed();
      };
      card.append(type);

      card.onclick = () => {
        if (!item.on && active() >= limit()) return say(`Maximum ${limit()} images`);
        item.on = !item.on;
        changed();
      };
      card.ondragstart = (e) => {
        dragged = item;
        e.dataTransfer.effectAllowed = "move";
        e.dataTransfer.setData("text/plain", item.name);
        card.classList.add("dragging");
      };
      card.ondragend = () => {
        dragged = null;
        clearMarks();
      };
      card.ondragover = (e) => {
        if (!dragged) return;
        e.preventDefault();
        for (const c of grid.children) c.classList.remove("before", "after");
        if (dragged !== item) card.classList.add(isAfter(e, card) ? "after" : "before");
      };
      card.ondrop = (e) => {
        if (!dragged) return;
        e.preventDefault();
        if (dragged === item) return;
        const moved = dragged;
        dragged = null;
        items = items.filter((i) => i !== moved);
        items.splice(items.indexOf(item) + (isAfter(e, card) ? 1 : 0), 0, moved);
        changed();
      };
      grid.append(card);
    }
    showCount();
  }

  async function importFiles(files) {
    const images = [...files].filter((f) => f.type.startsWith("image/") || IMAGE_FILE.test(f.name));
    if (!images.length) return;
    add.disabled = true;
    let failed = 0;
    for (const [i, file] of images.entries()) {
      clearTimeout(messageTimer);
      count.textContent = `Importing ${i + 1} / ${images.length}`;
      try {
        const body = new FormData();
        body.append("image", file);
        body.append("type", "input");
        body.append("subfolder", SUBFOLDER);
        const res = await api.fetchApi("/upload/image", { method: "POST", body });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const saved = await res.json();
        const known = items.some((x) => x.name === saved.name && x.subfolder === saved.subfolder);
        if (!known) items.push({ name: saved.name, subfolder: saved.subfolder, on: active() < limit() });
      } catch (err) {
        failed++;
        console.error("[Ref Image Optimizer]", file.name, err);
      }
    }
    add.disabled = false;
    changed();
    if (failed) say(`${failed} import(s) failed`);
  }

  add.onclick = () => picker.click();
  picker.onchange = () => {
    importFiles(picker.files);
    picker.value = "";
  };

  // Without stopPropagation, ComfyUI would try to open the dropped image as a workflow.
  const hasFiles = (e) => !dragged && [...(e.dataTransfer?.types ?? [])].includes("Files");
  root.addEventListener("dragover", (e) => {
    e.stopPropagation();
    if (!hasFiles(e)) return;
    e.preventDefault();
    root.classList.add("drop");
  });
  root.addEventListener("dragleave", (e) => {
    if (!root.contains(e.relatedTarget)) root.classList.remove("drop");
  });
  root.addEventListener("drop", (e) => {
    e.stopPropagation();
    root.classList.remove("drop");
    if (!hasFiles(e)) return;
    e.preventDefault();
    importFiles(e.dataTransfer.files);
  });
  // The wheel scrolls the rack when it overflows, otherwise it zooms the canvas.
  grid.addEventListener("wheel", (e) => {
    if (!e.ctrlKey && grid.scrollHeight > grid.clientHeight) e.stopPropagation();
  }, { passive: true });

  const widget = node.addDOMWidget(inputName, "SPACEGREMLIN_REF_RACK", root, {
    getValue: () => JSON.stringify(items),
    setValue: (v) => {
      items = parse(v);
      render();
    },
    getMinHeight: () => MIN_HEIGHT,
    hideOnZoom: false,
  });
  widget.applyLimit = () => {
    let n = 0;
    for (const i of items) if (i.on && ++n > limit()) i.on = false;
    changed();
  };
  render();
  return widget;
}

app.registerExtension({
  name: "SpaceGremlin.RefImageOptimizer",
  setup() {
    const style = el("style");
    style.textContent = CSS;
    document.head.append(style);
  },
  beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData.name !== "RefImageOptimizer") return;
    // Older workflows: "resize" (2nd widget) was removed, then "multiple" (3rd widget) was added.
    const configure = nodeType.prototype.configure;
    nodeType.prototype.configure = function (info, ...rest) {
      if (Array.isArray(info?.widgets_values)) {
        const v = [...info.widgets_values];
        if (typeof v[1] === "boolean") v.splice(1, 1);
        if (typeof v[2] === "string") v.splice(2, 0, 32);
        info = { ...info, widgets_values: v };
      }
      return configure.call(this, info, ...rest);
    };
  },
  // Older workflows: the "batch" output (2nd) was removed. Shift the links so nothing lands on the wrong image.
  beforeConfigureGraph(data) {
    for (const graph of [data, ...(data?.definitions?.subgraphs ?? [])]) {
      for (const node of graph?.nodes ?? []) {
        if (!["RefImageOptimizer", "SpaceGremlinImageOptimizer"].includes(node.type) || node.outputs?.[1]?.name !== "batch") continue;
        const dropped = new Set(node.outputs[1].links ?? []);
        node.outputs.splice(1, 1);
        node.outputs.forEach((output, i) => {
          if ("slot_index" in output) output.slot_index = i;
        });
        // A link is [id, from, fromSlot, to, toSlot, type], or an object inside subgraphs.
        const idOf = (l) => (Array.isArray(l) ? l[0] : l.id);
        graph.links = (graph.links ?? []).filter((l) => !dropped.has(idOf(l)));
        for (const link of graph.links) {
          if (Array.isArray(link)) {
            if (link[1] === node.id && link[2] > 1) link[2]--;
          } else if (link.origin_id === node.id && link.origin_slot > 1) link.origin_slot--;
        }
        for (const other of graph.nodes) {
          for (const input of other.inputs ?? []) if (dropped.has(input.link)) input.link = null;
        }
      }
    }
  },
  getCustomWidgets() {
    return {
      SPACEGREMLIN_REF_RACK: (node, inputName) => ({ widget: createRack(node, inputName) }),
    };
  },
  nodeCreated(node) {
    if (node.comfyClass !== "RefImageOptimizer") return;
    const max = node.widgets?.find((w) => w.name === "max_refs");
    const rack = node.widgets?.find((w) => w.name === "rack");
    if (max && rack) {
      const previous = max.callback;
      max.callback = function (...args) {
        const result = previous?.apply(this, args);
        rack.applyLimit();
        return result;
      };
    }
    node.setSize([Math.max(node.size[0], 440), Math.max(node.size[1], 780)]);
  },
});
