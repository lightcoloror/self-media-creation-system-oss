const test = require("node:test");
const assert = require("node:assert/strict");
const {Timeline} = require("../templates/rough-cut-preview/timeline.js");
const {LocalVideo} = require("../templates/rough-cut-preview/source.js");

const clip = {source_start: 1, source_end: 2, target_start: 0, target_end: 1, id: "first", speed: 1};
const recipe = {fps: 25, segments: [clip, {segment_id: "last", in_s: 4, out_s: 5, target_start_s: 1,
  target_end_s: 2, fragments: [{id: "cue", frame: 101}]}]};

test("the local media duration uses the same NTSC half-frame clock as recipe endpoints", async () => {
  const video = Object.create(LocalVideo.prototype);
  video.players = [{videoWidth: 128, duration: 0.25025, set src(_) { this.onloadeddata(); }}];
  const t = await video.load({fps: 30000 / 1001, sourceFrames: 8,
    segments: [{id: "end", in_s: 0.05005, out_s: 0.25025}]});
  assert.equal(t.sourceFrames, 8);
  assert.equal(t.at("cut", 0).frame, 2);
  assert.equal(t.at("cut", 5).frame, 7);
});

test("seek before the midpoint and only show the requested half-open frame interval", () => {
  for (const n of [24, 25, 30, 50, 60, 24000, 30000, 60000]) {
    const d = n > 120 ? 1001 : 1;
    const fps = n / d;
    const video = Object.create(LocalVideo.prototype);
    const player = {dataset: {mode: "source"}, readyState: 2};
    video.players = [player];
    for (const frame of [0, 97, 119, 120, 159, 119]) {
      const timeline = {fps, mode: "source", at: () => ({frame})};
      assert.equal(video.show(timeline), "");
      assert.ok(player.currentTime > frame * d / n && player.currentTime < (frame + 0.5) * d / n);
      assert.equal(player.hidden, false);
      for (const time of [(frame - 0.01) * d / n, (frame + 1) * d / n, NaN]) {
        player.currentTime = time;
        assert.match(video.show(timeline), /时间不符/);
        assert.equal(player.hidden, true);
      }
      player.currentTime = frame * d / n;
      player.seeking = true;
      assert.match(video.show(timeline), /正在定位/);
      assert.equal(player.hidden, true);
      player.seeking = false;
      assert.equal(video.show(timeline), "");
      assert.equal(player.hidden, false);
    }
  }
});

test("single-source recipe packs seconds once, respecting gaps, markers and the true video length", () => {
  const t = Timeline.fromRecipe(recipe, 150);
  assert.equal(t.cutFrames, 50);
  assert.deepEqual(t.at("source", 80), {frame: 80, id: null});
  assert.deepEqual(t.at("source", 149), {frame: 149, id: null});
  assert.equal(t.at("cut", 50), null);
  t.jump("cue");
  assert.deepEqual([t.head, t.timecode(), t.at("cut").frame], [26, "00:00:01:01", 101]);
  const frames = {fps: 30000 / 1001, segments: [{id: "one", start: 0, end: 108010}]};
  const ndf = Timeline.fromRecipe(frames, 108010);
  ndf.seek(108003);
  assert.equal(ndf.timecode(), "01:00:00:03");
  for (let k = 0; k < 100; k++) ndf.toggle();
  assert.equal(ndf.head, 108003);
});

test("reject mixed sources, ambiguous units, speed changes, bad clocks and mismatched duration", () => {
  assert.equal(Timeline.fromRecipe(recipe, 150).cutFrames, 50);
  for (const patch of [{speed: 0.75}, {start: 1, end: 2}, {target_end: 2}, {target_start: 0.4},
                       {source_start: "1"}, {source_end: 1.001}, {source_start: -0.001}]) {
    assert.throws(() => Timeline.fromRecipe({fps: 25, segments: [{...clip, ...patch}]}, 150), RangeError);
  }
  assert.throws(() => Timeline.fromRecipe({...recipe, sourceFrames: 151}, 150), /总帧数/);
  assert.throws(() => Timeline.fromRecipe({...recipe, fps: null}, 150), /帧率/);
  assert.throws(() => Timeline.fromRecipe({...recipe, segments: recipe.segments.map(
    (row, i) => ({...row, source_ref: {sha256: String(i)}}))}, 150), /单一原片/);
  assert.throws(() => Timeline.fromRecipe(recipe, 124), /总帧数/);
});

test("source identity is not lost when a reference is a string or its alias is present", () => {
  const rows = recipe.segments.map((row, i) => ({...row, source_ref: "camera-" + i}));
  assert.throws(() => Timeline.fromRecipe({...recipe, segments: rows}, 150), /单一原片/);
  assert.throws(() => Timeline.fromRecipe({...recipe, segments: [
    {...clip, source_ref: {path: "one"}, source_path: "two"}]}, 150), /冲突/);
  for (const source_ref of [{sha256: {}}, {path: ["two"]}, "  "]) {
    assert.throws(() => Timeline.fromRecipe({...recipe, segments: [{...clip, source_ref}]}, 150), /原片标识/);
  }
});

test("contradictory ID, time and in/out aliases cannot silently move an anchor", () => {
  for (const extra of [{segment_id: "wrong"}, {in_s: 0}, {target_start_s: 1}, {out_s: 3}]) {
    assert.throws(() => Timeline.fromRecipe({fps: 25, segments: [{...clip, ...extra}]}, 150), /冲突/);
  }
  assert.throws(() => Timeline.fromRecipe({...recipe, segments: [{...clip, id: "a\nb"}]}, 150), /ID/);
});
