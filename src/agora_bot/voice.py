"""Optional Chromium WebRTC publisher for a single authenticated canvas session."""
from concurrent.futures import Future
from pathlib import Path
from queue import Empty, Full, Queue
import asyncio
import re
import threading
import time

from agora_canvas import AgoraError, Disconnected


class VoiceCall:
    def __init__(self, canvas, channel, executable_path):
        if not isinstance(channel, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,96}', channel):
            raise ValueError("Expected voice channel ID")
        self.canvas = canvas
        self.channel = channel
        self._path = executable_path
        self._peer = canvas.peer_id
        self._queue = Queue(256)
        self._ready = Future()
        self._stop = threading.Event()
        self._worker = threading.Thread(target=self._run, daemon=True, name="agora-voice")
        self._joined = False
        self._muted = False
        self._refresh = float('inf')
        self.connected = False

    def start(self):
        if not self._peer or not self.canvas.presence_connected:
            raise Disconnected("Connect to the canvas before joining voice")
        self._worker.start()
        self._ready.result(timeout=self.canvas.timeout)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def close(self):
        self._stop.set()
        if self._worker.ident is not None:
            self._worker.join(timeout=10)

    def receive(self, event):
        kind = event.get('type')
        if kind in ('presence_disconnected', 'canvas_access_revoked', 'voice_channel_revoked') or (
                kind == 'rtc_peers' and event.get('self_peer_id') != self._peer):
            self._stop.set()
        control = kind in ('rtc_media_config', 'sfu_signal')
        if not self._stop.is_set() and (control or (
                kind == 'error' and str(event.get('code')).startswith(('VOICE_', 'SFU_', 'RTC_SIGNAL')))):
            try:
                self._queue.put_nowait((event, None))
            except Full:
                self._stop.set()
            return control
        return False

    def _command(self, action, value=None):
        if not self.connected or self._stop.is_set():
            raise Disconnected("Voice is not connected")
        result = Future()
        self._queue.put_nowait(({'type': action, 'value': value}, result))
        if self._stop.is_set():
            raise Disconnected("Voice session ended")
        try:
            result.result(timeout=self.canvas.timeout)
        except TimeoutError:
            self._stop.set()
            raise

    def play(self, path):
        """Stream a local browser-decodable file. Replaces current playback."""
        file = Path(path).resolve(strict=True)
        if not file.is_file():
            raise ValueError("Expected a regular file")
        self._command('play', str(file))

    def stop(self):
        self._command('stop')

    def mute(self, muted=True):
        self._command('mute', bool(muted))

    def _send(self, message):
        if self.canvas._voice is not self or self.canvas.peer_id != self._peer:
            raise Disconnected("Voice membership changed")
        self.canvas._presence.send_control(message)

    def _announce(self, active):
        self._send(dict(type='voice_state', active=active, muted=self._muted,
                        screen_sharing=False, channel=self.channel))

    def _state(self, state):
        if self.canvas._voice is self:
            self.canvas._presence_event(dict(type='voice_status', channel=self.channel, state=state))
        if state == 'connected':
            self.connected = True
            if not self._ready.done():
                self._ready.set_result(None)
        elif state in ('failed', 'closed', 'disconnected'):
            self.connected = False
            self._stop.set()

    async def _handle(self, page, event):
        kind = event['type']
        if kind == 'error':
            raise AgoraError('Voice rejected', code=event.get('code'))
        if kind == 'rtc_media_config':
            config = event.get('media_relay') or {}
            servers = config.get('ice_servers') or []
            for server in servers:
                urls = server.get('urls')
                urls = urls if isinstance(urls, list) else [urls]
                if not urls or not all(isinstance(u, str) and u.startswith('turns:') for u in urls):
                    raise AgoraError('Secure TURN required')
            if not servers:
                raise AgoraError('Voice relay unavailable', code='VOICE_RELAY_UNAVAILABLE')
            await page.evaluate('servers => configure(servers)', servers)
            self._refresh = max(time.time() + 10, config['expires_at'] - 60)
            if not self._joined:
                self._announce(True)
                self._joined = True
        elif kind == 'sfu_signal':
            await page.evaluate('event => negotiate(event)', event)
        elif kind == 'play':
            await page.locator('input').set_input_files(event['value'])
            await page.evaluate('playAudio()')
        elif kind == 'stop':
            await page.evaluate('stopAudio()')
        elif kind == 'mute':
            self._muted = event['value']
            await page.evaluate('value => muteAudio(value)', self._muted)
            self._announce(True)

    async def _pump(self, page):
        await page.expose_function('sendSignal', self._send)
        await page.expose_function('reportState', self._state)
        await page.evaluate(Path(__file__).with_suffix('.js').read_text(encoding='utf8'))
        self._send({'type': 'rtc_media_config'})
        while not self._stop.is_set():
            if time.time() >= self._refresh:
                self._send({'type': 'rtc_media_config'})
                self._refresh = time.time() + 15
            try:
                event, result = self._queue.get_nowait()
            except Empty:
                # Dispatch Chromium callbacks on the Playwright owner thread.
                await asyncio.sleep(.04)
                continue
            try:
                await self._handle(page, event)
            except Exception:
                if result is None:
                    raise
                result.set_exception(AgoraError('Voice command failed', code='VOICE_COMMAND_FAILED'))
            else:
                if result is not None:
                    result.set_result(None)

    async def _browser(self):
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            raise AgoraError('Install agora-canvas-bot[voice] and Playwright Chromium')
        async with async_playwright() as runtime:
            async with await runtime.chromium.launch(executable_path=self._path, args=[
                    '--autoplay-policy=no-user-gesture-required']) as browser:
                page = await browser.new_page()
                await self._pump(page)

    def _run(self):
        failure = Disconnected('Voice session ended')
        try:
            # This worker owns its event loop. Playwright closes its tasks on exit.
            loop = asyncio.new_event_loop()
            try:
                loop.run_until_complete(self._browser())
            finally:
                loop.run_until_complete(loop.shutdown_asyncgens())
                loop.run_until_complete(loop.shutdown_default_executor())
                loop.close()
        except AgoraError as exc:
            failure = exc
        except Exception:
            failure = AgoraError('Check Chromium installation and SFU connection', code='VOICE_FAILED')
        finally:
            self.connected = False
            self._stop.set()
            if self._joined:
                try:
                    self._announce(False)
                except Exception:
                    pass  # The broker also releases membership on disconnect.
            if not self._ready.done():
                self._ready.set_exception(failure)
            while not self._queue.empty():
                _, result = self._queue.get_nowait()
                if result is not None:
                    result.set_exception(failure)
            self._state('closed')
