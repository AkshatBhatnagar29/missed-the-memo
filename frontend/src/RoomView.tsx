import { type FormEvent, type ReactNode, useEffect, useState } from "react";
import type { Go } from "./Home";
import { dropSeat, type Live } from "./net";
import { play } from "./sound";
import type { Command, Player, RoomState, Round } from "./types";
import { Confetti, Face, HowToPlay, Invite, Message, Mute, Name, Timer, useDraft, useOnChange } from "./ui";

type Send = (cmd: Command) => void;
type LiveRoom = Omit<Live<RoomState>, "state"> & { state: RoomState };

const TITLES: Record<string, string> = {
  briefing: "Read your memo", clues: "Give a clue", discussion: "Who missed the memo?", voting: "Cast your vote",
  guess: "One last chance", reveal: "The truth",
};

export function RoomView({ live, watching, go, footer }: { live: LiveRoom; watching: boolean; go: Go; footer?: ReactNode }) {
  const { state, send, endsAt } = live;
  const { round, phase, you } = state;
  const myTurn = phase === "clues" && round?.current === you && you !== null;

  useOnChange(phase, (now) => {
    window.scrollTo(0, 0);
    if (now === "guess") play("stamp", 80);
    else if (now === "reveal") play("stamp", [60, 40, 60]);
    else if (now === "finished") play("win", 200);
    else if (now !== "clues" || !myTurn) play("phase");
  });
  useOnChange(myTurn, (now) => now && play("turn", [80, 60, 80]));
  useOnChange(round?.clues.length ?? 0, (now, before) => now > before && play("clue"));

  if (!watching && !you) {
    return (
      <Message title="You're not in this room">
        <p>The host may have removed you, or you left.</p>
        <button className="primary" onClick={() => { dropSeat(state.code); go(`/${state.code}`); }}>Join again</button>
      </Message>
    );
  }
  if (phase === "lobby") return <Lobby state={state} send={send} go={go} />;
  if (phase === "gathering") {
    return (
      <Message title={state.label ?? "Your table"}>
        <p>Taking your seats. Sit with these people if you can.</p>
        <Faces players={state.players} you={you} />
      </Message>
    );
  }
  if (phase === "finished" || !round) return <Finished state={state} send={send} go={go} footer={footer} />;

  return (
    <main className={`page table${watching ? " watching" : ""}`}>
      <header className="bar">
        <span>{state.label ?? state.code}<small>{state.round_no > state.settings.rounds ? "Tie-break round" : `Round ${state.round_no} of ${state.settings.rounds}`}</small></span>
        <Timer endsAt={endsAt} urgent={myTurn || phase === "voting"} />
        {/* The key closes the guide when it's time to act, so nobody misses their turn reading. */}
        <HowToPlay key={`${myTurn}${phase}`} icon />
        <Mute />
      </header>
      <h1 key={phase} className="phase-title">{TITLES[phase]}</h1>
      <p className="category">Category: <b>{round.category}</b></p>
      {watching && footer}
      {!round.role && !watching && <p className="note">You join from the next round.</p>}

      {phase === "briefing" ? (
        <Briefing key={state.round_no} state={state} round={round} send={send} />
      ) : (
        <>
          {round.role && phase !== "reveal" && phase !== "guess" && <Peek round={round} />}
          {phase === "guess" && <GuessPanel state={state} round={round} send={send} />}
          {phase === "reveal" && <Reveal state={state} round={round} />}
          <People state={state} round={round} send={send} />
          <Action key={`${phase}${round.clues.length}`} state={state} round={round} send={send} myTurn={myTurn} />
        </>
      )}
    </main>
  );
}

function Faces({ players, you, onRemove }: { players: Player[]; you: string | null; onRemove?: (id: string) => void }) {
  return (
    <ul className="faces">
      {players.map((p) => (
        <li key={p.id}>
          <Face avatar={p.avatar} size={52} away={!p.present} />
          <Name person={p} you={p.id === you} />
          {onRemove && p.id !== you && <button className="remove" aria-label={`Remove ${p.name}`} onClick={() => onRemove(p.id)}>×</button>}
        </li>
      ))}
    </ul>
  );
}

// ------------------------------------------------------------------- lobby

function Lobby({ state, send, go }: { state: RoomState; send: Send; go: Go }) {
  const { players, you, host_id, settings } = state;
  const host = you !== null && you === host_id;
  const hostName = players.find((p) => p.id === host_id)?.name ?? "the host";
  const missing = 4 - players.filter((p) => p.present).length;
  useOnChange(players.length, (now, before) => now > before && play("key"));
  return (
    <main className="page">
      <header className="bar"><span>Room {state.code}</span><Mute /></header>
      <section className="sheet">
        <Invite code={state.code} />
        <h2>{players.length} of 12 here</h2>
        <Faces players={players} you={you} onRemove={host ? (id) => send({ type: "kick", target: id }) : undefined} />
        {host && players.length < 12 && <button className="quiet" onClick={() => send({ type: "add_bot" })}>Add a practice bot</button>}
      </section>
      {host && <SettingsForm settings={settings} send={send} />}
      {!host && <p className="note">{settings.rounds} {settings.rounds === 1 ? "round" : "rounds"}, word pack: {settings.pack}</p>}
      <HowToPlay />
      {you && (
        <button className="quiet on-dark" onClick={() => { send({ type: "leave" }); dropSeat(state.code); go("/"); }}>Leave room</button>
      )}
      <div className="dock">
        {host ? (
          <button className="primary" disabled={missing > 0} onClick={() => send({ type: "start" })}>
            {missing > 0 ? `Waiting for ${missing} more` : "Start game"}
          </button>
        ) : <p>Waiting for {hostName} to start.</p>}
      </div>
    </main>
  );
}

function SettingsForm({ settings, send }: { settings: RoomState["settings"]; send: Send }) {
  const [words, setWords] = useState(settings.custom_words.join("\n"));
  const { rounds, pack, custom_words } = settings;
  const [draft, edit] = useDraft({ rounds, pack, custom_words });
  const custom = draft.pack === "Our office";
  const save = (change: Partial<typeof draft>) => send({ type: "settings", ...edit(change) });
  return (
    <section className="sheet settings">
      <Stepper label="Rounds" value={draft.rounds} onChange={(rounds) => save({ rounds })} />
      <PackSelect packs={settings.packs} value={draft.pack} onChange={(pack) => save({ pack })} />
      {custom && (
        <label>
          Your own words, one per line ({settings.custom_count} saved, at least 8)
          <textarea
            rows={6} value={words} placeholder={"The big meeting room\nThat one project\nFriday lunch"}
            onChange={(e) => setWords(e.target.value)} onBlur={() => save({ custom_words: words.split("\n").map((w) => w.slice(0, 60)).filter(Boolean).slice(0, 60) })}
          />
        </label>
      )}
    </section>
  );
}

export function Stepper({ label, value, onChange }: { label: string; value: number; onChange: (n: number) => void }) {
  return (
    <div className="stepper" role="group" aria-label={label}>
      <span>{label}</span>
      <button aria-label={`Fewer ${label}`} disabled={value <= 1} onClick={() => onChange(value - 1)}>−</button>
      <b>{value}</b>
      <button aria-label={`More ${label}`} disabled={value >= 8} onClick={() => onChange(value + 1)}>+</button>
    </div>
  );
}

export function PackSelect({ packs, value, onChange }: { packs: string[]; value: string; onChange: (p: string) => void }) {
  return (
    <label>
      Word pack
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        {packs.map((p) => <option key={p}>{p}</option>)}
      </select>
    </label>
  );
}

// ------------------------------------------------------------------- memo

function Memo({ round, open }: { round: Round; open: boolean }) {
  const crew = round.role === "crew";
  // Same size and colour for every role, so a glance at a neighbour's phone tells you nothing.
  return (
    <div className={open ? "memo open" : "memo"}>
      {open ? (
        <>
          <span className="memo-head">Memo</span>
          <p className="memo-word">{crew ? round.word : "You missed it"}</p>
          <p>{crew ? "Everyone has this word except one person. Hint at it, don't say it." : `You're the impostor. All you know is "${round.category}". Blend in.`}</p>
        </>
      ) : (
        <>
          <span className="memo-head">Confidential</span>
          <p className="memo-word">Hold to read</p>
          <p>Keep your screen to yourself.</p>
        </>
      )}
    </div>
  );
}

function useHold(onOpen?: () => void) {
  const [open, setOpen] = useState(false);
  const show = () => { if (!open) { setOpen(true); play("key"); onOpen?.(); } };
  const hide = () => setOpen(false);
  return {
    open,
    hold: {
      onPointerDown: show, onPointerUp: hide, onPointerLeave: hide, onPointerCancel: hide, onBlur: hide,
      onKeyDown: (e: React.KeyboardEvent) => (e.key === " " || e.key === "Enter") && show(),
      onKeyUp: hide,
      onContextMenu: (e: React.MouseEvent) => e.preventDefault(),
    },
  };
}

function Briefing({ state, round, send }: { state: RoomState; round: Round; send: Send }) {
  const [seen, setSeen] = useState(false);
  const { open, hold } = useHold(() => setSeen(true));
  const ready = state.you !== null && round.ready.includes(state.you);
  if (!round.role) return <section className="sheet"><p>Everyone is reading their memo.</p><Faces players={state.players.filter((p) => p.playing)} you={state.you} /></section>;
  return (
    <>
      <button className="memo-button" {...hold} aria-label={open ? undefined : "Hold to read your memo"}><Memo round={round} open={open} /></button>
      <div className="dock">
        <button className="primary" disabled={!seen || ready} onClick={() => send({ type: "ready", phase: "briefing" })}>
          {ready ? "Waiting for the others" : seen ? "Got it" : "Hold the memo to read it"}
        </button>
      </div>
    </>
  );
}

function Peek({ round }: { round: Round }) {
  const { open, hold } = useHold();
  return (
    <button className={open ? "peek open" : "peek"} {...hold}>
      {open ? (round.role === "crew" ? round.word : "You're the impostor") : "Hold to see your memo again"}
    </button>
  );
}

// ------------------------------------------------------------------- table

function People({ state, round, send }: { state: RoomState; round: Round; send: Send }) {
  const { phase, you } = state;
  const byId = new Map(state.players.map((p) => [p.id, p]));
  const mine = you ? (phase === "voting" ? round.my_vote : phase === "discussion" ? round.points[you] : null) : null;
  const canPick = round.role !== null && (phase === "discussion" || phase === "voting");
  // Fingers in discussion, real votes once they are public.
  const arrows = phase === "discussion" ? round.points : round.votes ?? {};
  return (
    <ul className="people">
      {round.order.map((id) => {
        const p = byId.get(id);
        if (!p) return null;
        const clues = round.clues.filter((c) => c.player_id === id);
        const from = Object.entries(arrows).filter(([, target]) => target === id).map(([voter]) => byId.get(voter));
        const body = (
          <>
            <Face avatar={p.avatar} away={!p.present} />
            <span className="who">
              <Name person={p} you={id === you} />
              <span className="clues">
                {clues.map((c, i) => c.text ? <q key={i}>{c.text}</q> : <em key={i}>said nothing</em>)}
                {round.current === id && <span className="dots" aria-label="thinking"><i /><i /><i /></span>}
              </span>
            </span>
            {from.length > 0 && (
              <span className="from" aria-label={`Picked by ${from.map((f) => f?.name).join(", ")}`}>
                {from.map((f) => f && <Face key={f.id} avatar={f.avatar} size={24} />)}
              </span>
            )}
            {phase === "voting" && round.voted.includes(id) && <span className="tag">voted</span>}
            {phase === "discussion" && round.ready.includes(id) && <span className="tag">ready</span>}
            {phase === "reveal" && <span className={round.deltas[id] ? "delta" : "delta zero"}>+{round.deltas[id] ?? 0}</span>}
          </>
        );
        const cls = ["person", round.current === id && "current", mine === id && "picked", round.impostor_id === id && "impostor"].filter(Boolean).join(" ");
        return (
          <li key={id}>
            {canPick && id !== you ? (
              <button className={cls} aria-pressed={mine === id} onClick={() => { play("key"); send({ type: phase === "voting" ? "vote" : "point", target: id }); }}>{body}</button>
            ) : <div className={cls}>{body}</div>}
          </li>
        );
      })}
    </ul>
  );
}

function Action({ state, round, send, myTurn }: { state: RoomState; round: Round; send: Send; myTurn: boolean }) {
  const { phase, you } = state;
  const [text, setText] = useState("");
  const ready = you !== null && round.ready.includes(you);
  const people = state.players.filter((p) => p.playing && !p.bot && p.present);
  const count = `${people.filter((p) => round.ready.includes(p.id)).length} of ${people.length}`;

  if (phase === "clues") {
    const name = state.players.find((p) => p.id === round.current)?.name;
    if (!myTurn) return <div className="dock"><p>{name} is writing a clue.</p></div>;
    const submit = (e: FormEvent) => { e.preventDefault(); if (text.trim()) send({ type: "clue", text }); };
    return (
      <form className="dock clue-form" onSubmit={submit}>
        <label htmlFor="clue">Your turn. Up to four words.</label>
        <div>
          <input id="clue" autoFocus value={text} maxLength={32} autoComplete="off" enterKeyHint="send" onChange={(e) => setText(e.target.value)} />
          <button className="primary" disabled={!text.trim()}>Send</button>
        </div>
      </form>
    );
  }
  if (!round.role) return null;
  if (phase === "voting") {
    return <div className="dock"><p>{round.my_vote ? `Vote in. ${round.voted.length} of ${round.order.length} voted. Tap to change it.` : "Tap whoever you think is bluffing."}</p></div>;
  }
  if (phase === "discussion" || phase === "reveal") {
    const last = state.round_no >= state.settings.rounds;
    const label = phase === "discussion" ? "Ready to vote" : last ? "See the results" : "Next round";
    return (
      <div className="dock">
        {phase === "discussion" && <p>Argue out loud. Tap someone to point at them.</p>}
        <button className="primary" disabled={ready} onClick={() => send({ type: "ready", phase })}>{ready ? `${count} ready` : label}</button>
      </div>
    );
  }
  return null;
}

function GuessPanel({ state, round, send }: { state: RoomState; round: Round; send: Send }) {
  const name = state.players.find((p) => p.id === round.impostor_id)?.name;
  if (!round.options) {
    return <section className="sheet verdict"><h2>{name} missed the memo</h2><p>Caught. If they can work out the word now, they still steal 2 points.</p></section>;
  }
  return (
    <section className="sheet verdict">
      <h2>They caught you</h2>
      <p>Pick the word on everyone else's memo to steal 2 points.</p>
      <div className="options">{round.options.map((w) => <button key={w} onClick={() => send({ type: "guess", word: w })}>{w}</button>)}</div>
    </section>
  );
}

function Reveal({ state, round }: { state: RoomState; round: Round }) {
  const name = state.players.find((p) => p.id === round.impostor_id)?.name ?? "They";
  const me = round.role === "impostor";
  const line = {
    escaped: me ? "You got away with it." : `${name} got away with it.`,
    comeback: `Caught, but ${me ? "you" : name} guessed the word anyway.`,
    caught: `Caught${round.guess ? `, and "${round.guess}" was the wrong guess` : " with no idea what the word was"}.`,
  }[round.outcome ?? "escaped"];
  return (
    <section className="sheet verdict">
      <p>The word was</p>
      <p className="memo-word">{round.word}</p>
      <h2>{me ? "You" : name} missed the memo</h2>
      <p>{line}</p>
      <span className={`stamp ${round.outcome}`} aria-hidden="true">{round.outcome === "escaped" ? "Escaped" : round.outcome === "comeback" ? "Comeback" : "Busted"}</span>
    </section>
  );
}

// ------------------------------------------------------------------- end

function Finished({ state, send, go, footer }: { state: RoomState; send: Send; go: Go; footer?: ReactNode }) {
  const byId = new Map(state.players.map((p) => [p.id, p]));
  const ranked = state.standings.map((id) => byId.get(id)).filter((p): p is Player => !!p);
  const winner = ranked[0];
  const won = winner?.id === state.you;
  const tied = !state.tournament && ranked.length > 1 && ranked[1]?.score === winner?.score;
  const hostName = state.players.find((p) => p.id === state.host_id)?.name;
  const [party, setParty] = useState(true);
  useEffect(() => {
    const id = window.setTimeout(() => setParty(false), 6000);
    return () => window.clearTimeout(id);
  }, []);
  return (
    <main className="page">
      {party && <Confetti />}
      <header className="bar"><span>{state.label ?? `Room ${state.code}`}</span><Mute /></header>
      <h1 className="phase-title">{tied ? "It's a tie" : won ? "You win" : winner ? `${winner.name} wins` : "Nobody showed up"}</h1>
      <Standings rows={ranked} you={state.you} />
      {footer}
      {!state.tournament && (
        <div className="dock">
          {state.you !== null && state.you === state.host_id
            ? <button className="primary" onClick={() => send({ type: "again" })}>Play again</button>
            : <p>{state.you ? `${hostName ?? "The host"} can start another game.` : "That's the game."}</p>}
          <button className="quiet on-dark" onClick={() => go("/")}>Back to start</button>
        </div>
      )}
    </main>
  );
}

export function Standings({ rows, you, advancing = [] }: { rows: (Player | (Omit<Player, "playing">))[]; you?: string | null; advancing?: string[] }) {
  return (
    <ol className="standings">
      {rows.map((p) => (
        <li key={p.id} className={[p.id === you && "me", advancing.includes(p.id) && "through"].filter(Boolean).join(" ")}>
          <span className="rank">{rows.findIndex((r) => r.score === p.score) + 1}</span>
          <Face avatar={p.avatar} size={32} away={!p.present} />
          <Name person={p} you={p.id === you} />
          {advancing.includes(p.id) && <span className="tag">through</span>}
          <b>{p.score}</b>
        </li>
      ))}
    </ol>
  );
}
