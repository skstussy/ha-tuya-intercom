// Installed by Tuya Intercom. All playback stays inside the current HA session.
(() => {
  const tag = "tuya-intercom-card";
  if (customElements.get(tag)) return;
  const root = () => document.querySelector("home-assistant");
  const current = () => root()?.hass;
  const routeFor = camera => current().callWS({ type: "tuya_intercom/talk_route", camera });
  const command = (camera, action, fields = {}) => current().callWS({
    type: "tuya_intercom/door", camera, action, ...fields
  });
  const dashboard = hass => {
    const panel = hass.panels?.[hass.panelUrl || location.pathname.split("/")[1]];
    return panel?.component_name === "lovelace" || (!panel && !!window.loadCardHelpers);
  };
  let active, connection, unsubscribe;
  let broadcast;
  // A closed browser peer can remain on go2rtc briefly. Coordinate the next
  // request on this dashboard without interrupting another viewer.
  const closing = new Map();
  const backendTests = new Set();
  const releasing = new Map();
  function releaseSpeaker(camera, action) {
    const pending = Promise.all([releasing.get(camera), command(camera,action).catch(() => {})]);
    releasing.set(camera, pending);
    pending.then(() => { if (releasing.get(camera) === pending) releasing.delete(camera); });
  }
  function markClosing(camera) {
    const token = {until:Date.now()+10000};
    closing.set(camera, token);
    setTimeout(() => { if (closing.get(camera) === token) closing.delete(camera); }, 10000);
  }
  async function waitForRelease(camera, valid) {
    const token = closing.get(camera);
    if (!token) return;
    while (valid() && token === closing.get(camera) && Date.now() < token.until) {
      let state;
      try { state = await command(camera,"bridge_status"); } catch { break; }
      if (!state?.audio_closing && state?.state !== "active") break;
      // Other dashboards may intentionally keep their previews open.
      if (!state.audio_closing && state.viewers > 0 && token.until - Date.now() < 7000) break;
      await new Promise(resolve => setTimeout(resolve,350));
    }
    if (valid() && closing.get(camera) === token) closing.delete(camera);
  }
  function releaseSender(preview, sender) {
    preview.detached = sender.replaceTrack(null).catch(() => {
      if (preview.sender === sender) preview.sender = null;
    });
  }
  const idleLimit = 120000;
  const sdFailure = error => ({
    sd_busy: "The camera is busy. Wait a moment before trying again.",
    sd_call_check: "Stop the Tuya call check under Call diagnostics before using the SD card.",
    sd_audio_active: "Direct audio is running. Stop it on the dashboard that started it, then retry.",
    sd_audio_closing: "Direct audio is still closing. Try again in a few seconds.",
    sd_clip_active: "Home Assistant is recording a clip. Stop recording or wait for it to finish.",
    sd_clip_saving: "Home Assistant is still saving a clip. Try again shortly.",
    sd_read_active: "Another SD request is running. Wait for it to finish before opening a recording.",
    sd_read_closing: "The previous SD session is still closing. Try again shortly.",
    sd_login: "Tuya rejected the session. Reconfigure SD access with a fresh QR code.",
    sd_offline: "Tuya reports the doorbell offline.",
    sd_mqtt: "Could not open the Tuya app messaging connection.",
    sd_gateway: "Tuya did not return the camera connection settings.",
    sd_config: "The doorbell returned incompatible connection settings.",
    sd_setup: "SD setup is incomplete. Reconfigure the account link.",
    sd_import: "HA could not load an SD playback dependency.",
    sd_protocol: "This camera uses a different playback protocol. The reader supports Tuya P2P type 4.",
    sd_transport: "The native SD reader stopped. The cause is unknown.",
    sd_security: "This camera uses an unsupported playback security level.",
    sd_cloud: "Tuya requires a server-managed session. This reader only supports direct playback.",
    sd_inventory: "Tuya did not supply a messaging version for this camera.",
    sd_mismatch: "Could not verify the paired camera and key. Reconfigure the SD link.",
    sd_version: "The reader does not support this camera's messaging version.",
    sd_camera_busy: "The camera reported busy. Close other viewers and retry.",
    sd_refused: "The camera refused or ended the SD session.",
    sd_lan: "The camera's local signaling connection failed.",
    sd_offer: "Could not send the playback request through Tuya messaging.",
    sd_bootstrap: "Tuya could not establish the initial playback session.",
    sd_status_route: "No supported route to request SD status from this camera.",
    sd_not_ready: "The camera reported that its SD card is not ready for playback.",
    sd_status: "The reader could not verify SD readiness with the camera.",
    sd_wake: "Camera wake failed or is cooling down. Wait before retrying.",
    sd_no_answer: "The camera did not answer the playback connection request in time.",
    sd_answer: "The reader could not interpret the camera's connection response.",
    sd_rejected: "The camera rejected a recording command.",
    sd_month_reply: "The camera replied with an unsupported calendar format. Try Load day.",
    sd_day_reply: "The camera replied with an unsupported daily index. Try Find days.",
    sd_paged_reply: "The camera returned an incompatible paged index. Try Find days.",
    sd_delivery: "The direct data channel stopped delivering packets.",
    sd_cleanup: "The previous camera session did not close cleanly. Wait before retrying.",
    sd_play_timeout: "The camera did not acknowledge the playback request.",
    sd_gather: "HA could not prepare the local network paths for SD playback.",
    sd_handshake: "The SD handshake stopped while waiting for the camera.",
    sd_path: "No direct network path was established. Check connectivity between HA and the doorbell.",
    sd_control: "The direct connection opened but camera control could not start.",
    sd_media: "The reader could not process the recording media.",
    sd_session: "The camera playback session could not start.",
    sd_catalog: "The camera returned an invalid recording index.",
    sd_catalog_timeout: "The camera did not return the recording index in time.",
    sd_timeout: "The SD request timed out. Close other viewers and retry.",
    sd_format: "HA could not convert the recording for playback."
  })[error?.code] || "Could not read the SD card. Check storage and close other viewers.";
  const viewPath = () => [current()?.panelUrl, location.pathname].join("|");
  // Per dashboard session only. No images, identifiers or history go to storage.
  const lastRings = new Map();
  const captions = new Set();
  const wave = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 10v4m4-8v12M10 2v20m4-15v10m4-12v14m4-9v4"/></svg>';
  const appearanceKey = camera => "tuya_intercom:appearance:" + camera;
  function classic(camera) {
    try { return localStorage.getItem(appearanceKey(camera)) === "classic"; }
    catch { return false; }
  }
  function styleCall(element, slot, camera) {
    const card = slot.getRootNode().host;
    element.toggleAttribute("data-classic", card?.localName === "tuya-intercom-card"
      ? card.hasAttribute("data-classic") : classic(camera));
  }

  const captionStyle = `
    tuya-sound-caption{display:flex;align-items:center;gap:7px;max-width:calc(100% - 24px);
      box-sizing:border-box;border:1px solid #ffffff40;border-radius:18px;background:#08141def;
      color:white;box-shadow:0 2px 12px #0003;font:600 13px/1.3 var(--ha-font-family-body,system-ui);
      padding:6px 11px;pointer-events:none;overflow:hidden;position:relative}
    tuya-sound-caption svg{width:20px;height:20px;fill:none;stroke:#69e3bb;stroke-width:2;stroke-linecap:round}
    :host(:not([data-classic])) tuya-sound-caption{background:var(--card-background-color,#fff);color:var(--primary-text-color,#202124);border-color:var(--divider-color)}
    :host(:not([data-classic])) tuya-sound-caption svg{stroke:var(--primary-color)}
    :host(:not([data-classic])) tuya-sound-caption em{color:var(--secondary-text-color)}
    tuya-sound-caption b{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    tuya-sound-caption em{font-style:normal;color:#baffea;font-variant-numeric:tabular-nums}
    @media(prefers-reduced-motion:no-preference){
      tuya-sound-caption{animation:appear .2s ease-out}
      @keyframes appear{from{opacity:0;transform:translateY(-5px)}}
    }`;
  class SoundCaption extends HTMLElement {
    connectedCallback() {
      this.setAttribute("role", "status");
      this.setAttribute("aria-atomic", "true");
      this.innerHTML = wave + "<b></b><em></em>";
      this.clear();
      captions.add(this);
    }
    disconnectedCallback() { captions.delete(this); this.clear(); }
    clear() {
      clearTimeout(this.expiry);
      this.hidden = true;
      this.at = 0;
    }
    update(camera, event) {
      if (this.getRootNode().host?.camera !== camera) return;
      if (!event) return this.clear();
      const at = event.time * 1000, age = Date.now() - at;
      if (event.camera !== camera || !Number.isFinite(age) || age < -1000 || age >= 8000 ||
          !/^[a-z_]{1,48}$/.test(event.sound) || !Number.isFinite(event.confidence) ||
          event.confidence < 0 || event.confidence > 1 || at < this.at ||
          (at === this.at && this.sound === event.sound)) return;
      this.clear();
      this.at = at;
      this.sound = event.sound;
      this.querySelector("b").textContent = event.sound.replaceAll("_", " ").replace(/^./, c => c.toUpperCase());
      this.querySelector("em").textContent = Math.round(event.confidence * 100) + "%";
      this.hidden = false;
      this.expiry = setTimeout(() => this.clear(), 8000 - age);
    }
  }
  customElements.define("tuya-sound-caption", SoundCaption);

  async function decodeAnnouncement(context, clip) {
    const audio = await context.decodeAudioData(Uint8Array.from(atob(clip.wav), c => c.charCodeAt(0)).buffer);
    // HA provides the final mono clip after applying announcement volume.
    let peak = 0;
    for (const sample of audio.getChannelData(0)) peak = Math.max(peak, Math.abs(sample));
    const level = peak > 0 ? Math.round(20 * Math.log10(peak)) : null;
    const label = level === null ? "Silent clip" :
      (level < -36 ? "Very quiet · " : "") + audio.duration.toFixed(1) + " s · Peak " + level + " dBFS";
    return {audio, label, silent:level === null};
  }

  async function senderReport(peer) {
    try {
      const stats = await peer.getStats();
      let packets = null, energy = null;
      stats.forEach(stat => {
        if ((stat.kind || stat.mediaType) !== "audio") return;
        if (stat.type === "outbound-rtp" && Number.isFinite(stat.packetsSent))
          packets = (packets || 0) + stat.packetsSent;
        if (stat.type === "media-source" && Number.isFinite(stat.totalAudioEnergy))
          energy = (energy || 0) + stat.totalAudioEnergy;
      });
      return {packets, energy};
    } catch { return {}; }
  }

  async function announcementReport(camera, peer) {
    const [browser, bridge] = await Promise.all([
      senderReport(peer), command(camera,"bridge_status").catch(() => null)
    ]);
    return {...browser, bridge:bridge?.speaker_packets};
  }

  function announcementResult(before, after) {
    const change = key => Number.isFinite(before[key]) && after[key] >= before[key] &&
      Number.isFinite(after[key]) ? after[key] - before[key] : null;
    const packets = change("packets"), bridge = change("bridge"), energy = change("energy");
    const count = (name, n) => name + (n === null ? " count unavailable" : " " + n + " packets");
    const result = packets === 0 ? "No outgoing WebRTC packets" :
      energy === 0 ? "No outgoing sound measured" :
      bridge === 0 ? "No increase at the bridge" :
      "Playback finished · Speaker unconfirmed";
    return result + " · " + count("Browser", packets) + " · " + count("go2rtc", bridge);
  }

  // Only an explicit Talk action can call this. Live view offers an empty sender.
  async function microphoneFor(signal, fail) {
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: { ideal: 1 }, autoGainControl: { ideal: true },
        echoCancellation: { ideal: true }, noiseSuppression: { ideal: true } }
    });
    const release = () => stream.getTracks().forEach(track => track.stop());
    if (signal.aborted) {
      release();
      return;
    }
    signal.addEventListener("abort", release, { once:true });
    const [track] = stream.getAudioTracks();
    if (!track || track.readyState === "ended") throw new DOMException("Missing audio track", "NotReadableError");
    track.enabled = false;
    if (track.kind === "audio" && "contentHint" in track) track.contentHint = "speech";
    track.onended = fail;
    return stream;
  }

  // HA owns the linked account. The browser receives only WebRTC signaling.
  async function appPeer(hass, camera, session, ready, fail) {
    const owner = session.owner = hass.connection;
    const { signal } = session;
    let peer, unsubscribe, offered = false, connected = false;
    const incoming = [], outgoing = [];
    const valid = () => !signal.aborted && !document.hidden && owner === current()?.connection;
    const timeout = setTimeout(() => fail("timeout"), 35000);
    signal.addEventListener("abort", () => {
      clearTimeout(timeout);
      clearTimeout(session.renewTimer);
      unsubscribe?.().catch(() => {});
      peer?.close();
    }, {once:true});

    const send = (kind, value) => {
      if (!valid()) throw Error();
      return hass.callWS({type:"tuya_intercom/live_signal", camera,
        subscription:session.subscription, kind, value});
    };
    const transmit = candidate => send("candidate",candidate).catch(() => fail("signaling"));
    async function handle(event) {
      if (!valid()) return;
      if (event.state === "listening_session") {
        session.subscription = event.subscription;
      } else if (event.state === "ready" && !peer && session.subscription) {
        peer = new RTCPeerConnection({iceServers:event.ice, bundlePolicy:"max-bundle"});
        // Tuya expects one bidirectional audio section FIRST, even during preview.
        // No microphone track exists until an explicit Talk and a fresh HA check.
        const audio = peer.addTransceiver("audio", {direction:"sendrecv"});
        const video = peer.addTransceiver("video", {direction:"recvonly"});
        for (const [kind, transceiver, supported] of [
          ["audio", audio, /^audio\/(PCMU|PCMA|opus)$/i],
          ["video", video, /^video\/H264$/i]
        ]) {
          const codecs = RTCRtpReceiver.getCapabilities(kind)?.codecs.filter(c => supported.test(c.mimeType));
          if (!codecs?.length || !transceiver.setCodecPreferences) return fail("codec");
          if (kind === "audio") codecs.sort((a,b) =>
            Number(/opus/i.test(a.mimeType)) - Number(/opus/i.test(b.mimeType)));
          transceiver.setCodecPreferences(codecs);
        }
        peer.onicecandidate = ({candidate}) => {
          if (!valid() || !candidate?.candidate) return;
          if (offered) transmit(candidate.candidate);
          else outgoing.push(candidate.candidate);
        };
        peer.onconnectionstatechange = () => {
          if (!valid()) return;
          if (["closed","failed","disconnected"].includes(peer.connectionState)) return fail("connection");
          if (connected || peer.connectionState !== "connected") return;
          if (video.currentDirection !== "recvonly") return fail("codec");
          connected = true;
          clearTimeout(timeout);
          const tracks = [video.receiver.track];
          if (["recvonly","sendrecv"].includes(audio.currentDirection)) tracks.push(audio.receiver.track);
          const sender = ["sendonly","sendrecv"].includes(audio.currentDirection) ? audio.sender : null;
          ready(new MediaStream(tracks), peer, sender);
        };
        await peer.setLocalDescription(await peer.createOffer());
        if (!valid()) return;
        await send("offer",peer.localDescription.sdp);
        if (!valid()) return;
        offered = true;
        for (const value of outgoing) transmit(value);
      } else if (event.state === "answer" && peer) {
        await peer.setRemoteDescription({type:"answer",sdp:event.sdp});
        for (const candidate of incoming) await peer.addIceCandidate(candidate);
      } else if (event.state === "candidate" && peer) {
        const candidate = {candidate:event.candidate,sdpMLineIndex:0};
        if (peer.remoteDescription) await peer.addIceCandidate(candidate);
        else if (incoming.length < 48) incoming.push(candidate);
      } else if (event.state === "failed" || event.state === "ended") {
        fail(event.stage || "ended");
      }
    }
    // Complete each SDP operation before applying the next trickled candidate.
    let chain = Promise.resolve();
    unsubscribe = await owner.subscribeMessage(event => {
      chain = chain.then(() => handle(event)).catch(() => fail("signaling"));
    }, {type:"tuya_intercom/listen",camera,live:true,renewable:true}, {resubscribe:false});
    if (signal.aborted) await unsubscribe();
  }

  // The optional speaker announcement uses its own bridge, never the live viewer.
  async function announcementBridge(hass, name, signal, ready, fail, stream) {
    if (!/^[\w][\w.-]{0,127}$/.test(name)) throw Error();
    const path = "/api/webrtc/ws?url=" + encodeURIComponent(name);
    const signed = await hass.callWS({ type: "auth/sign_path", path });
    if (signal.aborted) return;
    const url = new URL(hass.hassUrl(signed.path));
    url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
    const peer = new RTCPeerConnection();
    let socket;
    const timer = setTimeout(fail, 20000);
    signal.addEventListener("abort", () => {
      clearTimeout(timer);
      // An ended receiver on a mobile browser must never prevent closing the transport.
      try { peer.getTransceivers().forEach(t => t.receiver?.track?.stop()); } catch {}
      try { peer.close(); } finally { socket?.close(); }
    }, { once: true });
    socket = new WebSocket(url);
    const send = (type, value) => socket.send(JSON.stringify({ type, value }));
    const pending = [];
    let offered = false;
    peer.onicecandidate = event => {
      const value = event.candidate?.candidate || "";
      if (!offered) pending.push(value);
      else if (socket.readyState === WebSocket.OPEN) send("webrtc/candidate", value);
    };
    socket.onerror = fail;
    socket.onclose = () => {
      if (peer.connectionState !== "connected") fail();
    };
    const incoming = [];
    socket.onmessage = async event => {
      if (signal.aborted) return;
      try {
        const { type, value } = JSON.parse(event.data);
        if (type === "error") return fail();
        if (type === "webrtc/answer") {
          await peer.setRemoteDescription({ type: "answer", sdp: value });
          for (const candidate of incoming) await peer.addIceCandidate(candidate);
        } else if (type === "webrtc/candidate" && value) {
          const candidate = { candidate: value, sdpMid: "0" };
          if (peer.remoteDescription) await peer.addIceCandidate(candidate);
          else incoming.push(candidate);
        }
      } catch { fail(); }
    };
    socket.onopen = async () => {
      if (signal.aborted) return;
      try {
        const [track] = stream.getAudioTracks();
        if (!track || track.readyState === "ended") return fail({name:"NotReadableError"});
        track.enabled = false;
        track.onended = fail;
        const outbound = peer.addTransceiver(track, {direction:"sendonly"});
        peer.addTransceiver("video", { direction: "recvonly" });
        peer.addTransceiver("audio", { direction: "recvonly" });
        let connected = false;
        peer.onconnectionstatechange = () => {
          if (signal.aborted) return;
          if (["failed", "closed", "disconnected"].includes(peer.connectionState)) return fail();
          if (peer.connectionState !== "connected" || connected) return;
          connected = true;
          const tracks = peer.getTransceivers()
            .filter(t => t.currentDirection === "recvonly").map(t => t.receiver.track);
          if (outbound.currentDirection !== "sendonly" ||
              !tracks.some(t => t.kind === "video")) return fail();
          clearTimeout(timer);
          track.enabled = true;
          ready(new MediaStream(tracks), track, peer);
        };
        await peer.setLocalDescription(await peer.createOffer());
        send("webrtc/offer", peer.localDescription.sdp);
        offered = true;
        for (const value of pending) send("webrtc/candidate", value);
      } catch (error) { fail(error); }
    };
  }

  // Tap a source without connecting the analyser to a speaker. In particular,
  // the local microphone must never feed back through the listening path.
  function watchBands(ctx, source, meter, paused = () => false) {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 1024;
    analyser.minDecibels = -88;
    analyser.maxDecibels = -16;
    analyser.smoothingTimeConstant = .55;
    source.connect(analyser);
    const bins = new Uint8Array(analyser.frequencyBinCount);
    // Keep the bands within the useful range of narrowband doorbell audio.
    const edges = [65,180,310,480,720,1050,1560,2350,3800].map(hz =>
      Math.min(bins.length, Math.round(hz * analyser.fftSize / ctx.sampleRate)));
    const bars = Array.from(meter.children);
    let frame, last = -Infinity, stopped = false;
    const draw = now => {
      if (stopped) return;
      if (now - last >= 50) {
        last = now;
        meter.hidden = paused() || ctx.state !== "running";
        if (!meter.hidden) {
          analyser.getByteFrequencyData(bins);
          bars.forEach((bar, i) => {
            let peak = 0;
            for (let k = edges[i]; k < edges[i+1]; k++) peak = Math.max(peak, bins[k]);
            bar.style.setProperty("--level", String(peak / 255));
          });
        }
      }
      frame = requestAnimationFrame(draw);
    };
    frame = requestAnimationFrame(draw);
    return () => {
      stopped = true;
      cancelAnimationFrame(frame);
      meter.hidden = true;
      source.disconnect(analyser);
    };
  }

  const bands = "<i></i>".repeat(8);
  const template = document.createElement("template");
  template.innerHTML = `
    <style>
      ${captionStyle}
      :host{display:block;container-type:inline-size}
      .viewer{box-sizing:border-box;width:100%;text-align:left;overflow:hidden;
        padding:0;border-radius:16px;background:#101d29;color:#f6f9fc;
        font:500 15px/1.4 var(--ha-font-family-body,system-ui)}
      header{display:flex;gap:11px;align-items:center;padding:13px 16px;background:linear-gradient(105deg,#112435,#112231 60%,#173647)}
      header img{width:42px;height:42px;object-fit:contain}
      header div{flex:1;min-width:0}
      h2{margin:0;font-size:20px;overflow-wrap:anywhere}
      small{color:#b4d9e9;font-size:12px}
      #status::before{content:"";display:inline-block;width:7px;height:7px;border-radius:50%;background:#ffbf51;margin:0 7px 1px 0}
      #status.live::before{background:#5aedbc;box-shadow:0 0 9px #5aedbc77}
      button{background:#293947;color:inherit;border:0;font:inherit;padding:0 16px;
        min-height:44px;border-radius:24px;cursor:pointer}
      button:focus-visible{outline:3px solid white}
      button:disabled{opacity:.58;cursor:default}
      #close{display:flex;align-items:center;gap:6px;padding:0 13px;background:#b82740;
        color:#fff;font-size:14px;font-weight:650;white-space:nowrap}
      #close svg{width:19px;height:19px;fill:currentColor}
      #idleWarning{display:flex;align-items:center;justify-content:space-between;gap:8px;
        color:#ffde9d;background:#35291d;padding:6px 12px;font-size:13px}
      #keep{font-size:13px;background:#ffe0a2;color:#302009;white-space:nowrap}
      .stage{position:relative;isolation:isolate;background:#05090c}
      #view{position:relative;z-index:0;display:grid;grid-template-columns:minmax(0,1fr);place-items:center;min-height:139px;overflow:hidden}
      video{display:block;width:100%;max-height:58dvh;object-fit:contain}
      tuya-sound-caption{position:absolute;top:12px;right:12px;z-index:2}
      .dock{display:flex;align-items:center;gap:4px;position:absolute;z-index:2;bottom:12px;right:12px;
        background:#091623de;backdrop-filter:blur(10px);border:1px solid #ffffff40;border-radius:18px;
        box-shadow:0 3px 16px #0004;padding:4px}
      .dock button{position:relative;display:flex;align-items:center;justify-content:center;touch-action:manipulation;
        gap:7px;padding:0 13px;background:transparent;border-radius:13px;font-size:14px;font-weight:650}
      .dock svg{width:22px;height:22px;fill:none;stroke:currentColor;stroke-width:1.9;stroke-linecap:round;stroke-linejoin:round}
      #listen[aria-pressed=true]{background:#8ee7ff;color:#062634}
      #listen[aria-pressed=true] .cross,#listen[aria-pressed=false] .waves{display:none}
      #talk{background:#ffffff19}
      #talk[data-mic=pending]{background:#72460c;color:#fff2d8}
      #talk[data-mic=on]{background:#b32640;color:#fff}
      #levels{display:flex;align-items:center;gap:12px;padding:0 16px;min-height:44px;
        background:#0c1925;border-bottom:1px solid #ffffff16;color:#8ee7ff;font-size:13px;font-weight:600}
      #outside,#localMic{display:flex;align-items:center;gap:8px}
      #outside{flex:1;min-width:0}
      #localMic{color:#ff98aa;margin-left:auto}
      .bands{display:flex;align-items:center;gap:2px;height:24px}
      .bands i{background:currentColor;border-radius:2px;width:3px;height:100%;
        transform:scaleY(max(.085,var(--level,0)));opacity:calc(.28 + var(--level,0) * 2);transition:transform 65ms linear}
      #volume{min-width:48px;flex:1;width:0;height:40px;accent-color:#8ee7ff;margin:0;cursor:pointer}
      #percent{min-width:4ch;text-align:right;font-variant-numeric:tabular-nums}
      #volume:focus-visible{outline:2px solid currentColor;outline-offset:1px}
      #talk[data-mic=on] #mic{filter:drop-shadow(0 0 3px #ffc6cf88)}
      #incomingAudio{color:#99e7f6}
      footer{display:flex;flex-wrap:wrap;align-items:center;gap:9px;padding:11px 16px}
      #note{margin:0;color:#c0cedb;font-size:13px;flex:1;min-width:0}
      footer button{border:1px solid #ffffff21;white-space:nowrap;min-height:42px;padding:0 12px;font-size:13px}
      :host(:not([data-classic])) .viewer{background:var(--ha-card-background,var(--card-background-color,#fff));
        color:var(--primary-text-color,#202124);border-radius:var(--ha-card-border-radius,12px)}
      :host(:not([data-classic])) header{background:transparent}
      :host(:not([data-classic])) :is(small,#note){color:var(--secondary-text-color,#60666c)}
      :host(:not([data-classic])) #status::before{background:var(--warning-color,#ef9b26)}
      :host(:not([data-classic])) #status.live::before{background:var(--success-color,#36a269);box-shadow:none}
      :host(:not([data-classic])) :is(#levels,footer button,.dock,#idleWarning){
        background:var(--secondary-background-color,#eff3f6);color:var(--primary-text-color,#202124);
        border-color:var(--divider-color,#808c9633)}
      :host(:not([data-classic])) #volume{accent-color:var(--primary-color)}
      :host(:not([data-classic])) #localMic{color:var(--error-color)}
      :host(:not([data-classic])) #incomingAudio{color:var(--secondary-text-color,#60666c)}
      :host(:not([data-classic])) #talk[data-mic=off]{background:transparent}
      :host(:not([data-classic])) :is(#listen[aria-pressed=true],#keep){
        background:var(--primary-color,#007bad);color:var(--text-primary-color,white)}
      :host(:not([data-classic])) button:focus-visible{outline-color:var(--primary-color)}
      @media(hover:hover){.dock button:enabled:hover{box-shadow:inset 0 0 0 1px #ffffff80}}
      @container(max-width:480px){
        header{padding:10px;gap:6px} header img{width:35px;height:35px} h2{font-size:17px}
        .dock{right:7px;bottom:7px}.dock button{font-size:13px;padding:0 10px;gap:5px}
        footer{padding:9px 12px;flex-wrap:wrap} #note{min-width:110px}
        #levels{padding:0 12px;font-size:12px} #outside,#localMic{gap:6px}
        tuya-sound-caption{right:8px;top:8px}
      }
      @media(prefers-reduced-motion:no-preference){
        .viewer{animation:openView .22s ease-out}
        @keyframes openView{from{transform:translateY(12px) scale(.985);opacity:.25}}
        #talk[data-mic=pending] #mic{animation:breathe .85s infinite alternate}
        #talk[data-mic=on]{animation:broadcast 1.6s ease-out infinite}
        @keyframes breathe{from{opacity:.35}to{opacity:1}}
        @keyframes broadcast{0%{box-shadow:0 0 0 0 #ff698a99}85%,100%{box-shadow:0 0 0 7px #ff698a00}}
      }
      @container(max-width:330px){.bands{gap:1px}.bands i{width:2px}}
      @media(prefers-reduced-motion:reduce){.bands{display:none}}
      [hidden]{display:none!important}
    </style>
    <section class="viewer" aria-labelledby="title">
      <header><img src="/tuya_intercom/icon.png" alt=""><div><h2 id="title"></h2><small id="status"></small></div>
        <button id="close" title="Release the camera and microphone on this screen">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 7c-4.5 0-8.7 1.7-11.7 4.8a1 1 0 0 0 0 1.4l3 3a1 1 0 0 0 1.4 0c1-1 2-1.7 3.3-2.2v-3.4a15 15 0 0 1 8 0V14c1.3.5 2.3 1.2 3.3 2.2a1 1 0 0 0 1.4 0l3-3a1 1 0 0 0 0-1.4A16.4 16.4 0 0 0 12 7Z"/></svg>End call</button></header>
      <div class="stage">
        <div id="view"></div>

        <tuya-sound-caption id="caption"></tuya-sound-caption>
        <div class="dock" role="group" aria-label="Doorbell audio">
          <button id="listen" aria-pressed="false" disabled>
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 9h4l5-4v14l-5-4H3z"/>
              <path class="cross" d="m16 10 5 5m0-5-5 5"/>
              <g class="waves"><path d="M16 8q4 4 0 8"/><path d="M19 5q7 7 0 14"/></g></svg>
            <span id="listenLabel">Listen</span>
          </button>
          <button id="talk" data-mic="off" disabled>
            <svg id="mic" viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="2" width="6" height="13" rx="3"/>
              <path d="M5 11a7 7 0 0 0 14 0m-7 7v4m-3 0h6"/></svg>
            <span id="talkLabel">Talk</span>
          </button>
        </div>
      </div>
      <div id="levels" hidden>
        <label id="outside" hidden>Outside
          <span id="outsideMeter" class="bands" hidden aria-hidden="true">${bands}</span>
          <input id="volume" type="range" min="0" max="100" value="100" aria-label="Outdoor listening volume">
          <span id="percent">100%</span>
        </label>
        <div id="localMic" hidden>Mic<span id="meter" class="bands" hidden aria-hidden="true">${bands}</span></div>
      </div>
      <footer>
        <p id="note" role="status">Waiting for direct video…</p>
        <button id="pauseMic" hidden aria-pressed="false">Mute mic</button>




        <button id="retry" hidden>Retry video</button>
      </footer>

      <div id="incomingAudio" role="status" style="padding:0 16px 10px;font-size:13px" hidden></div>

      <div id="idleWarning" hidden><span id="remaining"></span><button id="keep">Keep open</button></div>
    </section>`;

  class LiveView extends HTMLElement {
    constructor() {
      super();
      this.attachShadow({ mode: "open" }).append(template.content.cloneNode(true));
      for (const element of this.shadowRoot.querySelectorAll("[id]")) this[element.id === "title" ? "heading" : element.id] = element;
      this.close.onclick = () => this.dismiss();
      for (const event of ["pointerdown", "keydown", "click"]) {
        this.addEventListener(event, () => {
          this.expires = Date.now() + idleLimit;
          this.idleWarning.hidden = true;
          this.extendAudio();
        }, true);
      }
      this.addEventListener("keydown", e => { if (e.key === "Escape") this.dismiss(); });
      this.listen.onclick = () => {
        this.explicitMute = !this.muted;
        this.sound(!this.muted);
      };
      this.volume.oninput = () => this.applyVolume();
      this.talk.onclick = () => this.call ? this.stop() : this.start();
      this.pauseMic.onclick = () => {
        const session = this.call;
        if (!session?.live || !session.track || session.track.readyState === "ended") return;
        session.paused = !session.paused;
        session.track.enabled = !session.paused;
        session.lastInput = session.lastSent = Date.now();
        this.note.textContent = session.paused ? "Microphone muted · Listening unchanged" : "Microphone on";
        this.controls();
      };
      this.retry.onclick = () => this.loadDirect();
      this.muted = true;
    }

    async open(camera, listen) {
      this.camera = camera;
      this.path = viewPath();
      this.expires = Date.now() + idleLimit;
      this.muted = !listen;
      if (listen) this.prepareOutput();
      this.heading.textContent = current().states[camera].attributes.friendly_name || camera;
      this.nextViewLease = Date.now() + 6500;
      await command(camera, "view").catch(() => {});
      if (!this.isConnected || active !== this || document.hidden) return;
      this.loadDirect();
      this.tick();
      const owner = connection;
      command(camera, "status").then(data => {
        if (this.isConnected && owner === connection && data?.monitoring && data.last)
          this.caption.update(camera, data.last);
      }).catch(() => {});
    }

    tick() {
      if (!this.isConnected) return;
      const seconds = Math.ceil((this.expires - Date.now()) / 1000);
      if (seconds <= 0) return this.dismiss();
      if (!document.hidden && Date.now() >= this.nextViewLease) {
        this.nextViewLease = Date.now() + 6500;
        command(this.camera, "view").catch(() => {});
      }
      this.idleWarning.hidden = seconds > 15;
      if (seconds <= 15) this.remaining.textContent = "Closing in " + seconds + "s";
      this.updateStatus();
      this.checkAudio();
      this.checkTalk();
      const report = this.ringReport;
      if (report && !report.pickedUp && this.playback) report.result = this.playback;
    }

    updateStatus() {
      const connected = this.playback === "Live · Direct";
      const label = this.call?.live ? "In call" : this.call ? "Connecting microphone…" :
        connected ? "Connected" : (this.playback || "Connecting…");
      const detail = connected ? " · Direct" : "";
      const text = label + (this.call && !this.call.live ? "" : detail);
      if (this.status.textContent !== text) this.status.textContent = text;
      this.status.classList.toggle("live", connected || !!this.call?.live);
    }

    async loadDirect() {
      if (this.call || !this.isConnected || document.hidden) return;
      this.releasePlayer();
      this.retry.hidden = true;
      this.listen.disabled = true;
      this.playback = "Connecting directly…";
      const session = this.preview = new AbortController();
      this.controls();
      const failed = stage => {
        if (session.signal.aborted || this.preview !== session) return;
        this.stop();
        this.releasePlayer();
        this.listen.disabled = true;
        this.retry.hidden = false;
        this.playback = "Direct live unavailable";
        this.controls();
        this.note.textContent = ({
          config:"Check your linked Tuya app session and WebRTC support.",
          codec:"This camera or browser did not offer compatible H.264 video.",
          mqtt:"Tuya signaling is unavailable. Check the linked app session.",
          busy:"Camera busy. Close other viewers and retry in a few seconds.",
          timeout:"No camera response. Close other viewers and retry.",
          ended:"Direct session ended.",
          connection:"Direct connection lost. Check your network and retry.",
          unavailable:"Direct live needs an administrator and a linked Tuya app."
        })[stage] || "Direct connection failed. Close other viewers and retry.";
      };
      try {
        await appPeer(current(), this.camera, session, (stream, peer, sender) => {
          if (session.signal.aborted || this.preview !== session) return;
          // The direct subscription has checked the app link and HA permissions.
          const player = this.player = document.createElement("video");
          session.peer = peer;
          session.sender = sender;
          Object.assign(player,{autoplay:true,muted:this.muted,playsInline:true,srcObject:stream});
          player.onerror = () => failed("codec");
          player.onplaying = player.onresize = () => {
            if (this.preview !== session || this.player !== player || !player.videoWidth) return;
            clearTimeout(this.watchdog);
            this.playback = "Live · Direct";
            this.controls();
          };
          this.watchdog = setTimeout(() => failed("timeout"), 10000);
          this.view.replaceChildren(player);
          this.useAudio(peer,stream);
          this.controls();
        }, failed);
      } catch (error) { failed(error?.code); }
    }

    prepareOutput() {
      // A mobile browser may require user activation long before WebRTC connects.
      if (!window.AudioContext) return;
      try {
        this.outputContext ||= new AudioContext();
        this.outputContext.resume().catch(() => {});
      } catch { /* The media element is still the primary output. */ }
    }

    disconnectOutput() {
      this.stopOutsideMeter?.();
      this.stopOutsideMeter = null;
      this.outputSource?.disconnect();
      this.outputSource = null;
      this.outputNode?.disconnect();
      this.outputNode = null;
      this.outputMedia = null;
      this.showLevels();
    }

    showLevels() {
      this.outside.hidden = this.muted || this.listen.disabled ||
        !(this.outputNode || this.outputMedia);
      this.localMic.hidden = !this.call?.live || this.call.paused || !this.call.track ||
        matchMedia("(prefers-reduced-motion: reduce)").matches;
      this.levels.hidden = this.outside.hidden && this.localMic.hidden;
    }

    listeningGain() {
      const gain = this.outputContext.createGain();
      gain.gain.value = this.volume.valueAsNumber / 100;
      gain.connect(this.outputContext.destination);
      return gain;
    }

    routeToSpeakers() {
      if (!this.outputSource || this.outputContext?.state !== "running") return false;
      if (this.outputNode) return true;
      // Mute just the video element to avoid playing the same track twice.
      const gain = this.listeningGain();
      this.outputMedia.muted = true;
      this.outputSource.connect(gain);
      this.outputNode = gain;
      return true;
    }

    applyVolume() {
      const level = this.volume.valueAsNumber / 100;
      const media = this.outputMedia;
      const gain = this.outputNode;
      let available = !!gain;
      if (gain) {
        gain.gain.setTargetAtTime(level, this.outputContext.currentTime, .012);
      } else if (media && "volume" in media) {
        try {
          media.volume = level;
          available = Math.abs(media.volume - level) < .001;
        } catch { /* Some mobile players only allow device volume. */ }
        if (!available) available = this.routeToSpeakers();
      }
      this.volume.hidden = !available;
      this.percent.textContent = available ? this.volume.value + "%" : "Use device volume";
      this.volume.setAttribute("aria-valuetext", this.volume.value + "%");
      this.showLevels();
    }

    connectOutput(media) {
      this.outputMedia = media;
      const ctx = this.outputContext;
      if (ctx && media.srcObject?.getAudioTracks?.().length) {
        try {
          this.outputSource = ctx.createMediaStreamSource(media.srcObject);
          this.stopOutsideMeter = watchBands(ctx, this.outputSource, this.outsideMeter);
        } catch { /* Keep standard media playback if metering isn't available. */ }
      }
      this.applyVolume();
    }

    audioMessage(text) {
      this.incomingAudio.hidden = !text;
      if (this.incomingAudio.textContent !== text) this.incomingAudio.textContent = text;
    }

    extendAudio() {
      const alt = this.preview;
      if (!alt?.subscription || document.hidden || !this.isConnected ||
          alt.owner !== current()?.connection || this.path !== viewPath()) return;
      // Coalesce pointerdown and click. Audio packets, Talk renewals and
      // dashboard polls never extend the user's listening session.
      if (alt.renewTimer) return;
      alt.renewTimer = setTimeout(async () => {
        alt.renewTimer = null;
        const valid = () => this.preview === alt && this.isConnected && !document.hidden &&
          alt.owner === current()?.connection && this.path === viewPath();
        if (!valid()) return;
        let renewed = false;
        try { renewed = await command(this.camera,"keep_audio",{subscription:alt.subscription}); } catch {}
        if (!valid()) return;
        if (!renewed) this.dismiss();
      }, 100);
    }

    useAudio(peer, stream) {
      this.disconnectOutput();
      this.audioPeer = peer;
      this.noTrack = !stream.getAudioTracks().length;
      this.listen.disabled = this.noTrack;
      if (this.noTrack) {
        this.audioMessage("No incoming audio track from the doorbell.");
        return;
      }
      this.sound(this.muted);
    }

    async checkAudio() {
      const peer = this.audioPeer;
      if (this.muted || this.listen.disabled || !peer || this.checking || !this.isConnected) return;
      if (this.noTrack) return this.audioMessage("No incoming audio track from the doorbell.");
      if (!peer.getStats) return;
      this.checking = true;
      try {
        const stats = await peer.getStats();
        if (peer !== this.audioPeer || this.muted || !this.isConnected) return;
        let packets = 0, energy = 0, measured = false;
        stats.forEach(stat => {
          if (stat.type !== "inbound-rtp" || (stat.kind || stat.mediaType) !== "audio") return;
          packets += stat.packetsReceived || 0;
          if (Number.isFinite(stat.totalAudioEnergy)) {
            energy += stat.totalAudioEnergy;
            measured = true;
          }
        });
        const now = Date.now();
        if (packets > this.packets) this.lastPacket = now;
        if (energy > this.energy) this.lastSound = now;
        this.packets = packets;
        this.energy = energy;
        if (now - this.lastPacket > 4500) return this.audioMessage("No audio packets from the doorbell.");
        else if (measured && now - this.lastSound > 6000) this.audioMessage("Audio connected · No sound detected at the door.");
        else if (measured && energy > 0) this.audioMessage("Receiving sound from the door");
        else if (packets) this.audioMessage("Receiving audio packets");
      } catch { /* Some mobile players do not expose receiver statistics. */ }
      finally { this.checking = false; }
    }

    sound(muted) {
      const target = this.player;
      if (!target) return;
      this.disconnectOutput();
      if (!muted && this.outputContext?.state !== "running") this.prepareOutput();
      this.muted = muted;
      target.muted = muted;
      const media = target;
      this.listenLabel.textContent = muted ? "Listen" : "Mute sound";
      this.listen.setAttribute("aria-pressed", String(!muted));
      if (!muted) this.connectOutput(media);
      else this.showLevels();
      this.packets = this.energy = 0;
      this.lastPacket = this.lastSound = Date.now();
      this.audioMessage("");
      const token = this.soundAttempt = Symbol();
      if (muted || !media.play || !media.paused) return;
      media.play()?.catch(error => {
        if (!this.isConnected || token !== this.soundAttempt ||
            this.player !== target || error.name === "AbortError") return;
        if (error.name === "NotAllowedError") {
          try {
            if (this.routeToSpeakers()) {
              media.play()?.catch(() => {
                if (this.player === media) this.audioMessage("Playback blocked. Tap Listen to retry.");
              });
              return;
            }
          } catch { this.disconnectOutput(); }
        }
        this.sound(true);
        this.audioMessage("Sound blocked. Tap Listen to retry.");
        media.play()?.catch(() => {});
      });
    }

    async checkTalk() {
      const session = this.call;
      if (!session?.live || session.checking || session.paused) return;
      if (session.track?.muted) {
        this.note.textContent = "Microphone interrupted · Check the phone’s audio input";
        return;
      }
      if (!session.peer?.getStats) return;
      session.checking = true;
      try {
        const stats = await session.peer.getStats();
        if (session !== this.call || session.signal.aborted || session.paused) return;
        let packets = 0, measured = false, energy = 0;
        stats.forEach(stat => {
          if ((stat.kind || stat.mediaType) !== "audio") return;
          if (stat.type === "outbound-rtp") packets += stat.packetsSent || 0;
          if (stat.type === "media-source" && Number.isFinite(stat.totalAudioEnergy)) {
            measured = true;
            energy += stat.totalAudioEnergy;
          }
        });
        const now = Date.now();
        if (packets > session.sent) session.lastSent = now;
        if (energy > session.energy) session.lastInput = now;
        session.sent = packets;
        session.energy = energy;
        const label = now - session.lastSent > 4500 ? "No outgoing audio packets · Stop and retry Talk" :
          measured && now - session.lastInput > 5000 ? "No microphone sound detected · Check your input" :
          packets && measured && energy > 0 ? "Sending microphone sound" :
          packets ? "Sending audio packets" : "Microphone on";
        if (this.note.textContent !== label) this.note.textContent = label;
      } catch { /* Some browsers expose only microphone permission state. */ }
      finally { session.checking = false; }
    }

    micOn(track) {
      const session = this.call;
      if (!session || session.signal.aborted || session.live) return;
      session.live = true;
      if (session.ring && session.owner === current()?.connection)
        command(this.camera, "pickup", {ring:session.ring}).catch(() => {});
      session.track = track;
      session.sent = session.energy = 0;
      session.lastInput = session.lastSent = Date.now();
      this.note.textContent = "Microphone on";
      this.controls();
      // Analyse the existing outbound track only. Never route it to the speakers.
      if (!track || !session.context || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
      try {
        const source = session.context.createMediaStreamSource(new MediaStream([track]));
        session.stopMeter = watchBands(session.context, source, this.meter, () => session.paused || track.muted);
      } catch { /* Browsers without analyser support still show the active mic. */ }
    }
    controls() {
      this.showLevels();
      this.pauseMic.hidden = !this.call?.live || !this.call.track;
      this.pauseMic.textContent = this.call?.paused ? "Resume mic" : "Mute mic";
      this.pauseMic.setAttribute("aria-pressed",String(!!this.call?.paused));
      this.updateStatus();
      const active = !!this.call;
      this.talk.dataset.mic = this.call?.paused ? "paused" : this.call?.live ? "on" : active ? "pending" : "off";
      this.talk.setAttribute("aria-pressed", String(!!this.call?.live && !this.call.paused));
      this.talkLabel.textContent = this.call?.live ? "Stop talking" : active ? "Cancel" : "Talk";
      this.talk.disabled = false;
      if (active) return;
      let reason = "";
      if (this.playback !== "Live · Direct") reason = "Waiting for direct video…";
      else if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia)
        reason = "Talk needs HTTPS and browser microphone support.";
      else if (!this.preview?.sender?.replaceTrack)
        reason = "Camera did not negotiate a speaker channel.";
      this.talk.disabled = !!reason;
      this.note.textContent = reason || "Microphone off · Tap Talk to speak";
    }

    releasePlayer() {
      clearTimeout(this.watchdog);
      this.preview?.abort();
      this.preview = null;
      this.disconnectOutput();
      this.audioPeer = null;
      this.audioMessage("");
      const old = this.player;
      this.player = null;
      if (old?.tagName === "VIDEO") old.srcObject = null;
      old?.remove();
    }

    async start() {
      if (this.talk.disabled || document.hidden || !this.isConnected || this.call) return;
      broadcast?.abort();
      if (!this.explicitMute) {
        // Unlock playback on the user's gesture, before awaiting HA.
        this.prepareOutput();
        this.muted = false;
        if (!this.listen.disabled) this.sound(false);
      }
      const session = this.call = new AbortController();
      try {
        const audio = navigator.audioSession;
        if (audio && audio.type !== "play-and-record") {
          const previous = audio.type;
          audio.type = "play-and-record";
          session.signal.addEventListener("abort", () => {
            try { if (audio.type === "play-and-record") audio.type = previous; } catch {}
          }, {once:true});
        }
      } catch { /* Other browsers select the audio session automatically. */ }
      session.ring = this.ringReport?.ring;
      session.owner = current()?.connection;
      if (!matchMedia("(prefers-reduced-motion: reduce)").matches && window.AudioContext) {
        try {
          session.context = new AudioContext();
          session.context.resume().catch(() => {});
        } catch { /* Meter is optional. */ }
      }
      session.signal.addEventListener("abort", () => {
        session.stopMeter?.();
        session.context?.close().catch(() => {});
        this.meter.hidden = true;
      }, {once:true});
      this.controls();
      this.note.textContent = "Connecting microphone…";
      const fail = error => {
        if (session.signal.aborted || this.call !== session) return;
        this.stop();
        this.note.textContent = ({
          NotAllowedError: "Microphone permission denied.",
          NotFoundError: "No microphone found on this device.",
          NotReadableError: "Microphone unavailable. Check other apps using it.",
          RouteChanged: "Cannot verify this doorbell. Close and reopen live view.",
          SpeakerBusy: "The doorbell speaker is in use."
        })[error?.name] || "Talk connection failed. Check the doorbell audio stream.";
      };
      try {
        if (releasing.has(this.camera)) await releasing.get(this.camera);
        if (this.preview?.detached) await this.preview.detached;
        if (session.signal.aborted) return;
        await command(this.camera, "talk");
        if (session.signal.aborted) return;
        const renew = setInterval(() => command(this.camera, "talk").catch(fail), 5000);
        session.signal.addEventListener("abort", () => clearInterval(renew), { once: true });
        // Only the existing, authorized direct peer can carry the microphone.
        const direct = this.preview;
        if (!direct?.sender || !await command(this.camera,"keep_audio",{subscription:direct.subscription}))
          return fail({name:"RouteChanged"});
        if (session.signal.aborted) return;
        if (direct !== this.preview || document.hidden || !this.isConnected ||
            session.owner !== current()?.connection || direct.peer.connectionState !== "connected")
          return fail({name:"RouteChanged"});
        const timeout = setTimeout(() => fail({name:"TimeoutError"}), 20000);
        session.signal.addEventListener("abort", () => clearTimeout(timeout), {once:true});
        const mic = await microphoneFor(session.signal, fail);
        if (session.signal.aborted) return;
        if (document.hidden || !this.isConnected || session.owner !== current()?.connection) return this.stop();
        const preview = this.preview;
        if (preview?.sender?.replaceTrack && preview.peer.connectionState === "connected") {
          const sender = preview.sender;
          const [track] = mic.getAudioTracks();
          session.preview = preview;
          // Detach even if Cancel arrives while replaceTrack is in flight. The
          // browser queues sender operations in order and abort stops capture.
          session.signal.addEventListener("abort", () => {
            releaseSender(preview, sender);
          }, {once:true});
          try {
            await sender.replaceTrack(track);
          } catch {
            preview.sender = null;
          }
          if (session.signal.aborted) return;
          if (preview !== this.preview || document.hidden || !this.isConnected ||
              session.owner !== current()?.connection || track.readyState === "ended") return this.stop();
          if (preview.sender) {
            clearTimeout(timeout);
            session.peer = preview.peer;
            track.enabled = true;
            this.micOn(track);
            return;
          }
          session.preview = null;
        }
        return fail({name:"RouteChanged"});
      } catch (error) { fail(error?.code === "busy" ? {name: "SpeakerBusy"} : error); }
    }

    stop() {
      const call = this.call;
      if (!call) return;
      this.call = null;
      call.abort();
      if (current()?.connection === call.owner) releaseSpeaker(this.camera, "end");
      this.controls();
    }

    dismiss() {
      this.remove();
    }

    disconnectedCallback() {
      this.stop();
      this.releasePlayer();
      this.outputContext?.close().catch(() => {});
      this.outputContext = null;
      this.view.replaceChildren();
      if (active === this) {
        active = undefined;
        for (const card of cards) card.speakerControls();
      }
      this.hostSlot?.refresh?.();
      if (this.hostSlot?.kind === "dashboard" && !this.hostSlot.childElementCount) this.hostSlot.remove();
    }
  }
  customElements.define("tuya-intercom-view", LiveView);

  const cards = new Set();
  const pending = new Map();

  // Use a card where visible. Otherwise insert an in-flow row in the current
  // Lovelace view. Never navigate, create a dialog or steal keyboard focus.
  function callSlot(camera) {
    const matches = [...cards].filter(card => card.camera === camera && card.isConnected);
    const visible = matches.find(card => {
      const rect = card.getBoundingClientRect();
      return rect.width && rect.top >= 0 && rect.top < innerHeight - 56;
    });
    if (visible) return visible.$("inline");
    const roots = [root().shadowRoot];
    let container;
    for (const parent of roots) {
      container = parent.querySelector("hui-view-container#view, hui-root #view");
      if (container) break;
      for (const host of parent.querySelectorAll("home-assistant-main,ha-panel-lovelace,partial-panel-resolver,hui-root,ha-app-layout,ha-drawer")) {
        if (host.shadowRoot) roots.push(host.shadowRoot);
      }
    }
    if (!container && matches.length) return matches[0].$("inline");
    const slot = document.createElement("div");
    slot.kind = "dashboard";
    slot.style.cssText = "display:block;width:min(720px,96%);margin:10px auto;position:sticky;top:calc(var(--header-height,56px) + 8px);z-index:3";
    (container || roots[0]).prepend(slot);
    return slot;
  }

  function clearCall(camera, result, keepSlot = false) {
    const entry = pending.get(camera);
    if (!entry) return;
    pending.delete(camera);
    clearTimeout(entry.timer);
    entry.banner.remove();
    if (entry.report) entry.report.result = result;
    if (entry.slot.kind === "dashboard") {
      if (!keepSlot) entry.slot.remove();
      else Object.assign(entry.slot.style, {position:"relative",top:"auto"});
    }
    entry.slot.refresh?.();
  }

  function openInline(camera, slot, listen, report) {
    if (document.hidden || !slot.isConnected || !current()?.states?.[camera] || !camera.startsWith("camera.") || !dashboard(current())) return;
    if (!report && backendTests.has(camera)) {
      for (const card of cards) if (card.camera === camera)
        card.$("bridgeNote").textContent = "Wait for the Home Assistant voice test to finish.";
      return;
    }
    clearCall(camera, "Opened", pending.get(camera)?.slot === slot);
    if (active?.camera === camera && active.parentNode === slot) return;
    broadcast?.abort();
    active?.dismiss();
    for (const card of cards) {
      card.dropAudio();
      if (card.camera === camera) card.clearBridge();
    }
    active = document.createElement("tuya-intercom-view");
    active.hostSlot = slot;
    active.ringReport = report;
    styleCall(active, slot, camera);
    slot.append(active);
    active.open(camera, listen);
    for (const card of cards) card.speakerControls();
  }

  function announce(camera, sensor, testSlot = null, ring, remaining = 30) {
    if (!current()?.states?.[camera] || !camera.startsWith("camera.")) return;
    const report = testSlot ? null : {time:new Date().toLocaleTimeString(), result:"Incoming call", ring};
    for (const card of cards) if (card.camera === camera) card.clearBridge();
    if (report) lastRings.set(camera, report);
    if (active?.camera === camera) {
      active.ringReport = report;
      active.tick();
      active.hostSlot.refresh?.();
      return;
    }
    const old = pending.get(camera);
    if (old && testSlot && old.report) return;
    const slot = testSlot || (old?.slot.isConnected && old.slot) || callSlot(camera);
    if (old) clearCall(camera, "Rang again", slot === old.slot);
    const banner = document.createElement("tuya-intercom-incoming");
    const shadow = banner.attachShadow({mode:"open"});
    shadow.innerHTML = `
      <style>
        :host{display:block;font:500 14px/1.3 var(--ha-font-family-body,system-ui)}
        .call{display:flex;align-items:center;gap:4px;background:linear-gradient(110deg,#072b31,#0d3844);
          color:white;padding:9px 10px;border:2px solid #6ff4c7;border-radius:16px}
        button{font:inherit;border:0;background:transparent;color:inherit;min-height:44px;cursor:pointer;border-radius:12px}
        button:focus-visible{outline:2px solid white}
        .answer{display:flex;flex:1;min-width:0;align-items:center;text-align:left;gap:14px;padding:7px}
        .icon{flex:none;display:grid;place-items:center;background:#76f6c4;color:#073b34;border-radius:50%;width:48px;height:48px}
        svg{width:24px;height:24px;fill:currentColor}
        b,small{display:block;overflow-wrap:anywhere} b{font-size:18px;letter-spacing:-.3px}
        small{color:#c6eee6;margin-top:3px;font-size:13px}
        .dismiss{width:44px;background:#ffffff12;font-size:24px}
        :host(:not([data-classic])) .call{background:var(--ha-card-background,var(--card-background-color,#fff));
          color:var(--primary-text-color,#202124);border-color:var(--primary-color,#007bad)}
        :host(:not([data-classic])) small{color:var(--secondary-text-color,#60666c)}
        :host(:not([data-classic])) .icon{background:var(--primary-color,#007bad);color:var(--text-primary-color,white)}
        :host(:not([data-classic])) button:focus-visible{outline-color:var(--primary-color)}
        @media(prefers-reduced-motion:no-preference){
          :host([data-classic]) .call{animation:glow 1.4s ease-in-out infinite}
          .icon{animation:pulse 1.4s ease-out infinite}
          svg{animation:ring 1.4s ease-in-out infinite}
          @keyframes glow{50%{border-color:#318981;box-shadow:inset 0 0 32px #3bf9ba2b}}
          @keyframes pulse{0%{box-shadow:0 0 0 0 #5ef7bd99}85%,100%{box-shadow:0 0 0 11px #5ef7bd00}}
          @keyframes ring{0%,35%,100%{transform:rotate(0)}9%,25%{transform:rotate(13deg)}17%{transform:rotate(-15deg)}}
        }
      </style>
      <div class="call" role="group" aria-label="Doorbell">
        <button class="answer"><span class="icon" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M6.6 10.8a15 15 0 0 0 6.6 6.6l2.2-2.2a1 1 0 0 1 1-.23 12 12 0 0 0 3.6.57 1 1 0 0 1 1 1V20a1 1 0 0 1-1 1A17 17 0 0 1 3 4a1 1 0 0 1 1-1h3.5a1 1 0 0 1 1 1 12 12 0 0 0 .57 3.6 1 1 0 0 1-.24 1.02Z"/></svg></span>
        <span role="status"><b></b><small></small></span></button>
        <button class="dismiss" aria-label="Dismiss incoming call on this screen">×</button>
      </div>`;
    shadow.querySelector("b").textContent = testSlot ? "Incoming call · Test" : "Incoming call";
    shadow.querySelector("small").textContent = (current().states[camera].attributes.friendly_name || camera) + " · Tap to view and listen";
    shadow.querySelector(".answer").onclick = () => openInline(camera, slot, true, report);
    shadow.querySelector(".dismiss").onclick = () => clearCall(camera, "Dismissed");
    const timer = setTimeout(() => clearCall(camera, "Missed call"), remaining * 1000);
    pending.set(camera, {slot,banner,timer,report,sensor});
    styleCall(banner, slot, camera);
    slot.append(banner);
    slot.refresh?.();
  }
  function sync() {
    const hass = current();
    if (broadcast && (document.hidden || broadcast.path !== viewPath() || connection !== hass?.connection || !dashboard(hass) || hass.connection?.connected === false))
      broadcast.abort();
    for (const [camera, call] of pending) {
      if (connection !== hass?.connection || hass?.connection?.connected === false ||
          !hass?.states?.[camera] || (call.sensor && !hass.states[call.sensor]) ||
          !dashboard(hass) || !call.banner.isConnected) clearCall(camera, "Missed call");
    }
    if (active && (document.hidden || active.path !== viewPath() || connection !== hass?.connection || !hass?.states?.[active.camera] ||
        !dashboard(hass) || hass.connection?.connected === false)) active.dismiss();
    active?.tick();
    if (connection === hass?.connection) return;
    lastRings.clear();
    for (const badge of captions) badge.clear();
    unsubscribe?.().catch(() => {});
    unsubscribe = undefined;
    connection = hass?.connection;
    if (!connection) return;
    const owner = connection;
    owner.subscribeMessage(({ camera, sensor, detection, levels, ring, picked_up }) => {
      const latest = current();
      if (latest?.connection !== owner || !dashboard(latest) || !latest.states?.[camera]) return;
      if (levels !== undefined) {
        if (!document.hidden) for (const card of cards)
          if (card.camera === camera && card.data?.admin && card.data.monitoring)
            card.meter(levels);
      } else if (detection !== undefined) {
        for (const badge of captions) badge.update(camera, detection);
      } else if (picked_up) {
        const report = lastRings.get(camera);
        if (!ring || !latest.states?.[sensor] || report?.ring !== ring) return;
        report.pickedUp = true;
        report.result = "Answered in HA";
        if (pending.get(camera)?.report === report) clearCall(camera, report.result);
        for (const card of cards) if (card.camera === camera) card.refresh();
      } else if (latest.states?.[sensor]) {
        broadcast?.abort();
        announce(camera, sensor, null, ring);
      }
    }, { type: "tuya_intercom/subscribe", audio: true, calls: true, levels: true }).then(remove => {
      if (owner === connection) unsubscribe = remove;
      else remove();
    }).catch(() => {
      setTimeout(() => { if (connection === owner) connection = undefined; }, 30000);
    });
  }
  window.addEventListener("pagehide", () => {
    broadcast?.abort();
    active?.dismiss();
    for (const camera of pending.keys()) clearCall(camera, "Missed call");
  });
  document.addEventListener("visibilitychange", sync);
  window.addEventListener("location-changed", sync);
  window.addEventListener("popstate", sync);
  setInterval(sync, 1000);
  sync();

  const settingLabels = {
    motion_sensitivity: {"0": "Low", "1": "Medium", "2": "High"},
    record_mode: {"1": "Events", "2": "Continuous"}
  };
  class IntercomCard extends HTMLElement {
    static getStubConfig(hass) {
      const entities = hass.entities || {};
      const devices = Object.values(hass.states)
        .filter(s => s.entity_id.startsWith("binary_sensor.") && s.attributes.source_entity)
        .map(s => entities[s.attributes.source_entity]?.device_id).filter(Boolean);
      const cameras = Object.keys(hass.states).filter(id => id.startsWith("camera.") &&
        devices.includes(entities[id]?.device_id));
      return { entity: cameras.length === 1 ? cameras[0] : "camera.front_door" };
    }
    getCardSize() { return this.$("controls")?.open ? 11 : 4; }
    constructor() {
      super();
      this.attachShadow({ mode: "open" });
      this.$ = id => this.shadowRoot.getElementById(id);
    }
    setConfig(config) {
      if (!config.entity?.startsWith("camera.")) throw Error("Choose a camera entity.");
      this.clearBridge();
      this.dropVideo();
      this.dropAudio();
      this.dismissedMail = this.mailLink = this.mailNoticeTime = null;
      this.cast?.abort();
      this.camera = config.entity;
      this.pendingAction = this.pendingSetting = null;
      this.data = null;
      this.videoKey = this.sdMode = null;
      this.stamp = null;
      this.version = (this.version || 0) + 1;
      this.shadowRoot.innerHTML = `
        <style>
          ${captionStyle}
          tuya-sound-caption{width:fit-content;margin:12px auto 0}
          :host{display:block}
          ha-card{display:block;overflow:hidden;color:var(--primary-text-color);font-size:14px;
            --line:var(--divider-color,#808c9633);--soft:var(--secondary-text-color,#71818f)}
          .hero{background:radial-gradient(ellipse at top right,#154962,transparent 78%),#0a1d30;
            color:white;padding:18px 18px 16px}
          #inline:not(:empty) + .hero{display:none}
          #inline:empty{display:none}
          #inline:not(:empty) ~ #mailNotice{display:none}
          #mailNotice{display:flex;flex-wrap:wrap;gap:10px;align-items:center;padding:12px 14px;
            background:#116b8115;border-bottom:1px solid var(--line)}
          #mailNotice ha-icon{color:var(--primary-color);--mdc-icon-size:24px}
          #mailNotice div{flex:1;min-width:0;font-size:14px}
          #mailNotice small{display:block;color:var(--soft);margin-top:3px}
          #mailPlay{background:#12687c;color:white;border-radius:22px;min-width:70px;padding:0 12px}
          #mailProgress{display:flex;width:100%;align-items:center;gap:10px;font-size:13px;padding:0;
            font-variant-numeric:tabular-nums;color:var(--soft)}
          #mailSeek{flex:1;min-width:0;min-height:32px;accent-color:var(--primary-color,#12687c);padding:0;margin:0}
          #mailHint:not(:empty){width:100%;font-size:13px;color:var(--soft)}
          #mailHint:empty{display:none}
          #mailDismiss{background:transparent;font-size:20px;padding:0 8px}
          .identity,.actions,.row,.bar,.pair{display:flex;align-items:center;gap:10px}
          .identity img{width:54px;height:54px;object-fit:contain}
          .identity div{flex:1;min-width:0}
          .idle{display:flex;align-items:center;gap:6px;padding:6px 10px;border-radius:18px;
            color:#d5e7f0;background:#ffffff10;font-size:13px;font-weight:600}
          .idle::before{content:"";width:7px;height:7px;border-radius:50%;background:#a5bece}
          strong{font-size:21px;line-height:1.2;display:block;overflow-wrap:anywhere;letter-spacing:-.35px}
          .hero small{color:#bfdae7;display:block;margin-top:5px}
          .actions{margin-top:16px;display:grid;grid-template-columns:1.2fr 1fr}
          .actions button{display:flex;gap:7px;align-items:center;justify-content:center;min-height:44px;padding:0 6px}
          .actions ha-icon{--mdc-icon-size:19px}
          #live{color:#032533;background:#64e1f5}
          #test{background:#ffffff0c;color:white;border:1px solid #ffffff45}
          #ringResult:not(:empty){display:block;padding:11px 18px;color:var(--soft);border-bottom:1px solid var(--line)}
          #bridgeNote:not(:empty){display:block;padding:10px 18px;line-height:1.45;background:var(--secondary-background-color)}
          summary,button,select{cursor:pointer}
          button,select,input{font:inherit;border:0;background:var(--secondary-background-color,#eef2f6);
            color:inherit;border-radius:12px;min-height:40px;padding:0 12px;max-width:100%;box-sizing:border-box}
          button{font-weight:600} button:disabled,select:disabled{cursor:default;opacity:.55}
          button:focus-visible,summary:focus-visible,select:focus-visible{outline:2px solid var(--primary-color);outline-offset:2px}
          .appearance{box-sizing:border-box;padding:8px 17px;border-top:1px solid var(--line)}
          :host(:not([data-classic])) .hero{color:var(--primary-text-color);background:var(--ha-card-background,var(--card-background-color,transparent))}
          :host(:not([data-classic])) .hero small,:host(:not([data-classic])) .idle{color:var(--soft)}
          :host(:not([data-classic])) .idle{background:var(--secondary-background-color)}
          :host(:not([data-classic])) .idle::before{background:currentColor}
          :host(:not([data-classic])) #test{background:var(--secondary-background-color);color:var(--primary-text-color);border-color:var(--line)}
          :host(:not([data-classic])) :is(#live,#snapshot,#answerSave,#mailPlay,button[aria-checked=true]){
            background:var(--primary-color,#007bad);color:var(--text-primary-color,white)}
          :host(:not([data-classic])) #mailNotice{background:var(--secondary-background-color)}
          :host(:not([data-classic])) #sdTimeline i{background:var(--primary-color)}
          :host(:not([data-classic])) #sdSeek{accent-color:var(--primary-color)}
          #controls>summary{padding:0 17px;min-height:50px}
          #controls>summary::after{margin-left:auto}
          #controls[open]>summary{background:var(--secondary-background-color,#808c9612)}
          #controls>details{border-top:1px solid var(--line);padding:0 17px}
          summary{min-height:50px;display:flex;align-items:center;gap:10px;font-weight:600;list-style:none}
          summary:focus-visible{outline-offset:-3px}
          summary::-webkit-details-marker{display:none}
          summary::after{content:"";width:7px;height:7px;flex:none;margin-right:4px;color:var(--soft);
            border-right:2px solid currentColor;border-bottom:2px solid currentColor;transform:rotate(-45deg)}
          details[open]>summary::after{transform:rotate(45deg)}
          @media(prefers-reduced-motion:no-preference){summary::after{transition:transform .16s ease}}
          summary span{margin-left:auto;text-align:right;color:var(--soft);font-size:12px;font-weight:500}
          summary ha-icon{color:var(--primary-color);--mdc-icon-size:21px}
          .row{width:100%;justify-content:space-between;flex-wrap:wrap;min-height:44px}
          .row>span{flex:1;min-width:90px}
          .row select{max-width:56%;font-size:13px}
          .row button[role=switch]{min-width:80px;border-radius:22px;font-size:13px;
            display:inline-flex;align-items:center;justify-content:space-between;gap:6px}
          button[role=switch]::before{content:"";width:17px;height:17px;border-radius:50%;
            background:var(--soft);opacity:.75}
          button[aria-checked=true]::before{order:1;background:#fff;opacity:1}
          #speaker{text-transform:capitalize}
          button[aria-checked=true],#snapshot{background:#12687c;color:white}
          .bar{width:100%;justify-content:space-between;font-size:12px;font-weight:600;letter-spacing:.07em;text-transform:uppercase}
          .bar small{letter-spacing:0;text-transform:none;color:var(--soft);font-weight:400}
          .split{border-top:1px solid var(--line);margin-top:8px;padding-top:16px}
          meter{width:100%;height:10px;accent-color:var(--primary-color)}
          #photosInfo,#settingStatus:not(:empty){padding:9px 11px;background:var(--secondary-background-color);border-radius:10px}
          #settingStatus:empty{display:none}
          .pair{width:100%;flex-wrap:wrap}.pair button{flex:auto}
          #clear{color:var(--error-color);background:transparent}
          #older,#newer{padding:0 10px}
          #taken{color:var(--soft);flex:1;text-align:center}
          .empty{display:grid;justify-items:center;gap:10px;padding:15px 4px;text-align:center;color:var(--soft);width:100%}
          .empty ha-icon{--mdc-icon-size:32px}
          section{display:flex;gap:8px;flex-wrap:wrap;align-items:center;padding:4px 0 16px}
          p,small{margin:0;font-size:13px;line-height:1.45}
          p{width:100%;color:var(--soft)}
          #photo{width:100%;border-radius:12px}
          #movie{width:100%;border-radius:12px;background:#091623;max-height:50vh}
          #videoSave{display:block;text-align:center;color:var(--primary-color);padding:10px}
          #clipList,#sdList,#sdSeek,#sdTimeline,#sdTools{width:100%;min-width:0}
          #sdTimeline{position:relative;height:22px;background:var(--secondary-background-color);border-radius:6px;overflow:hidden}
          #sdTimeline i{position:absolute;top:3px;bottom:3px;background:#039bb1;border-radius:2px;min-width:2px}
          #sdTools{display:grid;gap:10px} #sdSeek{accent-color:#039bb1}
          #sdProgress{display:flex;gap:12px;align-items:center;font-size:13px;font-variant-numeric:tabular-nums}
          #sdBar{min-width:40px;width:0;flex:1;height:10px;accent-color:var(--primary-color)}
          #clipDelete{color:var(--error-color)}
          #sentinelWarning{box-sizing:border-box;padding:8px 12px;color:inherit;border-inline-start:4px solid var(--warning-color,#f5a623);
            background:color-mix(in srgb,var(--warning-color,#f5a623) 12%,transparent)}
          #labels{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));max-height:172px;overflow:auto;width:100%}
          label{display:flex;gap:6px;align-items:center}
          #player label{width:100%;flex-wrap:wrap}
          #level,#voiceLevel{flex:1;min-width:90px;accent-color:var(--primary-color)}
          #answering .voiceLevel{display:flex;flex-wrap:wrap}
          #levelValue{font-variant-numeric:tabular-nums}
          #labels input{min-height:22px}
          #soundStats{width:100%;padding:12px;box-sizing:border-box;background:var(--secondary-background-color,#eef2f6);border-radius:14px}
          #soundStats .bar{font-size:13px;font-variant-numeric:tabular-nums}
          #soundMeter{display:flex;align-items:end;gap:5px;height:38px;margin:10px 0}
          #soundMeter i{flex:1;height:100%;transform-origin:bottom;transform:scaleY(.06);
            background:linear-gradient(#59dcbe,#0586aa);border-radius:4px}
          @media(prefers-reduced-motion:no-preference){#soundMeter i{transition:transform .24s ease-out}}
          #soundHistory{padding:0;margin:4px 0 0;list-style:none;max-height:155px;overflow:auto}
          #soundHistory li{display:grid;grid-template-columns:1fr auto auto;gap:12px;border-top:1px solid var(--line);
            padding:7px 0;align-items:center;font-size:13px;font-variant-numeric:tabular-nums;text-transform:capitalize}
          #soundHistory time,#soundStats small{color:var(--soft)}
          #soundStats small{display:block;line-height:1.5}
          #announceText{flex:1;min-width:140px}
          #answering label{display:grid;width:100%;font-size:13px;font-weight:600;min-width:0}
          #answering :is(input,select,audio){width:100%;min-width:0;font-weight:400}
          #answering audio{height:42px}
          #answering .bar{margin-top:10px}
          #answerSave{background:#12687c;color:white}
          #mailDelete{background:transparent;color:var(--error-color)}
          #mailbox{width:100%;min-width:0;padding:0}
          #answerError:not(:empty){color:var(--error-color)}
          #error:not(:empty){display:block;padding:12px 18px;color:var(--error-color)}
          @media (hover:hover){button:not(:disabled):hover{filter:brightness(1.1)}summary:hover{color:var(--primary-color)}}
          [hidden]{display:none!important}
        </style>
        <ha-card>
          <div id="inline"></div>
          <div class="hero">
            <div class="identity">
              <img src="/tuya_intercom/icon.png" alt="">
              <div><strong id="name"></strong><small id="storage">Checking storage…</small></div>
              <span id="localState" class="idle" title="Live view on this screen is closed">View closed</span>
            </div>
            <div class="actions">
              <button id="live"><ha-icon icon="mdi:video-outline"></ha-icon>Live view</button>
              <button id="test" title="Show a test call on this screen only"><ha-icon icon="mdi:bell-outline"></ha-icon>Test call</button>
            </div>
            <tuya-sound-caption id="caption"></tuya-sound-caption>
          </div>
          <div id="mailNotice" hidden>
            <ha-icon icon="mdi:voicemail"></ha-icon>
            <div role="status"><b id="mailTitle"></b><small id="mailWhen"></small></div>
            <button id="mailPlay" aria-label="Play saved voicemail">Play</button>
            <button id="mailDismiss" aria-label="Dismiss voicemail notice">×</button>
            <audio id="mailQuick" preload="metadata" hidden></audio>
            <section id="mailProgress" hidden>
              <input type="range" id="mailSeek" aria-label="Voicemail position" min="0" value="0" step="0.1">
              <span id="mailTime"></span>
            </section>
            <span id="mailHint" role="status"></span>
          </div>
          <small id="ringResult" role="status"></small>
          <small id="bridgeNote" role="status"></small>
          <details id="controls">
            <summary><ha-icon icon="mdi:tune-variant"></ha-icon>Intercom controls</summary>
            <label class="row appearance"><span>Theme</span>
              <select id="appearance" aria-label="Intercom theme">
                <option value="ha">Home Assistant</option>
                <option value="classic">Classic</option>
              </select>
            </label>
          <details id="record">
            <summary><ha-icon icon="mdi:motion-sensor"></ha-icon>Recording &amp; motion<span id="motionState"></span></summary>
            <section>
              <div class="bar">Motion detection</div>
              <div class="row" hidden><span>Motion alarm</span><button id="motion_switch" role="switch" aria-label="Motion alarm"></button></div>
              <label class="row" hidden><span>Sensitivity</span><select id="motion_sensitivity"></select></label>
              <p id="motionTip"></p>
              <div class="bar split">SD card<small id="space"></small></div>
              <meter id="usage" min="0" max="1" aria-label="SD space used" hidden></meter>
              <label class="row" hidden><span>Record mode</span><select id="record_mode"></select></label>
              <div class="row" hidden><span>Motion recording</span><button id="motion_record" role="switch" aria-label="Motion recording"></button></div>
              <div class="row" hidden><span>Video recording</span><button id="record_switch" role="switch" aria-label="Video recording"></button></div>
              <p id="recordTip"></p>
              <p id="settingStatus" role="status"></p>
            </section>
          </details>
          <details id="videos" hidden>
            <summary><ha-icon icon="mdi:movie-open-play-outline"></ha-icon>Recordings<span id="clipCount"></span></summary>
            <section>
              <div class="pair"><button id="localTab">HA clips</button><button id="sdTab">SD card</button></div>
              <p id="videoInfo" role="status"></p>
              <div id="sdProgress" hidden><progress id="sdBar" aria-label="SD playback progress"></progress><span id="sdElapsed"></span></div>
              <div id="localTools" class="pair">
                <select id="clipList" aria-label="Private Home Assistant clips"></select>
                <button id="clipPlay">Open clip</button><button id="clipDelete">Delete</button>
              </div>
              <div id="sdTools" hidden>
                <div class="pair"><input type="date" aria-label="SD recording date" id="sdDay"><button id="sdBrowse">Load day</button></div>
                <div class="pair"><button id="sdMonth" title="List dates with recordings in the selected month">Find days</button>
                  <select id="sdDates" hidden aria-label="Days with SD recordings"></select></div>
                <div id="sdTimeline" hidden aria-label="Recorded times over 24 hours"></div>
                <select id="sdList" hidden aria-label="SD recording"></select>
                <input id="sdSeek" hidden type="range" min="0" step="1" aria-label="Start time within recording">
                <div class="pair"><button id="sdShort" hidden>Preview 10s</button>
                  <button id="sdPlay" hidden>Open recording</button></div>
              </div>
              <video id="movie" controls playsinline hidden preload="metadata"></video>
              <a id="videoSave" hidden>Download MP4</a>
            </section>
          </details>
          <details id="photos">
            <summary><ha-icon icon="mdi:image-multiple-outline"></ha-icon>Motion gallery<span id="count"></span></summary>
            <section>
              <div class="row" hidden><span>Save motion photos</span><button hidden role="switch" aria-label="Save motion photos" id="capture"></button></div>
              <p id="photosInfo" role="status"></p>
              <p id="motionReport" hidden></p>
              <div id="empty" class="empty" hidden><ha-icon icon="mdi:image-outline"></ha-icon>No photos saved yet</div>
              <img id="photo" alt="Doorbell snapshot" hidden>
              <div class="pair" id="browse" hidden><button id="older">Older</button><small id="taken"></small><button id="newer">Newer</button></div>
              <div class="pair"><button id="snapshot" hidden>Take photo</button><button hidden id="clear">Clear gallery</button></div>
              <p>Home Assistant stores the latest 20 photos. Open Recordings for videos.</p>
            </section>
          </details>
          <details>
            <summary><ha-icon icon="mdi:bullhorn-outline"></ha-icon>Speaker<span id="speaker"></span></summary>
            <section>
              <p id="speakerInfo"></p>
              <section id="player" hidden>
                <button id="chime">Test chime</button><button id="castChime" hidden>WebRTC chime</button><button id="halt">Stop</button>
                <p id="chimeState" role="status"></p>
                <label>Chimes &amp; media <output id="levelValue" for="level"></output><input id="level" type="range" min="0" max="100" value="40"></label>
                <select id="voice" aria-label="Text to speech provider"></select>
                <input id="announceText" maxlength="200" placeholder="Announcement" aria-label="Announcement">
                <button id="announce">Announce</button>
                <p>The selected speech provider processes this text.</p>
              </section>
            </section>
          </details>
          <details id="answering" hidden>
            <summary><ha-icon icon="mdi:voicemail"></ha-icon>Answering service<span id="answerState"></span></summary>
            <section>
              <p id="answerInfo" role="status"></p>
              <label>Local voice pipeline<select id="pipeline"></select></label>
              <label class="voiceLevel">Voice volume <output id="voicePercent" for="voiceLevel"></output>
                <input type="range" id="voiceLevel" min="1" max="100" value="65">
              </label>
              <p>Preview plays here. Close Live view before testing the outdoor speaker. Automatic answering still waits for an unanswered ring.</p>
              <div class="pair"><button id="previewVoice">Preview here</button><button id="voiceTest">Test voice at door</button></div>
              <p id="sampleState" role="status"></p>
              <div class="bar split">WebRTC announcement</div>
              <p>Send a message from this dashboard with Live view closed. Leave blank for a short voice test.</p>
              <input id="castText" maxlength="180" aria-label="WebRTC announcement" placeholder="Optional message">
              <button id="cast">Speak via WebRTC</button>
              <p id="castState" role="status"></p>
              <label>Public delivery instructions (optional)
                <input id="delivery" maxlength="160" placeholder="Leave blank to offer voicemail">
              </label>
              <p><span id="pickupDelay"></span> Talk takes over. Visitors can ask about deliveries, contacting the owner, time and date. Never enter access codes or private details.</p>
              <div class="pair"><button id="answerSave">Enable</button><button id="answerOff" hidden>Turn off</button></div>
              <div class="bar split">Private voicemail<small id="mailCount"></small></div>
              <p>HA keeps the latest 10 messages for administrators. Each can be up to 30 seconds long.</p>
              <section id="mailbox" hidden>
                <label>Message<select id="mailList"></select></label>
                <div class="pair"><button id="mailLoad">Load message</button><button id="mailDelete">Delete</button></div>
                <audio id="mailAudio" controls preload="none" hidden></audio>
              </section>
              <p id="answerError" role="alert"></p>
            </section>
          </details>
          <details>
            <summary><ha-icon icon="mdi:waveform"></ha-icon>Audio Sentinel<span id="sentinel"></span></summary>
            <section>
              <div id="soundStats" hidden>
                <div class="bar"><b id="soundCount"></b><span id="soundFrames"></span></div>
                <div id="soundMeter" role="img" aria-label="Doorbell audio levels from low to high frequencies">
                  <i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i>
                </div>
                <small id="soundHealth"></small>
                <small id="soundTotals"></small>
                <ol id="soundHistory" aria-label="Latest detections"></ol>
              </div>
              <p id="audioInfo" role="status" hidden></p>
              <p id="detection"></p>
              <section id="monitorSettings" hidden>
                <p>Monitoring uses the doorbell microphone even with dashboards closed and resumes after HA restarts. It pauses for calls, Live view and SD playback. Linked cameras can use Direct audio. The first start downloads the verified model. Only monitor where permitted.</p>
                <div id="labels"></div>
                <p id="sentinelWarning" role="note"><strong>Known issue</strong> — On affected models, the physical doorbell button won’t work while Sentinel is listening. Only enable Sentinel if you don’t need the doorbell to ring.</p>
                <label>Minimum score <input id="threshold" type="number" value="0.4" step="0.05" min="0.01" max="1"></label>
                <button id="monitor" aria-describedby="sentinelWarning"></button><button id="apply">Apply</button>
              </section>
            </section>
          </details>
          <details id="phoneAlerts" hidden>
            <summary><ha-icon icon="mdi:cellphone-message"></ha-icon>Phone alerts<span id="phoneState"></span></summary>
            <section>
              <p>Get alerts for rings and saved voicemail. Tap a voicemail alert to open this dashboard, then select Play. Only administrators can play messages. Tuya Smart alerts stay separate.</p>
              <label class="row">Companion app<select id="phoneTarget"></select></label>
              <label class="row">Notify me about<select id="phoneMode">
                <option value="voicemail">Voicemail only</option>
                <option value="rings">Rings only</option>
                <option value="both">Rings and voicemail</option>
              </select></label>
              <button id="phoneSave">Save phone alerts</button>
              <p id="phoneInfo" role="status"></p>
            </section>
          </details>
          <details id="signals" hidden>
            <summary><ha-icon icon="mdi:phone-check-outline"></ha-icon>Call diagnostics<span id="signalStatus"></span></summary>
            <section>
              <p>Watch this doorbell for two minutes. Only event labels and relative times stay in memory. No audio, video or call commands. The answering service keeps its current settings.</p>
              <p id="signalHelp"></p>
              <div class="pair">
                <button id="watchHA">Watch HA</button>
                <button id="watchApp">Watch HA + Tuya</button>
              </div>
              <p id="signalLog" style="white-space:pre-line" role="status"></p>
              <div id="pickupCheck" hidden>
                <strong>Tuya pickup</strong>
                <p>Check support or read the current call status using your linked Tuya account. Both checks are read-only.</p>
                <div class="pair">
                  <button id="checkPickup">Check support</button>
                  <button id="callStatus">Read call status</button>
                </div>
                <p id="pickupStatus" role="status"></p>
                <div id="pickupTest" hidden>
                  <p>For one new ring within five minutes of the check, an administrator tapping Talk within 30 seconds can send an answer to Tuya. End call closes HA media. This test cannot send a native hang-up.</p>
                  <button id="armPickup">Enable one pickup</button>
                </div>
              </div>
            </section>
          </details>
          </details>
          <small role="alert" id="error"></small>
        </ha-card>`;
      const el = this.$;
      el("inline").refresh = () => this.refresh();
      this.applyAppearance(classic(this.camera));
      el("appearance").onchange = () => {
        const useClassic = el("appearance").value === "classic";
        try {
          if (useClassic) localStorage.setItem(appearanceKey(this.camera), "classic");
          else localStorage.removeItem(appearanceKey(this.camera));
        } catch { /* Storage may be disabled in a private browser. */ }
        for (const card of cards) if (card.camera === this.camera) card.applyAppearance(useClassic);
        if (active?.camera === this.camera) active.toggleAttribute("data-classic", useClassic);
        pending.get(this.camera)?.banner.toggleAttribute("data-classic", useClassic);
      };
      el("controls").ontoggle = () => {
        if (el("controls").open) return;
        // Close private players and clear previews using each section's existing
        // cleanup. Live calls and background services are independent of this menu.
        for (const section of el("controls").querySelectorAll("details[open]")) section.open = false;
      };
      el("localTab").onclick = () => this.videoTab(false);
      el("sdTab").onclick = () => this.videoTab(true);
      el("videos").ontoggle = () => { if (!el("videos").open) this.dropVideo(); };
      el("clipList").onchange = () => this.dropVideo();
      el("sdBrowse").onclick = () => this.browseDay();
      el("sdMonth").onclick = () => this.browseMonth();
      el("sdDates").onchange = () => {
        if (!el("sdDates").value) return;
        el("sdDay").value = el("sdDates").value;
        this.videoTab(true);
      };
      el("sdDay").onchange = () => this.videoTab(true);
      el("sdList").onchange = () => this.selectTime(true);
      el("sdSeek").oninput = () => this.selectTime(false);
      el("clipPlay").onclick = () => this.openMovie(false);
      el("sdPlay").onclick = () => this.openMovie(true);
      el("sdShort").onclick = () => this.openMovie(true,10);
      el("clipDelete").onclick = async () => {
        const clip = el("clipList").value;
        if (!clip || !confirm("Delete this private Home Assistant clip? SD recordings will stay on the doorbell.")) return;
        this.dropVideo();
        try { await command(this.camera,"delete_clip",{clip}); this.fetch(); }
        catch { el("videoInfo").textContent = "Could not delete clip."; }
      };
      el("test").onclick = () => announce(this.camera, null, el("inline"));
      el("phoneSave").onclick = () => {
        const target = el("phoneTarget").value;
        const mode = el("phoneMode");
        if (target && !confirm("Send alerts to " + target.slice(11) + " (" + mode.selectedOptions[0].text +
            ")? Notifications may appear on the lock screen. No images or audio are included.")) return;
        this.fetch("phone",{target,path:target ? location.pathname : "",phone_mode:mode.value});
      };
      el("watchHA").onclick = () => this.fetch("call_check",{enabled:!this.data?.call_check?.active});
      el("watchApp").onclick = () => this.fetch("call_check",{enabled:true,native:true});
      el("checkPickup").onclick = () => this.fetch("check_pickup");
      el("callStatus").onclick = () => this.fetch("call_status");
      el("armPickup").onclick = () => this.fetch("arm_pickup",{enabled:!this.data?.feedback?.armed});
      el("live").onclick = () => openInline(this.camera, el("inline"), false);
      el("photos").ontoggle = () => this.photo();
      el("older").onclick = () => this.photo(1);
      el("newer").onclick = () => this.photo(-1);
      el("capture").onclick = () => this.fetch("capture", { enabled: !this.data.saving });
      el("snapshot").onclick = () => this.fetch("snapshot");
      el("answerSave").onclick = () => {
        const pipeline = el("pipeline").value;
        if (!pipeline || !window.confirm("Enable automatic answering? " + el("pickupDelay").textContent + " Verify your Wyoming speech services run locally and the greeting is audible. Visitors can hear your delivery instructions. After a recording notice, requested messages are kept in HA and may be included in backups. This setting survives restarts.")) return;
        this.fetch("answer", {enabled:true, pipeline, delivery:el("delivery").value.trim()});
      };
      el("answerOff").onclick = () => this.fetch("answer", {enabled:false, delivery:this.data.answer.delivery});
      el("previewVoice").onclick = () => this.previewVoice();
      el("voiceLevel").oninput = e => { el("voicePercent").value = e.target.value + "%"; };
      el("voiceLevel").onchange = async e => {
        if (this.pendingAction) return;
        const level = +e.target.value;
        e.target.blur();
        await this.fetch("voice_volume", {voice_percent:level});
      };
      const confirmSend = text => !active && !this.pendingAction && !backendTests.has(this.camera) && window.confirm(text);
      el("voiceTest").onclick = () => {
        if (this.cast) return this.cast.abort();
        if (confirmSend("Play a short voice test at the door at " + el("voiceLevel").value + "%?")) {
          el("answerError").textContent = "";
          el("castState").textContent = "";
          this.testAtDoor();
        }
      };
      el("cast").onclick = () => {
        if (this.cast) return this.cast.abort();
        if (confirmSend("Send this voice message or test to the doorbell at " + el("voiceLevel").value + "%?")) this.speak();
      };
      el("mailList").onchange = () => { if (!this.mailToken?.quick) this.dropAudio(); };
      el("mailDismiss").onclick = () => {
        if (this.mailToken?.quick) this.dropAudio();
        this.dismissedMail = this.mailNoticeTime;
        el("mailNotice").hidden = true;
      };
      const quickAudio = el("mailQuick");
      el("mailPlay").onclick = () => {
        if (active || document.hidden || el("mailNotice").hidden || !this.mailNoticeTime) return;
        if (!this.mailToken?.quick) return this.loadMessage(true);
        if (quickAudio.paused) this.playQuick(this.mailToken);
        else quickAudio.pause();
      };
      quickAudio.onplay = quickAudio.onpause = quickAudio.onended = () => this.updateQuick();
      quickAudio.ontimeupdate = quickAudio.onloadedmetadata = () => this.updateQuick();
      el("mailSeek").oninput = () => {
        if (this.mailToken?.quick && Number.isFinite(quickAudio.duration))
          quickAudio.currentTime = Number(el("mailSeek").value);
      };
      quickAudio.onerror = () => {
        if (this.mailToken?.quick && quickAudio.error) {
          this.dropAudio();
          el("mailHint").textContent = "Could not play this message. Try again.";
        }
      };
      el("answering").ontoggle = () => {
        if (!el("answering").open) {
          if (!this.mailToken?.quick) this.dropAudio();
          if (this.cast?.previewOnly) this.cast.abort();
        }
      };
      el("mailLoad").onclick = () => this.loadMessage();
      el("mailDelete").onclick = () => {
        if (!window.confirm("Permanently delete this voice message from Home Assistant?")) return;
        this.dropAudio();
        this.fetch("delete_mail", {timestamp:Number(el("mailList").value)});
      };
      for (const key of ["motion_switch","motion_record","record_switch"])
        el(key).onclick = () => this.setting(key);
      for (const key of Object.keys(settingLabels))
        el(key).onchange = e => this.setting(key, e.target.value);
      el("clear").onclick = () => {
        if (window.confirm("Delete all Home Assistant snapshots saved by this intercom?")) this.fetch("clear");
      };
      el("monitor").onclick = () => this.monitor(!this.data.monitoring);
      el("apply").onclick = () => this.monitor(this.data.monitoring);
      el("chime").onclick = () => this.service("media_player", "play_media", {
        media_content_type: "music", media_content_id: "tuya-intercom://speaker-test"
      });
      el("level").oninput = e => { el("levelValue").value = e.target.value + "%"; };
      el("level").onchange = e => this.service("media_player", "volume_set", { volume_level: +e.target.value / 100 });
      el("castChime").onclick = () => {
        if (this.cast) return this.cast.abort();
        if (confirmSend("Play one short chime through WebRTC at the current chime volume?")) this.speak(true);
      };
      el("halt").onclick = () => this.cast ? this.cast.abort() : this.service("media_player", "media_stop");
      el("announce").onclick = () => {
        const message = el("announceText").value.trim();
        if (message && el("voice").value)
          this.service("tts", "speak", { entity_id: el("voice").value, message, media_player_entity_id: this.data.speaker });
      };
      this.refresh();
      if (this.isConnected) this.fetch();
    }
    applyAppearance(useClassic) {
      this.toggleAttribute("data-classic", useClassic);
      this.$("appearance").value = useClassic ? "classic" : "ha";
    }
    connectedCallback() {
      cards.add(this);
      this.fetch();
      this.timer = setInterval(() => { if (!document.hidden) { this.refresh(); this.fetch(); } }, 8000);
    }
    disconnectedCallback() {
      cards.delete(this);
      clearTimeout(this.meterTimer);
      this.clearBridge();
      this.dropVideo();
      this.cast?.abort();
      clearInterval(this.timer);
      this.dropAudio();
      this.version++;
      this.pendingAction = this.pendingSetting = null;
      this.$("photo")?.removeAttribute("src");
      this.stamp = undefined;
    }
    set hass(value) {
      const initial = !this._hass;
      this._hass = value;
      this.refresh();
      if (initial && this.isConnected) this.fetch();
    }
    refresh() {
      if (!this.camera || !this._hass) return;
      const state = this._hass.states[this.camera];
      const name = state?.attributes.friendly_name || this.camera;
      if (this.$("name").textContent !== name) this.$("name").textContent = name;
      this.$("test").disabled = this.$("live").disabled = !state;
      const report = state && lastRings.get(this.camera);
      const label = report ? "Last ring on this screen · " + report.time + " · " + report.result : "";
      if (this.$("ringResult").textContent !== label) this.$("ringResult").textContent = label;
      if (this.data) this.settings();
    }
    settings() {
      const el = this.$, {controls = {}, writable = [], storage, saving, motion, photo_status} = this.data;
      const get = key => this._hass.states[controls[key]];
      const ready = ["Ready", "Low space"].includes(storage.state);
      const alarm = get("motion_switch")?.state;
      const mode = get("record_mode")?.state;
      const text = (id, value) => {
        if (el(id).textContent !== value) el(id).textContent = value;
      };
      for (const key of ["motion_switch","motion_sensitivity","record_mode","motion_record","record_switch"]) {
        const input = el(key), state = get(key);
        input.parentElement.hidden = !state;
        if (!state) continue;
        const value = state.state;
        const labels = settingLabels[key];
        const options = (state.attributes?.options || []).filter(opt => labels?.[opt]);
        const available = labels ? options.includes(value) : ["on","off"].includes(value);
        input.title = writable.includes(key) ? "" : "Read only";
        input.disabled = !available || !writable.includes(key) || !!this.pendingSetting ||
          (!ready && ["record_switch","motion_record","record_mode"].includes(key) && value !== "on");
        if (labels) {
          const signature = JSON.stringify([options, available]);
          if (input.dataset.options !== signature) {
            const items = options.map(opt => new Option(labels[opt], opt));
            if (!available) items.unshift(new Option("Unavailable", ""));
            input.replaceChildren(...items);
            input.dataset.options = signature;
          }
          if (input.value !== value && available) input.value = value;
        } else {
          input.setAttribute("aria-checked", String(value === "on"));
          text(key, !available ? "Unavailable" : value === "on" ? "On" : "Off");
        }
      }
      text("motionState", alarm === "on" ? "Motion on" : alarm === "off" ? "Motion off" : "Check settings");
      text("motionTip", !get("motion_switch") ? "Check motion detection in Tuya Smart." :
        "Motion alarm enables detection and may also send Tuya alerts.");
      text("recordTip", !ready ? "Check the SD card in Tuya Smart before enabling recording." :
        !get("record_switch") ? "Video recording controls are unavailable." :
        mode === "1" ? "Event clips can include motion and rings. Check Recordings → SD card or Tuya Smart." :
        mode === "2" ? "Continuous mode saves video whenever recording is on." : "Check the recording mode in Tuya Smart.");
      const gb = kb => (kb / 1048576).toFixed(1) + " GiB";
      text("space", storage.total_kb ? gb(storage.free_kb) + " free of " + gb(storage.total_kb) : storage.state);
      el("usage").hidden = !storage.total_kb;
      if (storage.total_kb) el("usage").value = storage.used_kb / storage.total_kb;
      el("snapshot").disabled = !!this.pendingAction || storage.state === "Unavailable";
      el("capture").disabled = !!this.pendingAction || (!saving && storage.state === "Unavailable");
      text("photosInfo", this.pendingAction === "snapshot" ? "Taking photo…" :
        photo_status === "Snapshot failed" ? "Photo failed. Open live view to check the connection." :
        !motion ? "Motion picture reports unavailable." :
        !saving ? "Automatic saving is off. Turn it on to keep future motion photos across restarts." :
        alarm === "off" ? "Turn on Motion alarm under Recording & motion to receive events." :
        photo_status === "Off" ? "Waiting for motion" : photo_status);
    }
    async setting(key, option) {
      const el = this.$;
      const id = this.data?.controls?.[key];
      const state = this._hass.states[id];
      if (!state || el(key).disabled || this.pendingSetting || !this.data.writable?.includes(key)) return;
      const select = !!settingLabels[key];
      if (select && (!settingLabels[key][option] || !state.attributes.options.includes(option))) return;
      if (!id.startsWith(select ? "select." : "switch.")) return;
      const desired = select ? option : state.state === "on" ? "off" : "on";
      const mode = this._hass.states[this.data.controls.record_mode]?.state;
      if ((key === "record_mode" && desired === "2") ||
          (key === "record_switch" && desired === "on" && mode !== "1")) {
        const warning = key === "record_switch" && mode !== "2" ?
          "Recording mode unknown. Enable recording even if it may run continuously?" :
          "Use continuous SD recording? This can save video around the clock.";
        if (!window.confirm(warning)) {
          if (select) el(key).value = state.state;
          return;
        }
      }
      const field = el(key);
      this.pendingSetting = key;
      el("settingStatus").textContent = "Waiting for the doorbell…";
      this.settings();
      try {
        await this._hass.callService(select ? "select" : "switch", select ? "select_option" : "turn_" + desired,
          {entity_id: id, ...(select ? {option} : {})});
        for (let n = 0; n < 20 && this.isConnected && this._hass.states[id]?.state !== desired; n++)
          await new Promise(resolve => setTimeout(resolve, 300));
        if (field !== el(key)) return;
        el("settingStatus").textContent = this._hass.states[id]?.state === desired ? "" :
          "Change not confirmed. Check the device in Tuya Smart.";
      } catch {
        if (field === el(key)) el("settingStatus").textContent = "Change failed. Check your permissions and Tuya connection.";
      } finally {
        if (field === el(key)) {
          this.pendingSetting = null;
          field.blur();
          if (this.data) this.settings();
          this.fetch();
        }
      }
    }
    async testAtDoor() {
      const camera = this.camera, owner = current()?.connection, el = this.$;
      if (active || backendTests.has(camera) || this.pendingAction || broadcast) return;
      const pipeline = el("pipeline").value;
      backendTests.add(camera);
      this.speakerControls();
      const valid = () => this.isConnected && camera === this.camera && owner === current()?.connection &&
        !document.hidden && !active && !broadcast && el("pipeline").value === pipeline;
      try {
        el("voiceTest").disabled = true;
        if (releasing.has(camera)) await releasing.get(camera);
        if (closing.has(camera)) {
          el("sampleState").textContent = "Waiting for the previous connection to close…";
          await waitForRelease(camera, valid);
        }
        if (!valid()) {
          el("sampleState").textContent = "Test cancelled.";
          return;
        }
        await this.fetch("test_voice", {pipeline});
        markClosing(camera);
      } finally {
        backendTests.delete(camera);
        if (this.isConnected && camera === this.camera) {
          el("bridgeNote").textContent = "";
          this.speakerControls();
        }
      }
    }
    async previewVoice() {
      if (this.cast?.previewOnly) return this.cast.abort();
      const el = this.$, pipeline = el("pipeline").value, status = el("sampleState");
      if (!pipeline || document.hidden || broadcast || active?.call || backendTests.has(this.camera)) return;
      const session = this.cast = broadcast = new AbortController();
      session.path = viewPath();
      session.previewOnly = true;
      const {signal} = session;
      let context, source;
      const finish = text => {
        if (signal.aborted) return;
        session.result = text;
        session.abort();
      };
      const timer = setTimeout(() => finish("Local preview timed out."), 45000);
      signal.addEventListener("abort", () => {
        clearTimeout(timer);
        source?.disconnect();
        context?.close().catch(() => {});
        this.cast = broadcast = null;
        el("previewVoice").textContent = "Preview here";
        if (this.data) this.answering(this.data);
        status.textContent = session.result || "Preview stopped.";
      }, {once:true});
      el("previewVoice").textContent = "Stop preview";
      el("voiceLevel").disabled = true;
      el("voiceTest").disabled = true;
      el("answerError").textContent = el("castState").textContent = "";
      status.textContent = "Preparing local preview…";
      try {
        context = new AudioContext();
        await context.resume();
        if (signal.aborted) return;
        const clip = await command(this.camera, "browser_voice", {pipeline, message:""});
        if (signal.aborted) return;
        const {audio,label,silent} = await decodeAnnouncement(context, clip);
        if (signal.aborted) return;
        if (silent) return finish("Silent clip · Check the voice and announcement volume.");
        if (context.state !== "running" || document.hidden || !this.isConnected) return finish("Preview interrupted.");
        // No bridge, cast reservation, camera or microphone. Local output only.
        source = context.createBufferSource();
        source.buffer = audio;
        source.connect(context.destination);
        source.onended = () => finish("Preview finished on this device · " + label);
        status.textContent = "Playing here · " + label;
        source.start();
      } catch { finish("Preview unavailable · Check your local voice, announcement volume and device audio."); }
    }
    async speak(chime = false) {
      const el = this.$, camera = this.camera, owner = current()?.connection;
      const pipeline = el("pipeline").value;
      const status = el(chime ? "chimeState" : "castState");
      if ((!chime && !pipeline) || document.hidden || broadcast || active || backendTests.has(camera)) {
        status.textContent = "Finish any active call first.";
        return;
      }
      const session = broadcast = this.cast = new AbortController();
      session.path = viewPath();
      const signal = session.signal;
      let context, source, destination, renew, finish, baseline, reserved = false;
      const complete = message => {
        if (signal.aborted) return;
        session.result = message;
        session.abort();
      };
      const fail = () => complete("WebRTC speech failed. Check the local voice, stream and speaker.");
      const timeout = setTimeout(fail, 90000);
      signal.addEventListener("abort", () => {
        clearTimeout(timeout);
        clearInterval(renew);
        clearTimeout(finish);
        clearTimeout(baseline);
        if (session.connected) markClosing(camera);
        destination?.stream.getTracks().forEach(track => track.stop());
        source?.disconnect();
        context?.close().catch(() => {});
        if (reserved && current()?.connection === owner) releaseSpeaker(camera, "end_cast");
        this.cast = broadcast = null;
        if (this.data) this.answering(this.data);
        el("voiceTest").textContent = "Test voice at door";
        el("cast").textContent = "Speak via WebRTC";
        el("castChime").textContent = "WebRTC chime";
        status.textContent = session.result || "Stopped";
      }, {once:true});
      el("cast").textContent = "Stop sending";
      el("voiceLevel").disabled = true;
      el("previewVoice").disabled = true;
      el("voiceTest").textContent = "Stop sending";
      el("castChime").textContent = "Stop sending";
      status.textContent = chime ? "Preparing chime…" : "Preparing voice…";
      try {
        context = new AudioContext();
        await context.resume();
        if (signal.aborted) return;
        if (releasing.has(camera)) await releasing.get(camera);
        if (signal.aborted) return;
        if (closing.has(camera)) {
          status.textContent = "Waiting for the previous connection to close…";
          await waitForRelease(camera, () => !signal.aborted);
          if (signal.aborted) return;
          status.textContent = "Preparing audio…";
        }
        if (signal.aborted || document.hidden || owner !== current()?.connection) return fail();
        const route = await routeFor(camera);
        if (!route.allowed || !route.stream || signal.aborted) return fail();
        const clip = await command(camera, "browser_voice", chime ? {chime:true} : {pipeline, message:el("castText").value.trim()});
        if (signal.aborted) return;
        const {audio, label, silent} = await decodeAnnouncement(context, clip);
        if (signal.aborted) return;
        if (silent) return complete("Silent clip · Nothing sent to the door.");
        const latest = await routeFor(camera);
        if (signal.aborted || !latest.allowed || latest.stream !== route.stream || owner !== current()?.connection) return fail();
        reserved = true;
        await command(camera, "cast");
        if (signal.aborted) return;
        renew = setInterval(() => command(camera, "cast").catch(fail), 2000);
        destination = context.createMediaStreamDestination();
        try { destination.channelCount = 1; } catch { /* Some browsers fix the Web Audio channel count. */ }
        // Once a buffer ends Chrome can stop feeding the track altogether.
        // Clock the sender through startup and the tail until context.close().
        const silence = context.createConstantSource();
        silence.offset.value = 0;
        silence.connect(destination);
        silence.start();
        const [voiceTrack] = destination.stream.getAudioTracks();
        if ("contentHint" in voiceTrack) voiceTrack.contentHint = "speech";
        source = context.createBufferSource();
        source.buffer = audio;
        source.connect(destination);
        status.textContent = "Connecting to the door…";
        const play = (_stream, _track, peer) => {
          if (signal.aborted || document.hidden || !this.isConnected || context.state !== "running") return fail();
          session.connected = true;
          // Keep startup silence and the long drain out of packet measurements.
          let before;
          baseline = setTimeout(() => { before = announcementReport(camera, peer); }, 950);
          source.onended = () => {
            if (signal.aborted) return;
            status.textContent = "Finishing speaker playback…";
            clearTimeout(baseline);
            const report = before ? Promise.all([before, announcementReport(camera, peer)]) : null;
            finish = setTimeout(async () => {
              const result = report ? announcementResult(...await report) : "Audio counts unavailable";
              complete(label + " · " + result);
            }, 4000);
          };
          status.textContent = chime ? "Sending chime over WebRTC…" : "Sending voice over WebRTC…";
          source.start(context.currentTime + 1);
        };
        await announcementBridge(current(), latest.stream, signal, play, fail, destination.stream);
      } catch { fail(); }
    }
    updateQuick() {
      const el = this.$, audio = el("mailQuick");
      const ready = this.mailToken?.quick && audio.hasAttribute("src");
      const label = ready && !audio.paused ? "Pause" : "Play";
      if (el("mailPlay").textContent !== label) {
        el("mailPlay").textContent = label;
        el("mailPlay").setAttribute("aria-label", label + " saved voicemail");
      }
      el("mailProgress").hidden = !ready || !Number.isFinite(audio.duration);
      if (el("mailProgress").hidden) return;
      const clock = s => Math.floor(s/60) + ":" + String(Math.floor(s%60)).padStart(2,"0");
      el("mailSeek").max = audio.duration;
      el("mailSeek").value = audio.currentTime;
      el("mailTime").textContent = clock(audio.currentTime) + " / " + clock(audio.duration);
      el("mailSeek").setAttribute("aria-valuetext", el("mailTime").textContent);
    }
    async playQuick(token) {
      this.$("mailHint").textContent = "";
      try { await this.$("mailQuick").play(); }
      catch {
        if (this.mailToken === token && this.$("mailQuick").paused)
          this.$("mailHint").textContent = "Tap Play again to listen.";
      }
    }
    dropAudio() {
      const audio = this.$(this.mailToken?.quick ? "mailQuick" : "mailAudio");
      this.mailToken = null;
      if (this.$("mailPlay")) {
        this.$("mailPlay").disabled = false;
        this.$("mailHint").textContent = "";
        this.updateQuick();
      }
      if (audio?.hasAttribute("src")) {
        audio.pause();
        audio.removeAttribute("src");
        audio.load();
        audio.hidden = true;
      }
    }
    async loadMessage(quick = false) {
      this.dropAudio();
      const el = this.$, token = this.mailToken = {quick};
      const timestamp = quick ? this.mailNoticeTime : Number(el("mailList").value);
      const audio = el(quick ? "mailQuick" : "mailAudio");
      const hint = el(quick ? "mailHint" : "answerError");
      if (quick) el("mailPlay").disabled = true;
      hint.textContent = quick ? "Loading voicemail…" : "";
      try {
        const item = await command(this.camera, "mail", {timestamp});
        if (token !== this.mailToken) return;
        const closed = quick ? el("mailNotice").hidden || timestamp !== this.mailNoticeTime
          : !el("answering").open || !el("controls").open;
        if (!this.isConnected || closed || document.hidden || active) return this.dropAudio();
        if (!item?.wav || item.time !== timestamp) throw Error();
        hint.textContent = "";
        audio.src = "data:audio/wav;base64," + item.wav;
        if (quick) {
          el("mailPlay").disabled = false;
          await this.playQuick(token);
        } else audio.hidden = false;
      } catch {
        if (this.mailToken === token) {
          this.dropAudio();
          hint.textContent = "Message unavailable.";
        }
      }
    }
    showVoicemail(messages, ref = new URLSearchParams(location.search).get("intercom_mail")) {
      const el = this.$, notice = el("mailNotice");
      const linked = ref && /^[a-f0-9]{24}$/.test(ref) ? ref : null;
      const changed = linked !== this.mailLink;
      if (changed) {
        this.mailLink = linked;
        this.dismissedMail = null;
        this.linkOpenedAt = messages[0]?.time || 0;
      }
      // Never silently substitute a different recording for a deleted one.
      const targeted = linked && (messages[0]?.time || 0) <= this.linkOpenedAt;
      const message = targeted ? messages.find(m => m.ref === linked) : messages[0];
      const timestamp = message?.time || 0;
      if (timestamp !== this.mailNoticeTime) {
        if (this.mailToken?.quick) this.dropAudio();
        el("mailHint").textContent = "";
      }
      this.mailNoticeTime = timestamp;
      notice.hidden = (!message && !targeted) || this.dismissedMail === this.mailNoticeTime;
      if (notice.hidden) return;
      const title = message ? "Voicemail saved" : "Voicemail unavailable";
      const when = message ? new Date(message.time*1000).toLocaleString(undefined,
        {month:"short",day:"numeric",hour:"numeric",minute:"2-digit"}) + " · " + message.seconds + " s" :
        "This message is no longer in this mailbox.";
      if (el("mailTitle").textContent !== title) el("mailTitle").textContent = title;
      if (el("mailWhen").textContent !== when) el("mailWhen").textContent = when;
      el("mailPlay").hidden = !message;
      if (changed && targeted && message && !active) notice.scrollIntoView({block:"center"});
    }
    speakerControls() {
      const el = this.$;
      if (!el || !this.data) return;
      const busy = !!active || backendTests.has(this.camera);
      for (const key of ["chime","announce","castChime"]) el(key).disabled = busy;
      if (active) el("speakerInfo").textContent = "End Live view before playing audio at the door.";
      else if (!el("player").hidden) el("speakerInfo").textContent = "Plays at the door. Test at low volume.";
      this.answering(this.data);
    }
    answering(data) {
      const el = this.$, service = data?.admin && data.answer;
      el("answering").hidden = !service;
      if (!service) {
        el("mailNotice").hidden = true;
        el("mailTitle").textContent = el("mailWhen").textContent = "";
        this.mailNoticeTime = this.mailLink = null;
        this.cast?.abort();
        this.dropAudio();
        el("delivery").value = "";
        el("pipeline").replaceChildren();
        el("mailList").replaceChildren();
        delete el("pipeline").dataset.key;
        delete el("mailList").dataset.key;
        return;
      }
      const {pipeline, choices, messages, delivery, status} = service;
      this.showVoicemail(messages);
      el("pickupDelay").textContent = Number.isInteger(service.pickup_seconds)
        ? "Home Assistant starts connecting after " + service.pickup_seconds + " seconds without pickup."
        : "Home Assistant answers unanswered rings.";
      const enabled = !!pipeline;
      const voice = el("pipeline"), list = el("mailList");
      const key = JSON.stringify([choices,pipeline,delivery]);
      if (key !== voice.dataset.key) {
        voice.dataset.key = key;
        const options = Object.entries(choices).map(([id, name]) => new Option(name, id));
        voice.replaceChildren(...options);
        if (!options.length) voice.add(new Option("No local pipeline available",""));
        voice.value = choices[pipeline] ? pipeline : options.find(o => /jarvis/i.test(o.text))?.value || options[0]?.value || "";
        el("delivery").value = delivery;
      }
      const available = !!voice.value && !!data.speaker && !["unknown","unavailable",undefined].includes(this._hass.states[data.speaker]?.state);
      el("answerState").textContent = (enabled ? "On" : "Off") + (messages.length ? " · " + messages.length + " saved" : "");
      el("answerInfo").textContent = !voice.value ? "Choose English Wyoming speech recognition and speech synthesis in HA Voice assistants." :
        !available ? "Connect the doorbell speaker before enabling." :
        enabled && !choices[pipeline] ? "The saved pipeline is missing. Choose a replacement." :
        enabled ? status : "Check the doorbell speaker before enabling automatic replies.";
      el("answerSave").textContent = enabled ? "Save changes" : "Enable";
      el("answerSave").disabled = !available;
      const busy = backendTests.has(this.camera) || this.pendingAction === "voice_volume";
      if (this.shadowRoot.activeElement !== el("voiceLevel") && Number.isInteger(service.voice_percent))
        el("voiceLevel").value = service.voice_percent;
      el("voicePercent").value = el("voiceLevel").value + "%";
      el("voiceLevel").disabled = !!this.pendingAction || !!this.cast || busy;
      el("voiceTest").disabled = !!active || !available || !!this.cast?.previewOnly || busy;
      el("previewVoice").disabled = !this.cast?.previewOnly && (!voice.value || !window.AudioContext || !!this.cast || busy);
      el("cast").disabled = !this.cast && (!!active || !available || !window.AudioContext || busy);
      el("answerOff").hidden = !enabled;
      el("mailCount").textContent = messages.length + " of 10";
      el("mailbox").hidden = !messages.length;
      const stamps = JSON.stringify(messages);
      if (list.dataset.key !== stamps) {
        list.dataset.key = stamps;
        const before = list.value;
        list.replaceChildren(...messages.map(m => new Option(new Date(m.time*1000).toLocaleString() + " · " + m.seconds + " s", m.time)));
        if (messages.some(m => String(m.time) === before)) list.value = before;
        else if (!this.mailToken?.quick) this.dropAudio();
      }
    }
    async service(domain, action, values = {}) {
      try {
        this.$("error").textContent = "";
        await this._hass.callService(domain, action, { entity_id: this.data.speaker, ...values });
        this.fetch();
      } catch { this.$("error").textContent = "Speaker action failed. Check permissions and the go2rtc connection."; }
    }
    meter(levels) {
      clearTimeout(this.meterTimer);
      const bars = this.$("soundMeter").children;
      for (let i = 0; i < bars.length; i++) {
        const value = Number.isFinite(levels?.[i]) ? levels[i] : 0;
        bars[i].style.transform = "scaleY(" + Math.max(.06, Math.min(1, value/100)) + ")";
      }
      if (levels) this.meterTimer = setTimeout(() => this.meter(), 1800);
    }
    soundStats(data) {
      const el = this.$, stats = data?.admin && data.monitoring && data.analysis;
      el("soundStats").hidden = !stats;
      el("detection").hidden = !!stats;
      if (!stats || !data.sentinel.startsWith("Listening")) this.meter();
      if (!stats) {
        el("soundHistory").replaceChildren();
        for (const key of ["soundHealth","soundTotals","soundFrames","soundCount"]) el(key).textContent = "";
        return;
      }
      const when = at => new Date(at*1000).toLocaleTimeString();
      const entries = Object.entries(stats.counts);
      const total = entries.reduce((sum,[,n]) => sum + n, 0);
      el("soundCount").textContent = total + (total === 1 ? " detection" : " detections");
      el("soundFrames").textContent = stats.windows + " audio checks";
      el("soundHealth").textContent = stats.detail || (data.sentinel.startsWith("Paused")
        ? "Resumes automatically when the camera is free."
        : stats.last_frame ? "Last audio at " + when(stats.last_frame) : "Waiting for audio");
      el("soundTotals").textContent = entries.sort((a,b)=>b[1]-a[1])
        .map(([name,n]) => name.replaceAll("_"," ") + " × " + n).join(" · ");
      el("soundHistory").replaceChildren(...stats.history.map(item => {
        const row = document.createElement("li");
        for (const [tag,value] of [["b",item.sound.replaceAll("_"," ")],
          ["span",Math.round(item.confidence*100)+"%"],["time",when(item.time)]]) {
          const node = document.createElement(tag);
          node.textContent = value;
          row.append(node);
        }
        return row;
      }));
    }
    monitor(enabled) {
      const sounds = [...this.$("labels").querySelectorAll("input:checked")].map(box => box.value);
      const threshold = +this.$("threshold").value;
      if (enabled && (!sounds.length || !Number.isFinite(threshold) || threshold < 0.01 || threshold > 1)) {
        this.$("error").textContent = "Choose sounds and a score between 0.01 and 1.";
        return;
      }
      this.fetch("monitor", enabled ? { enabled, sounds, threshold } : { enabled });
    }
    clearBridge() {
      if (this.$("bridgeNote")) this.$("bridgeNote").textContent = "";
    }

    dropVideo() {
      this.movieToken = Symbol();
      if (this.movieUrl) URL.revokeObjectURL(this.movieUrl);
      this.movieUrl = null;
      const movie = this.$("movie");
      if (!movie) return;
      this.$("sdProgress").hidden = true;
      movie.pause();
      movie.removeAttribute("src");
      movie.load();
      movie.hidden = this.$("videoSave").hidden = true;
      this.$("videoSave").removeAttribute("href");
    }

    videoTab(sd) {
      this.dropVideo();
      const el = this.$;
      this.sdMode = sd;
      el("sdTab").disabled = sd;
      el("localTab").disabled = !sd;
      el("localTools").hidden = sd || !this.data.clips.length;
      el("sdTools").hidden = !sd || !this.data.sd_linked;
      for (const id of ["sdTimeline","sdList","sdSeek","sdPlay","sdShort"]) el(id).hidden = true;
      const now = new Date();
      el("sdDay").max = new Date(now - now.getTimezoneOffset()*60000).toISOString().slice(0,10);
      if (!el("sdDay").value) el("sdDay").value = el("sdDay").max;
      const dates = el("sdDates");
      if (!sd || !this.data.sd_linked || dates.dataset.month !== el("sdDay").value.slice(0,7)) {
        dates.replaceChildren();
        dates.hidden = true;
      } else dates.value = el("sdDay").value;
      el("videoInfo").textContent = sd ? this.data.sd_linked ? "Load a date or find recorded days in its month." :
        "Open Settings → Devices & services → Tuya Intercom → ⋮ → Reconfigure to link SD playback." :
        this.data.clips.length ? "Private HA clips · Administrators only" : "Tap Record in live view to save up to 60 seconds.";
    }

    lockSD(locked) {
      this.sdLocked = locked;
      for (const id of ["sdDay","sdBrowse","sdMonth","sdDates","sdList","sdSeek","sdPlay","sdShort"])
        this.$(id).disabled = locked;
      this.$("sdTools").setAttribute("aria-busy", String(locked));
      this.$("sdProgress").hidden = !locked;
      this.$("sdBar").removeAttribute("value");
      this.$("sdElapsed").textContent = "";
    }

    watchSD(fields, valid) {
      const el = this.$, bar = el("sdBar"), info = el("videoInfo");
      const start = performance.now();
      const duration = Math.min(fields.seconds, fields.end - fields.position);
      let polling = false, stopped = false;
      if (duration) info.textContent = "Connecting to the doorbell…";
      const timer = setInterval(async () => {
        if (!valid() || stopped) return clearInterval(timer);
        el("sdElapsed").textContent = Math.floor((performance.now()-start)/1000) + "s elapsed";
        if (!duration || polling) return;
        polling = true;
        try {
          const state = await command(this.camera, "sd_progress");
          if (!valid() || stopped) return;
          if (state.stage === "reading") {
            const seconds = state.seconds;
            if (Number.isInteger(seconds) && seconds >= 0 && seconds <= duration) {
              info.textContent = "Reading SD video · " + seconds + " of " + duration + "s";
              bar.max = duration;
              bar.value = seconds;
            } else {
              bar.removeAttribute("value");
              info.textContent = "Reading SD video…";
            }
          } else if (state.stage === "preparing") {
            bar.removeAttribute("value");
            info.textContent = "Preparing MP4…";
          }
        } catch { /* The original read can complete without status updates. */ }
        finally { polling = false; }
      }, 1000);
      return () => { stopped = true; clearInterval(timer); };
    }

    async readSD(fields) {
      const el = this.$, token = this.movieToken, owner = current()?.connection;
      const info = el("videoInfo"), reading = info.textContent;
      const camera = this.camera;
      const valid = () => this.isConnected && this.movieToken === token &&
        camera === this.camera && owner === current()?.connection;
      const waiting = {
        sd_audio_closing: "Waiting for Direct audio to close…",
        sd_clip_saving: "Waiting for Home Assistant to save the clip…",
        sd_read_closing: "Waiting for the previous SD session to close…"
      };
      this.lockSD(true);
      // Retry only a refused request during cleanup. Never repeat an accepted read.
      for (let attempt = 0; valid(); attempt++) {
        try {
          const stop = this.watchSD(fields,valid);
          let result;
          try { result = await command(camera,"sd",fields); }
          finally { stop(); }
          if (!valid()) break;
          info.textContent = reading;
          return result;
        } catch (error) {
          if (!valid() || attempt >= 15 || !Object.hasOwn(waiting, error?.code)) throw error;
          info.textContent = waiting[error.code];
          await new Promise(resolve => setTimeout(resolve, 1000));
        }
      }
      throw Error("SD request dismissed");
    }

    async browseMonth() {
      const el = this.$, input = el("sdDay"), dates = el("sdDates");
      if (!input.value || !input.checkValidity() || el("sdMonth").disabled) return;
      this.videoTab(true);
      const token = this.movieToken, month = input.value.slice(0,7);
      el("videoInfo").textContent = "Checking recorded days for " + month + "…";
      dates.hidden = true;
      dates.replaceChildren();
      try {
        const {days,source} = await this.readSD({month});
        if (token !== this.movieToken) return;
        el("videoInfo").textContent = days.length ? "Choose a recorded date, then Load day." : "No recorded days reported for " + month + ".";
        if (source === "compatibility") el("videoInfo").textContent += " · Compatibility mode";
        if (!days.length) return;
        dates.dataset.month = month;
        dates.replaceChildren(new Option("Recorded dates",""), ...days.map(day=>new Option(day,day)));
        if (days.includes(input.value)) dates.value = input.value;
        dates.hidden = false;
      } catch (error) {
        if (token === this.movieToken) el("videoInfo").textContent = sdFailure(error);
      } finally { this.lockSD(false); }
    }

    async browseDay() {
      const el = this.$;
      if (this.sdLocked || !el("sdDay").value || !el("sdDay").checkValidity()) return;
      this.videoTab(true);
      const token = this.movieToken;
      el("videoInfo").textContent = "Reading SD timeline…";
      try {
        const {rows,source} = await this.readSD({day:el("sdDay").value});
        if (token !== this.movieToken) return;
        this.rows = rows;
        el("videoInfo").textContent = rows.length ? rows.length + " recordings · midnight to midnight" : "No recordings for this day.";
        if (source === "compatibility") el("videoInfo").textContent += " · Compatibility mode";
        if (!rows.length) return;
        const stamp = t => new Date(t*1000).toLocaleTimeString();
        const midnight = new Date(el("sdDay").value+"T00:00:00").getTime()/1000;
        el("sdList").replaceChildren(...rows.map(([a,b],i)=>new Option(stamp(a)+" – "+stamp(b),i)));
        el("sdTimeline").replaceChildren(...rows.map(([a,b])=>{
          const bar = document.createElement("i");
          bar.style.left = (a-midnight)/864+"%";
          bar.style.width = (b-a)/864+"%";
          return bar;
        }));
        el("sdTimeline").hidden = el("sdList").hidden = el("sdPlay").hidden = false;
        this.selectTime(true);
      } catch (error) {
        if (token === this.movieToken) el("videoInfo").textContent = sdFailure(error);
      } finally { this.lockSD(false); }
    }

    selectTime(reset) {
      this.dropVideo();
      const el = this.$, [a,b] = this.rows[+el("sdList").value];
      const seek = el("sdSeek");
      seek.hidden = b-a <= 60;
      seek.max = b-a-1;
      if (reset) seek.value = 0;
      const pos = a + Number(seek.value);
      el("sdShort").hidden = b-pos <= 10;
      el("sdPlay").textContent = "Open " + Math.min(b-pos,60) + "s from " + new Date(pos*1000).toLocaleTimeString();
    }

    async openMovie(sd, seconds = 60) {
      if (sd && this.sdLocked) return;
      this.dropVideo();
      const el = this.$, token = this.movieToken, owner = current()?.connection;
      const valid = () => token === this.movieToken && this.isConnected && owner === current()?.connection;
      try {
        let item = this.data.clips.find(c=>c.id===el("clipList").value);
        let time;
        if (sd) {
          const [start,end] = this.rows[+el("sdList").value];
          time = start+Number(el("sdSeek").value);
          el("videoInfo").textContent = "Reading recording from SD…";
          item = await this.readSD({start,end,position:time,seconds});
        } else time = Number(item.id.split("-")[0]);
        if (!item?.size || item.size > 33554432) throw Error();
        const parts = [];
        for (let offset=0;offset<item.size;) {
          if (!valid()) return;
          if (sd) {
            el("sdBar").max = item.size;
            el("sdBar").value = offset;
            el("sdElapsed").textContent = Math.floor(offset*100/item.size) + "%";
            el("videoInfo").textContent = "Transferring MP4…";
          } else el("videoInfo").textContent = "Loading · " + Math.floor(offset*100/item.size) + "%";
          const data = await command(this.camera,"clip",{clip:item.id,offset});
          const part = Uint8Array.from(atob(data.part),c=>c.charCodeAt(0));
          if (!part.length || offset+part.length>item.size) throw Error();
          parts.push(part);
          offset += part.length;
        }
        if (!valid()) return;
        this.movieUrl = URL.createObjectURL(new Blob(parts,{type:"video/mp4"}));
        el("movie").src = el("videoSave").href = this.movieUrl;
        el("videoSave").download = "doorbell-"+time+".mp4";
        el("movie").hidden = el("videoSave").hidden = false;
        el("videoInfo").textContent = (sd ? "SD · " : "HA · ") + new Date(time*1000).toLocaleString();
      } catch (error) { if (valid()) el("videoInfo").textContent = sd ? sdFailure(error) : "Clip unavailable. Try again with live view closed."; }
      finally { if (sd) this.lockSD(false); }
    }

    async fetch(action = "status", fields) {
      if (!this._hass || !this.camera || !current() || this.pendingAction) return;
      const version = ++this.version;
      const el = this.$;
      if (action !== "status") {
        this.pendingAction = action;
        if (["check_pickup","call_status","arm_pickup"].includes(action))
          el("pickupStatus").textContent = "Checking…";
        if (action === "test_voice") {
          el("voiceTest").disabled = true;
          el("sampleState").textContent = "Sending from Home Assistant…";
        }
        if (action === "voice_volume") {
          el("voiceLevel").disabled = el("voiceTest").disabled = el("cast").disabled = el("previewVoice").disabled = true;
          el("answerError").textContent = "";
        }
        for (const id of ["snapshot","capture","clear"]) el(id).disabled = true;
        if (action === "snapshot") el("photosInfo").textContent = "Taking photo…";
      }
      try {
        const data = await command(this.camera, action, fields);
        if (this.version !== version || !this.isConnected) return;
        this.data = data;
        const incoming = data.incoming;
        if (incoming?.ring && incoming.remaining > 0 && incoming.remaining <= 30 &&
            !document.hidden && current()?.states?.[incoming.sensor] &&
            lastRings.get(this.camera)?.ring !== incoming.ring && !pending.has(this.camera) &&
            active?.camera !== this.camera)
          announce(this.camera,incoming.sensor,null,incoming.ring,incoming.remaining);
        const phone = data.admin && data.phone;
        el("phoneAlerts").hidden = !phone;
        const selector = el("phoneTarget");
        const optionsKey = JSON.stringify([phone?.choices,phone?.target,phone?.mode]);
        if (selector.dataset.key !== optionsKey || action === "phone") {
          el("phoneMode").value = phone?.target ? phone.mode || "rings" : "voicemail";
          selector.dataset.key = optionsKey;
          selector.replaceChildren(new Option("Off",""));
          if (phone) {
            for (const target of phone.choices) selector.add(new Option(target.slice(11).replaceAll("_"," "),target));
            if (phone.target && !phone.choices.includes(phone.target))
              selector.add(new Option("Unavailable phone",phone.target));
            selector.value = phone.target;
          }
        }
        el("phoneState").textContent = phone?.target ?
          ({voicemail:"Voicemail",both:"Rings & voicemail",rings:"Rings"})[phone.mode || "rings"] : "Off";
        el("phoneInfo").textContent = phone ? phone.status + (phone.path ? " · " + phone.path :
          phone.choices.length ? "" : " · No Companion app registered") : "";
        const check = data.admin && data.call_check;
        el("signals").hidden = !check;
        const feedback = data.admin && data.sd_linked && data.feedback;
        el("pickupCheck").hidden = !feedback;
        el("checkPickup").disabled = el("callStatus").disabled = !!(feedback?.busy || feedback?.armed);
        el("pickupStatus").textContent = feedback?.status || "";
        el("pickupTest").hidden = !feedback?.available && !feedback?.armed;
        el("armPickup").disabled = !!feedback?.busy;
        el("armPickup").textContent = feedback?.armed ? "Cancel pickup test" : "Enable one pickup";
        el("signalStatus").textContent = check?.state || "";
        el("signalLog").textContent = check?.events?.join("\n") || (check?.active ? "Waiting for signals…" : "");
        el("watchHA").textContent = check?.active ? "Stop check" : "Watch HA";
        el("watchApp").hidden = !data.sd_linked || !!check?.active;
        el("signalHelp").textContent = data.sd_linked
          ? "Watch HA + Tuya uses the linked app session. SD browsing pauses during that check."
          : "To include Tuya app signals, link SD access through Reconfigure.";
        el("videos").hidden = !data.admin || !Array.isArray(data.clips);
        if (el("videos").hidden) {
          el("sdDates").replaceChildren();
          el("sdDates").hidden = true;
          this.videoKey = null;
          this.sdMode = false;
          this.dropVideo();
        }
        else {
          const key = JSON.stringify([data.clips,data.sd_linked]);
          if (key !== this.videoKey) {
            this.videoKey = key;
            el("clipList").replaceChildren(...data.clips.map(c=>new Option(new Date(Number(c.id.split("-")[0])*1000).toLocaleString()+" · "+(c.size/1048576).toFixed(1)+" MB",c.id)));
            if (!this.sdMode || !data.sd_linked) this.videoTab(false);
          }
          el("clipCount").textContent = data.clips.length+"/10 HA" + (data.sd_linked ? " · SD linked" : "");
        }
        this.speakerControls();
        if (action === "test_voice") {
          el("answerError").textContent = "";
          el("sampleState").textContent = "Home Assistant sent WebRTC packets · Speaker unconfirmed.";
        }
        if (action === "answer" || action === "delete_mail") el("answerError").textContent = "";
        if (action !== "status") el("error").textContent = "";
        const { storage, images, last } = data;
        if (!data.monitoring) el("caption").clear();
        else if (last) el("caption").update(this.camera, last);
        el("storage").textContent = "SD · " + storage.state +
          (storage.recording == null ? "" : storage.recording ? " · Recording enabled" : " · Recording off");
        el("count").textContent = images.length + " saved" + (data.motion ? (data.saving ? " · Auto on" : " · Auto off") : "");
        el("motionReport").hidden = !data.motion;
        el("motionReport").textContent = data.last_motion
          ? "Last motion report · " + new Date(data.last_motion * 1000).toLocaleString()
          : "No motion report received this session";
        el("empty").hidden = !!images.length;
        el("browse").hidden = !images.length;
        el("capture").parentElement.hidden = !data.admin || (!data.motion && !data.saving);
        el("capture").hidden = false;
        el("capture").setAttribute("aria-checked", String(data.saving));
        el("capture").textContent = data.saving ? "On" : "Off";
        el("snapshot").hidden = !data.admin;
        el("clear").hidden = !data.admin || !images.length;
        if (action === "snapshot") this.stamp = null;
        this.photo();
        this.settings();
        el("sentinel").textContent = data.sentinel;
        this.soundStats(data);
        const retrying = data.sentinel?.includes("retrying");
        el("audioInfo").hidden = !retrying;
        const hint = {
          empty: "go2rtc found the microphone but received no audio packets. Check outdoor sound in Tuya Smart.",
          missing: "go2rtc has no incoming microphone track. Check the doorbell stream.",
          packets: "go2rtc received audio packets but Sentinel could not process the feed. Check the audio codec and FFmpeg.",
          unmatched: "Audio Sentinel could not verify a go2rtc source. Check the linked Tuya app.",
          rejected: "go2rtc declined the audio stream. Check the source and audio codec."
        }[data.audio_hint];
        el("audioInfo").textContent = retrying ?
          (hint || (data.analysis?.detail ? "No usable camera audio." : "No usable camera audio. Check the Tuya link or the optional bridge.")) + " Retrying in 30 seconds." : "";
        el("detection").textContent = last ? last.sound.replaceAll("_", " ") + " · " +
          Math.round(last.confidence*100) + "% · " + new Date(last.time*1000).toLocaleString() : "No detections this session";
        el("monitorSettings").hidden = !data.admin;
        el("monitor").textContent = data.monitoring ? "Stop monitoring" : "Start monitoring";
        el("apply").hidden = !data.monitoring;
        if (!el("labels").children.length) {
          el("threshold").value = data.threshold;
          for (const sound of data.sounds) {
            const box = document.createElement("input");
            box.type = "checkbox";
            box.value = sound;
            box.checked = data.selected.includes(sound);
            const label = document.createElement("label");
            label.append(box, sound.replaceAll("_", " "));
            el("labels").append(label);
          }
        }
        const player = this._hass.states[data.speaker];
        const ready = player && !["unknown", "unavailable"].includes(player.state);
        el("speaker").textContent = ready ? player.state : "Unavailable";
        el("speakerInfo").textContent = active ? "End Live view before playing audio at the door." : ready ? "Plays at the door. Test at low volume." :
          "Needs a matched two-way Tuya stream in go2rtc.";
        el("player").hidden = !ready;
        el("castChime").hidden = !data.admin || !window.AudioContext;
        if (ready) {
          if (this.shadowRoot.activeElement !== el("level")) el("level").value = player.attributes.volume_level * 100;
          el("levelValue").value = el("level").value + "%";
          const voices = Object.keys(this._hass.states).filter(id => id.startsWith("tts."));
          if (el("voice").length !== voices.length) el("voice").replaceChildren(
            ...voices.map(id => new Option(this._hass.states[id].attributes.friendly_name || id, id)));
          for (const id of ["voice", "announceText", "announce"]) el(id).hidden = !voices.length;
        }
      } catch {
        if (this.version !== version || !this.isConnected) return;
        if (action === "status") {
          this.clearBridge();
          el("signals").hidden = true;
          el("signalLog").textContent = "";
          this.dropVideo();
          el("videos").hidden = true;
          this.videoKey = this.sdMode = null;
          el("storage").textContent = "Linked doorbell unavailable";
          el("caption").clear();
          el("photo").removeAttribute("src");
          this.stamp = null;
          this.data = null;
          this.answering(null);
          this.soundStats(null);
          for (const id of ["player","monitorSettings","browse","photo","usage"]) el(id).hidden = true;
          for (const id of ["motionState","motionTip","recordTip","space","photosInfo","motionReport","count","speaker","sentinel","detection"]) el(id).textContent = "";
          for (const input of this.shadowRoot.querySelectorAll("#record .row, #photos .row")) input.hidden = true;
          el("snapshot").hidden = el("clear").hidden = true;
        } else if (action === "test_voice") {
          el("sampleState").textContent = "";
          if (this.data) this.answering(this.data);
          el("answerError").textContent = "Voice test failed. Check the local pipeline, speaker volume and go2rtc playback.";
        } else if (action === "voice_volume") {
          el("answerError").textContent = "Voice volume could not be saved.";
        } else if (action === "phone") {
          el("phoneInfo").textContent = "Could not save. Check dashboard path and phone registration.";
        } else if (["check_pickup","call_status","arm_pickup"].includes(action)) {
          el("pickupStatus").textContent = "Check camera control permission and try again.";
        } else if (action === "call_check") {
          el("signalLog").textContent = "Could not change the check. Close SD playback and check camera access.";
        } else if (action === "answer" || action === "delete_mail") {
          el("answerError").textContent = "Change failed. Check speaker, pipeline and access.";
        } else el("error").textContent = action === "snapshot" ?
          "Photo unavailable. Wait 10 seconds and check the camera." : "Action unavailable. Check doorbell access.";
      } finally {
        if (action !== "status" && this.version === version) {
          this.pendingAction = null;
          for (const id of ["snapshot","capture","clear"]) el(id).disabled = false;
          if (this.data) {
            this.settings();
            this.answering(this.data);
          }
        }
      }
    }
    async photo(step = 0) {
      const el = this.$;
      const images = this.data?.images || [];
      const position = Math.max(0, images.indexOf(this.stamp)) + step;
      el("older").disabled = position >= images.length - 1;
      el("newer").disabled = position <= 0;
      const timestamp = el("photos").open && images[position];
      if (this.stamp === timestamp && timestamp) return;
      this.stamp = timestamp;
      el("photo").hidden = true;
      el("photo").removeAttribute("src");
      el("taken").textContent = "";
      if (!timestamp) return;
      try {
        const camera = this.camera;
        const item = await command(camera, "image", {timestamp});
        if (this.camera !== camera || this.stamp !== timestamp || !item || !this.isConnected) return;
        el("photo").src = "data:image/jpeg;base64," + item.jpeg;
        el("photo").hidden = false;
        el("taken").textContent = new Date(timestamp*1000).toLocaleString();
      } catch { this.stamp = null; }
    }
  }
  customElements.define(tag, IntercomCard);
  (window.customCards ||= []).push({
    type: tag, name: "Tuya Intercom", description: "Open the doorbell camera on demand."
  });
})();
