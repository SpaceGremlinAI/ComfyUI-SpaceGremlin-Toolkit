import { app } from "/scripts/app.js";
import { api } from "/scripts/api.js";

const SUBFOLDER = "ref_rack"; // ComfyUI/input/ref_rack
const MIN_HEIGHT = 360; // three visible rows of thumbnails
// Settings shown in References mode only; the others apply to both.
const REF_ONLY = ["aspect_ratio", "max_refs", "longest_side", "remove_background", "rmbg_model", "sensitivity", "process_res"];
const IMAGE_FILE = /\.(png|jpe?g|webp|bmp|gif|tiff?)$/i;

const CSS = `
.sgrack{display:flex;flex-direction:column;gap:6px;width:100%;height:100%;min-height:${MIN_HEIGHT}px;box-sizing:border-box;
  padding:6px;border-radius:6px;background:#1b1c20;color:#d6d8de;font:12px system-ui,sans-serif}
.sgrack.drop{outline:2px dashed #6fb1ff;outline-offset:-2px}
.sgrack-bar{display:flex;align-items:center;gap:8px;flex:none}
.sgrack-bar button{padding:4px 10px;border:1px solid #4a4d57;border-radius:4px;background:#2b2d34;color:inherit;font:inherit;cursor:pointer}
.sgrack-bar button:hover{background:#383b44}
.sgrack-size{color:#fff}
.sgrack-size small{margin-left:6px;color:#9498a3;font-size:11px}
.sgrack-count{margin-left:auto;font-variant-numeric:tabular-nums}
.sgrack-count.full{color:#ffb454}
.sgrack-view{position:relative;flex:1;min-height:0}
.sgrack-grid{position:absolute;inset:0;overflow-y:auto;display:grid;gap:6px;align-content:start;grid-auto-rows:max-content;
  grid-template-columns:repeat(auto-fill,minmax(92px,1fr))}
.sgrack-empty{grid-column:1/-1;padding:24px 8px;text-align:center;color:#9498a3}
.sgrack-item{position:relative;aspect-ratio:1;border:2px solid transparent;border-radius:5px;background:#101114;
  cursor:pointer;overflow:hidden;user-select:none}
.sgrack-item img{width:100%;height:100%;object-fit:contain;display:block;opacity:.4;pointer-events:none}
.sgrack-item.on{border-color:#6fb1ff}
.sgrack-item.on img{opacity:1}
.sgrack-item.before{box-shadow:-4px 0 0 #ffb454}
.sgrack-item.after{box-shadow:4px 0 0 #ffb454}
.sgrack-item.dragging{opacity:.35}
.sgrack-num{position:absolute;left:3px;top:3px;min-width:18px;height:18px;line-height:18px;border-radius:9px;
  background:#6fb1ff;color:#0b1420;font-weight:700;text-align:center}
.sgrack-frame{position:absolute;left:3px;top:3px;height:18px;padding:0 7px;border:0;border-radius:9px;background:#ffb454;color:#241500;
  font:700 11px/18px system-ui;cursor:pointer}
.sgrack-frame:hover{outline:1px solid #fff}
.sgrack-item.frame{border-color:#ffb454}
.sgrack-type{position:absolute;left:3px;bottom:3px;padding:0 6px;height:18px;border:0;border-radius:9px;
  background:#000b;color:#fff;font:600 11px/18px system-ui;cursor:pointer}
.sgrack-type.decor{background:#4fae7b;color:#06150d}
.sgrack-type:hover{outline:1px solid #fff}
.sgrack-del{position:absolute;right:3px;top:3px;width:20px;height:20px;padding:0;border:0;border-radius:10px;
  background:#000b;color:#fff;font:14px/20px system-ui;cursor:pointer;opacity:0}
.sgrack-item:hover .sgrack-del,.sgrack-del:focus-visible{opacity:1}
.sgrack-del:hover{background:#c33}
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
  let items = []; // { name, subfolder, on, decor, frame }: on/decor for references, frame for First / Last
  let dragged = null;
  let messageTimer;

  const root = el("div", "sgrack");
  const bar = el("div", "sgrack-bar");
  const add = el("button", "", "Import");
  add.type = "button";
  const size = el("span", "sgrack-size");
  size.title = "Video size sent to width and height";
  const count = el("span", "sgrack-count");
  const grid = el("div", "sgrack-grid");
  const picker = el("input");
  picker.type = "file";
  picker.accept = "image/*";
  picker.multiple = true;
  picker.style.display = "none";
  bar.append(add, size, count);
  const view = el("div", "sgrack-view"); // node height does not depend on the number of images
  view.append(grid);
  root.append(bar, view, picker);

  const frameMode = () => node.widgets?.find((w) => w.name === "first_last")?.value === true;
  const maxRefs = () => node.widgets?.find((w) => w.name === "max_refs")?.value ?? 9;
  const limit = () => (frameMode() ? 2 : maxRefs());
  const active = () => items.filter((i) => (frameMode() ? i.frame : i.on)).length;
  const freeFrame = () => ["first", "last"].find((f) => !items.some((i) => i.frame === f));

  function toggleItem(item) {
    if (frameMode()) {
      if (item.frame) delete item.frame;
      else if (freeFrame()) item.frame = freeFrame();
      else return say("First and Last are taken");
    } else {
      if (!item.on && active() >= limit()) return say(`Maximum ${limit()} images`);
      item.on = !item.on;
    }
    changed();
  }
  function swapFrames() {
    for (const i of items) if (i.frame) i.frame = i.frame === "first" ? "last" : "first";
    changed();
  }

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
  // Asks the server, so the size shown is always the one the run will use.
  let sizeTimer;
  let sizeRequest = 0;
  function showSize() {
    clearTimeout(sizeTimer);
    sizeTimer = setTimeout(async () => {
      const id = ++sizeRequest;
      const names = ["first_last", "aspect_ratio", "megapixels", "multiple"];
      const wired = names.some((name) => node.inputs?.find((i) => i.name === name)?.link != null);
      let result = null;
      if (!wired) {
        const body = Object.fromEntries(names.map((name) => [name, node.widgets?.find((w) => w.name === name)?.value]));
        body.rack = JSON.stringify(items);
        try {
          const res = await api.fetchApi("/spacegremlin/image_optimizer/size", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
          });
          result = (await res.json()).size;
        } catch { /* server away: show nothing */ }
      }
      if (id !== sizeRequest) return;
      size.replaceChildren();
      if (result) size.append(`${result[0]} × ${result[1]}`, el("small", "", `${((result[0] * result[1]) / 1048576).toFixed(2)} MP`));
    }, 120);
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
    if (!items.length) grid.append(el("div", "sgrack-empty", "Import images or drop them here"));
    let n = 0;
    for (const item of items) {
      const frames = frameMode();
      const selected = frames ? !!item.frame : item.on;
      const card = el("div", "sgrack-item" + (selected ? " on" : "") + (frames && selected ? " frame" : ""));
      card.title = item.name;
      card.draggable = true;
      const img = el("img");
      const q = new URLSearchParams({ filename: item.name, subfolder: item.subfolder ?? "", type: "input" });
      img.src = api.apiURL("/view?" + q);
      img.alt = item.name;
      img.loading = "lazy";
      card.append(img);
      if (selected && !frames) card.append(el("span", "sgrack-num", String(++n)));
      if (selected && frames) {
        const badge = el("button", "sgrack-frame", item.frame === "first" ? "First" : "Last");
        badge.type = "button";
        badge.title = "Click to swap First and Last";
        badge.onclick = (e) => {
          e.stopPropagation();
          swapFrames();
        };
        card.append(badge);
      }
      const del = el("button", "sgrack-del", "×");
      del.type = "button";
      del.title = "Remove from rack";
      del.onclick = (e) => {
        e.stopPropagation();
        items = items.filter((i) => i !== item);
        changed();
      };
      card.append(del);
      const type = el("button", "sgrack-type" + (item.decor ? " decor" : ""), item.decor ? "Scene" : "Subject");
      type.type = "button";
      type.title = item.decor
        ? "Scene: keeps its background, trimmed to the multiple. Click to switch to Subject."
        : "Subject (character / object): cut out on white. Click to switch to Scene.";
      type.onclick = (e) => {
        e.stopPropagation();
        item.decor = !item.decor;
        changed();
      };
      if (!frames) card.append(type);

      card.onclick = () => toggleItem(item);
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
    showSize();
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
        if (!known) {
          const item = { name: saved.name, subfolder: saved.subfolder, on: !frameMode() && active() < limit() };
          if (frameMode() && freeFrame()) item.frame = freeFrame();
          items.push(item);
        }
      } catch (err) {
        failed++;
        console.error("[Ref + First Last Optimizer]", file.name, err);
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

  const widget = node.addDOMWidget(inputName, "SPACEGREMLIN_IMAGE_RACK", root, {
    getValue: () => JSON.stringify(items),
    setValue: (v) => {
      items = parse(v);
      render();
    },
    getMinHeight: () => MIN_HEIGHT,
    hideOnZoom: false,
  });
  widget.renderRack = render;
  widget.showSize = showSize;
  widget.applyLimit = () => {
    let n = 0;
    for (const i of items) if (i.on && ++n > maxRefs()) i.on = false;
    changed();
  };
  render();
  return widget;
}

app.registerExtension({
  name: "SpaceGremlin.ImageOptimizer",
  setup() {
    const style = el("style");
    style.textContent = CSS;
    document.head.append(style);
  },
  beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData.name !== "SpaceGremlinImageOptimizer") return;
    // Older workflows: aspect_ratio and duration did not exist, and the video settings came later in the list.
    const configure = nodeType.prototype.configure;
    nodeType.prototype.configure = function (info, ...rest) {
      const v = info?.widgets_values;
      if (Array.isArray(v) && typeof v[1] === "number") {
        const [mode, maxRefs, longest, megapixels, multiple, ...others] = v;
        info = { ...info, widgets_values: [mode, "16:9 (Widescreen)", megapixels, multiple, 5, maxRefs, longest, ...others] };
      }
      return configure.call(this, info, ...rest);
    };
  },
  getCustomWidgets() {
    return {
      SPACEGREMLIN_IMAGE_RACK: (node, inputName) => ({ widget: createRack(node, inputName) }),
    };
  },
  nodeCreated(node) {
    if (node.comfyClass !== "SpaceGremlinImageOptimizer") return;
    const find = (name) => node.widgets.find((w) => w.name === name);
    const rack = find("rack");

    function applyMode() {
      const frames = find("first_last").value === true;
      const before = node.computeSize()[1];
      for (const name of REF_ONLY) {
        const w = find(name);
        w.hidden = frames;
        w.options = { ...w.options, hidden: frames };
      }
      const after = node.computeSize()[1];
      node.setSize([node.size[0], Math.max(after, node.size[1] + after - before)]);
      rack.renderRack();
      node.graph?.setDirtyCanvas?.(true, true);
    }
    for (const [name, action] of [
      ["first_last", applyMode],
      ["max_refs", () => rack.applyLimit()],
      ["aspect_ratio", () => rack.showSize()],
      ["megapixels", () => rack.showSize()],
      ["multiple", () => rack.showSize()],
    ]) {
      const w = find(name);
      const previous = w.callback;
      w.callback = function (...args) {
        const result = previous?.apply(this, args);
        action();
        return result;
      };
    }
    const configure = node.onConfigure;
    node.onConfigure = function (...args) {
      const result = configure?.apply(this, args);
      applyMode();
      return result;
    };
    applyMode();
    node.setSize([Math.max(node.size[0], 440), node.computeSize()[1]]);
  },
});
