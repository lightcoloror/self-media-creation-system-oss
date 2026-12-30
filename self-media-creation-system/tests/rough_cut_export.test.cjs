const test = require("node:test");
const assert = require("node:assert/strict");
const {Timeline} = require("../templates/rough-cut-preview/timeline.js");

test("NTSC half frames and both adjacent binary64 inputs, across 100,000 frames per clock", () => {
  const view = new DataView(new ArrayBuffer(8));
  for (const n of [24000, 30000, 60000]) {
    const fps = n / 1001;
    // All products are exact small integers. Divide only once to obtain
    // the time a JSON reader would receive, independently of Timeline.
    for (let k = 0; k < 100000; k++) {
      const tie = (2 * k + 1) * 1001 / (2 * n);
      view.setFloat64(0, tie);
      const bits = view.getBigUint64(0);
      view.setBigUint64(0, bits - 1n);
      assert.equal(Timeline.toFrame(view.getFloat64(0), fps), k);
      assert.equal(Timeline.toFrame(tie, fps), k + 1);
      view.setBigUint64(0, bits + 1n);
      assert.equal(Timeline.toFrame(view.getFloat64(0), fps), k + 1);
    }
  }
});

test("NTSC source, target, duration and aliases use the same half-up clock", () => {
  const fps = 30000 / 1001;
  const doc = {fps, segments: [
    {id: "a", in_s: 0, out_s: 0.05005, target_end_s: 0.05005, duration_s: 0.05005},
    {id: "b", source_start: 0.05005, source_end: 0.15015, target_start: 0.05005},
  ]};
  const t = Timeline.fromRecipe(JSON.parse(JSON.stringify(doc)), 10);
  assert.deepEqual(t.exportCut().segments, [{id: "a", start: 0, end: 2}, {id: "b", start: 2, end: 5}]);
  assert.equal(Timeline.toFrame(0.05005, 29.97), 1);
  assert.equal(Timeline.toFrame(0, fps), 0);
  assert.equal(Timeline.toFrame(Number.MIN_VALUE, fps), 0);
  for (const seconds of [-1, NaN, Infinity, "0.05005", 2 ** 53]) {
    assert.throws(() => Timeline.toFrame(seconds, fps), RangeError);
  }
});

test("the 25 fps half-frame at 0.58 s rounds up, without promoting an earlier instant", () => {
  const start = seconds => Timeline.fromRecipe({fps: 25, segments: [
    {id: "A", source_start: seconds, source_end: 1},
  ]}, 25).at("cut").frame;
  assert.equal(start(0.5799999999999998), 14);
  assert.equal(start(0.58), 15);
  assert.equal(start(0.5800000000000002), 15);
});

test("converting both source and target half frames preserves duration across a join", () => {
  const timeline = Timeline.fromRecipe({fps: 25, segments: [
    {id: "a", source_start: 0, source_end: 0.58, target_start: 0, target_end: 0.58},
    {id: "b", source_start: 0.8, source_end: 1, target_start: 0.58, target_end: 0.8},
  ]}, 25);
  assert.equal(timeline.cutFrames, 20);
  assert.equal(timeline.at("cut", 14).frame, 14);
  assert.equal(timeline.at("cut", 15).frame, 20);
});

test("export is detached, path-free and reloadable regardless of the current view or redo stack", () => {
  const t = Timeline.fromRecipe({fps: 30000 / 1001, source_video: "local", segments: [
    {id: "a", start: 3, end: 10, text: "unused"},
    {id: "b", start: 15, end: 20, fragments: [{id: "f", frame: 17}]},
    {id: "c", start: 23, end: 35},
  ]}, 40);
  t.edit("a", {inFrame: 6, outFrame: 7});
  t.edit("b", {keep: false});
  t.edit("c", {outFrame: 27});
  t.undo();
  t.jump("f");
  assert.equal(t.mode, "source");
  const plan = t.exportCut();
  assert.deepEqual(plan, {schema: "self-media.rough-cut-preview.v1", fps: 30000 / 1001,
    sourceFrames: 40, cutFrames: 13, segments: [{id: "a", start: 6, end: 7}, {id: "c", start: 23, end: 35}]});
  const reloaded = Timeline.fromRecipe(JSON.parse(JSON.stringify(plan)), 40);
  for (let n = 0; n <= 13; ++n) assert.deepEqual(reloaded.at("cut", n), t.at("cut", n));
  assert.throws(() => Timeline.fromRecipe({...plan, cutFrames: 14}, 40), /粗剪总帧数/);
  assert.equal(t.redo(), true);
  assert.equal(t.exportCut().cutFrames, 5);
  plan.segments[0].start = 0;
  assert.equal(t.exportCut().segments[0].start, 6);
  for (const id of ["a", "c"]) t.edit(id, {keep: false});
  assert.throws(() => t.exportCut(), /粗剪为空/);
  t.undo();
  assert.equal(t.exportCut().cutFrames, 4);
});
