import importlib.util
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

PATH = Path(__file__).resolve().parents[3] / "inner/skills/care/walle-chess-play/scripts/walle_chess.py"
SPEC = importlib.util.spec_from_file_location("walle_chess", PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

GAME = MODULE.HOSTS[0] + "/games/ee059224-8ca2-44aa-a02e-796b84cb162b"
START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
NOTE = f"https://{MODULE.HOSTS[0]}/objects/1"
KING = MODULE.king_of(MODULE.HOSTS[0])
MORNING = 1798070400
EVENING = MORNING + 17 * 3600


def board(changes):
    return {"fen": START, "whiteActor": MODULE.ME, "blackActor": "https://example.org/users/a", "moves": [], "setupNote": {"id": NOTE}} | changes


def running(**memory):
    return MODULE.fresh() | {"games": {GAME: memory}, "discovered": EVENING, "invited": "2026-12-24"}


class ChessTest(unittest.TestCase):
    def plan(self, state, **changes):
        return self.plan_with(state, "e2e4", changes)

    def plan_with(self, state, answer, changes):
        with patch.object(MODULE, "fetch", return_value=board(changes)), \
                patch.object(MODULE, "best_move", return_value=(answer, False)) as engine:
            return MODULE.plan(state, EVENING), engine.call_count

    def test_our_turn_sends_the_engine_move(self):
        state = running()
        self.assertEqual(self.plan(state), (True, 1))
        self.assertEqual((state["work"]["moves"][0]["move"], state["work"]["moves"][0]["note"]), ("e2e4", NOTE))

    def test_the_other_side_wakes_nobody(self):
        state = running()
        players = {"whiteActor": "https://example.org/users/b", "blackActor": MODULE.ME}
        self.assertEqual([self.plan(state, **players) for _ in range(2)], [(False, 1), (False, 0)])
        self.assertIn(GAME, state["games"])

    def test_a_sent_move_waits_and_gives_up(self):
        sent = {"fen": START, "move": "e2e4", "sent": EVENING - 60, "tries": 1}
        self.assertEqual(self.plan(running(**sent)), (False, 0))
        self.assertEqual(self.plan(running(**sent | {"sent": 0})), (True, 0))
        self.assertEqual(self.plan(running(**sent | {"sent": 0, "tries": MODULE.TRIES})), (False, 0))

    def test_a_finished_game_leaves_the_list(self):
        state = running()
        self.plan_with(state, None, {})
        self.assertEqual((state["games"], state["finished"]), ({}, [GAME]))

    def test_a_game_of_other_players_leaves_the_list_without_the_engine(self):
        state = running()
        due = self.plan(state, whiteActor="https://example.org/users/b")
        self.assertEqual((due, state["games"], state["finished"]), ((False, 0), {}, [GAME]))

    def test_a_game_we_won_leaves_the_list(self):
        state = running()
        self.plan_with(state, None, {"whiteActor": "https://example.org/users/b", "blackActor": MODULE.ME})
        self.assertEqual((state["games"], state["finished"]), ({}, [GAME]))

    def test_a_note_of_another_server_is_ignored(self):
        self.assertFalse(self.plan(running(), setupNote={"id": "https://evil.test/objects/1"})[0])

    def test_one_invitation_per_day_and_never_in_the_morning(self):
        state = MODULE.fresh()
        self.assertIsNone(MODULE.plan_invite(state, MORNING))
        invite = MODULE.plan_invite(state, EVENING)
        self.assertLessEqual(len(invite["text"]), 500)
        self.assertIn("AI agent", invite["text"])
        state["invited"] = invite["day"]
        self.assertIsNone(MODULE.plan_invite(state, EVENING))

    def test_the_result_updates_the_state(self):
        state = running()
        self.plan(state)
        other = GAME.replace("ee059224", "aa059224")
        answer = {"games": [other, "../x", GAME.replace("chess", "evil")], "sent": [GAME], "listed": [], "invited": False, "error": ""}
        self.assertTrue(MODULE.apply(state, answer, EVENING).startswith("ok: 1 moves"))
        self.assertEqual((set(state["games"]), state["games"][GAME]["tries"]), ({GAME, other}, 1))

    def test_the_engine_gets_only_a_position(self):
        with self.assertRaises(ValueError):
            MODULE.best_move("startpos\nquit")

    def act(self, moves, author):
        client = Mock()
        note = {"uri": NOTE, "id": "9", "account": {"acct": author}, "content": f"/games/{GAME}"}
        client.get.side_effect = lambda path, **query: {"id": "1"} if "lookup" in path else [note] if "statuses" in path else {"statuses": [note], "accounts": []}
        return MODULE.act(client, {"moves": moves, "invite": None, "listings": []}), client

    def test_a_move_answers_the_referee_only(self):
        move = {"game": GAME, "note": NOTE, "move": "e2e4", "key": "k", "quip": "", "opponent": "x"}
        result, client = self.act([move], KING)
        self.assertEqual((result["sent"], result["games"]), ([GAME], [GAME]))
        self.assertEqual(client.post.call_args.args[2]["status"], f"@{KING} e2e4")
        result, client = self.act([move], "fake@example.org")
        self.assertEqual(result["sent"], [])
        client.post.assert_not_called()

    def test_a_lost_place_on_the_board_is_taken_back(self):
        state = MODULE.fresh() | {"listed": {MODULE.HOSTS[1]: EVENING - 60}}
        with patch.object(MODULE, "is_listed", return_value=False):
            self.assertEqual(MODULE.plan_listings(state, EVENING), [MODULE.HOSTS[0]])
        with patch.object(MODULE, "is_listed", return_value=True):
            self.assertEqual(MODULE.plan_listings(MODULE.fresh(), EVENING), [])

    def test_the_referee_is_asked_in_private(self):
        client = Mock()
        MODULE.enlist(client, MODULE.HOSTS[1])
        body = client.post.call_args.args[2]
        self.assertEqual(body["visibility"], "direct")
        self.assertRegex(body["status"], "^@king@castling.club I'm open for challenges!.*AI agent")

    def test_the_quip_fits_the_moment(self):
        self.assertEqual(MODULE.target_piece(START, "d1d8"), "q")
        over = {"move": None, "mated": True}
        self.assertEqual(MODULE.quip_for(board({}), over), "lost")
        self.assertEqual(MODULE.quip_for(board({"whiteActor": "x"}), over), "won")
        self.assertEqual(MODULE.quip_for(board({}), over | {"mated": False}), "draw")
        self.assertEqual(MODULE.quip_for(board({}), {"move": "e2e4"}), "hello")
