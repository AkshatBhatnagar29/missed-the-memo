import { useCallback, useEffect, useRef, useState } from "react";
import type { Command, GameState } from "./types";

export interface Seat {
  code: string;
  kind: "room" | "tournament";
  player_id: string;
  token: string;
}

const seatKey = (code: string) => `memo:seat:${code}`;

export function saveSeat(seat: Seat) {
  try {
    localStorage.setItem(seatKey(seat.code), JSON.stringify(seat));
  } catch {
    // Private browsing: the seat lasts until the tab closes.
  }
}

export function loadSeat(code: string): Seat | null {
  try {
    return JSON.parse(localStorage.getItem(seatKey(code)) ?? "null");
  } catch {
    return null;
  }
}

export function dropSeat(code: string) {
  try {
    localStorage.removeItem(seatKey(code));
  } catch {
    // Nothing stored, nothing to remove.
  }
}

export async function api<T>(path: string, body?: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, {
      method: body ? "POST" : "GET",
      headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new Error("Can't reach the game server. Check your connection and try again.");
  }
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    throw new Error(typeof data?.detail === "string" ? data.detail : "That didn't work. Check what you typed and try again.");
  }
  return data as T;
}

export interface Live<S extends GameState> {
  state: S | null;
  /** performance.now() time at which the current phase ends. */
  endsAt: number | null;
  online: boolean;
  gone: boolean;
  error: { text: string; n: number } | null;
  send: (cmd: Command) => void;
}

const PING_MS = 20_000;
const PONG_MS = 8_000;

/** Follows one game. Reconnects by itself; the first message back is always the full current state. */
export function useGame<S extends GameState>(code: string, token: string | null): Live<S> {
  const [view, setView] = useState<{ state: S; endsAt: number | null } | null>(null);
  const [online, setOnline] = useState(false);
  const [gone, setGone] = useState(false);
  const [error, setError] = useState<Live<S>["error"]>(null);
  const socket = useRef<WebSocket | null>(null);
  const lastSent = useRef({ text: "", at: 0 });

  const fail = useCallback((text: string) => setError((e) => ({ text, n: (e?.n ?? 0) + 1 })), []);

  useEffect(() => {
    let closed = false;
    let tries = 0;
    let version = 0;
    let retry: number | undefined;
    let pongTimer: number | undefined;

    const connect = () => {
      window.clearTimeout(retry);
      const scheme = location.protocol === "https:" ? "wss" : "ws";
      const ws = new WebSocket(`${scheme}://${location.host}/ws/${code}`);
      socket.current = ws;
      ws.onopen = () => ws.send(JSON.stringify({ type: "hello", token }));
      ws.onmessage = (event) => {
        const msg = JSON.parse(event.data);
        if (msg.type === "state") {
          tries = 0;
          setOnline(true);
          if (msg.v < version) return;
          version = msg.v;
          const { ends_in } = msg.state;
          setView({ state: msg.state, endsAt: ends_in === null ? null : performance.now() + ends_in });
        } else if (msg.type === "pong") {
          window.clearTimeout(pongTimer);
        } else if (msg.type === "error") {
          fail(msg.message);
        } else if (msg.type === "gone") {
          closed = true;
          setGone(true);
          ws.close();
        }
      };
      ws.onclose = () => {
        if (socket.current !== ws) return;
        window.clearTimeout(pongTimer);
        setOnline(false);
        if (closed) return;
        // Jitter, so a whole office doesn't reconnect in the same instant after a restart.
        const delay = Math.min(5000, 300 * 2 ** tries++) * (0.5 + Math.random());
        retry = window.setTimeout(connect, delay);
      };
    };

    // A phone that slept can hold a socket that looks open but is dead, so ask.
    const check = () => {
      const ws = socket.current;
      if (closed || !ws) return;
      if (ws.readyState === WebSocket.OPEN) {
        ws.send("ping");
        window.clearTimeout(pongTimer);
        pongTimer = window.setTimeout(() => {
          ws.close();
          ws.onclose?.(new CloseEvent("close"));
        }, PONG_MS);
      } else if (ws.readyState === WebSocket.CLOSED) {
        tries = 0;
        connect();
      }
    };
    const onVisible = () => document.visibilityState === "visible" && check();
    const beat = window.setInterval(check, PING_MS);
    document.addEventListener("visibilitychange", onVisible);
    window.addEventListener("online", check);
    connect();

    return () => {
      closed = true;
      window.clearTimeout(retry);
      window.clearTimeout(pongTimer);
      window.clearInterval(beat);
      document.removeEventListener("visibilitychange", onVisible);
      window.removeEventListener("online", check);
      const ws = socket.current;
      socket.current = null;
      ws?.close();
    };
  }, [code, token, fail]);

  const send = useCallback(
    (cmd: Command) => {
      const ws = socket.current;
      if (ws?.readyState !== WebSocket.OPEN) {
        fail("Reconnecting. Try again in a second.");
        return;
      }
      const text = JSON.stringify(cmd);
      const now = performance.now();
      // A double tap on a slow connection is one action. Adding several bots is not.
      if (cmd.type !== "add_bot" && text === lastSent.current.text && now - lastSent.current.at < 700) return;
      lastSent.current = { text, at: now };
      ws.send(text);
    },
    [fail],
  );

  return { state: view?.state ?? null, endsAt: view?.endsAt ?? null, online, gone, error, send };
}
