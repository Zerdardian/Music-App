"""Songs that were only downloaded for a request, and that got skipped soon: they can be deleted again, and blocked.
Those that were taken out of the queue before they played are only deleted.

The files go to the Recycle Bin, and that waits a moment: if somebody goes back to the song, it stays. So do songs
that the user wants to keep: favourites, songs in a playlist and songs that wait in Up next again.
"""

ACTIONS = {"keep": "Keep it", "delete": "Delete it", "block": "Delete and block it"}
WITHIN = {15: "15 seconds", 30: "30 seconds", 60: "1 minute", 90: "1½ minutes", 120: "2 minutes", 180: "3 minutes",
          300: "5 minutes", 0: "No limit"}
WAIT = 10                # seconds between the skip and deleting
TRIES = 6                # if the file is still in use


class Cleanup:
    def __init__(self, plugin):
        self.plugin, self.api = plugin, plugin.api
        self.api.on("song_skipped", self._skipped)

    def _skipped(self, song):
        settings, request = self.plugin.settings, self.plugin.requests.current
        within = settings["skipped_within"]
        if settings["skipped"] not in ("delete", "block") or request is None or request["path"] != song["path"] \
                or not request.get("downloaded") or within and song["heard"] >= within:
            return
        self.api.after(WAIT * 1000, lambda: self._remove(song["path"], TRIES, settings["skipped"] == "block"))

    def dropped(self, request):
        """This request was taken out of Up next: by the viewer, or by the user."""
        if request.get("downloaded") and self.plugin.settings["skipped"] in ("delete", "block"):
            self.api.after(WAIT * 1000, lambda: self._remove(request["path"], TRIES, False))

    def _kept(self, path):
        """Does the user want this song after all?"""
        now = self.api.current_song()
        return now is not None and now["path"] == path or path in self.api.up_next(unloaded=True) \
            or self.api.is_favourite(path) or any(path in self.api.get_playlist(p) for p in self.api.playlists())

    def _remove(self, path, tries, block):
        song = self.api.song(path)
        if song is None or self.plugin.settings["skipped"] not in ("delete", "block") or self._kept(path):
            return
        if block:
            # (Without the album: another link to this song can have another one, or none.)
            self.plugin.blocked.change([["song", song["title"], song["artist"] or "", ""]], True)
        if not self.api.recycle_songs([path]):
            if tries > 1:
                self.api.after(WAIT * 1000, lambda: self._remove(path, tries - 1, block))
            else:
                self.api.log(f"can't delete {path}: it's in use, or there's no permission")
            return
        name = f"{song['title']} by {song['artist']}" if song["artist"] else song["title"]
        said = f"{name} is in the Recycle Bin" + (", and blocked" if block else "")
        self.api.log(f"downloaded request: {said}")
        self.api.flash(f"Downloaded request: {said}")
        self.plugin.note("", "(removed)", said)
