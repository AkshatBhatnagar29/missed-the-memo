// Every sound is synthesised, so there is nothing to download.

let ctx: AudioContext | null = null;
let muted = false;
try {
  muted = localStorage.getItem("memo:muted") === "1";
} catch {
  // Storage blocked: start with sound on.
}

// Phones only allow audio after a touch.
window.addEventListener("pointerdown", () => {
  ctx ??= new AudioContext();
  if (ctx.state === "suspended") void ctx.resume();
});

export const isMuted = () => muted;
export function setMuted(value: boolean) {
  muted = value;
  try {
    localStorage.setItem("memo:muted", value ? "1" : "0");
  } catch {
    // Still muted for this visit.
  }
}

function tone(freq: number, at: number, length: number, type: OscillatorType = "triangle", gain = 0.16, slideTo?: number) {
  if (!ctx) return;
  const t = ctx.currentTime + at;
  const osc = ctx.createOscillator();
  const vol = ctx.createGain();
  osc.type = type;
  osc.frequency.setValueAtTime(freq, t);
  if (slideTo) osc.frequency.exponentialRampToValueAtTime(slideTo, t + length);
  vol.gain.setValueAtTime(gain, t);
  vol.gain.exponentialRampToValueAtTime(0.0001, t + length);
  osc.connect(vol).connect(ctx.destination);
  osc.start(t);
  osc.stop(t + length);
}

const sounds = {
  key: () => tone(900, 0, 0.04, "square", 0.04),
  clue: () => [0, 0.06, 0.12].forEach((t) => tone(700 + Math.random() * 200, t, 0.04, "square", 0.05)),
  turn: () => { tone(660, 0, 0.12); tone(990, 0.12, 0.22); },
  phase: () => tone(440, 0, 0.18, "sine", 0.14, 660),
  tick: () => tone(1200, 0, 0.05, "square", 0.05),
  stamp: () => { tone(160, 0, 0.22, "sawtooth", 0.35, 40); tone(90, 0, 0.3, "sine", 0.5, 35); },
  win: () => [523, 659, 784, 1047].forEach((f, i) => tone(f, i * 0.11, 0.28)),
  lose: () => [392, 330, 262].forEach((f, i) => tone(f, i * 0.16, 0.3)),
};

export function play(name: keyof typeof sounds, vibrate?: number | number[]) {
  if (muted) return;
  if (ctx?.state === "running") sounds[name]();
  if (vibrate) navigator.vibrate?.(vibrate);
}
