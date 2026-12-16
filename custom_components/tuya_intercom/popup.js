// Installed by Tuya Intercom. All playback stays inside the current HA session.
(() => {
  const tag = "tuya-intercom-card";
  if (customElements.get(tag)) return;
  const root = () => document.querySelector("home-assistant");
  const current = () => root()?.hass;
  const routeFor = camera => current().callWS({ type: "tuya_intercom/talk_route", camera });
  const dashboard = hass => {
    const panel = hass.panels?.[hass.panelUrl || location.pathname.split("/")[1]];
    return panel?.component_name === "lovelace" || (!panel && !!window.loadCardHelpers);
  };
  let active, connection, unsubscribe;

  // The WebRTC Camera integration proxies signaling to its own go2rtc server.
  // Keep the socket, peer and microphone bound to a single explicit user action.
  async function bridge(hass, name, signal, ready, fail) {
    if (!/^[\w][\w.-]{0,127}$/.test(name)) throw Error();
    const path = "/api/webrtc/ws?url=" + encodeURIComponent(name);
    const signed = await hass.callWS({ type: "auth/sign_path", path });
    if (signal.aborted) return;
    const url = new URL(hass.hassUrl(signed.path));
    url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
    const peer = new RTCPeerConnection();
    let socket, microphone;
    const timer = setTimeout(fail, 20000);
    signal.addEventListener("abort", () => {
      clearTimeout(timer);
      microphone?.getTracks().forEach(track => track.stop());
      peer.close();
      socket?.close();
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
        microphone = await navigator.mediaDevices.getUserMedia({ audio: true });
        if (signal.aborted) {
          microphone.getTracks().forEach(track => track.stop());
          return;
        }
        const [track] = microphone.getAudioTracks();
        track.enabled = false;
        track.onended = fail;
        const outbound = peer.addTransceiver(track, { direction: "sendonly" });
        peer.addTransceiver("video", { direction: "recvonly" });
        peer.addTransceiver("audio", { direction: "recvonly" });
        peer.onconnectionstatechange = () => {
          if (signal.aborted) return;
          if (["failed", "closed", "disconnected"].includes(peer.connectionState)) return fail();
          if (peer.connectionState !== "connected") return;
          const tracks = peer.getTransceivers()
            .filter(t => t.currentDirection === "recvonly").map(t => t.receiver.track);
          if (outbound.currentDirection !== "sendonly" ||
              !tracks.some(t => t.kind === "video")) return fail();
          clearTimeout(timer);
          track.enabled = true;
          ready(new MediaStream(tracks));
        };
        await peer.setLocalDescription(await peer.createOffer());
        send("webrtc/offer", peer.localDescription.sdp);
        offered = true;
        for (const value of pending) send("webrtc/candidate", value);
      } catch (error) { fail(error); }
    };
  }

  const template = document.createElement("template");
  template.innerHTML = `
    <style>
      dialog{box-sizing:border-box;width:min(680px,96vw);max-width:96vw;max-height:94dvh;
        padding:0;border:0;border-radius:22px;background:#121c26;color:#f6f9fc;
        font:500 15px/1.4 var(--ha-font-family-body,system-ui);box-shadow:0 20px 80px #0008}
      dialog::backdrop{background:#060c14af}
      header,footer{display:flex;gap:10px;align-items:center;padding:14px 18px}
      header div{flex:1;min-width:0}
      h2{margin:0;font-size:20px;overflow-wrap:anywhere}
      small{color:#9ddcfa;font-size:13px}
      button{background:#293947;color:inherit;border:0;font:inherit;padding:0 16px;
        min-height:44px;border-radius:24px;cursor:pointer}
      button:focus-visible{outline:3px solid white}
      button:disabled{opacity:.58;cursor:default}
      #close{font-size:24px;padding:0;width:44px}
      #talk:not(:disabled){background:#95e2ff;color:#042339}
      #talk[aria-pressed=true]{background:#ffb4ac;color:#440b0b}
      #view{display:grid;place-items:center;background:#05090c;min-height:125px}
      ha-camera-stream,video{display:block;width:100%;max-height:58dvh;object-fit:contain}
      footer{flex-wrap:wrap;padding-bottom:10px}
      #note{margin:0 18px 16px;color:#c0cedb;font-size:13px}
      #keep{margin-left:auto}
      [hidden]{display:none!important}
    </style>
    <dialog aria-labelledby="title">
      <header><div><small id="status"></small><h2 id="title"></h2></div>
        <button id="close" aria-label="Close live view" autofocus>×</button></header>
      <div id="view"></div>
      <footer>
        <button id="listen">Listen</button><button id="talk" disabled>Talk</button>
        <button id="retry" hidden>Retry video</button><button id="keep">Keep open</button>
      </footer>
      <p id="note" role="status">Checking two-way audio…</p>
    </dialog>`;

  class LiveView extends HTMLElement {
    constructor() {
      super();
      this.attachShadow({ mode: "open" }).append(template.content.cloneNode(true));
      this.dialog = this.shadowRoot.querySelector("dialog");
      for (const element of this.shadowRoot.querySelectorAll("[id]")) this[element.id === "title" ? "heading" : element.id] = element;
      this.close.onclick = () => this.dismiss();
      this.dialog.oncancel = e => { e.preventDefault(); this.dismiss(); };
      this.dialog.onclose = () => this.dismiss();
      this.keep.onclick = () => this.schedule(false);
      this.listen.onclick = () => this.sound(!this.muted);
      this.talk.onclick = () => this.call ? this.stop() : this.start();
      this.retry.onclick = () => this.load();
      this.muted = true;
    }

    open(camera, automatic) {
      this.camera = camera;
      this.heading.textContent = current().states[camera].attributes.friendly_name || camera;
      this.schedule(automatic);
      this.dialog.showModal();
      this.load();
      routeFor(camera).then(route => {
        this.route = route;
        this.controls();
      }).catch(() => { this.note.textContent = "Talk discovery failed. Reopen to retry."; });
    }

    schedule(automatic) {
      this.deadline = automatic ? Date.now() + 30000 : 0;
      this.keep.hidden = !automatic;
      this.tick();
    }

    tick() {
      const seconds = Math.ceil((this.deadline - Date.now()) / 1000);
      if (this.deadline && seconds <= 0) return this.dismiss();
      this.status.textContent = (this.deadline ? "Doorbell • " + seconds + "s" : "Live view") +
        (this.playback ? " · " + this.playback : "");
    }

    async load() {
      this.stop();
      this.view.replaceChildren();
      this.player = undefined;
      this.playback = "Connecting…";
      this.retry.hidden = true;
      this.listen.disabled = true;
      this.muted = true;
      this.listen.textContent = "Listen";
      this.capable = false;
      this.streamType = undefined;
      this.controls();
      clearTimeout(this.watchdog);
      const attempt = this.attempt = Symbol();
      try {
        if (!customElements.get("ha-camera-stream")) {
          const helpers = await window.loadCardHelpers();
          helpers.createCardElement({ type: "picture-entity", entity: this.camera, camera_view: "live" });
          await Promise.race([customElements.whenDefined("ha-camera-stream"),
            new Promise((_, reject) => setTimeout(reject, 8000))]);
        }
        if (!this.isConnected || attempt !== this.attempt) return;
        const hass = current();
        const state = hass.states[this.camera];
        if (!state || state.state === "unavailable") throw Error();
        const player = this.player = document.createElement("ha-camera-stream");
        Object.assign(player, { hass, stateObj: state, muted: true, controls: false,
          fitMode: "contain", aspectRatio: 16 / 9 });
        player.addEventListener("camera-capabilities-changed", e => {
          this.capable = !!e.detail.capabilities?.two_way_audio;
          this.controls();
        });
        player.addEventListener("stream-type-changed", e => {
          this.streamType = e.detail.type;
          if (this.call?.native && this.streamType !== "web_rtc") this.stop();
          this.controls();
        });
        player.addEventListener("microphone-changed", e => {
          if (!this.call?.native) return;
          const state = e.detail.state;
          if (state === "off" || state === "denied") {
            this.call = null;
            this.controls();
            if (state === "denied") this.note.textContent = "Microphone permission denied.";
          } else this.note.textContent = state === "on" ? "Microphone on" : "Connecting microphone…";
        });
        player.addEventListener("camera-stream-status-changed", e => {
          if (this.player !== player || this.remote) return;
          const s = e.detail;
          if (s.disconnected || s.unavailable) return this.failed();
          if (s.connecting) return;
          clearTimeout(this.watchdog);
          this.retry.hidden = s.type !== "mjpeg";
          this.playback = s.type === "mjpeg" ? "Preview" : s.hasAudio ? "Live" : "Video only";
          this.listen.disabled = !s.hasAudio;
          this.tick();
        });
        player.addEventListener("load", () => {
          if (this.player !== player || this.remote || this.playback !== "Connecting…") return;
          clearTimeout(this.watchdog);
          this.playback = "Camera";
          this.listen.disabled = false;
        });
        this.watchdog = setTimeout(() => this.failed(), 15000);
        this.view.append(player);
      } catch { this.failed(); }
    }

    failed() {
      this.playback = "Check camera playback";
      this.retry.hidden = false;
      this.tick();
    }

    sound(muted) {
      const target = this.remote || this.player;
      if (!target) return;
      target.muted = this.muted = muted;
      if (target.videoElement) target.videoElement.muted = muted;
      this.listen.textContent = muted ? "Listen" : "Mute";
    }
    controls() {
      const active = !!this.call;
      this.talk.setAttribute("aria-pressed", String(active));
      this.talk.textContent = active ? "Stop talking" : "Talk";
      this.talk.disabled = false;
      if (active) return;
      let reason;
      if (!this.route) reason = "Checking two-way audio…";
      else if (!this.route.allowed) reason = "Talk requires camera control permission.";
      else if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia)
        reason = "Talk needs HTTPS and browser microphone support.";
      else if (this.nativeTalk || this.route.stream) reason = "";
      else if (this.capable) reason = "Talk needs an active WebRTC stream.";
      else reason = ({
        restricted: "Your account cannot use named WebRTC streams.",
        ambiguous: "Multiple go2rtc streams match this doorbell. Talk is off.",
        missing: "No matching Tuya Smart stream in go2rtc.",
        no_bridge: "For talk, connect Tuya Smart to go2rtc with WebRTC Camera.",
        offline: "The WebRTC Camera server is unavailable."
      })[this.route.reason] || "Two-way audio is unavailable for this camera.";
      this.talk.disabled = !!reason;
      this.note.textContent = reason || "Microphone off • Select Talk to speak.";
    }

    get nativeTalk() {
      return this.capable && this.streamType === "web_rtc" && !!this.player?.toggleMicrophone;
    }

    async start() {
      if (this.talk.disabled || document.hidden || !this.isConnected) return;
      const session = this.call = new AbortController();
      session.native = this.nativeTalk;
      this.controls();
      this.note.textContent = "Connecting microphone…";
      const fail = error => {
        if (session.signal.aborted || this.call !== session) return;
        this.stop();
        this.note.textContent = error?.name === "NotAllowedError" ?
          "Microphone permission denied." : "Talk connection failed. Check the doorbell audio stream.";
      };
      try {
        if (session.native) {
          await this.player.toggleMicrophone();
          return;
        }
        // Recheck the exact device association immediately before opening a microphone.
        const latest = await routeFor(this.camera);
        if (session.signal.aborted) return;
        if (!latest.allowed || !latest.stream || latest.stream !== this.route.stream) return fail();
        await bridge(current(), latest.stream, session.signal, stream => {
          if (session.signal.aborted) return;
          this.remote = document.createElement("video");
          Object.assign(this.remote, { autoplay: true, muted: this.muted, playsInline: true, srcObject: stream });
          if (this.player) {
            this.player.muted = true;
            this.player.hidden = true;
          }
          clearTimeout(this.watchdog);
          this.retry.hidden = true;
          this.listen.disabled = !stream.getAudioTracks().length;
          this.playback = "WebRTC";
          this.view.append(this.remote);
          this.note.textContent = "Microphone on";
        }, fail);
      } catch (error) { fail(error); }
    }

    stop() {
      const call = this.call;
      if (!call) return;
      this.call = null;
      call.abort();
      if (call.native) {
        this.player.microphoneTrack?.stop();
        this.player.toggleMicrophone().catch(() => {});
      }
      if (this.remote) {
        this.remote.srcObject = null;
        this.remote.remove();
        this.remote = null;
        if (this.player) this.player.hidden = false;
        if (this.isConnected) this.load();
      }
      this.controls();
    }

    dismiss() {
      this.dialog.close();
      this.remove();
    }

    disconnectedCallback() {
      clearTimeout(this.watchdog);
      this.stop();
      this.view.replaceChildren();
      if (active === this) active = undefined;
    }
  }
  customElements.define("tuya-intercom-view", LiveView);

  function show(camera, automatic) {
    if (!current()?.states?.[camera] || !camera.startsWith("camera.")) return;
    if (active?.camera === camera) {
      active.schedule(automatic && !!active.deadline);
      return;
    }
    active?.dismiss();
    active = document.createElement("tuya-intercom-view");
    root().shadowRoot.append(active);
    active.open(camera, automatic);
  }

  function sync() {
    const hass = current();
    if (active && (connection !== hass?.connection || !hass?.states?.[active.camera] ||
        !dashboard(hass) || hass.connection?.connected === false)) active.dismiss();
    active?.tick();
    if (connection === hass?.connection) return;
    unsubscribe?.().catch(() => {});
    unsubscribe = undefined;
    connection = hass?.connection;
    if (!connection) return;
    const owner = connection;
    owner.subscribeMessage(({ camera, sensor }) => {
      const latest = current();
      if (latest?.connection === owner && dashboard(latest) && latest.states?.[sensor])
        show(camera, true);
    }, { type: "tuya_intercom/subscribe" }).then(remove => {
      if (owner === connection) unsubscribe = remove;
      else remove();
    }).catch(() => {
      setTimeout(() => { if (connection === owner) connection = undefined; }, 30000);
    });
  }
  window.addEventListener("pagehide", () => active?.dismiss());
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) active?.stop();
    sync();
  });
  setInterval(sync, 1000);
  sync();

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
    getCardSize() { return 1; }
    setConfig(config) {
      if (!config.entity?.startsWith("camera.")) throw Error("Choose a camera entity.");
      this.camera = config.entity;
      this.innerHTML = `<ha-card><button style="display:flex;align-items:center;gap:14px;
        background:transparent;border:0;border-radius:inherit;padding:18px;width:100%;
        color:var(--primary-text-color);font:inherit;cursor:pointer;text-align:left">
        <ha-icon icon="mdi:doorbell-video" style="color:var(--primary-color)"></ha-icon>
        <strong style="flex:1"></strong><span>Live view</span>
        <ha-icon icon="mdi:chevron-right"></ha-icon></button></ha-card>`;
      this.querySelector("button").onclick = () => show(this.camera, false);
      this.refresh();
    }
    set hass(value) { this._hass = value; this.refresh(); }
    refresh() {
      if (!this.camera || !this._hass) return;
      const state = this._hass.states[this.camera];
      const title = state?.attributes.friendly_name || this.camera;
      const label = this.querySelector("strong");
      if (label.textContent !== title) label.textContent = title;
      this.querySelector("button").disabled = !state;
      this.querySelector("span").textContent = state ? "Live view" : "Unavailable";
    }
  }
  customElements.define(tag, IntercomCard);
  (window.customCards ||= []).push({
    type: tag, name: "Tuya Intercom", description: "Open the doorbell camera on demand."
  });
})();
