"use strict";

const byId = id => document.getElementById(id);
const scrub = byId("scrub");
const list = byId("list");
const picker = byId("picker");
let timeline = sampleTimeline();
let video;
let activeRow;
let entries = new Map();

function showFrame() {
  const t = timeline;
  const image = t.at(t.mode);
  const sample = byId("sample");
  sample.hidden = Boolean(video) || !image;
  if (!sample.hidden) drawSample(sample, image);
  const status = video ? video.show(t) : "";
  const empty = byId("empty");
  empty.textContent = image ? status : t.cutFrames ? "粗剪已结束 · 按 V 查看原片" : "粗剪为空 · 可在片段列表中恢复";
  empty.hidden = !empty.textContent;
  byId("imageInfo").textContent = image
    ? (image.id ?? "片段间隙") + " · 原片第 " + image.frame + " 帧"
    : "当前时间码无粗剪画面";
  for (const mode of ["source", "cut"]) byId(mode).setAttribute("aria-pressed", t.mode === mode);
}

function render() {
  const t = timeline;
  showFrame();
  byId("tc").textContent = t.timecode();
  byId("frame").textContent = t.head + " 帧";
  byId("needle").style.left = 100 * t.head / Math.max(t.sourceFrames - 1, 1) + "%";
  scrub.setAttribute("aria-valuenow", t.head);
  scrub.setAttribute("aria-valuetext", t.timecode() + "，第 " + t.head + " 帧");
  byId("prev").disabled = t.head === 0;
  byId("next").disabled = t.head === t.sourceFrames - 1;
  byId("undo").disabled = !t.depth.undo;
  byId("redo").disabled = !t.depth.redo;
  const entry = entries.get(t.selected);
  if (activeRow === entry?.row) return;
  entries.get(activeRow?.id)?.item.removeAttribute("aria-current");
  activeRow = entry?.row;
  byId("selection").textContent = t.selected ?? "无片段";
  for (const el of byId("editor").elements) el.disabled = !entry;
  byId("keep").textContent = entry ? (activeRow.keep ? "删除此段" : "恢复此段") : "删除此段";
  for (const key of ["inFrame", "outFrame"]) {
    const el = byId(key);
    el.value = entry ? activeRow[key] : "";
    if (entry) {
      el.min = activeRow.start + Number(key === "outFrame");
      el.max = activeRow.end - Number(key === "inFrame");
    }
  }
  if (!entry) return;
  entry.item.setAttribute("aria-current", "true");
  const top = entry.item.offsetTop, bottom = top + entry.item.offsetHeight;
  if (top < list.scrollTop || bottom > list.scrollTop + list.clientHeight) {
    list.scrollTop = top - (list.clientHeight - entry.item.offsetHeight) / 2;
  }
}

function idButton(id, label) {
  const button = document.createElement("button");
  button.textContent = id;
  button.title = label || id;
  button.dataset.id = id;
  button.onclick = () => jump(id);
  return button;
}

function paintTrack(track, spans) {
  track.replaceChildren();
  for (const span of spans) {
    const block = document.createElement("i");
    block.style.left = 100 * span.start / timeline.sourceFrames + "%";
    block.style.width = 100 * (span.end - span.start) / timeline.sourceFrames + "%";
    track.append(block);
  }
}

function renderEdit(message = "") {
  const t = timeline;
  byId("exportCut").disabled = !t.cutFrames;
  byId("message").textContent = message;
  byId("count").textContent = t.spans.length + " / " + t.segments.length + " 段保留";
  byId("project").textContent = (video ? "本地原片" : "合成素材") + " · " + t.fps.toFixed(3).replace(/\.?0+$/, "") + " fps · NDF";
  byId("rawLength").textContent = t.timecode(t.sourceFrames);
  byId("cutLength").textContent = t.timecode(t.cutFrames);
  scrub.setAttribute("aria-valuemax", t.sourceFrames - 1);
  // Draw retained windows over a striped source, including trimmed heads, tails and gaps.
  paintTrack(byId("rawTrack"), t.segments.filter(row => row.keep)
    .map(row => ({start: row.inFrame, end: row.outFrame})));
  paintTrack(byId("cutTrack"), t.spans);
  activeRow = null;
  entries = new Map();
  const rows = document.createDocumentFragment();
  for (const row of t.segments) {
    const item = document.createElement("div");
    item.className = "entry";
    item.classList.toggle("deleted", !row.keep);
    const time = document.createElement("span");
    time.textContent = t.timecode(row.start);
    time.title = "原片起点";
    const state = document.createElement("span");
    state.textContent = !row.keep ? "已删" :
      row.inFrame !== row.start || row.outFrame !== row.end ? "微调" : "保留";
    const markers = document.createElement("div");
    for (const marker of row.fragments) markers.append(idButton(marker.id, marker.text));
    item.append(idButton(row.id, row.text), time, markers, state);
    rows.append(item);
    entries.set(row.id, {row, item});
  }
  list.replaceChildren(rows);
  render();
}

function jump(id) {
  try {
    const old = timeline.mode;
    timeline.jump(id);
    byId("message").textContent = old !== timeline.mode ? "该位置已删减，已定位到原片。" : "";
    render();
    scrub.focus({preventScroll: true});
    const stage = document.querySelector(".stage");
    const rect = stage.getBoundingClientRect();
    if (rect.top < 0 || rect.bottom > window.innerHeight) stage.scrollIntoView({block: "start"});
  } catch (error) {
    byId("message").textContent = error.message;
  }
}

byId("find").onsubmit = event => {
  event.preventDefault();
  jump(byId("query").value.trim());
};

function change(patch) {
  try {
    if (timeline.edit(timeline.selected, patch)) renderEdit("已修改 " + timeline.selected + "，可撤销。");
    else byId("message").textContent = "入出点未改变。";
  } catch (error) {
    byId("message").textContent = error.message;
  }
}
byId("keep").onclick = () => change({keep: !activeRow.keep});
byId("editor").onsubmit = event => {
  event.preventDefault();
  change({inFrame: byId("inFrame").valueAsNumber, outFrame: byId("outFrame").valueAsNumber});
};
byId("undo").onclick = () => { if (timeline.undo()) renderEdit("已撤销一次修改。"); };
byId("redo").onclick = () => { if (timeline.redo()) renderEdit("已重做一次修改。"); };

byId("exportCut").onclick = () => {
  const plan = timeline.exportCut();
  const file = new Blob([JSON.stringify(plan, null, 2) + "\n"], {type: "application/json"});
  const link = document.createElement("a");
  link.download = video ? "rough-cut.json" : "sample-rough-cut.json";
  link.href = URL.createObjectURL(file);
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  byId("message").textContent = "剪辑单仅包含保留的 " + plan.cutFrames + " 帧，不含原片和历史记录。";
};

for (const mode of ["source", "cut"]) {
  byId(mode).onclick = () => {
    timeline.hold(false);
    if (timeline.mode !== mode) timeline.toggle();
    render();
  };
}

function step(delta) {
  timeline.seek(timeline.head + delta);
  byId("message").textContent = "";
  render();
}
byId("prev").onclick = () => step(-1);
byId("next").onclick = () => step(1);

function drag(event) {
  if (!scrub.hasPointerCapture(event.pointerId)) return;
  const rect = scrub.getBoundingClientRect();
  timeline.drag((event.clientX - rect.left) / rect.width);
  byId("message").textContent = "";
  render();
}
scrub.onpointerdown = event => {
  if (event.button !== 0 || !event.isPrimary) return;
  scrub.setPointerCapture(event.pointerId);
  drag(event);
};
scrub.onpointermove = scrub.onpointerup = drag;

function release() {
  if (!timeline.held) return;
  timeline.hold(false);
  render();
}
function isV(event) { return event.code === "KeyV" || event.key.toLowerCase() === "v"; }
window.addEventListener("keyup", event => { if (isV(event)) release(); });
window.addEventListener("blur", release);
document.addEventListener("visibilitychange", () => { if (document.hidden) release(); });
document.addEventListener("keydown", event => {
  if (picker.open || event.isComposing || event.altKey || event.target.closest?.("input, textarea, [contenteditable]")) return;
  if (event.ctrlKey || event.metaKey) {
    const key = event.key.toLowerCase();
    if (!["z", "y"].includes(key)) return;
    event.preventDefault();
    if (!event.repeat) byId(key === "y" || event.shiftKey ? "redo" : "undo").click();
  } else if (isV(event)) {
    event.preventDefault();
    if (event.repeat) return;
    if (event.shiftKey) timeline.toggle();
    else timeline.hold(true);
    render();
  } else if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
    event.preventDefault();
    step(event.key === "ArrowLeft" ? -1 : 1);
  } else if (event.target === scrub && ["Home", "End", "ArrowUp", "ArrowDown"].includes(event.key)) {
    event.preventDefault();
    step({Home: -timeline.sourceFrames, End: timeline.sourceFrames, ArrowUp: 1, ArrowDown: -1}[event.key]);
  }
});

byId("open").onclick = () => {
  release();
  byId("loadError").textContent = "";
  picker.showModal();
};
byId("cancel").onclick = () => picker.close();
byId("load").onsubmit = async event => {
  event.preventDefault();
  if (byId("apply").disabled) return;
  byId("apply").disabled = true;
  byId("loadError").textContent = "正在校验素材…";
  const candidate = new LocalVideo(byId("movie").files[0]);
  let cancelled = false;
  const cancel = () => { cancelled = true; };
  picker.addEventListener("close", cancel);
  try {
    const recipe = JSON.parse(await byId("recipe").files[0].text());
    const next = await candidate.load(recipe);
    if (cancelled || !picker.open) return;
    video?.dispose();
    video = candidate;
    video.attach(byId("screens"), showFrame);
    timeline = next;
    byId("query").value = "";
    byId("load").reset();
    picker.close();
    renderEdit("仅按所选时间轴预览。请核实视频来源和帧率。");
  } catch (error) {
    if (!cancelled) byId("loadError").textContent = error instanceof SyntaxError ? "无法解析时间轴 JSON" : error.message;
  } finally {
    picker.removeEventListener("close", cancel);
    if (candidate !== video) candidate.dispose();
    byId("apply").disabled = false;
  }
};

renderEdit();
