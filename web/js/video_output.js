import { app } from "/scripts/app.js";
import { api } from "/scripts/api.js";

const SETTINGS = ["folder", "filename", "mode", "prores_profile", "format", "encoder", "rate_control",
  "crf", "bitrate_mbps", "max_bitrate_mbps", "embed_workflow"];

// Only the settings that matter for the current choices are shown.
const VISIBLE = {
  prores_profile: (v) => v("mode"),
  format: (v) => !v("mode"),
  encoder: (v) => !v("mode"),
  rate_control: (v) => !v("mode"),
  crf: (v) => !v("mode") && v("rate_control") === "CRF",
  bitrate_mbps: (v) => !v("mode") && v("rate_control") !== "CRF",
  max_bitrate_mbps: (v) => !v("mode") && v("rate_control") === "VBR",
};

const find = (node, name) => node.widgets.find((w) => w.name === name);
const warn = (detail) =>
  app.extensionManager.toast.add({ severity: "warn", summary: "Video Output", detail, life: 7000 });

async function post(route, body) {
  const res = await api.fetchApi("/spacegremlin/video_output/" + route, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return res.json();
}

function setHidden(widget, hidden) {
  if (!!widget.hidden === hidden) return false;
  widget.hidden = hidden;
  widget.options = { ...widget.options, hidden };
  return true;
}

function refresh(node) {
  const value = (name) => find(node, name)?.value;
  const before = node.computeSize()[1];
  let changed = false;
  for (const [name, test] of Object.entries(VISIBLE)) {
    changed = setHidden(find(node, name), !test(value)) || changed;
  }
  if (!changed) return;
  const [minWidth, minHeight] = node.computeSize();
  node.setSize([Math.max(node.size[0], minWidth), Math.max(node.size[1] + minHeight - before, minHeight)]);
  node.graph?.setDirtyCanvas(true, true);
}

app.registerExtension({
  name: "SpaceGremlin.VideoOutput",
  nodeCreated(node) {
    if (node.comfyClass !== "SpaceGremlinVideoOutput") return;

    const browse = node.addWidget("button", "browse", null, async () => {
      try {
        const folder = find(node, "folder");
        const data = await post("pick_folder", { folder: folder.value });
        if (data.error) warn(data.error);
        else if (data.folder) folder.value = data.folder;
      } catch (e) {
        warn(String(e));
      }
    }, { serialize: false });
    browse.label = "Browse folder";

    // Encodes the last generated video again, with the settings currently on the node.
    const save = node.addWidget("button", "save_preview", null, async () => {
      if (save._busy) return;
      if (!node.properties.videoToken) {
        show("Nothing to save yet: run the workflow first");
        return;
      }
      save._busy = true;
      show("Saving...");
      try {
        const settings = Object.fromEntries(SETTINGS.map((name) => [name, find(node, name).value]));
        const data = await post("save", { token: node.properties.videoToken, settings });
        show(data.saved ? "Saved: " + data.saved : data.error);
        if (data.error) warn(data.error);
      } catch (e) {
        show("Save failed");
        warn(String(e));
      }
      save._busy = false;
    }, { serialize: false });
    save.label = "Save this video";

    const status = document.createElement("div");
    status.style.cssText =
      "font:11px/16px system-ui,sans-serif;color:#a9adb8;padding:0 6px;height:32px;overflow:hidden;overflow-wrap:anywhere";
    const show = (text) => {
      status.textContent = text;
      status.title = text;
    };
    const line = node.addDOMWidget("status", "SPACEGREMLIN_STATUS", status, {
      serialize: false,
      getMinHeight: () => 32,
      getMaxHeight: () => 32,
    });
    line.serialize = false;

    for (const name of ["mode", "rate_control"]) {
      const widget = find(node, name);
      const previous = widget.callback;
      widget.callback = function (...args) {
        const result = previous?.apply(this, args);
        refresh(node);
        return result;
      };
    }
    const configure = node.onConfigure;
    node.onConfigure = function (...args) {
      const result = configure?.apply(this, args);
      refresh(node);
      return result;
    };
    const executed = node.onExecuted;
    node.onExecuted = function (output) {
      const result = executed?.apply(this, arguments);
      const info = output?.video_output?.[0];
      if (info) {
        // Kept with the workflow, so the button still works after reloading the page.
        node.properties.videoToken = info.token;
        show(info.saved ? "Saved: " + info.saved : "Preview only, nothing saved yet");
      }
      return result;
    };
    refresh(node);
    node.setSize([Math.max(node.size[0], 400), node.size[1]]);
  },
});
