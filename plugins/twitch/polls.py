"""Polls and predictions, for other plugins such as Stream helper: a part of Channel (see channel.py, also for done(answer, problem)).

Only for Affiliates and Partners. They can be started and ended on Twitch itself too: chat.py hears about them, also about one that was busy
already when the player connected. Everywhere, one looks like this:
{"kind": "poll" or "prediction", "id", "title", "ends" (time.time(): when nobody can choose any more, by itself),
 "state": a poll: "open", "over" or "gone" (thrown away); a prediction: "open", "closed" (it waits for how it ends), "won" or "back" (everybody gets
 their points back), "wins": the ids of the answers with the most votes (a poll that's over), or the one that it was,
 "answers": [{"id", "title", "votes" (points, for a prediction), "viewers" (0: not known), "top": [(name, points put in, points won), ...]}]}
"""

from datetime import datetime

from .account import POLLS, PREDICTIONS

POLL_TITLE, PREDICTION_TITLE, LONGEST_ANSWER = 60, 45, 25
MOST = {"poll": 5, "prediction": 10}            # answers
SECONDS = {"poll": (15, 1800), "prediction": (30, 1800)}
PATHS = {"poll": "polls", "prediction": "predictions"}
STATES = {"poll": {"active": "open", "completed": "over", "terminated": "over"},
          "prediction": {"active": "open", "locked": "closed", "resolved": "won", "canceled": "back", "cancelled": "back"}}


def _moment(text):
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
    except (AttributeError, ValueError):
        return 0.0


def read(kind, found, state=""):
    """One as described above, from what Twitch tells (when asked, or by itself: then state says what happened)."""
    asked = "choices" if kind == "poll" else "outcomes"
    state = state or STATES[kind].get((found.get("status") or "").lower(), "gone" if kind == "poll" else "back")
    ends = _moment(found.get("ends_at") or found.get("locks_at"))
    if not ends:
        ends = _moment(found.get("started_at") or found.get("created_at")) + int(found.get("duration") or found.get("prediction_window") or 0)
    answers = [{"id": one["id"], "title": one["title"], "votes": int(one.get("votes" if kind == "poll" else "channel_points") or 0),
                "viewers": int(one.get("users") or 0),
                "top": [(top.get("user_name") or top.get("user_login") or "", int(top.get("channel_points_used") or 0), int(top.get("channel_points_won") or 0))
                        for top in one.get("top_predictors") or ()]} for one in found.get(asked) or ()]
    most = max((one["votes"] for one in answers), default=0)
    wins = [one["id"] for one in answers if most and one["votes"] == most] if state == "over" else \
        [found["winning_outcome_id"]] if state == "won" and found.get("winning_outcome_id") else []
    return {"kind": kind, "id": found["id"], "title": found["title"], "ends": ends, "state": state, "wins": wins, "answers": answers}


def event(kind, found):
    """The same, for an event of ALERTS in chat.py, such as channel.poll.end."""
    about, what = kind.split(".")[1:]
    return read(about, found, "" if what == "end" else "closed" if what == "lock" else "open")


def newest(account, channel, kind):
    """The last one, or None."""
    found = account.api("GET", PATHS[kind], {"broadcaster_id": channel, "first": 1}).get("data")
    return read(kind, found[0]) if found else None


class Polls:
    """(A part of Channel.) The answer of each of these: how it is now, as described above."""

    def start_poll(self, title, answers, seconds, points, done):
        """points: channel points for each extra vote (0: no extra votes)."""
        body = {"title": title[:POLL_TITLE], "choices": [{"title": one[:LONGEST_ANSWER]} for one in answers[:MOST["poll"]]], "duration": self._seconds("poll", seconds)}
        if points:
            body.update(channel_points_voting_enabled=True, channel_points_per_vote=max(1, min(1_000_000, int(points))))
        self._choose("POST", "poll", body, done)

    def start_prediction(self, title, answers, seconds, done):
        self._choose("POST", "prediction", {"title": title[:PREDICTION_TITLE], "outcomes": [{"title": one[:LONGEST_ANSWER]} for one in answers[:MOST["prediction"]]],
                                            "prediction_window": self._seconds("prediction", seconds)}, done)

    def end_poll(self, id, throw_away, done):
        """throw_away: Twitch doesn't show how it ended either."""
        self._choose("PATCH", "poll", {"id": id, "status": "ARCHIVED" if throw_away else "TERMINATED"}, done)

    def end_prediction(self, id, how, done, winner=""):
        """how: "close" (nobody can choose any more), "won" (winner: the id of that answer) or "back" (everybody gets their points back)."""
        body = {"id": id, "status": {"close": "LOCKED", "won": "RESOLVED", "back": "CANCELED"}[how]}
        self._choose("PATCH", "prediction", {**body, "winning_outcome_id": winner} if how == "won" else body, done)

    def look_for(self, kind, done):
        """The last one, also if it's over, or None if there never was one."""
        self._ask(lambda account, channel: newest(account, channel, kind), done, POLLS if kind == "poll" else PREDICTIONS)

    @staticmethod
    def _seconds(kind, seconds):
        shortest, longest = SECONDS[kind]
        return max(shortest, min(longest, int(seconds)))

    def _choose(self, method, kind, body, done):
        def work(account, channel):
            return read(kind, account.api(method, PATHS[kind], body={"broadcaster_id": channel, **body})["data"][0])
        self._ask(work, done, POLLS if kind == "poll" else PREDICTIONS)
