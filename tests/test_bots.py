"""Managing bots, and calls that end with the session they belong to."""
import tempfile
import unittest
from pathlib import Path

from agora_canvas import AgoraClient, CanvasSession
from agora_bot import BotClient, BotSession

BOT = {'user_id': 9, 'nickname': 'helper', 'tag_number': 3, 'canvas_id': 42, 'active': True}
CREATED = {'bot': BOT, 'token': 'agora_bot_9.' + 'a' * 43}


class Call:
    def __init__(self):
        self.events, self.closed = [], False

    def receive(self, event):
        self.events.append(event['type'])
        return event['type'] == 'sfu_signal'

    def close(self):
        self.closed = True


class BotTests(unittest.TestCase):
    def setUp(self):
        self.client = BotClient(token='manager')
        self.addCleanup(self.client.close)
        self.requests, self.participants = [], []
        self.client.request = self.request
        self.canvas = self.client.canvas(42)
        self.canvas.settings = lambda: {'participants': self.participants}
        self.canvas.invite = lambda *handle: self.participants.append(dict(zip(('nickname', 'tag_number'), handle)))
        self.canvas.remove_participant = lambda *handle: self.requests.append(('remove', handle))

    def request(self, method, path, **kwargs):
        self.requests.append((method, path))
        return {'POST': CREATED, 'GET': [BOT]}.get(method)

    def test_client_opens_bot_sessions_while_the_sdk_keeps_its_own(self):
        self.assertIsInstance(self.canvas, BotSession)
        with AgoraClient(token='user') as client:
            self.assertIs(type(client.canvas(42)), CanvasSession)
        with self.assertRaises(ValueError):
            BotClient.from_bot('user-token')

    def test_create_invites_and_saves(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'bot.json'
            self.assertEqual(self.canvas.create_bot('helper', token_file=path), CREATED)
            self.assertEqual(self.participants, [{'nickname': 'helper', 'tag_number': 3}])
            with BotClient.from_bot_file(path) as bot:
                self.assertEqual(bot.bot_canvas_id, 42)
            self.requests.clear()
            with self.assertRaises(FileExistsError):
                self.canvas.create_bot('again', token_file=path)
            self.assertEqual(self.requests, [])

    def test_a_bot_that_cannot_be_invited_is_revoked(self):
        def refuse(*handle):
            raise RuntimeError('refused')
        self.canvas.invite = refuse
        with self.assertRaises(RuntimeError):
            self.canvas.create_bot('helper')
        self.assertEqual(self.requests[-1], ('DELETE', '/api/canvases/42/bots/9'))

    def test_revoke_removes_the_participant_first(self):
        self.participants.append({'nickname': 'helper', 'tag_number': 3})
        self.canvas.revoke_bot(9)
        self.assertEqual(self.requests[-2:], [('remove', ('helper', 3)), ('DELETE', '/api/canvases/42/bots/9')])
        self.client.rotate_bot(42, 9)
        self.assertEqual(self.requests[-1], ('POST', '/api/canvases/42/bots/9/rotate'))

    def test_a_call_hears_what_ends_it(self):
        call = self.canvas._voice = Call()
        self.canvas._presence_event({'type': 'sfu_signal'})
        self.assertIsNone(self.canvas.next_event(timeout=0))
        self.canvas._connection_lost()
        self.canvas._handle({'type': 'canvas_access_revoked', 'code': 'X'})
        self.assertEqual(call.events, ['sfu_signal', 'presence_disconnected', 'canvas_access_revoked'])
        self.canvas.close()
        self.assertTrue(call.closed)


if __name__ == '__main__':
    unittest.main()
