# Missed the Memo

An office impostor game. Everyone receives the same secret memo, except one person who missed it. Give clues, argue, vote them out. Works for one table of 4 to 12, or as a tournament for up to 300 people. Everyone plays from their own phone's browser, with nothing to install.

![The secret memo, the discussion and the reveal](docs/screens.png)

**Live:** https://imposter-memo.onrender.com (the first visit can take about a minute while the free server wakes up)

**Trying it alone?** Start a room and add three practice bots, or run a tournament and add bots six at a time. Bots follow simple rules with some randomness; no AI model is involved.

## How to play

1. Hold the memo to read your word. The impostor sees only the category.
2. Take turns giving a clue of up to four words.
3. Argue out loud and tap someone to point a finger at them, live on everybody's phone.
4. Vote. If the impostor alone has the most votes they are caught, but can still guess the word to steal points.

The full guide is in the game: **How to play** on the start, join and lobby screens, and the **?** button during a round.

| Result | Points |
|---|---|
| You voted for the impostor | 2 |
| Impostor caught and guesses wrong | 1 extra for each of the others |
| Impostor escapes (including a tied vote) | 3 |
| Impostor caught but guesses the word | 2 |

**Tournament:** the organiser opens it on a shared screen and people scan the QR code. Players are seated at tables of 4 to 8 and move between tables automatically. With up to 4 tables the top two go through; with more, only winners do, so that even 300 people reach the final in three stages. Knocked-out players watch the final live on their phones.

## Choices about the game

- **Why this game.** It needs talking, not gaming skill, so everyone in an office can play. The phone holds the secret and the fun happens in the room.
- **Office words.** Six packs (meetings, pantry, office people and so on), plus your own list of words, such as project names.
- **Memos look the same for every role** and show only while held, so a glance at a neighbour's phone gives nothing away.
- **The impostor rarely goes first, but can.** Speaking first blind is unfair. "The first player is always innocent" would be a free tell.
- **The game never tells the impostor "you can't use the secret word"**, because that error would reveal it.
- **Everyone is impostor once** before anyone repeats, as long as there are enough rounds.
- **No dead time.** Each phase ends as soon as everyone present has acted, and has a timer in case someone doesn't.

## Architecture

```
 phones ── WebSocket ──► FastAPI node 1 ─┐
 phones ── WebSocket ──► FastAPI node 2 ─┼──► Redis   game state · timers · change notices
 screen ── WebSocket ──► FastAPI node n ─┘
```

| Layer | Files | Job |
|---|---|---|
| Rules | `backend/app/game/` | Pure state machines for a room and a tournament. No network, clock or database, so a whole game runs in a unit test in milliseconds. |
| Runtime | `runtime.py` | Load, apply rules, commit, deliver messages between games. Fires timers. |
| Store | `store.py` | One contract, two versions: Redis, or in-memory for development. |
| Fan-out | `hub.py` | Pushes each player their own view of the state. |
| Interface | `frontend/src/` | React. Draws whatever state arrives and holds no rules. |

**Decisions worth asking about**

- **The server decides everything.** Phones send intentions ("vote for Ana") and the server checks turn, phase and seat. Secrets are filtered in one function, `Room.view`, so an impostor's phone never receives the word. A test checks every view at every step of 25 random games.
- **Nodes hold no game state.** Any node can serve any player, so capacity grows by adding nodes, with no sticky sessions. If a node dies, its players reconnect to another and carry on.
- **Compare-and-swap instead of distributed locks.** Every commit carries the version it read. If two nodes collide, the loser reruns the pure rules on fresh state. State, next timer and change notice are written in one Lua script, so they can't disagree.
- **Timers live in Redis** as a sorted set. One node claims each due timer under a 5 second lease, so a crash delays a timer instead of losing it.
- **Tables and tournaments are separate games** that exchange messages through an outbox saved with the state. Delivery is at least once and handlers ignore repeats. Tables therefore spread over nodes, and a slow table affects nobody else.
- **Whole snapshots instead of deltas.** A snapshot is a few kilobytes at most on a phone, and reconnecting, missed messages and slow phones all get the same fix: send the latest one.
- **No accounts.** A signed token in the browser is your seat, so a refresh puts you back in it.
- **One container serves the API and the interface**, so there is one URL, one deploy and no CORS.

**Limits, honestly**

- Game state is temporary, even with Redis: gone six hours after the last move. History or all-time leaderboards would need Postgres.
- The commit script touches a game and the shared timer set together. Redis Cluster would need timers split by shard. One Redis is far from its limit at this size.
- The live demo is one free node using the in-memory store, so a restart or redeploy ends any running game. It also sleeps after 15 idle minutes, and the first visit can then take about a minute. Setting `REDIS_URL` moves state to Redis, and a paid plan allows several nodes. Neither needs a code change.
- Clearing browser data loses your seat. Anyone with the code can join until the game starts; the host can remove them from the lobby.

## Tested

- 56 backend tests, with the server tests run on both stores and on two nodes sharing Redis.
- 200 simulated players over real sockets on two nodes: 40 tables in 3 stages, every player finished, no errors and no leaked words.
- 100 players with one of the two nodes killed mid-game: every player reconnected and finished.
- With 200 players, an action was committed in 2 ms (median) and 20 ms (99th percentile). Clients were on the same machine, so real phones add their network delay.
- On the live Render server, from one distant machine: 30 separate rooms (180 players) at once, and a full 300-player tournament (50, then 8, then 1 table). Every player finished, no votes were lost and no words leaked. Actions were committed in about 0.3 seconds with 200 players and 0.4 with 300. In one 300-player run with 60 more players in other rooms, 40 connections dropped or opened slowly; all of them reconnected and finished.
- Also on the live server: 20 people racing for 11 seats, forged seat tokens, junk messages and floods of messages and new rooms, all handled as intended.
- A full game and a tournament through real Chrome at phone and laptop sizes. Not yet tested on a physical iPhone or Android phone.

## Run it

```bash
# Development, no Redis needed
cd backend && python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements-dev.txt
uvicorn app.main:create_app --factory --reload
cd frontend && npm install && npm run dev      # second terminal, http://localhost:5173

# Two nodes with Redis
TIME_SCALE=0.1 docker compose up --build

# Tests, and the load test against those two nodes
cd backend && python -m pytest
python scripts/simulate.py --players 200 --url http://localhost:8001 --url http://localhost:8002
```

**Deploy:** on [Render](https://render.com), choose New, then Blueprint, and pick this repository. `render.yaml` creates one free web service that keeps state in memory. To survive restarts or run several nodes, create a Render Key Value instance in the same region and set its internal URL as `REDIS_URL` on the service.

| Variable | Meaning |
|---|---|
| `REDIS_URL` | Shared state. Without it, state stays in memory on one node. |
| `SECRET_KEY` | Signs seat tokens. Required with Redis. |
| `TIME_SCALE` | Multiplies the phase, break and bot timers. `0.1` for load tests, normally unset. |
