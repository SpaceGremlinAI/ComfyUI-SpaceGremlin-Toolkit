import { app } from "/scripts/app.js";

const NODE = "SpaceGremlinLoraLoader";
const STEP = 0.05;
const ROW_HEIGHT = 58;
const BAR_HEIGHT = 74;

let files = []; // LoRAs known by ComfyUI, refreshed with the "R" key

const CSS = `
.sglora{width:100%;box-sizing:border-box;padding:6px;border-radius:6px;background:#1b1c20;color:#d6d8de;
  font:12px system-ui,sans-serif;display:flex;flex-direction:column;gap:6px}
.sglora *{box-sizing:border-box}
.sglora button{border:1px solid #4a4d57;border-radius:4px;background:#2b2d34;color:inherit;font:inherit;cursor:pointer;padding:0}
.sglora button:hover{background:#383b44}
.sglora input{height:22px;min-width:0;border:1px solid #3a3d46;border-radius:4px;background:#101114;color:inherit;font:inherit;padding:0 6px;outline:none}
.sglora input:focus{border-color:#6fb1ff}
.sglora-add{height:26px;font-weight:600!important}
.sglora-bar{display:flex;align-items:center;gap:8px;height:24px}
.sglora-row{display:flex;align-items:center;gap:6px;height:52px;padding:0 2px;border-radius:4px;background:#23252b}
.sglora-row.before{box-shadow:0 -4px 0 -1px #ffb454}
.sglora-row.after{box-shadow:0 4px 0 -1px #ffb454}
.sglora-row.dragging{opacity:.35}
.sglora-row.off .sglora-main,.sglora-row.off .sglora-force,.sglora.off .sglora-row{opacity:.45}
.sglora-grip{flex:none;width:14px;height:46px;line-height:46px;text-align:center;color:#7d818c;cursor:grab;user-select:none}
.sglora-main{flex:1;min-width:0;display:flex;flex-direction:column;gap:3px}
.sglora-name{height:22px;width:100%;padding:0 6px!important;text-align:left;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.sglora-name.missing{border-color:#d9534f;color:#ff9a96}
.sglora-words{display:flex;gap:3px}
.sglora-trigger{flex:1}
.sglora-sep{flex:none;width:30px;text-align:center;padding:0 2px!important}
.sglora-force{flex:none;display:flex;height:26px}
.sglora-force input{width:46px;height:26px;text-align:center;padding:0 2px;border-radius:4px 0 0 4px}
.sglora-force div{display:flex;flex-direction:column;width:16px}
.sglora-force button{flex:1;font-size:7px;line-height:1;border-radius:0;border-left:0}
.sglora-force button+button{border-top:0}
.sglora-targets{flex:none;display:flex;flex-direction:column;gap:3px}
.sglora-switch{display:flex;align-items:center;justify-content:space-between;gap:5px;width:78px;height:22px;padding:0 4px 0 6px!important;
  font-size:10px!important;color:#8b8f9a!important}
.sglora-switch i{position:relative;flex:none;width:22px;height:12px;border-radius:6px;background:#4a4d57}
.sglora-switch i::after{content:"";position:absolute;left:1px;top:1px;width:10px;height:10px;border-radius:5px;background:#fff}
.sglora-switch.on{color:#fff!important}
.sglora-switch.on i{background:#4f9cf0}
.sglora-switch.on i::after{left:11px}
.sglora-del{flex:none;width:18px;height:22px;border:0!important;background:none!important;color:#7d818c!important;font-size:15px!important}
.sglora-del:hover{color:#ff7a75!important}
`;

function el(tag, className, text) {
  const e = document.createElement(tag);
  if (className) e.className = className;
  if (text !== undefined) e.textContent = text;
  if (tag === "button") e.type = "button";
  return e;
}

function toggle(label, on, title, onChange) {
  const b = el("button", "sglora-switch" + (on ? " on" : ""), label);
  b.append(el("i"));
  b.title = title;
  b.setAttribute("aria-pressed", String(on));
  b.onclick = onChange;
  return b;
}

const shortName = (name) => name.replace(/\.(safetensors|sft|ckpt|pt|pth|bin)$/i, "");
const clamp = (v) => Math.round(Math.min(100, Math.max(-100, v)) * 100) / 100;

function createList(node, inputName) {
  let state = { enabled: true, rows: [] };
  let dragged = null;
  const root = el("div", "sglora");

  const height = () => BAR_HEIGHT + state.rows.length * ROW_HEIGHT;

  function notify() {
    node.graph?.setDirtyCanvas?.(true, true);
    app.extensionManager?.workflow?.activeWorkflow?.changeTracker?.checkState?.();
  }
  // before: list height before the change, so the node grows or shrinks by the same amount
  function changed(before = height()) {
    render();
    const min = node.computeSize();
    node.setSize([node.size[0], Math.max(min[1], node.size[1] + height() - before)]);
    notify();
  }
  function edit(change) {
    const before = height();
    change();
    changed(before);
  }

  function pick(event, onPick) {
    if (!files.length) return;
    new LiteGraph.ContextMenu(files, {
      event,
      className: "dark",
      scale: Math.max(1, app.canvas.ds.scale),
      callback: (name) => onPick(typeof name === "string" ? name : name?.content),
    });
  }

  function clearMarks() {
    for (const r of root.children) r.classList.remove("before", "after", "dragging");
  }
  function isAfter(e, box) {
    const r = box.getBoundingClientRect();
    return e.clientY > r.top + r.height / 2;
  }

  function buildRow(row) {
    const box = el("div", "sglora-row" + (row.model || row.clip ? "" : " off"));

    const grip = el("div", "sglora-grip", "⠿");
    grip.title = "Drag to reorder";
    grip.draggable = true;
    grip.ondragstart = (e) => {
      dragged = row;
      e.dataTransfer.effectAllowed = "move";
      e.dataTransfer.setData("text/plain", row.name);
      e.dataTransfer.setDragImage(box, 8, 26);
      box.classList.add("dragging");
    };
    grip.ondragend = () => {
      dragged = null;
      clearMarks();
    };
    box.ondragover = (e) => {
      if (!dragged) return;
      e.preventDefault();
      for (const r of root.children) r.classList.remove("before", "after");
      if (dragged !== row) box.classList.add(isAfter(e, box) ? "after" : "before");
    };
    box.ondrop = (e) => {
      if (!dragged) return;
      e.preventDefault();
      e.stopPropagation();
      if (dragged === row) return;
      const moved = dragged;
      dragged = null;
      edit(() => {
        state.rows = state.rows.filter((r) => r !== moved);
        state.rows.splice(state.rows.indexOf(row) + (isAfter(e, box) ? 1 : 0), 0, moved);
      });
    };

    const main = el("div", "sglora-main");
    const missing = !files.includes(row.name);
    const name = el("button", "sglora-name" + (missing ? " missing" : ""), shortName(row.name));
    name.title = missing ? `File not found: ${row.name}` : row.name;
    name.onclick = (e) => pick(e, (picked) => edit(() => (row.name = picked)));
    const words = el("div", "sglora-words");
    const trigger = el("input", "sglora-trigger");
    trigger.placeholder = "trigger words";
    trigger.value = row.trigger;
    trigger.oninput = () => (row.trigger = trigger.value);
    trigger.onchange = notify;
    const separator = el("input", "sglora-sep");
    separator.title = "Separator placed after this trigger (\\n for a new line)";
    separator.value = row.separator;
    separator.oninput = () => (row.separator = separator.value);
    separator.onchange = notify;
    words.append(trigger, separator);
    main.append(name, words);

    const force = el("div", "sglora-force");
    const strength = el("input");
    strength.title = "Strength";
    strength.inputMode = "decimal";
    strength.value = row.strength.toFixed(2);
    const setStrength = (value) => {
      if (Number.isFinite(value)) row.strength = clamp(value);
      strength.value = row.strength.toFixed(2);
      notify();
    };
    strength.onchange = () => setStrength(parseFloat(strength.value.replace(",", ".")));
    const arrows = el("div");
    const up = el("button", "", "▲");
    const down = el("button", "", "▼");
    up.onclick = () => setStrength(row.strength + STEP);
    down.onclick = () => setStrength(row.strength - STEP);
    arrows.append(up, down);
    force.append(strength, arrows);

    const targets = el("div", "sglora-targets");
    targets.append(
      toggle("MODEL", row.model, "Apply to the model", () => edit(() => (row.model = !row.model))),
      toggle("CLIP", row.clip, "Apply to the text encoder, only for LoRAs that need it", () => edit(() => (row.clip = !row.clip))),
    );

    const del = el("button", "sglora-del", "×");
    del.title = "Remove";
    del.onclick = () => edit(() => (state.rows = state.rows.filter((r) => r !== row)));

    box.append(grip, main, force, targets, del);
    return box;
  }

  function render() {
    root.classList.toggle("off", !state.enabled);
    const add = el("button", "sglora-add", files.length ? "+ Add LoRA" : "No LoRA found in models/loras");
    add.onclick = (e) =>
      pick(e, (name) =>
        edit(() => state.rows.push({ name, trigger: "", separator: ",", strength: 1, model: true, clip: false })));
    const bar = el("div", "sglora-bar");
    const on = state.enabled ? state.rows.filter((r) => r.model || r.clip).length : 0;
    bar.append(
      toggle(state.enabled ? "ON" : "OFF", state.enabled, "Turn the whole list on or off", () => edit(() => (state.enabled = !state.enabled))),
      el("span", "", `${on} / ${state.rows.length} on`),
    );
    root.replaceChildren(add, bar, ...state.rows.map(buildRow));
  }

  // Typing must not trigger canvas shortcuts (Delete, Ctrl+C...), nor drag the node.
  for (const type of ["keydown", "keyup", "copy", "paste", "cut"]) {
    root.addEventListener(type, (e) => {
      if (e.target.tagName === "INPUT" && !((e.ctrlKey || e.metaKey) && e.key === "Enter")) e.stopPropagation();
    });
  }
  root.addEventListener("pointerdown", (e) => {
    if (e.target.closest("input,button,.sglora-grip")) e.stopPropagation();
  });

  const widget = node.addDOMWidget(inputName, "SPACEGREMLIN_LORAS", root, {
    getValue: () => JSON.stringify(state),
    setValue: (value) => {
      let saved = {};
      try {
        saved = typeof value === "string" ? JSON.parse(value || "{}") : value ?? {};
      } catch { /* unreadable: start empty */ }
      state = {
        enabled: saved.enabled !== false,
        rows: (Array.isArray(saved.rows) ? saved.rows : []).filter((r) => r?.name).map((r) => ({
          name: r.name,
          trigger: r.trigger ?? "",
          separator: r.separator ?? ",",
          strength: Number.isFinite(r.strength) ? r.strength : 1,
          model: r.model !== false,
          clip: r.clip === true,
        })),
      };
      render();
    },
    getMinHeight: height,
    getMaxHeight: height,
    hideOnZoom: false,
  });
  widget.renderList = render;
  render();
  return widget;
}

app.registerExtension({
  name: "SpaceGremlin.LoraLoader",
  setup() {
    const style = el("style");
    style.textContent = CSS;
    document.head.append(style);
  },
  getCustomWidgets() {
    return {
      SPACEGREMLIN_LORAS: (node, inputName, inputData) => {
        files = inputData[1]?.files ?? files;
        return { widget: createList(node, inputName) };
      },
    };
  },
  refreshComboInNodes(defs) {
    files = defs?.[NODE]?.input?.required?.loras?.[1]?.files ?? files;
    for (const node of app.graph?.nodes ?? app.graph?._nodes ?? []) {
      if (node.comfyClass === NODE) node.widgets?.find((w) => w.name === "loras")?.renderList();
    }
  },
  nodeCreated(node) {
    if (node.comfyClass === NODE) node.setSize([Math.max(node.size[0], 440), node.computeSize()[1]]);
  },
});
