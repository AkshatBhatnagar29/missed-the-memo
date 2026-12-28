import qrcode from "qrcode-generator";
import { type CSSProperties, type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import type { Live } from "./net";
import { isMuted, play, setMuted } from "./sound";
import type { GameState, Person } from "./types";

export const FACE_COUNT = 12;
const SKIN = ["#ffd84a", "#ff9eb5", "#8fe0c0", "#9fc5ff", "#ffb37a", "#d3b8ff", "#c5e86c", "#ffffff", "#7fdbe8", "#f7a1e0", "#f2cf9b", "#b9c4d6"];
const EYES = [
  <><circle cx="17" cy="21" r="2.6" /><circle cx="31" cy="21" r="2.6" /></>,
  <><path d="M13 22q4-5 8 0M27 22q4-5 8 0" fill="none" /></>,
  <><circle cx="17" cy="21" r="6" fill="#fff" /><circle cx="31" cy="21" r="6" fill="#fff" /><path d="M23 21h2" /><circle cx="18" cy="22" r="2" /><circle cx="30" cy="22" r="2" /></>,
  <><path d="M13 20h8M27 20h8" fill="none" /></>,
];
const MOUTHS = [
  <path d="M17 31q7 7 14 0" fill="none" />,
  <path d="M18 33h12" fill="none" />,
  <path d="M17 30h14q-1 8-7 8t-7-8z" />,
];

export function Face({ avatar, size = 40, away = false }: { avatar: number; size?: number; away?: boolean }) {
  return (
    <svg className={away ? "face away" : "face"} width={size} height={size} viewBox="0 0 48 48" aria-hidden="true">
      <rect x="1.5" y="1.5" width="45" height="45" rx="13" fill={SKIN[avatar % SKIN.length]} />
      {EYES[avatar % EYES.length]}
      {MOUTHS[avatar % MOUTHS.length]}
    </svg>
  );
}

export function Name({ person, you }: { person: Person; you?: boolean }) {
  return (
    <span className="name">
      {person.name}
      {you && <small> you</small>}
      {person.bot && <small> bot</small>}
      {!person.present && <small> away</small>}
    </span>
  );
}

export function Qr({ url }: { url: string }) {
  const { path, n } = useMemo(() => {
    const qr = qrcode(0, "M");
    qr.addData(url);
    qr.make();
    const size = qr.getModuleCount();
    let d = "";
    for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) if (qr.isDark(y, x)) d += `M${x} ${y}h1v1h-1z`;
    return { path: d, n: size };
  }, [url]);
  return (
    <svg className="qr" viewBox={`-3 -3 ${n + 6} ${n + 6}`} role="img" aria-label={`QR code for ${url}`} shapeRendering="crispEdges">
      <path d={path} />
    </svg>
  );
}

export function useSecondsLeft(endsAt: number | null) {
  const left = () => (endsAt === null ? null : Math.max(0, Math.ceil((endsAt - performance.now()) / 1000)));
  const [seconds, setSeconds] = useState(left);
  useEffect(() => {
    setSeconds(left());
    if (endsAt === null) return;
    const id = window.setInterval(() => setSeconds(left()), 200);
    return () => window.clearInterval(id);
  }, [endsAt]);
  return seconds;
}

export function Timer({ endsAt, urgent }: { endsAt: number | null; urgent?: boolean }) {
  const seconds = useSecondsLeft(endsAt);
  const hurry = seconds !== null && seconds <= 5;
  useEffect(() => {
    if (hurry && urgent && seconds) play("tick");
  }, [seconds, hurry, urgent]);
  if (seconds === null) return null;
  return (
    <span className={hurry ? "timer hurry" : "timer"} role="timer" aria-label={`${seconds} seconds left`}>
      {seconds}
    </span>
  );
}

export function Mute() {
  const [off, setOff] = useState(isMuted());
  return (
    <button className="icon" aria-label={off ? "Turn sound on" : "Turn sound off"} onClick={() => { setMuted(!off); setOff(!off); }}>
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M4 9v6h4l5 4V5L8 9z" fill="currentColor" />
        {off ? <path d="M17 9l5 6M22 9l-5 6" /> : <path d="M17 8.5a5 5 0 010 7M19.5 6a9 9 0 010 12" />}
      </svg>
    </button>
  );
}

export function Status({ live }: { live: Live<GameState> }) {
  const [shown, setShown] = useState<string | null>(null);
  useEffect(() => {
    if (!live.error) return;
    setShown(live.error.text);
    const id = window.setTimeout(() => setShown(null), 3500);
    return () => window.clearTimeout(id);
  }, [live.error]);
  return (
    <div className="toasts" role="status">
      {!live.online && live.state && <p className="toast">Reconnecting. Your seat is safe.</p>}
      {shown && <p className="toast bad">{shown}</p>}
    </div>
  );
}

export function Invite({ code, big }: { code: string; big?: boolean }) {
  const url = `${location.origin}/${code}`;
  const [copied, setCopied] = useState(false);
  const share = async () => {
    try {
      if (navigator.share) await navigator.share({ title: "Missed the Memo", text: `Join my game with code ${code}`, url });
      else {
        await navigator.clipboard.writeText(url);
        setCopied(true);
        window.setTimeout(() => setCopied(false), 2000);
      }
    } catch {
      // Closed the share sheet, or the clipboard is blocked. The code is on screen either way.
    }
  };
  return (
    <div className={big ? "invite big" : "invite"}>
      <Qr url={url} />
      <div>
        <p>Join at <b>{location.host}</b> with code</p>
        <strong className="code">{code}</strong>
        <button className="quiet" onClick={share}>{copied ? "Link copied" : "Share link"}</button>
      </div>
    </div>
  );
}

export function Rules() {
  return (
    <details className="rules">
      <summary>How to play</summary>
      <ol>
        <li>Everyone gets the same secret word, except one impostor who only sees the category.</li>
        <li>Take turns giving a short clue. Prove you know the word without giving it away.</li>
        <li>Talk it over, point fingers, then vote.</li>
        <li>A caught impostor gets one comeback: guess the word to steal points.</li>
      </ol>
      <p>Right vote: 2 points. Impostor caught and guesses wrong: 1 more for each of the others. Impostor escapes: 3. Comeback guess: 2.</p>
    </details>
  );
}

/** Keeps phones awake while a game is open. */
export function useWakeLock() {
  useEffect(() => {
    let lock: WakeLockSentinel | null = null;
    const grab = () => {
      if (document.visibilityState === "visible") navigator.wakeLock?.request("screen").then((l) => (lock = l), () => {});
    };
    grab();
    document.addEventListener("visibilitychange", grab);
    return () => {
      document.removeEventListener("visibilitychange", grab);
      void lock?.release();
    };
  }, []);
}

/** Shows edits at once instead of after a round trip, so quick taps add up. Falls back to the server's value. */
export function useDraft<T extends object>(saved: T): [T, (change: Partial<T>) => T] {
  const [draft, setDraft] = useState<T | null>(null);
  const latest = useRef(saved);
  latest.current = draft ?? saved;
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const edit = (change: Partial<T>) => {
    const next = { ...latest.current, ...change };
    latest.current = next;
    setDraft(next);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setDraft(null), 2000);
    return next;
  };
  return [draft ?? saved, edit];
}

/** Runs `fn` when `value` changes, but not on first render. */
export function useOnChange<T>(value: T, fn: (now: T, before: T) => void) {
  const last = useRef(value);
  useEffect(() => {
    if (last.current !== value) fn(value, last.current);
    last.current = value;
  });
}

const CONFETTI = Array.from({ length: 36 }, (_, i) => ({
  "--x": `${(i * 37) % 100}%`, "--d": `${(i % 9) * 0.12}s`, "--r": `${(i * 83) % 360}deg`, "--c": SKIN[i % 7],
}) as CSSProperties);

export const Confetti = () => <div className="confetti" aria-hidden="true">{CONFETTI.map((s, i) => <i key={i} style={s} />)}</div>;

export function Message({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <main className="page centre">
      <section className="sheet">
        <h1>{title}</h1>
        {children}
      </section>
    </main>
  );
}
