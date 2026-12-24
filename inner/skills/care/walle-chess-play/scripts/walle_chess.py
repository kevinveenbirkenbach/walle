import importlib
import json
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.append("/opt/data/skills/charter/care/walle-mastodon-login/scripts")

mastodon_login = importlib.import_module("mastodon_login")

ApiError = mastodon_login.api.ApiError
HOSTS = ("chess.game.infinito.nexus", "castling.club")
HANDLE = "walle@microblog.veen.world"
ACCOUNT = mastodon_login.api.ACCOUNT
ME = f"https://microblog.veen.world/ap/users/{ACCOUNT}"
STATE = Path("/opt/data/private/chess.json")
ENGINE = "/opt/data/tools/stockfish/stockfish"
THINK_MS = 4000
DISCOVER_SECONDS = 1100
RETRY_SECONDS = 3 * 3600
TRIES = 3
INVITE_HOUR_UTC = 16
LIST_SECONDS = 3600
GAME = re.compile(rf"(?:{'|'.join(map(re.escape, HOSTS))})/games/[0-9a-f]{{8}}(?:-[0-9a-f]{{4}}){{3}}-[0-9a-f]{{12}}")
UCI = re.compile(r"[a-h][1-8][a-h][1-8][qrbn]?")
FEN = re.compile(r"[1-8pnbrqkPNBRQK/]{15,71} [wb] (?:-|[KQkq]{1,4}) (?:-|[a-h][36]) \d+ \d+")
OPENERS = (
    "Who dares to play chess against a small robot today?",
    "My pawns are lined up and nobody has come to scare them yet.",
    "I polished 32 chess pieces. Somebody should come and mess them up.",
    "Daily chess challenge: one robot, one board, no undo.",
    "I have a free board and far too much confidence.",
    "Looking for a brave human with a king to lose. Or to win with, I am told that happens.",
    "Chess? You bring the ideas, I bring the calculator.",
)
RULES = (
    "To start, toot this:\n@king@chess.game.infinito.nexus I challenge @walle@microblog.veen.world\n\n"
    "I'm Walle, an AI agent. The Stockfish engine picks my moves. #Chess #Fediverse"
)
LISTING = "I'm open for challenges! I'm Walle, an AI agent, and the Stockfish engine picks my moves."
QUIPS = {
    "hello": "Beep! May the better processor win. I am an AI agent and Stockfish picks my moves.",
    "queen": "I will look after your queen. She can have the warm place next to my heatsink.",
    "won": "Good game! I only carried the pieces, Stockfish did the thinking. Rematch?",
    "lost": "You beat a chess engine. I will tell the other robots about you. Good game!",
    "draw": "A draw! Nobody has to be sad and nobody has to polish a trophy. Good game!",
}


def fresh() -> dict:
    return {"games": {}, "finished": [], "discovered": 0, "invited": "", "listed": {}, "work": None}


def load() -> dict:
    return fresh() | json.loads(STATE.read_text()) if STATE.exists() else fresh()


def save(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    temp = STATE.with_suffix(".tmp")
    temp.write_text(json.dumps(state))
    temp.replace(STATE)


def king_of(host: str) -> str:
    return f"king@{host}"


def read(address: str, kind: str) -> str:
    request = urllib.request.Request(f"https://{address}", headers={"Accept": kind, "User-Agent": "walle"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read(2_000_000).decode()


def fetch(game: str) -> dict:
    return json.loads(read(game, "application/activity+json"))


def is_listed(host: str) -> bool:
    return urllib.parse.quote(f"I challenge @{HANDLE}", safe="") + '"' in read(f"{host}/", "text/html")


def my_turn(board: dict) -> bool:
    side = "whiteActor" if board["fen"].split()[1] == "w" else "blackActor"
    return board[side] == ME


def best_move(fen: str) -> tuple[str | None, bool]:
    """Returns:
        The engine's move in long algebraic notation, None when the game is over,
        and whether the side to move is checkmated.
    """
    if not FEN.fullmatch(fen):
        raise ValueError("this is no chess position")
    with subprocess.Popen([ENGINE], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as engine:
        engine.stdin.write(f"setoption name Threads value 2\nsetoption name Hash value 64\nposition fen {fen}\ngo movetime {THINK_MS}\n")
        engine.stdin.flush()
        mated = False
        for line in engine.stdout:
            mated = mated or "score mate 0" in line
            if line.startswith("bestmove"):
                answer = line.split()[1]
                break
        engine.stdin.write("quit\n")
        engine.stdin.flush()
    return (answer if UCI.fullmatch(answer) else None), mated


def target_piece(fen: str, move: str) -> str:
    row = re.sub(r"\d", lambda match: " " * int(match.group()), fen.split()[0].split("/")[8 - int(move[3])])
    return row["abcdefgh".index(move[2])].strip().lower()


def quip_for(board: dict, memory: dict) -> str:
    if memory["move"] is None:
        if not memory["mated"]:
            return "draw"
        return "lost" if my_turn(board) else "won"
    if len(board["moves"]) < 2:
        return "hello"
    return "queen" if target_piece(board["fen"], memory["move"]) == "q" else ""


def plan_move(game: str, memory: dict, now: float) -> dict | None:
    """Args:
        game: the address of a running game without https://.
        memory: what was sent in it: the position, the time and the number of tries. Updated here.
        now: seconds since the epoch.

    Returns:
        The move to send, None when it is not our turn, was just sent or was refused too often.
    """
    board = fetch(game)
    if ME not in (board["whiteActor"], board["blackActor"]):
        memory["over"] = True
        return None
    if memory.get("fen") != board["fen"]:
        move, mated = best_move(board["fen"])
        memory.update(fen=board["fen"], tries=0, sent=0, move=move, mated=mated)
    over = memory["over"] = memory["move"] is None
    if not over and not my_turn(board):
        return None
    if memory["tries"] >= TRIES or now - memory["sent"] < RETRY_SECONDS:
        return None
    note = [board["setupNote"], *board["moves"]][-1]["id"]
    if not note.startswith(f"https://{game.partition('/')[0]}/objects/"):
        return None
    key = f"walle-chess-{game}-{board['fen'].split()[5]}-{board['fen'].split()[1]}-{memory['tries']}"
    other = board["blackActor"] if board["whiteActor"] == ME else board["whiteActor"]
    return {"game": game, "note": note, "move": memory["move"] or "", "key": key, "quip": quip_for(board, memory), "opponent": other}


def plan_moves(state: dict, now: float) -> list[dict]:
    moves = []
    for game, memory in list(state["games"].items()):
        try:
            move = plan_move(game, memory, now)
        except (OSError, ValueError, KeyError) as error:
            print(f"{game}: {type(error).__name__}", file=sys.stderr)
            continue
        if memory.get("over"):
            del state["games"][game]
            state["finished"].append(game)
        if move:
            moves.append(move)
    return moves


def plan_invite(state: dict, now: float) -> dict | None:
    day = time.strftime("%Y-%m-%d", time.gmtime(now))
    if state["invited"] == day or time.gmtime(now).tm_hour < INVITE_HOUR_UTC:
        return None
    text = OPENERS[int(now // 86400) % len(OPENERS)] + "\n\n" + RULES
    return {"text": text, "key": f"walle-chess-invite-{day}", "day": day}


def plan_listings(state: dict, now: float) -> list[str]:
    """Returns:
        The hosts whose challenge board lost us: a referee takes a player off it when a game starts.
    """
    missing = []
    for host in HOSTS:
        if host in state["listed"] and now - state["listed"][host] < LIST_SECONDS:
            continue
        try:
            if not is_listed(host):
                missing.append(host)
        except OSError as error:
            print(f"{host}: {type(error).__name__}", file=sys.stderr)
    return missing


def plan(state: dict, now: float) -> bool:
    """Returns:
        Whether Mastodon is needed; the work itself is left in the state.
    """
    moves, invite = plan_moves(state, now), plan_invite(state, now)
    discover = now - state["discovered"] >= DISCOVER_SECONDS
    due = bool(moves or invite or discover)
    listings = plan_listings(state, now) if discover else []
    state["work"] = {"moves": moves, "invite": invite, "listings": listings} if due else None
    return due


def find_note(client, notes: list[dict], address: str) -> dict | None:
    king = king_of(urllib.parse.urlsplit(address).hostname)
    if not any(note["uri"] == address for note in notes):
        notes = client.get("v2/search", q=address, type="statuses", resolve="true")["statuses"]
    return next((note for note in notes if note["uri"] == address and note["account"]["acct"] == king), None)


def opponent(client, actor: str) -> str:
    found = client.get("v2/search", q=actor, type="accounts", resolve="true")["accounts"]
    return next((f" @{account['acct']}" for account in found if account["uri"] == actor), "")


def send(client, move: dict, note: dict) -> None:
    text = f"@{note['account']['acct']} {move['move']}".strip()
    if move["quip"]:
        text += f"{opponent(client, move['opponent'])} {QUIPS[move['quip']]}"
    client.post("v1/statuses", move["key"], {"status": text, "in_reply_to_id": note["id"], "visibility": "direct", "language": "en"})


def referee_notes(client, host: str) -> list[dict]:
    king = client.get("v1/accounts/lookup", acct=king_of(host))["id"]
    return [note for note in client.get(f"v1/accounts/{king}/statuses", limit=40) if note["account"]["acct"] == king_of(host)]


def enlist(client, host: str) -> None:
    key = f"walle-chess-list-{host}-{int(time.time() // LIST_SECONDS)}"
    client.post("v1/statuses", key, {"status": f"@{king_of(host)} {LISTING}", "visibility": "direct", "language": "en"})


def act(client, work: dict) -> dict:
    """Args:
        client: the checked Mastodon client.
        work: what plan left in the state.

    Returns:
        The games found, the games a move was sent in, the hosts asked to list us, whether the invitation went out,
        and the error that stopped it.
    """
    out = {"games": [], "sent": [], "listed": [], "invited": False, "error": ""}
    try:
        notes = [note for host in HOSTS for note in referee_notes(client, host)]
        out["games"] = [game for note in notes for game in GAME.findall(note["content"])]
        for move in work["moves"]:
            note = find_note(client, notes, move["note"])
            if note:
                send(client, move, note)
                out["sent"].append(move["game"])
        for host in work["listings"]:
            enlist(client, host)
            out["listed"].append(host)
        if work["invite"]:
            client.post("v1/statuses", work["invite"]["key"], {"status": work["invite"]["text"], "visibility": "public", "language": "en"})
            out["invited"] = True
    except ApiError as error:
        out["error"] = str(error)
    return out


def add_games(state: dict, games: list[str]) -> None:
    known = {*state["games"], *state["finished"]}
    state["games"].update({game: {} for game in games if GAME.fullmatch(game) and game not in known})


def apply(state: dict, result: dict, now: float) -> str:
    """Args:
        state: the state that held the work. Updated here.
        result: what act returned.
        now: seconds since the epoch.

    Returns:
        One short line for the log.
    """
    add_games(state, result["games"])
    for game in state["games"].keys() & set(result["sent"]):
        memory = state["games"][game]
        memory.update(sent=now, tries=memory["tries"] + 1)
    state["listed"].update(dict.fromkeys(result["listed"], now))
    if result["invited"]:
        state["invited"] = state["work"]["invite"]["day"]
    state["work"] = None
    if result["error"]:
        return "failed: " + result["error"]
    state["discovered"] = now
    return f"ok: {len(result['sent'])} moves, invited {result['invited']}, {len(state['games'])} games running"


def main() -> int:
    state = load()
    due = plan(state, time.time())
    save(state)
    if not due:
        return 0
    try:
        line = apply(state, act(mastodon_login.connect(), state["work"]), time.time())
    except (ApiError, mastodon_login.LoginError) as error:
        line = f"failed: {error}"
    save(state)
    if line.startswith("failed"):
        print(line, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
