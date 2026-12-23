"""Our own commands and rewards for a plugin that has them all in one list, such as Stream helper (see extras.py): what they do, and
which of the texts belong to which."""

# The command -> (what it does, what it's called in a list of things that happen)
DOES = {"sr": ("Requests a song", "Request a song"), "song": ("Tells which song is playing", "Tell which song is playing"),
        "last": ("Tells which song played before", "Tell which song played before"),
        "like": ("Likes the song that's playing", "Like the song that's playing"),
        "queue": ("Tells which songs are up next", "Tell which songs are up next"),
        "when": ("Tells when their own song plays", "Tell when their own song plays"),
        "wrongsong": ("Takes back their last request", "Take back their last request"),
        "skip": ("Skips the song, or votes for it", "Skip the song, or vote for it"),
        "requests": ("Opens or closes song requests", "Open or close song requests")}
# The command -> its texts, in groups
TEXTS_OF = {
    "sr": (("It worked", ("added", "changed", "place_first", "place_other", "other_songs", "which_song", "choice", "downloading")),
           ("It didn't work", ("closed", "viewer_blocked", "not_allowed", "how", "not_found", "only_artist", "random_none", "one_waiting",
                               "more_waiting", "in_queue", "playing_now", "played_lately", "too_long", "blocked", "gone", "busy",
                               "went_wrong")),
           ("Links", ("no_links", "other_link", "link_not_one", "link_whole", "link_not_music", "link_not_youtube", "link_not_spotify",
                      "link_live", "link_failed", "download_failed", "link_stopped"))),
    "song": (("", ("song_playing", "song_paused", "nothing_playing", "requested")),),
    "last": (("", ("last_song", "no_last")),),
    "like": (("", ("liked", "liked_before")),),
    "queue": (("", ("queue", "queue_more", "queue_yours", "queue_empty", "queue_empty_closed")),),
    "when": (("", ("when", "when_yours")),),
    "wrongsong": (("", ("removed", "removed_link", "none_waiting", "paid_stays")),),
    "skip": (("", ("skipped", "votes", "votes_mods", "voted", "just_skipped", "held")),),
    "requests": (("", ("requests_on", "requests_off")),)}
OF_COMMANDS = {text for groups in TEXTS_OF.values() for _, them in groups for text in them}
# The texts that mean that it worked: then more can happen
WORKED = {"sr": ("added", "changed"), "song": ("song_playing", "song_paused"), "last": ("last_song",), "like": ("liked",),
          "queue": ("queue",), "when": ("when",), "wrongsong": ("removed", "removed_link"), "skip": ("skipped",),
          "requests": ("requests_on", "requests_off")}
# The same for our rewards: one for channel points ("song" and "skip" of points.py) and one for Bits (bitsong.py)
REWARDS = {"reward:song": ("To the front of Up next", "Request a song"), "reward:skip": ("Skips the song right away", "Skip the song"),
           "reward:bits": ("To the front of Up next", "Request a song")}
_BACK = ("points_back", "points_stuck", "reward_off", "reward_late")        # (for every reward)
TEXTS_OF.update({"reward:song": (("", ("moved", "not_allowed_points", "how_points", *_BACK)),), "reward:skip": (("", _BACK),),
                 "reward:bits": (("", ("moved", "how_points", "bits_kept")),)})
OF_REWARDS = {text for key in REWARDS for _, them in TEXTS_OF[key] for text in them}
SAME_AS = {"reward:song": "sr", "reward:skip": "skip", "reward:bits": "sr"}     # the command that has their other texts
RULES = {"sr": "How long a song can be, links, when it can be requested again, …", "skip": "How many mods or viewers it takes."}
