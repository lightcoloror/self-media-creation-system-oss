"use strict";

// In the browser timeline.js is loaded as a classic script before this file.
const PreviewTimeline = typeof module === "undefined" ? Timeline : require("./timeline.js").Timeline;

// Deterministic illustration, not a thumbnail or an encoded source.
function sampleTimeline() {
  let end = 0;
  const segments = Array.from({length: 100}, (_, i) => {
    const n = String(i + 1).padStart(3, "0");
    const start = end;
    end += 32 + (17 * i) % 39;
    return {id: "S" + n, start, end, keep: i % 5 !== 1,
      fragments: [{id: "F" + n, frame: start + Math.floor((end - start) / 2)}]};
  });
  const timeline = new PreviewTimeline({fps: 25, segments});
  timeline.jump("F004");
  return timeline;
}

function drawSample(canvas, {id, frame}) {
  const ctx = canvas.getContext("2d");
  const segment = Number(id.slice(1));
  const [sky, horizon, far, near, land] = [
    ["#243c63", "#f7a387", "#a9616a", "#623e58", "#302944"],
    ["#357380", "#fde5ab", "#66948c", "#38616b", "#163847"],
    ["#36537e", "#ecc1a2", "#7e7895", "#4c547b", "#262e51"],
    ["#9c564f", "#ffc280", "#da825b", "#9d4f42", "#522f3c"],
  ][segment % 4];
  const gradient = ctx.createLinearGradient(0, 0, 0, 420);
  gradient.addColorStop(0, sky);
  gradient.addColorStop(0.8, horizon);
  gradient.addColorStop(1, far);
  ctx.fillStyle = gradient;
  ctx.fillRect(0, 0, 960, 500);
  ctx.fillStyle = "#fff4cb";
  ctx.beginPath();
  ctx.arc(530 + 190 * Math.sin(frame * 0.007), 166 + 47 * Math.cos(frame * 0.02), 57, 0, 2 * Math.PI);
  ctx.fill();
  for (const [layer, color] of [far, near, land].entries()) {
    ctx.beginPath();
    ctx.moveTo(0, 500);
    for (let x = 0; x <= 960; x += 8) {
      const a = x + frame * (layer + 1) * 0.6;
      const y = 274 + layer * 65 + 53 * Math.sin(a / 145 + layer) + 17 * Math.sin(a / 64)
        + 5 * Math.sin(a / 13 + layer);
      ctx.lineTo(x, y);
    }
    ctx.lineTo(960, 500);
    ctx.fillStyle = color;
    ctx.fill();
  }
  ctx.fillStyle = "#fffaf2";
  ctx.font = "bold 48px monospace";
  ctx.fillText(id, 38, 430);
  ctx.font = "24px monospace";
  ctx.fillText("FRAME " + String(frame).padStart(5, "0"), 40, 465);
  // The 16 little squares are a machine-readable source-frame slate, low bit first.
  for (let i = 0; i < 16; ++i) {
    ctx.fillStyle = frame & (1 << i) ? "#ffffff" : "#101010";
    ctx.fillRect(670 + 16 * i, 450, 12, 14);
  }
}

// Pre-seek both paused decoders, so V never writes currentTime. A pending seek
// hides stale output. Only the current projection can reveal its decoded image.
class LocalVideo {
  constructor(file) {
    this.url = URL.createObjectURL(file);
    this.players = ["source", "cut"].map(mode => {
      const player = document.createElement("video");
      player.dataset.mode = mode;
      player.muted = true;
      player.playsInline = true;
      player.hidden = true;
      return player;
    });
  }

  async load(recipe) {
    const opened = this.players.map(player => new Promise((resolve, reject) => {
      player.onloadeddata = resolve;
      player.onerror = () => reject(new Error("浏览器无法解码这段视频"));
      player.src = this.url;
    }));
    let timer;
    try {
      await Promise.race([Promise.all(opened), new Promise((_, reject) => {
        timer = setTimeout(() => reject(new Error("视频读取超时")), 15000);
      })]);
      const video = this.players[0];
      if (!video.videoWidth || !Number.isFinite(video.duration)) throw new Error("需要有画面和时长的视频");
      return PreviewTimeline.fromRecipe(recipe, PreviewTimeline.toFrame(video.duration, recipe.fps));
    } finally {
      clearTimeout(timer);
    }
  }

  attach(container, refresh) {
    container.replaceChildren(...this.players);
    for (const player of this.players) {
      player.onloadeddata = null;
      player.onseeked = player.onerror = refresh;
    }
  }

  show(timeline) {
    let status = "";
    for (const player of this.players) {
      const mode = player.dataset.mode;
      const image = timeline.at(mode);
      player.hidden = true;
      if (!image) continue;
      if (!player.error && player.dataset.frame !== String(image.frame)) {
        player.dataset.frame = String(image.frame);
        // Chromium can show the following H.264 keyframe at the preceding
        // frame's midpoint. Seek inside the first half, away from either edge.
        player.currentTime = PreviewTimeline.frameTime(image.frame + 0.25, timeline.fps);
      }
      if (mode !== timeline.mode) continue;
      const time = player.currentTime;
      if (player.error) status = "这帧无法解码";
      else if (player.seeking || player.readyState < 2) status = "正在定位画面…";
      else if (!Number.isFinite(time) || time < PreviewTimeline.frameTime(image.frame, timeline.fps) ||
               time >= PreviewTimeline.frameTime(image.frame + 1, timeline.fps)) status = "本帧与原片时间不符";
      else player.hidden = false;
    }
    return status;
  }

  dispose() {
    for (const player of this.players) {
      player.onseeked = player.onerror = player.onloadeddata = null;
      player.removeAttribute("src");
      player.load();
    }
    URL.revokeObjectURL(this.url);
  }
}

if (typeof module !== "undefined") module.exports = {LocalVideo};
