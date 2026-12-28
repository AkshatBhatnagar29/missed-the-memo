// Mirrors Room.view() and Tournament.view() on the server.

export interface Person {
  id: string;
  name: string;
  avatar: number;
  bot: boolean;
  present: boolean;
}

export interface Player extends Person {
  score: number;
  playing: boolean;
}

export type RoomPhase =
  | "lobby" | "gathering" | "briefing" | "clues" | "discussion" | "voting" | "guess" | "reveal" | "finished";

export interface Round {
  category: string;
  order: string[];
  laps: number;
  current: string | null;
  clues: { player_id: string; text: string | null }[];
  ready: string[];
  points: Record<string, string>;
  voted: string[];
  my_vote: string | null;
  role: "crew" | "impostor" | null;
  word: string | null;
  impostor_id: string | null;
  votes: Record<string, string> | null;
  options: string[] | null;
  guess: string | null;
  outcome: "escaped" | "comeback" | "caught" | null;
  deltas: Record<string, number>;
}

export interface RoomState {
  kind: "room";
  code: string;
  phase: RoomPhase;
  you: string | null;
  host_id: string | null;
  tournament: string | null;
  label: string | null;
  ends_in: number | null;
  round_no: number;
  settings: { rounds: number; pack: string; packs: string[]; custom_count: number; custom_words: string[] };
  players: Player[];
  standings: string[];
  round: Round | null;
}

export interface TableCard {
  code: string;
  label: string;
  round_no: number;
  done: boolean;
  advancing: string[];
  players: (Person & { score: number })[];
}

export interface TournamentState {
  kind: "tournament";
  code: string;
  title: string;
  phase: "lobby" | "stage" | "break" | "finished";
  stage: number;
  is_final: boolean;
  rounds: number;
  pack: string;
  packs: string[];
  you: string | null;
  organiser: boolean;
  ends_in: number | null;
  joined: number;
  present: number;
  entered: number;
  advance: number | null;
  me: { name: string; avatar: number; out: boolean; table: string | null } | null;
  final_table: string | null;
  tables: TableCard[];
  people?: Person[];
}

export type GameState = RoomState | TournamentState;

export type Command =
  | { type: "start" | "next" | "again" | "leave" }
  | { type: "ready"; phase: RoomPhase }
  | { type: "settings"; rounds: number; pack: string; custom_words?: string[] }
  | { type: "add_bot"; count?: number }
  | { type: "kick" | "point" | "vote"; target: string }
  | { type: "clue"; text: string }
  | { type: "guess"; word: string };
