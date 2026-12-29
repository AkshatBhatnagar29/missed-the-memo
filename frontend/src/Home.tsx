import { type FormEvent, useEffect, useState } from "react";
import { api, saveSeat, type Seat } from "./net";
import { Face, FACE_COUNT, HowToPlay } from "./ui";

export type Go = (path: string) => void;

const storedName = () => {
  try {
    return localStorage.getItem("memo:name") ?? "";
  } catch {
    return "";
  }
};

function useSubmit(go: Go) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (path: string, body: { name: string; avatar: number } | { title: string }) => {
    setBusy(true);
    setError("");
    try {
      const seat = await api<Seat>(path, body);
      saveSeat(seat);
      if ("name" in body) {
        try {
          localStorage.setItem("memo:name", body.name);
        } catch {
          // Only a convenience for next time.
        }
      }
      go(`/${seat.code}`);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };
  return { error, busy, submit };
}

function You({ label, busy, onSubmit }: { label: string; busy: boolean; onSubmit: (name: string, avatar: number) => void }) {
  const [name, setName] = useState(storedName);
  const [avatar, setAvatar] = useState(() => Math.floor(Math.random() * FACE_COUNT));
  const submit = (e: FormEvent) => {
    e.preventDefault();
    onSubmit(name, avatar);
  };
  return (
    <form onSubmit={submit}>
      <div className="you">
        <button type="button" className="face-pick" aria-label="Change face" onClick={() => setAvatar((avatar + 1) % FACE_COUNT)}>
          <Face avatar={avatar} size={64} />
          <small>Change</small>
        </button>
        <label>
          Your name
          <input value={name} onChange={(e) => setName(e.target.value)} maxLength={16} required autoComplete="given-name" enterKeyHint="go" />
        </label>
      </div>
      <button className="primary" disabled={busy || !name.trim()}>{busy ? "One moment" : label}</button>
    </form>
  );
}

export function Home({ go }: { go: Go }) {
  const [mode, setMode] = useState<"join" | "room" | "tournament">("join");
  const [code, setCode] = useState("");
  const [title, setTitle] = useState("");
  const { error, busy, submit } = useSubmit(go);
  const back = <button className="quiet" onClick={() => setMode("join")}>Back</button>;

  return (
    <main className="page home">
      <header className="hero">
        <div className="memos" aria-hidden="true">
          {["Samosa", "Samosa", null, "Samosa"].map((word, i) => (
            <div key={i} className={word ? "mini" : "mini blank"}>
              <span>Memo</span>
              <b>{word ?? ""}</b>
            </div>
          ))}
        </div>
        <h1>Missed the Memo</h1>
        <p>Everyone got the same memo, except one of you. Find out who's bluffing.</p>
      </header>

      <section className="sheet">
        {mode === "join" && (
          <>
            <form onSubmit={(e) => { e.preventDefault(); if (code.length === 5) go(`/${code}`); }}>
              <label>
                Game code
                <input
                  className="code-input" value={code} placeholder="ABCDE" autoCapitalize="characters" autoComplete="off" spellCheck={false}
                  onChange={(e) => setCode(e.target.value.toUpperCase().replace(/[^A-Z]/g, "").slice(0, 5))} enterKeyHint="go"
                />
              </label>
              <button className="primary" disabled={code.length !== 5}>Join game</button>
            </form>
            <div className="choices">
              <button onClick={() => setMode("room")}><b>Start a room</b><span>4 to 12 people, about 15 minutes</span></button>
              <button onClick={() => setMode("tournament")}><b>Run a tournament</b><span>The whole office, up to 300 people</span></button>
            </div>
          </>
        )}
        {mode === "room" && (
          <>
            <h2>Start a room</h2>
            <You label="Create room" busy={busy} onSubmit={(name, avatar) => submit("/api/rooms", { name, avatar })} />
            {back}
          </>
        )}
        {mode === "tournament" && (
          <>
            <h2>Run a tournament</h2>
            <p>Open this on the screen everyone can see. Want to play too? Join from your phone like everybody else.</p>
            <form onSubmit={(e) => { e.preventDefault(); submit("/api/tournaments", { title }); }}>
              <label>
                Event name
                <input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={40} required placeholder="Friday office cup" />
              </label>
              <button className="primary" disabled={busy || !title.trim()}>{busy ? "One moment" : "Create tournament"}</button>
            </form>
            {back}
          </>
        )}
        {error && <p className="form-error" role="alert">{error}</p>}
      </section>
      <HowToPlay />
    </main>
  );
}

interface Peek {
  kind: "room" | "tournament";
  phase: string;
  title: string | null;
}

export function JoinPage({ code, go }: { code: string; go: Go }) {
  const [game, setGame] = useState<Peek | null>(null);
  const [missing, setMissing] = useState("");
  const { error, busy, submit } = useSubmit(go);
  useEffect(() => {
    api<Peek>(`/api/games/${code}`).then(setGame, (e: Error) => setMissing(e.message));
  }, [code]);

  const closed = game?.kind === "tournament" && game.phase !== "lobby";
  return (
    <main className="page centre">
      <section className="sheet">
        <h1>{game?.title ?? `Room ${code}`}</h1>
        {missing ? (
          <p>{missing}</p>
        ) : closed ? (
          <p>This tournament has already started, but you can watch it.</p>
        ) : (
          <You label={game?.kind === "tournament" ? "Join tournament" : "Join room"} busy={busy || !game} onSubmit={(name, avatar) => submit(`/api/games/${code}/join`, { name, avatar })} />
        )}
        {error && <p className="form-error" role="alert">{error}</p>}
        {game && <button className={closed ? "primary" : "quiet"} onClick={() => go(`/${code}/screen`)}>Just watch</button>}
        <button className="quiet" onClick={() => go("/")}>{missing ? "Back to start" : "Use another code"}</button>
      </section>
      <HowToPlay />
    </main>
  );
}
