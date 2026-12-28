import "@fontsource-variable/archivo/wdth.css";
import "@fontsource/courier-prime/latin-700.css";
import { StrictMode, useCallback, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { Home, JoinPage } from "./Home";
import { loadSeat, useGame } from "./net";
import { RoomView } from "./RoomView";
import "./styles.css";
import { TournamentView } from "./TournamentView";
import type { GameState } from "./types";
import { Message, Status, useWakeLock } from "./ui";

function Game({ code, token, go }: { code: string; token: string | null; go: (path: string) => void }) {
  const live = useGame<GameState>(code, token);
  useWakeLock();
  const { state } = live;
  if (live.gone) {
    return (
      <Message title="This game has ended">
        <p>Games are cleared a few hours after the last move.</p>
        <button className="primary" onClick={() => go("/")}>Back to start</button>
      </Message>
    );
  }
  if (!state) return <Message title="Opening the envelope"><p>Connecting to the game.</p></Message>;
  return (
    <>
      <Status live={live} />
      {state.kind === "room"
        ? <RoomView live={{ ...live, state }} watching={!token} go={go} />
        : <TournamentView live={{ ...live, state }} token={token} go={go} />}
    </>
  );
}

function App() {
  // An object, because joining stays on the same path and must still re-read the stored seat.
  const [{ path }, setRoute] = useState({ path: location.pathname });
  useEffect(() => {
    const onPop = () => setRoute({ path: location.pathname });
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);
  const go = useCallback((to: string) => {
    if (to !== location.pathname) history.pushState(null, "", to);
    setRoute({ path: to });
    window.scrollTo(0, 0);
  }, []);

  const [, first = "", second] = path.split("/");
  const code = first.toUpperCase();
  if (!code) return <Home go={go} />;
  const watching = second === "screen";
  const seat = watching ? null : loadSeat(code);
  if (!seat && !watching) return <JoinPage key={code} code={code} go={go} />;
  return <Game key={path} code={code} token={seat?.token ?? null} go={go} />;
}

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
