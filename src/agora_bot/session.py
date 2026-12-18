from pathlib import Path
import threading

from agora_canvas import CanvasSession

from .credentials import save_bot_credentials


class BotSession(CanvasSession):
    """A canvas session that can also manage bots and publish audio to a voice channel."""

    def __init__(self, *args, **kwargs):
        self._voice = None
        self._voice_lock = threading.RLock()
        super().__init__(*args, **kwargs)

    def create_bot(self, name, *, token_file=None):
        """Create and invite a bot. Its token is only ever in this answer."""
        if token_file is not None:
            destination = Path(token_file).expanduser()
            if destination.exists() or destination.is_symlink():
                raise FileExistsError("Credential file already exists")
        created = self.client.request("POST", f"/api/canvases/{self.canvas_id}/bots", json={"name": name})
        bot = created["bot"]
        try:
            self.invite(bot["nickname"], bot["tag_number"])
            if token_file is not None:
                save_bot_credentials(token_file, created, base_url=self.client.base_url)
        except Exception:
            try:
                self.client.revoke_bot(self.canvas_id, bot["user_id"])
            except Exception:
                pass
            raise
        return created

    def revoke_bot(self, bot_id):
        """Remove the participant, which ends its connection, then its credential."""
        bot = next((b for b in self.client.bots(self.canvas_id) if b["user_id"] == bot_id), None)
        if bot:
            handle = bot["nickname"], bot["tag_number"]
            if any((p["nickname"], p["tag_number"]) == handle for p in self.settings()["participants"]):
                self.remove_participant(*handle)
        return self.client.revoke_bot(self.canvas_id, bot_id)

    def join_voice(self, channel="general", *, executable_path=None):
        """Wait for a connected relay-only SFU session. One call per canvas session."""
        from .voice import VoiceCall
        with self._voice_lock:
            call = VoiceCall(self, channel, executable_path)
            self.leave_voice()
            self._voice = call
            try:
                call.start()
            except BaseException:
                self.leave_voice()
                raise
            return call

    def leave_voice(self):
        with self._voice_lock:
            if self._voice:
                self._voice.close()
                self._voice = None

    def close(self):
        self.leave_voice()
        super().close()

    # A call ends with the connection or the access it was made with.
    def _presence_event(self, event):
        call = self._voice
        if call and call.receive(event):
            return
        super()._presence_event(event)

    def _handle(self, event):
        call = self._voice
        if call and event.get("type") == "canvas_access_revoked":
            call.receive(event)
        super()._handle(event)

    def _connection_lost(self):
        call = self._voice
        if call:
            call.receive({"type": "presence_disconnected"})
        super()._connection_lost()
