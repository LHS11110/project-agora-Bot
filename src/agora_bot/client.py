from agora_canvas import AgoraClient

from .credentials import load_bot_credentials


class BotClient(AgoraClient):
    """Signs in as a bot, or manages bots with a canvas manager's own token."""

    @classmethod
    def from_bot(cls, token, **kwargs):
        if not token.startswith("agora_bot_"):
            raise ValueError("Expected a bot credential")
        return cls(token=token, **kwargs)

    @classmethod
    def from_bot_file(cls, path, **kwargs):
        saved = load_bot_credentials(path)
        kwargs.setdefault("base_url", saved["base_url"])
        client = cls.from_bot(saved["token"], **kwargs)
        client.bot_canvas_id = saved["bot"]["canvas_id"]
        return client

    def _session_class(self):
        from .session import BotSession
        return BotSession

    def bots(self, canvas_id):
        return self.request("GET", f"/api/canvases/{int(canvas_id)}/bots")

    def revoke_bot(self, canvas_id, bot_id):
        return self.request("DELETE", f"/api/canvases/{int(canvas_id)}/bots/{int(bot_id)}")

    def rotate_bot(self, canvas_id, bot_id):
        return self.request("POST", f"/api/canvases/{int(canvas_id)}/bots/{int(bot_id)}/rotate")
