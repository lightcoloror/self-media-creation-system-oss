// Run with node --test tests/rough_cut_preview.test.cjs. No DOM, network or third-party modules.
const test = require("node:test");
const assert = require("node:assert/strict");
const { Timeline } = require("../templates/rough-cut-preview/timeline.js");

function sample() {
  return new Timeline({fps: 25, segments: [
    {id: "a", start: 0, end: 5, keep: false, fragments: [{id: "a-2", frame: 2}]},
    {id: "b", start: 5, end: 9, fragments: [{id: "b-1", frame: 6}]},
    {id: "c", start: 9, end: 12, inFrame: 10, outFrame: 11,
      fragments: [{id: "c-tail", frame: 11}]},
  ]});
}

test("ID jump uses the packed offset and the next frame at a half-open seam", () => {
  const t = sample();
  t.jump("b-1");
  assert.equal(t.head, 1);
  assert.deepEqual(t.at("cut"), {id: "b", frame: 6});
  t.jump("c");
  assert.equal(t.head, 4);
  assert.deepEqual(t.at("cut"), {id: "c", frame: 10});
  assert.equal(t.timecode(), "00:00:00:04");
});

test("deleted and trimmed fragments remain addressable on the original", () => {
  const t = sample();
  t.jump("a-2");
  assert.deepEqual([t.mode, t.selected, t.head], ["source", "a", 2]);
  t.toggle();
  t.jump("c-tail");
  assert.deepEqual([t.mode, t.selected, t.head], ["source", "c", 11]);
  assert.throws(() => t.jump("absent"));
  assert.equal(t.head, 11);
});

test("V repeats, release and sticky comparison preserve head and edit target", () => {
  const t = sample();
  t.seek(3);
  t.hold(true);
  t.hold(true);
  assert.deepEqual([t.mode, t.head, t.at(t.mode).frame, t.selected], ["source", 3, 3, "b"]);
  t.hold(false);
  assert.deepEqual([t.mode, t.head, t.at(t.mode).frame], ["cut", 3, 8]);
  t.toggle();
  t.hold(true);
  t.hold(false);
  assert.deepEqual([t.mode, t.head, t.depth], ["source", 3, {undo: 0, redo: 0}]);
});

test("one edit restores both handles, keep flag and transport even after navigation", () => {
  const t = sample();
  t.seek(3);
  const before = JSON.stringify(t.segments);
  t.edit("b", {inFrame: 6, outFrame: 8, keep: false});
  const after = JSON.stringify(t.segments);
  assert.notEqual(before, after);
  t.toggle();
  t.seek(10);
  assert.equal(t.undo(), true);
  assert.equal(JSON.stringify(t.segments), before);
  assert.deepEqual([t.mode, t.selected, t.head], ["cut", "b", 3]);
  assert.equal(t.undo(), false);
  assert.equal(t.redo(), true);
  assert.equal(JSON.stringify(t.segments), after);
  assert.equal(t.redo(), false);
});

test("rejected and no-op edits preserve redo, a new edit discards it", () => {
  const t = sample();
  t.edit("a", {keep: true});
  t.undo();
  for (const changes of [{keep: 0}, {inFrame: 6.1}, {inFrame: 8, outFrame: 8},
                         {outFrame: 10}, {id: "a"}, {start: 1}, {keep: false, inFrame: 3}]) {
    assert.throws(() => t.edit("b", changes));
  }
  assert.equal(t.edit("a", {keep: false}), false);
  assert.deepEqual(t.depth, {undo: 0, redo: 1});
  t.edit("b", {outFrame: 8});
  assert.equal(t.redo(), false);
  assert.equal(t.cutFrames, 4);
});

test("the cut tail and empty timeline never borrow a stale last frame", () => {
  const t = sample();
  t.drag(1);
  assert.equal(t.head, 11);
  assert.equal(t.at("cut"), null);
  t.edit("c", {keep: false});
  t.edit("b", {keep: false});
  assert.equal(t.cutFrames, 0);
  for (let f = 0; f < 12; ++f) assert.equal(t.at("cut", f), null);
  t.undo();
  assert.equal(t.at("cut", 3).frame, 8);
  assert.equal(t.at("cut", 4), null);
  t.drag(-0.2);
  assert.equal(t.head, 0);
  assert.throws(() => t.drag(NaN));
});

test("IDs are unique across segments and markers, state cannot alias caller objects", () => {
  const row = {id: "x", start: 0, end: 2, fragments: [{id: "z", frame: 1}]};
  for (const rows of [[], [row, {id: "z", start: 2, end: 3}], [row, {id: "y", start: 1, end: 3}],
    [{...row, end: 0}], [{...row, end: 1}], [{...row, id: " "}], [{...row, start: NaN}]]) {
    assert.throws(() => new Timeline({fps: 25, segments: rows}));
  }
  const t = new Timeline({fps: 25, segments: [row]});
  row.fragments[0].frame = 0;
  row.end = 7;
  assert.ok(Object.isFrozen(t.segments) && Object.isFrozen(t.segments[0]));
  t.jump("z");
  assert.equal(t.head, 1);
  assert.equal(t.cutFrames, 2);
});

// Independent oracle: enumerate each surviving source frame. No span lookup, time conversion
// or history operation from the implementation is used to produce the expected state.
test("100 segments: exact scrub, both ID types, comparison and full history", () => {
  const seed = 20261229;
  let state = seed;
  function random(n) {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
    return Math.floor(state / 2 ** 32 * n);
  }
  const source = [];
  const rows = Array.from({length: 100}, (_, i) => {
    const id = "seg-" + i, start = source.length, end = start + 7 + random(54);
    for (let f = start; f < end; ++f) source.push({id, frame: f});
    return {id, start, end, keep: i % 5 !== 1, inFrame: start, outFrame: end,
      fragments: [{id: "word-" + i, frame: start + random(end - start)}]};
  });
  const t = new Timeline({fps: 25, segments: structuredClone(rows)});
  const result = {seed, segments: rows.length, frames: source.length, maxError: {}, counts: {},
    changedImages: 0, absentImages: 0, mappedFrames: 0, tailFrames: 0, historyDepth: 0};
  function measure(kind, actual, expected) {
    assert.ok(Number.isSafeInteger(actual) && Number.isSafeInteger(expected), kind);
    const delta = Math.abs(actual - expected);
    result.maxError[kind] = Math.max(result.maxError[kind] || 0, delta);
    result.counts[kind] = (result.counts[kind] || 0) + 1;
    assert.equal(delta, 0, kind + " expected " + expected + " got " + actual);
  }
  function packed() {
    return rows.flatMap(r => r.keep ? source.slice(r.inFrame, r.outFrame) : []);
  }
  function checkImage(kind, expected) {
    const actual = t.at(t.mode);
    if (!expected) {
      assert.equal(actual, null);
      result.absentImages++;
    } else {
      assert.equal(actual.id, expected.id);
      measure(kind, actual.frame, expected.frame);
    }
  }
  function navigate() {
    const cut = packed();
    for (const r of rows) {
      for (const key of [r.id, r.fragments[0].id]) {
        const raw = key === r.id ? r.inFrame : r.fragments[0].frame;
        const expected = cut.findIndex(x => x.frame === raw);
        if (t.mode !== "cut") t.toggle();
        t.jump(key);
        assert.equal(t.mode, expected < 0 ? "source" : "cut");
        measure("jump", t.head, expected < 0 ? (key === r.id ? r.start : raw) : expected);
        assert.equal(t.selected, r.id);
        checkImage("jumpImage", source[expected < 0 && key === r.id ? r.start : raw]);
      }
    }
    if (t.mode !== "cut") t.toggle();
    for (let i = 0; i < source.length; i++) {
      const tick = i % 2 ? source.length - 1 - (i >> 1) : i >> 1;
      t.drag(tick / (source.length - 1));
      measure("drag", t.head, tick);
      const stamp = [Math.floor(tick / 90000), Math.floor(tick / 1500) % 60,
        Math.floor(tick / 25) % 60, tick % 25].map(n => String(n).padStart(2, "0")).join(":");
      assert.equal(t.timecode(), stamp);
      checkImage("dragImage", cut[tick]);
      const selected = t.selected;
      for (const down of [true, true, false]) {
        t.hold(down);
        measure("compare", t.head, tick);
        assert.equal(t.timecode(), stamp);
        assert.equal(t.mode, down ? "source" : "cut");
        assert.equal(t.selected, selected);
        checkImage("compareImage", down ? source[tick] : cut[tick]);
      }
      if (cut[tick] && cut[tick].frame !== tick) result.changedImages++;
    }
  }
  function verify(kind, expectedHead) {
    const cut = packed();
    measure(kind, t.head, expectedHead);
    assert.equal(t.cutFrames, cut.length);
    for (let k = 0; k < rows.length; ++k) {
      const {id, keep, inFrame, outFrame} = t.segments[k];
      const r = rows[k];
      assert.deepEqual([id, keep, inFrame, outFrame], [r.id, r.keep, r.inFrame, r.outFrame]);
    }
    for (let f = 0; f < source.length; f++) {
      const a = t.at("cut", f);
      if (f < cut.length) {
        assert.equal(a.id, cut[f].id);
        measure(kind + "Image", a.frame, cut[f].frame);
        result.mappedFrames++;
      } else {
        assert.equal(a, null);
        result.tailFrames++;
      }
    }
  }
  navigate();
  const history = [];
  function apply(index, patch) {
    const before = rows[index], after = {...before, ...patch}, tick = random(source.length);
    t.seek(tick);
    assert.equal(t.edit(before.id, patch), true);
    rows[index] = after;
    history.push({index, before, after, tick});
    verify("edit", tick);
  }
  for (let i = 0; i < rows.length; ++i) {
    apply(i, {keep: !rows[i].keep});
    apply(i, {inFrame: rows[i].start + 1 + random(2), outFrame: rows[i].end - 1 - random(2)});
    apply(i, {keep: !rows[i].keep});
  }
  assert.deepEqual(t.depth, {undo: 300, redo: 0});
  result.historyDepth = history.length;
  navigate();
  for (const h of history.slice().reverse()) {
    assert.equal(t.undo(), true);
    rows[h.index] = h.before;
    verify("undo", h.tick);
  }
  assert.equal(t.undo(), false);
  navigate();
  for (const h of history) {
    assert.equal(t.redo(), true);
    rows[h.index] = h.after;
    verify("redo", h.tick);
  }
  assert.equal(t.redo(), false);
  navigate();
  assert.equal(result.counts.jump, 800);
  assert.equal(result.counts.drag, 4 * source.length);
  assert.equal(result.counts.compare, 3 * result.counts.drag);
  assert.equal(result.counts.undo, 300);
  assert.equal(result.counts.redo, 300);
  assert.equal(result.mappedFrames + result.tailFrames, 900 * source.length);
  for (const field of ["mappedFrames", "tailFrames", "absentImages", "changedImages"]) {
    assert.ok(result[field] > 1000, field);
  }
  console.log("ROUGH_CUT_STRESS " + JSON.stringify(result));
});

test("positive control: a single unedited 25 fps clip shows identical frames", () => {
  const t = new Timeline({fps: 25, segments: [{id: "plain", start: 0, end: 30}]});
  t.seek(26);
  assert.equal(t.timecode(), "00:00:01:01");
  for (const mode of ["source", "cut"]) assert.deepEqual(t.at(mode), {id: "plain", frame: 26});
});
