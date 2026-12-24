import json
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

SERVER = "https://chess.game.infinito.nexus"
KING = "king@chess.game.infinito.nexus"
ACCOUNT = "117799485158936521"
ME = f"https://microblog.veen.world/ap/users/{ACCOUNT}"
STATE = Path("/opt/data/private/chess.json")
ENGINE = "/opt/data/tools/stockfish/stockfish"
THINK_MS = 4000
DISCOVER_SECONDS = 4 * 3600
RETRY_SECONDS = 3 * 3600
TRIES = 3
INVITE_HOUR_UTC = 16
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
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
PAGE = """(async()=>{
if(location.origin!=="https://microblog.veen.world")return JSON.stringify({error:"wrong origin"});
const seed=document.querySelector("#initial-state"),token=seed&&JSON.parse(seed.textContent).meta.access_token;
if(!token)return JSON.stringify({error:"signed out"});
const work=__WORK__,h={Authorization:"Bearer "+token},out={games:[],sent:[],invited:false,error:""};
const call=async(path,options={})=>{const r=await fetch("/api/v1/"+path,{redirect:"error",...options,headers:{...h,...options.headers}});
if(!r.ok)throw new Error(path.split("?")[0].replace(/[0-9]+/g,"ID")+" HTTP "+r.status);return r.json()};
const post=(key,body)=>call("statuses",{method:"POST",headers:{"Content-Type":"application/json","Idempotency-Key":key},body:JSON.stringify(body)});
try{
const me=await call("accounts/verify_credentials");
if(me.id!==work.account)throw new Error("wrong account");
const king=await call("accounts/lookup?acct="+encodeURIComponent(work.king));
const notes=(await call("accounts/"+king.id+"/statuses?limit=40")).filter(s=>s.account.acct===work.king);
out.games=notes.flatMap(s=>[...s.content.matchAll(/\\/games\\/([0-9a-f-]{36})/g)].map(m=>m[1]));
for(const m of work.moves){
let note=notes.find(s=>s.uri===m.note);
if(!note){const r=await fetch("/api/v2/search?resolve=true&type=statuses&q="+encodeURIComponent(m.note),{headers:h,redirect:"error"});
if(r.ok)note=(await r.json()).statuses.find(s=>s.uri===m.note&&s.account.acct===work.king)}
if(!note)continue;
await post(m.key,{status:"@"+work.king+" "+m.move,in_reply_to_id:note.id,visibility:"direct",language:"en"});
out.sent.push(m.game)}
if(work.invite){await post(work.invite.key,{status:work.invite.text,visibility:"public",language:"en"});out.invited=true}
}catch(e){out.error=e.message}
return JSON.stringify(out)})()"""


def fresh() -> dict:
    return {"games": {}, "finished": [], "discovered": 0, "invited": "", "work": None}


def load() -> dict:
    return json.loads(STATE.read_text()) if STATE.exists() else fresh()


def save(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    temp = STATE.with_suffix(".tmp")
    temp.write_text(json.dumps(state))
    temp.replace(STATE)


def fetch(game: str) -> dict:
    request = urllib.request.Request(f"{SERVER}/games/{game}", headers={"Accept": "application/activity+json", "User-Agent": "walle"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read(2_000_000))


def my_turn(board: dict) -> bool:
    side = "whiteActor" if board["fen"].split()[1] == "w" else "blackActor"
    return board[side] == ME


def best_move(fen: str) -> str | None:
    """Returns:
        The engine's move in long algebraic notation, None when the game is over.
    """
    if not FEN.fullmatch(fen):
        raise ValueError("this is no chess position")
    with subprocess.Popen([ENGINE], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as engine:
        engine.stdin.write(f"setoption name Threads value 2\nsetoption name Hash value 64\nposition fen {fen}\ngo movetime {THINK_MS}\n")
        engine.stdin.flush()
        answer = next(line.split()[1] for line in engine.stdout if line.startswith("bestmove"))
        engine.stdin.write("quit\n")
        engine.stdin.flush()
    return answer if UCI.fullmatch(answer) else None


def plan_move(game: str, memory: dict, now: float) -> dict | None:
    """Args:
        game: the UUID of a running game.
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
        memory.update(fen=board["fen"], tries=0, sent=0, move=best_move(board["fen"]))
    if memory["move"] is None:
        memory["over"] = True
        return None
    if not my_turn(board):
        return None
    if memory["tries"] >= TRIES or now - memory["sent"] < RETRY_SECONDS:
        return None
    note = [board["setupNote"], *board["moves"]][-1]["id"]
    if not note.startswith(SERVER + "/objects/"):
        return None
    key = f"walle-chess-{game}-{board['fen'].split()[5]}-{board['fen'].split()[1]}-{memory['tries']}"
    return {"game": game, "note": note, "move": memory["move"], "key": key}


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
        elif move:
            moves.append(move)
    return moves


def plan_invite(state: dict, now: float) -> dict | None:
    day = time.strftime("%Y-%m-%d", time.gmtime(now))
    if state["invited"] == day or time.gmtime(now).tm_hour < INVITE_HOUR_UTC:
        return None
    text = OPENERS[int(now // 86400) % len(OPENERS)] + "\n\n" + RULES
    return {"text": text, "key": f"walle-chess-invite-{day}", "day": day}


def plan(state: dict, now: float) -> bool:
    """Returns:
        Whether the signed-in page has something to do; the work itself is left in the state.
    """
    moves, invite = plan_moves(state, now), plan_invite(state, now)
    discover = now - state["discovered"] >= DISCOVER_SECONDS
    due = bool(moves or invite or discover)
    state["work"] = {"account": ACCOUNT, "king": KING, "moves": moves, "invite": invite} if due else None
    return due


def script() -> str:
    work = load()["work"]
    if work is None:
        raise ValueError("no chess work is waiting")
    return PAGE.replace("__WORK__", json.dumps(work))


def add_games(state: dict, games: list[str]) -> None:
    known = {*state["games"], *state["finished"]}
    state["games"].update({game: {} for game in games if UUID.fullmatch(game) and game not in known})


def apply(state: dict, result: dict, now: float) -> str:
    """Args:
        state: the state that held the work. Updated here.
        result: what the page answered.
        now: seconds since the epoch.

    Returns:
        One short line for the log.
    """
    if result["error"] and "games" not in result:
        return "failed: " + result["error"]
    add_games(state, result["games"])
    for game in result["sent"]:
        memory = state["games"][game]
        memory.update(sent=now, tries=memory["tries"] + 1)
    if result["invited"]:
        state["invited"] = state["work"]["invite"]["day"]
    state["work"] = None
    if result["error"]:
        return "failed: " + result["error"]
    state["discovered"] = now
    return f"ok: {len(result['sent'])} moves, invited {result['invited']}, {len(state['games'])} games running"


def record(answer: str) -> str:
    state = load()
    line = apply(state, json.loads(answer), time.time())
    save(state)
    return line


def main() -> None:
    state = load()
    due = plan(state, time.time())
    save(state)
    print(json.dumps({"wakeAgent": due}))


if __name__ == "__main__":
    main()
