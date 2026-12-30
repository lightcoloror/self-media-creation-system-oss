// The browser class runs unchanged. The independent oracle keeps entire source
// arrays and snapshots, with no projection, binary search or edit history code.
const assert = require("node:assert/strict");
const {Timeline} = require("../templates/rough-cut-preview/timeline.js");

function scenario({id, seed, numerator, denominator, frames}) {
  const fps = numerator / denominator;
  let state = (seed + Math.imul(id, 0x9e3779b9)) >>> 0;
  function random(n) {
    state = (Math.imul(1664525, state) + 1013904223) >>> 0;
    return Math.floor(n * state / 2 ** 32);
  }
  const count = 6 + random(6);
  const source = Array.from({length: frames}, (_, i) => i);
  const rows = Array.from({length: count}, (_, i) => ({
    id: "S" + i,
    start: Math.floor(frames * i / count) + (i ? random(3) : 0),
    end: Math.floor(frames * (i + 1) / count) - (i + 1 < count ? random(3) : 0),
  }));
  // Exercise both integer recipes and the seconds importer. Half frames tie up.
  const recipe = id % 3 ? rows : rows.map(({id, start, end}) => ({
    id, source_start: start ? (2 * start - 1) * denominator / (2 * numerator) : 0,
    source_end: (2 * end - 1) * denominator / (2 * numerator),
  }));
  const t = Timeline.fromRecipe({fps, sourceFrames: frames, segments: recipe}, frames);
  const pool = rows.map((_, i) => i);
  const pick = () => pool.splice(random(pool.length), 1)[0];
  const deleted = pick(), nested = pick(), single = pick(), branch = pick();
  const history = [rows.map(({start, end}) => source.slice(start, end))];
  let step = 0, checked = 0, positions = 0;
  const operations = [];
  function verify() {
    const expected = history[step].flat();
    assert.equal(t.cutFrames, expected.length);
    const actual = expected.map((_, n) => t.at("cut", n).frame);
    assert.deepEqual(actual, expected, "case " + id + ", step " + operations.length);
    assert.equal(t.at("cut", expected.length), null);
    checked++;
    positions += actual.length;
    return actual;
  }
  function edit(index, patch, retained) {
    t.seek(random(frames));
    assert.equal(t.edit(rows[index].id, patch), true);
    const next = history[step].slice();
    next[index] = retained;
    history.splice(++step, Infinity, next);
    operations.push([index, patch]);
    verify();
  }
  function move(kind) {
    assert.equal(t[kind](), true);
    step += kind === "undo" ? -1 : 1;
    operations.push(kind);
    verify();
  }
  verify();
  const {start, end} = rows[nested];
  const left = start + 1 + random(3), right = end - 1 - random(3);
  const tick = rows[single].start + 2 + random(rows[single].end - rows[single].start - 4);
  edit(deleted, {keep: false}, []);
  edit(nested, {inFrame: left}, source.slice(left, end));
  edit(nested, {outFrame: right}, source.slice(left, right));
  edit(nested, {inFrame: left + 1, outFrame: right - 1}, source.slice(left + 1, right - 1));
  edit(single, {inFrame: tick, outFrame: tick + 1}, [tick]);
  edit(nested, {keep: false}, []);
  const depth = 3 + random(4);
  for (let k = 0; k < depth; ++k) move("undo");
  for (let k = 0; k < depth - 1; ++k) move("redo");
  if (id % 2) {
    edit(branch, {keep: false}, []);
    assert.equal(t.redo(), false); // branch after undo
  } else {
    move("redo");
    move("undo"); // export with a pending redo
  }
  t.jump(rows[deleted].id);
  assert.equal(t.mode, "source");
  const plan = t.exportCut();
  const preview = verify();
  const injected = plan.segments.findIndex(row => row.id === rows[single].id);
  assert.ok(injected >= 0);
  assert.deepEqual(plan.segments[injected], {id: rows[single].id, start: tick, end: tick + 1});
  assert.equal(plan.cutFrames, preview.length);
  assert.ok(!plan.segments.some(row => row.id === rows[deleted].id));
  return {id, plan, preview, injected, checked, positions, operations};
}

const cases = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
process.stdout.write(JSON.stringify(cases.map(scenario)));
