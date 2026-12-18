"""Local Chromium loopback. Only the test substitutes host ICE for TURN."""
import asyncio
import importlib.util
import math
import os
from pathlib import Path
import struct
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import wave

from agora_canvas import AgoraError, Disconnected
from agora_bot import BotSession
from agora_bot.voice import VoiceCall


class VoiceTest(unittest.TestCase):
    def setUp(self):
        self.canvas = BotSession(None, 42, timeout=10)
        self.addCleanup(self.canvas.close)
        self.canvas._presence._handle(dict(type='rtc_peers', self_peer_id='me',
                                           peers=[dict(peer_id='other')]))

    def test_channel_name_is_checked_before_anything_starts(self):
        with self.assertRaises(ValueError):
            self.canvas.join_voice('bad channel')

    def test_no_direct_fallback(self):
        call = VoiceCall(self.canvas, 'general', None)
        for servers in ([], [{'urls': 'stun:invalid'}]):
            with self.assertRaises(AgoraError):
                loop = asyncio.new_event_loop()
                self.addCleanup(loop.close)
                loop.run_until_complete(call._handle(None, dict(type='rtc_media_config', media_relay=dict(ice_servers=servers))))

    @unittest.skipUnless(importlib.util.find_spec('playwright') and os.getenv('AGORA_TEST_CHROME'),
                         'Set AGORA_TEST_CHROME and install the voice extra')
    def test_audio_published(self):
        heard = threading.Event()
        pump = VoiceCall._pump
        states = []

        async def loopback(call, page):
            await page.expose_function('heard', heard.set)
            await page.expose_function('offer', call.receive)
            await page.evaluate("""async () => {
              const Native = RTCPeerConnection;
              window.RTCPeerConnection = function(config) {
                if (config.iceTransportPolicy !== 'relay') throw Error('expected relay');
                return new Native();
              };
              const receiver = new Native();
              window.sink = new Audio();
              receiver.ontrack = ({track}) => { sink.srcObject = new MediaStream([track]); sink.play(); };
              const tx = receiver.addTransceiver('audio', {direction:'recvonly'});
              await receiver.setLocalDescription(await receiver.createOffer());
              if (receiver.iceGatheringState !== 'complete')
                await new Promise(resolve => receiver.onicecandidate = e => !e.candidate && resolve());
              window.start = () => offer({type:'sfu_signal', action:'offer', session:'test',
                  description:receiver.localDescription.toJSON(), publish:{voice:tx.mid}});
              window.answer = async e => {
                if (e.action === 'answer') await receiver.setRemoteDescription(e.description);
                else await receiver.addIceCandidate(e.candidate);
              };
              const timer = setInterval(async () => {
                for (const stat of (await receiver.getStats()).values()) {
                  if (stat.type === 'inbound-rtp' && stat.totalAudioEnergy > .001) {
                    clearInterval(timer);
                    heard();
                  }
                }
              }, 50);
            }""")
            await page.evaluate("""() => {
              const bind = setInterval(() => {
                if (!window.negotiate) return;
                clearInterval(bind);
                window.sendSignal = answer;
                start();
              }, 50);
            }""")
            await pump(call, page)

        def send(event):
            if event['type'] == 'rtc_media_config':
                self.canvas._presence_event(dict(type='rtc_media_config', media_relay=dict(
                    expires_at=time.time()+600, ice_servers=[dict(urls='turns:example.invalid')])))
            elif event['type'] == 'voice_state':
                states.append((event['channel'], event['active'], event['muted']))

        self.canvas._presence.send_control = send
        with tempfile.TemporaryDirectory() as folder, patch.object(VoiceCall, '_pump', loopback):
            path = Path(folder) / 'tone.wav'
            with wave.open(str(path), 'wb') as output:
                output.setparams((1, 2, 16000, 0, 'NONE', ''))
                output.writeframes(b''.join(struct.pack('<h', int(15000*math.sin(i*.17))) for i in range(32000)))
            with self.canvas.join_voice('talk', executable_path=os.environ['AGORA_TEST_CHROME']) as call:
                call.mute()
                call.mute(False)
                call.play(path)
                self.assertTrue(heard.wait(4))
                call.stop()
            self.assertEqual(states, [('talk', True, m) for m in (False, True, False)] + [('talk', False, False)])
            with self.assertRaises(Disconnected):
                call.play(path)
