// Runs in an empty local browser page. No canvas credentials or microphone access.
() => {
  const audio = new Audio();
  const context = new AudioContext();
  const output = context.createMediaStreamDestination();
  context.createMediaElementSource(audio).connect(output);
  const track = output.stream.getAudioTracks()[0];
  const input = document.createElement('input');
  input.type = 'file';
  document.body.append(input);
  let pc, session, servers, source;
  const signal = fields => sendSignal({type: 'sfu_signal', session, ...fields});

  window.configure = iceServers => {
    servers = iceServers;
    if (pc) {
      pc.setConfiguration({...pc.getConfiguration(), iceServers});
      return signal({action: 'restart', rebuild: false});
    }
  };
  window.negotiate = async event => {
    if (event.action === 'candidate') {
      if (pc && event.session === session) await pc.addIceCandidate(event.candidate);
      return;
    }
    if (event.action !== 'offer') return;
    if (!pc || session !== event.session) {
      pc?.close();
      session = event.session;
      const peer = pc = new RTCPeerConnection({
        iceServers: servers, iceTransportPolicy: 'relay', bundlePolicy: 'max-bundle',
      });
      peer.onicecandidate = ({candidate}) => {
        if (candidate && peer === pc) signal({action: 'candidate', candidate: candidate.toJSON()});
      };
      peer.onconnectionstatechange = () => {
        if (peer === pc) reportState(peer.connectionState);
      };
    }
    await pc.setRemoteDescription(event.description);
    const tx = pc.getTransceivers().find(t => t.mid === event.publish?.voice);
    if (!tx || tx.receiver.track.kind !== 'audio') throw Error('Missing voice transceiver');
    tx.direction = 'sendonly';
    await tx.sender.replaceTrack(track);
    await pc.setLocalDescription();
    await signal({action: 'answer', description: pc.localDescription.toJSON()});
  };
  window.stopAudio = () => {
    audio.pause();
    audio.removeAttribute('src');
    audio.load();
    if (source) URL.revokeObjectURL(source);
    source = null;
    input.value = '';
  };
  window.playAudio = async () => {
    const file = input.files[0];
    stopAudio();
    await context.resume();
    audio.src = source = URL.createObjectURL(file);
    await audio.play();
  };
  window.muteAudio = muted => { track.enabled = !muted; };
  audio.onended = () => reportState('ended');
  audio.onerror = () => reportState('audio_error');
}
