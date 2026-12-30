// One integer transport for two views. Intervals are half-open. All IDs are stable
// source anchors: an edit changes the projection, never the original coordinates.
"use strict";

// JSON carries the nearest binary64 value of a time. Match the exact rational
// half-frame to that value, never to a second division by an already rounded fps.
const ntscRates = new Map([24000, 30000, 60000].map(n => [n / 1001, n]));

function frameClock(fps) {
  if (!Number.isFinite(fps) || fps < 1 || fps > 120) throw new RangeError("请在时间轴标明原片帧率");
  const ntsc = ntscRates.get(fps);
  const [whole, fraction = ""] = String(fps).split(".");
  const num = ntsc ? BigInt(ntsc) : BigInt(whole + fraction);
  const den = ntsc ? 1001n : 10n ** BigInt(fraction.length);
  const view = new DataView(new ArrayBuffer(8));
  return seconds => {
    if (!Number.isFinite(seconds) || seconds < 0) throw new RangeError("秒数必须为非负数");
    if (seconds === 0) return 0;
    if (seconds > Number.MAX_SAFE_INTEGER) throw new RangeError("帧号超出精确范围");
    view.setFloat64(0, seconds);
    const bits = view.getBigUint64(0);
    const exponent = bits >> 52n;
    const unit = 1n << 52n;
    const significand = (bits & (unit - 1n)) + (exponent ? unit : 0n);
    // The upper edge of this number's rounding interval is halfway to
    // nextUp(seconds). Include that edge only for an even significand.
    // 1076 = binary64 bias + 52 fraction bits + the midpoint bit.
    const upper = (2n * significand + 1n) * num;
    const scale = den << (1076n - (exponent || 1n));
    const frame = (2n * upper + scale - (significand & 1n)) / (2n * scale);
    if (frame > BigInt(Number.MAX_SAFE_INTEGER)) throw new RangeError("帧号超出精确范围");
    return Number(frame);
  };
}

class Timeline {
  #ids = new Map();
  #rows;
  #cut;
  #offsets = new Map();
  #head = 0;
  #selected;
  #base = "cut";
  #held = false;
  #past = [];
  #future = [];

  static toFrame(seconds, fps) { return frameClock(fps)(seconds); }

  static frameTime(frame, fps) {
    const ntsc = ntscRates.get(fps);
    return ntsc ? frame * 1001 / ntsc : frame / fps;
  }

  // A read-only subset of rough_cut_checks.timeline_rows. Never dereference a path
  // in an imported document. The user selects one CFR video independently.
  static fromRecipe(doc, sourceFrames) {
    const {fps, segments = doc.nle_segments} = doc;
    const toFrame = frameClock(fps);
    if (doc.sourceFrames !== undefined && doc.sourceFrames !== sourceFrames) {
      throw new RangeError("视频与时间轴的总帧数不符");
    }
    if (!Array.isArray(segments)) throw new TypeError("请提供片段列表");
    let cursor = 0;
    const sources = new Set();
    const alias = (a, b) => {
      if (a !== undefined && b !== undefined && a !== b) throw new RangeError("时间轴字段冲突");
      return a === undefined ? b : a;
    };
    const rows = segments.map(row => {
      const ref = row.source_ref ?? (row.source_path === undefined ? doc.source_video : undefined);
      const path = alias(typeof ref === "string" ? ref : ref?.path, row.source_path);
      const hash = alias(ref?.sha256, row.source_sha256);
      for (const value of [path, hash]) {
        if (value !== undefined && (typeof value !== "string" || !value.trim())) {
          throw new RangeError("无效的原片标识");
        }
      }
      if (ref !== undefined && !path && !hash) throw new RangeError("缺少原片标识");
      sources.add(hash ? "sha256:" + hash : path ? "path:" + path : null);
      if (sources.size > 1) throw new RangeError("仅支持单一原片");
      if (row.speed !== undefined && row.speed !== 1) throw new RangeError("仅支持原速预览");
      const id = alias(row.id, row.segment_id);
      const seconds = ["source_start", "source_end", "in_s", "out_s"].some(key => key in row);
      if (seconds && ("start" in row || "end" in row)) throw new RangeError("不能混用秒和帧的边界");
      const start = seconds ? toFrame(alias(row.source_start, row.in_s)) : row.start;
      const end = seconds ? toFrame(alias(row.source_end, row.out_s)) : row.end;
      const length = row.keep === false ? 0 : (row.outFrame ?? end) - (row.inFrame ?? start);
      const targetStart = alias(row.target_start, row.target_start_s);
      const targetEnd = alias(row.target_end, row.target_end_s);
      if ((targetStart !== undefined && toFrame(targetStart) !== cursor) ||
          (targetEnd !== undefined && toFrame(targetEnd) !== cursor + length) ||
          (row.duration_s !== undefined && toFrame(row.duration_s) !== length)) {
        throw new RangeError("目标时间与原速粗剪不符");
      }
      cursor += length;
      return {...row, id, start, end};
    });
    const timeline = new Timeline({fps, segments: rows, sourceFrames});
    if (doc.cutFrames !== undefined && doc.cutFrames !== timeline.cutFrames) {
      throw new RangeError("粗剪总帧数与片段不符");
    }
    return timeline;
  }

  constructor({fps, segments, sourceFrames}) {
    if (!Number.isFinite(fps) || fps < 1 || fps > 120) throw new RangeError("帧率须在 1 到 120 之间");
    if (!Array.isArray(segments) || !segments.length) throw new TypeError("请提供片段列表");
    this.fps = fps;
    const register = (id, anchor) => {
      if (typeof id !== "string" || !id || id !== id.trim() || /[\r\n\t]/.test(id) || this.#ids.has(id)) {
        throw new TypeError("片段和残句需要互不重复的有效 ID");
      }
      this.#ids.set(id, anchor);
    };
    let last = 0;
    const rows = segments.map((row, index) => {
      const {id, start, end, inFrame = start, outFrame = end, keep = true, fragments = [], text = ""} = row;
      register(id, {index});
      if (![start, end].every(Number.isSafeInteger) || start < last || end <= start) {
        throw new RangeError("片段需按原片先后排列，不能重叠或为空");
      }
      last = end;
      if (typeof text !== "string" || !Array.isArray(fragments)) throw new TypeError("请检查片段内容");
      const markers = fragments.map(({id, frame, text = ""}) => {
        register(id, {index, frame});
        if (!Number.isSafeInteger(frame) || frame < start || frame >= end || typeof text !== "string") {
          throw new RangeError("残句帧须在所属片段内");
        }
        return Object.freeze({id, frame, text});
      });
      return Timeline.#validated({id, start, end, text, fragments: Object.freeze(markers), keep, inFrame, outFrame});
    });
    this.sourceFrames = sourceFrames === undefined ? last : sourceFrames;
    if (!Number.isSafeInteger(this.sourceFrames) || this.sourceFrames < last) {
      throw new RangeError("原片总帧数不足");
    }
    this.#pack(rows);
    this.#selected = this.at("cut")?.id ?? rows[0].id;
    Object.freeze(this);
  }

  static #validated(row) {
    const {start, end, inFrame, outFrame, keep} = row;
    if (typeof keep !== "boolean" || ![inFrame, outFrame].every(Number.isSafeInteger) ||
        !(start <= inFrame && inFrame < outFrame && outFrame <= end)) {
      throw new RangeError("入出点不能越界，且须至少保留一帧");
    }
    return Object.freeze(row);
  }

  // Rebuild only on an edit. History stores one row per change, never the frame array.
  #pack(rows) {
    const cut = [];
    this.#offsets.clear();
    let start = 0;
    for (const {id, keep, inFrame, outFrame} of rows) {
      if (!keep) continue;
      const end = start + (outFrame - inFrame);
      this.#offsets.set(id, start);
      cut.push(Object.freeze({id, start, end, inFrame}));
      start = end;
    }
    this.#rows = Object.freeze(rows);
    this.#cut = Object.freeze(cut);
  }

  get segments() { return this.#rows; }
  get spans() { return this.#cut; }
  get cutFrames() { return this.#cut.at(-1)?.end ?? 0; }
  get head() { return this.#head; }
  get selected() { return this.#selected; }
  get held() { return this.#held; }
  get mode() { return (this.#base === "cut") !== this.#held ? "cut" : "source"; }
  get depth() { return {undo: this.#past.length, redo: this.#future.length}; }

  // Export source windows, never the projected playhead, an input path or review decisions.
  exportCut() {
    if (!this.cutFrames) throw new RangeError("粗剪为空，请先恢复片段");
    const segments = this.#rows.filter(row => row.keep)
      .map(({id, inFrame: start, outFrame: end}) => ({id, start, end}));
    return {schema: "self-media.rough-cut-preview.v1", fps: this.fps,
      sourceFrames: this.sourceFrames, cutFrames: this.cutFrames, segments};
  }

  timecode(frame = this.#head) {
    // Non-drop frame labels. Never feed a displayed timecode back into the cursor.
    const nominal = Math.round(this.fps);
    const seconds = Math.floor(frame / nominal);
    return [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60, frame % nominal]
      .map(n => String(n).padStart(2, "0")).join(":");
  }

  at(mode, tick = this.#head) {
    if (mode !== "source" && mode !== "cut") throw new TypeError("未知时间轴");
    if (!Number.isSafeInteger(tick) || tick < 0 || tick >= this.sourceFrames) return null;
    const spans = mode === "cut" ? this.#cut : this.#rows;
    let lo = 0, hi = spans.length;
    while (lo < hi) {
      const mid = Math.floor((lo + hi) / 2);
      if (spans[mid].end <= tick) lo = mid + 1;
      else hi = mid;
    }
    const span = spans[lo];
    if (mode === "source") return {id: span && span.start <= tick ? span.id : null, frame: tick};
    return span ? {id: span.id, frame: span.inFrame + (tick - span.start)} : null;
  }

  seek(frame) {
    if (!Number.isSafeInteger(frame)) throw new RangeError("请指定整数帧");
    this.#head = Math.max(0, Math.min(this.sourceFrames - 1, frame));
    this.#selected = this.at(this.mode)?.id ?? null;
  }

  drag(fraction) {
    if (!Number.isFinite(fraction)) throw new RangeError("无效的拖动位置");
    this.seek(Math.round(Math.min(1, Math.max(0, fraction)) * (this.sourceFrames - 1)));
  }

  jump(id) {
    const anchor = this.#ids.get(id);
    if (!anchor) throw new RangeError("没有这个片段或残句 ID");
    const row = this.#rows[anchor.index];
    const frame = anchor.frame ?? row.inFrame;
    if (this.mode === "cut" && row.keep && row.inFrame <= frame && frame < row.outFrame) {
      this.#head = this.#offsets.get(row.id) + (frame - row.inFrame);
    } else {
      // A removed marker has no cut frame. Show the actual source, never a neighbour.
      this.#head = anchor.frame ?? row.start;
      if (this.mode !== "source") this.toggle();
    }
    this.#selected = row.id;
  }

  hold(down) { this.#held = Boolean(down); }
  toggle() { this.#base = this.#base === "cut" ? "source" : "cut"; }

  #snapshot(index) {
    return {index, row: this.#rows[index], head: this.#head, selected: this.#selected, base: this.#base};
  }

  #restore({index, row, head, selected, base}) {
    const rows = this.#rows.slice();
    rows[index] = row;
    this.#pack(rows);
    this.#head = head;
    this.#selected = selected;
    this.#base = base;
  }

  edit(id, patch) {
    const anchor = this.#ids.get(id);
    if (!anchor || anchor.frame !== undefined) throw new RangeError("请选择一个片段");
    const fields = ["keep", "inFrame", "outFrame"];
    if (!patch || typeof patch !== "object" || Array.isArray(patch) ||
        Object.keys(patch).some(key => !fields.includes(key))) throw new TypeError("不可编辑的字段");
    const before = this.#snapshot(anchor.index);
    const row = Timeline.#validated({...before.row, ...patch});
    if (fields.every(k => row[k] === before.row[k])) return false;
    const after = {...before, row, selected: id};
    this.#restore(after);
    this.#past.push({before, after});
    this.#future.length = 0;
    return true;
  }

  #move(from, to, endpoint) {
    if (!from.length) return false;
    const change = from.pop();
    this.#restore(change[endpoint]);
    to.push(change);
    return true;
  }

  undo() { return this.#move(this.#past, this.#future, "before"); }
  redo() { return this.#move(this.#future, this.#past, "after"); }
}

// Classic script for file://, the identical class under Node for offline verification.
if (typeof module !== "undefined") module.exports = {Timeline};
