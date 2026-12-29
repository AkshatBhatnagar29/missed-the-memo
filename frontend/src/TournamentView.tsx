import type { Go } from "./Home";
import { dropSeat, type Live, useGame } from "./net";
import { PackSelect, RoomView, Standings, Stepper } from "./RoomView";
import type { RoomState, TournamentState } from "./types";
import { Confetti, Face, HowToPlay, Invite, Message, Mute, Name, Status, Timer, useDraft, useOnChange } from "./ui";
import { play } from "./sound";

type LiveEvent = Omit<Live<TournamentState>, "state"> & { state: TournamentState };

export function TournamentView({ live, token, go }: { live: LiveEvent; token: string | null; go: Go }) {
  return live.state.me ? <Phone live={live} token={token} go={go} /> : <BigScreen live={live} go={go} kicked={!!token && !live.state.organiser} />;
}

/** One table, on its own socket. Tables are separate games, so they can live on any server. */
function TableSocket({ code, token, go, note }: { code: string; token: string | null; go: Go; note?: string }) {
  const live = useGame<RoomState>(code, token);
  if (!live.state) return <Message title="Finding your table" />;
  const watching = !token || !live.state.you;
  return (
    <>
      <Status live={live} />
      <RoomView live={{ ...live, state: live.state }} watching={watching} go={go} footer={note ? <p className="note">{note}</p> : undefined} />
    </>
  );
}

// ------------------------------------------------------------------- phone

function Phone({ live, token, go }: { live: LiveEvent; token: string | null; go: Go }) {
  const { state, send } = live;
  const me = state.me!;
  useOnChange(state.phase, (now) => {
    if (now === "break") play(me.out ? "lose" : "win", 150);
  });

  if (state.phase === "lobby") {
    return (
      <Message title={`You're in, ${me.name}`}>
        <Face avatar={me.avatar} size={96} />
        <p>{state.title} starts when the organiser says so. {state.joined} {state.joined === 1 ? "person has" : "people have"} joined.</p>
        <p>Keep this page open. It takes you to your table by itself.</p>
        <HowToPlay />
        <button className="quiet" onClick={() => { send({ type: "leave" }); dropSeat(state.code); go("/"); }}>Leave tournament</button>
      </Message>
    );
  }
  if (state.phase === "stage" && me.table && !me.out) {
    return <TableSocket key={me.table} code={me.table} token={token} go={go} note={state.is_final ? undefined : "Your table's result counts when every table is done."} />;
  }
  if (state.phase === "stage" && state.final_table) {
    return <TableSocket key={state.final_table} code={state.final_table} token={null} go={go} note="You're watching the final." />;
  }
  if (state.phase === "finished") return <Podium state={state} you={state.you} />;

  const table = state.tables.find((t) => t.code === me.table);
  const place = (table?.players.findIndex((p) => p.id === state.you) ?? -1) + 1;
  return (
    <main className="page">
      <header className="bar"><span>{state.title}</span><Mute /></header>
      <h1 className="phase-title">{me.out ? "You're out" : "You're through"}</h1>
      {!me.out && <Confetti />}
      <p className="note">
        {me.out
          ? place > 0 ? `You finished in place ${place} of ${table!.players.length}, on points and then correct votes. Stay on this page to watch the final live.` : "Stay on this page to watch the final live."
          : <>Next table opens in <Timer endsAt={live.endsAt} /> seconds, or sooner.</>}
      </p>
      {table && <Standings rows={table.players} you={state.you} advancing={table.advancing} />}
    </main>
  );
}

function Podium({ state, you }: { state: TournamentState; you: string | null }) {
  const rows = state.tables[0]?.players ?? [];
  return (
    <main className="page">
      <Confetti />
      <header className="bar"><span>{state.title}</span><Mute /></header>
      <h1 className="phase-title">{rows[0]?.id === you && you ? "You are the champion" : `${rows[0]?.name} is the champion`}</h1>
      <Standings rows={rows} you={you} />
      <p className="note">{state.entered} players took part. Level scores are split by correct votes, then by a draw.</p>
    </main>
  );
}

// ------------------------------------------------------------------- shared screen

function BigScreen({ live, go, kicked }: { live: LiveEvent; go: Go; kicked: boolean }) {
  const { state, send, endsAt } = live;
  const [draft, edit] = useDraft({ rounds: state.rounds, pack: state.pack });
  const save = (change: Partial<typeof draft>) => send({ type: "settings", ...edit(change) });
  useOnChange(state.joined, (now, before) => now > before && play("key"));
  useOnChange(state.phase, (now) => play(now === "finished" ? "win" : "phase"));

  if (state.phase === "lobby") {
    if (kicked) {
      return (
        <Message title="You're not in this tournament">
          <button className="primary" onClick={() => { dropSeat(state.code); go("/"); }}>Back to start</button>
        </Message>
      );
    }
    return (
      <main className="page wide">
        <header className="bar"><span>{state.title}</span><Mute /></header>
        <div className="split">
          <section className="sheet">
            <Invite code={state.code} big />
            {state.organiser && (
              <div className="settings">
                <Stepper label="Rounds per table" value={draft.rounds} onChange={(rounds) => save({ rounds })} />
                <PackSelect packs={state.packs} value={draft.pack} onChange={(pack) => save({ pack })} />
                <button className="quiet" onClick={() => send({ type: "add_bot", count: 6 })}>Add 6 practice bots</button>
              </div>
            )}
          </section>
          <section>
            <h1 className="phase-title">{state.joined} joined</h1>
            <ul className="faces on-dark">
              {state.people?.map((p) => (
                <li key={p.id}>
                  <Face avatar={p.avatar} size={52} away={!p.present} />
                  <Name person={p} />
                  {state.organiser && <button className="remove" aria-label={`Remove ${p.name}`} onClick={() => send({ type: "kick", target: p.id })}>×</button>}
                </li>
              ))}
            </ul>
            <p className="note">Tables of 4 to 8. The best from each table meet at one final table.</p>
            <HowToPlay />
          </section>
        </div>
        {state.organiser && (
          <div className="dock">
            <button className="primary" disabled={state.present < 4} onClick={() => send({ type: "start" })}>
              {state.present < 4 ? `Waiting for ${4 - state.present} more` : `Start with ${state.present} players`}
            </button>
          </div>
        )}
      </main>
    );
  }
  if (state.phase === "stage" && state.final_table) {
    return <TableSocket key={state.final_table} code={state.final_table} token={null} go={go} note={`${state.title}, live from the final table.`} />;
  }
  if (state.phase === "finished") return <Podium state={state} you={null} />;

  const done = state.tables.filter((t) => t.done).length;
  const through = state.tables.reduce((n, t) => n + t.advancing.length, 0);
  return (
    <main className="page wide">
      <header className="bar"><span>{state.title}<small>Stage {state.stage}</small></span>{state.phase === "break" && <Timer endsAt={endsAt} />}<Mute /></header>
      <h1 className="phase-title">{state.phase === "break" ? `${through} go through` : `${done} of ${state.tables.length} tables done`}</h1>
      <p className="note">{state.advance === 1 ? "The winner of each table goes through." : "The top two at each table go through."}</p>
      <div className="tables">
        {state.tables.map((t) => (
          <section key={t.code} className={t.done ? "table-card done" : "table-card"}>
            <h2>{t.label}<small>{t.done ? "Done" : t.round_no ? `Round ${t.round_no} of ${state.rounds}` : "Sitting down"}</small></h2>
            <Standings rows={t.players} advancing={t.advancing} />
          </section>
        ))}
      </div>
      {state.phase === "break" && state.organiser && (
        <div className="dock"><button className="primary" onClick={() => send({ type: "next" })}>{through <= 8 ? "Start the final" : "Start the next stage"}</button></div>
      )}
    </main>
  );
}
