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
  // Per dashboard session only. No images, identifiers or history go to storage.
  const lastRings = new Map();

  // The WebRTC Camera integration proxies signaling to its own go2rtc server.
  // Viewers negotiate receive-only tracks. Only the Talk action may request a mic.
  async function bridge(hass, name, signal, ready, fail, talk = false) {
    if (!/^[\w][\w.-]{0,127}$/.test(name)) throw Error();
    const path = "/api/webrtc/ws?url=" + encodeURIComponent(name);
    const signed = await hass.callWS({ type: "auth/sign_path", path });
    if (signal.aborted) return;
    const url = new URL(hass.hassUrl(signed.path));
    url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
    const peer = new RTCPeerConnection();
    let socket, microphone;
    const timer = setTimeout(fail, talk ? 20000 : 12000);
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
        let track, outbound;
        if (talk) {
          microphone = await navigator.mediaDevices.getUserMedia({ audio: true });
          if (signal.aborted) {
            microphone.getTracks().forEach(track => track.stop());
            return;
          }
          [track] = microphone.getAudioTracks();
          track.enabled = false;
          track.onended = fail;
          outbound = peer.addTransceiver(track, { direction: "sendonly" });
        }
        peer.addTransceiver("video", { direction: "recvonly" });
        peer.addTransceiver("audio", { direction: "recvonly" });
        peer.onconnectionstatechange = () => {
          if (signal.aborted) return;
          if (["failed", "closed", "disconnected"].includes(peer.connectionState)) return fail();
          if (peer.connectionState !== "connected") return;
          const tracks = peer.getTransceivers()
            .filter(t => t.currentDirection === "recvonly").map(t => t.receiver.track);
          if ((talk && outbound.currentDirection !== "sendonly") ||
              !tracks.some(t => t.kind === "video")) return fail();
          clearTimeout(timer);
          if (track) track.enabled = true;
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

    open(camera, automatic, test = false) {
      this.camera = camera;
      this.test = test;
      this.heading.textContent = current().states[camera].attributes.friendly_name || camera;
      this.schedule(automatic);
      this.dialog.showModal();
      this.load();
      routeFor(camera).then(route => {
        this.route = Object.freeze({ ...route });
        this.controls();
        if (this.videoFailed) this.fallback();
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
      this.status.textContent = (this.deadline ? (this.test ? "Test" : "Doorbell") + " • " + seconds + "s" : "Live view") +
        (this.playback ? " · " + this.playback : "");
      const report = this.ringReport;
      if (report && this.playback) report.result = this.playback;
    }

    async load() {
      this.stop();
      this.cancelPreview();
      this.videoFailed = false;
      this.triedPreview = false;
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
          if (this.player !== player || !this.call?.native) return;
          const state = e.detail.state;
          if (state === "off" || state === "denied") {
            this.stop();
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
          this.videoFailed = s.type === "mjpeg";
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
        this.fallbackTimer = setTimeout(() => {
          if (this.playback === "Connecting…" || this.videoFailed) this.fallback();
        }, 1500);
        this.view.append(player);
      } catch { this.failed(); }
    }

    failed() {
      this.videoFailed = true;
      this.playback = "Check camera playback";
      this.retry.hidden = false;
      this.tick();
      this.fallback();
    }

    cancelPreview() {
      clearTimeout(this.fallbackTimer);
      this.preview?.abort();
      this.preview = null;
    }

    async fallback() {
      if (this.triedPreview || !this.isConnected || this.call || !this.route?.stream) return;
      this.triedPreview = true;
      const session = this.preview = new AbortController();
      const failed = () => {
        if (session.signal.aborted) return;
        this.cancelPreview();
        if (this.player?.tagName === "VIDEO") {
          this.player.srcObject = null;
          this.player.remove();
          this.player = null;
          this.listen.disabled = true;
        }
        if (this.videoFailed || !this.player) this.failed();
      };
      try {
        const latest = await routeFor(this.camera);
        if (session.signal.aborted || this.call) return;
        if (!latest.allowed || latest.stream !== this.route.stream) return failed();
        await bridge(current(), latest.stream, session.signal, stream => {
          if (session.signal.aborted || !this.isConnected || this.call) return;
          if (!this.videoFailed && this.playback !== "Connecting…") return this.cancelPreview();
          clearTimeout(this.watchdog);
          this.player = document.createElement("video");
          Object.assign(this.player, { autoplay: true, muted: this.muted, playsInline: true, srcObject: stream });
          this.player.onerror = failed;
          this.player.onplaying = () => {
            if (session.signal.aborted) return;
            clearTimeout(this.watchdog);
            this.playback = "Live · WebRTC";
            this.listen.disabled = !stream.getAudioTracks().length;
            this.tick();
          };
          this.watchdog = setTimeout(failed, 8000);
          this.retry.hidden = true;
          this.playback = "Connecting WebRTC…";
          this.view.replaceChildren(this.player);
          this.controls();
        }, failed);
      } catch { failed(); }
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
        unverified: "Cannot verify the active Tuya stream. Check local go2rtc configuration access.",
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
      if (this.talk.disabled || document.hidden || !this.isConnected || this.call) return;
      const session = this.call = new AbortController();
      session.native = this.nativeTalk;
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
        await command(this.camera, "talk");
        if (session.signal.aborted) return;
        const renew = setInterval(() => command(this.camera, "talk").catch(fail), 5000);
        session.signal.addEventListener("abort", () => clearInterval(renew), { once: true });
        if (session.native) {
          await this.player.toggleMicrophone();
          return;
        }
        // Recheck the exact device association immediately before opening a microphone.
        const latest = await routeFor(this.camera);
        if (session.signal.aborted) return;
        if (!latest.allowed || !latest.stream || latest.stream !== this.route.stream)
          return fail({name: "RouteChanged"});
        await bridge(current(), latest.stream, session.signal, stream => {
          if (session.signal.aborted) return;
          if (document.hidden || !this.isConnected) return this.stop();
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
        }, fail, true);
      } catch (error) { fail(error?.code === "busy" ? {name: "SpeakerBusy"} : error); }
    }

    stop() {
      const call = this.call;
      if (!call) return;
      this.call = null;
      call.abort();
      if (current()?.connection === connection) command(this.camera, "end").catch(() => {});
      if (call.native) {
        this.player.microphoneTrack?.stop();
        // Removing the player cancels any pending browser permission request too.
        this.player.remove();
        if (this.isConnected) this.load();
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
      this.cancelPreview();
      this.stop();
      this.view.replaceChildren();
      if (active === this) active = undefined;
    }
  }
  customElements.define("tuya-intercom-view", LiveView);

  function show(camera, automatic, test = false) {
    if (!current()?.states?.[camera] || !camera.startsWith("camera.")) return;
    let report;
    if (automatic && !test) {
      report = { time: new Date().toLocaleTimeString(), result: "Opening…" };
      lastRings.set(camera, report);
    }
    if (active?.camera === camera) {
      if (report) {
        active.test = false;
        active.ringReport = report;
      }
      active.schedule(automatic && !!active.deadline);
      return;
    }
    active?.dismiss();
    active = document.createElement("tuya-intercom-view");
    root().shadowRoot.append(active);
    active.ringReport = report;
    active.open(camera, automatic, test);
  }

  function sync() {
    const hass = current();
    if (active && (connection !== hass?.connection || !hass?.states?.[active.camera] ||
        !dashboard(hass) || hass.connection?.connected === false)) active.dismiss();
    active?.tick();
    if (connection === hass?.connection) return;
    lastRings.clear();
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
    getCardSize() { return 5; }
    constructor() {
      super();
      this.attachShadow({ mode: "open" });
      this.$ = id => this.shadowRoot.getElementById(id);
    }
    setConfig(config) {
      if (!config.entity?.startsWith("camera.")) throw Error("Choose a camera entity.");
      this.camera = config.entity;
      this.data = null;
      this.stamp = null;
      this.version = (this.version || 0) + 1;
      this.shadowRoot.innerHTML = `
        <style>
          ha-card{display:block;overflow:hidden;color:var(--primary-text-color);font-size:14px}
          .hero{display:flex;align-items:center;gap:14px;background:linear-gradient(125deg,#102637,#19546a);
            color:white;padding:20px;flex-wrap:wrap}
          .hero div{flex:1;min-width:105px} strong{font-size:19px;display:block;overflow-wrap:anywhere}
          .hero small{color:#b8e5f5;display:block;margin-top:3px}
          .hero ha-icon{--mdc-icon-size:30px}
          #live{color:#072c3d;background:#a5e8ff}
          #test{background:#ffffff17;color:white;border:1px solid #ffffff55}
          #ringResult:not(:empty){display:block;padding:10px 18px;color:var(--secondary-text-color)}
          summary,button,select{cursor:pointer}
          button,select,input{font:inherit;border:0;background:var(--secondary-background-color,#eef2f6);
            color:inherit;border-radius:18px;min-height:42px;padding:0 14px;max-width:100%;box-sizing:border-box}
          select,input{border-radius:10px}
          button{font-weight:600} button:disabled{cursor:default;opacity:.55}
          details{border-bottom:1px solid var(--divider-color,#9993);padding:0 18px}
          summary{min-height:54px;display:flex;align-items:center;gap:10px;font-weight:500}
          summary::-webkit-details-marker{display:none}
          summary::after{content:"›";font-size:20px} details[open] summary::after{transform:rotate(90deg)}
          summary span{margin-left:auto;text-align:right;color:var(--secondary-text-color);font-size:13px}
          summary ha-icon{color:var(--primary-color)}
          section{display:flex;gap:8px;flex-wrap:wrap;align-items:center;padding:4px 0 16px}
          p,small{margin:0;font-size:13px;line-height:1.45}
          p{width:100%;color:var(--secondary-text-color)}
          #photo{width:100%;border-radius:12px}
          #labels{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));max-height:172px;overflow:auto;width:100%}
          label{display:flex;gap:6px;align-items:center}
          #labels input{min-height:22px}
          #announceText{flex:1;min-width:140px}
          #error:not(:empty){display:block;padding:12px 18px;color:var(--error-color)}
          [hidden]{display:none!important}
        </style>
        <ha-card>
          <div class="hero">
            <ha-icon icon="mdi:doorbell-video"></ha-icon>
            <div><strong id="name"></strong><small id="storage">Checking storage…</small></div>
            <button id="test" title="Open a muted 30-second test on this screen only">Test popup</button>
            <button id="live">Live view</button>
          </div>
          <small id="ringResult" role="status"></small>
          <details id="photos">
            <summary><ha-icon icon="mdi:image-multiple-outline"></ha-icon>Motion gallery<span id="count"></span></summary>
            <section>
              <p id="photosInfo"></p>
              <img id="photo" alt="Doorbell snapshot" hidden>
              <button id="older">Older</button><button id="newer">Newer</button><small id="taken"></small>
              <button hidden id="capture"></button><button hidden id="clear">Clear gallery</button>
              <p>Home Assistant keeps up to 20 snapshots. The doorbell’s SD archive is separate.</p>
            </section>
          </details>
          <details>
            <summary><ha-icon icon="mdi:bullhorn-outline"></ha-icon>Speaker<span id="speaker"></span></summary>
            <section>
              <p id="speakerInfo"></p>
              <section id="player" hidden>
                <button id="chime">Test chime</button><button id="halt">Stop</button>
                <label>Volume<input id="level" type="range" min="0" max="100" value="40"></label>
                <select id="voice" aria-label="Text to speech provider"></select>
                <input id="announceText" maxlength="200" placeholder="Announcement" aria-label="Announcement">
                <button id="announce">Announce</button>
                <p>The selected speech provider processes this text.</p>
              </section>
            </section>
          </details>
          <details>
            <summary><ha-icon icon="mdi:waveform"></ha-icon>Audio Sentinel<span id="sentinel"></span></summary>
            <section>
              <p id="detection"></p>
              <section id="monitorSettings" hidden>
                <p>Uses the doorbell microphone while dashboards are closed. Downloads the verified model on first start. Only monitor where permitted.</p>
                <div id="labels"></div>
                <label>Minimum score <input id="threshold" type="number" value="0.4" step="0.05" min="0.01" max="1"></label>
                <button id="monitor"></button><button id="apply">Apply</button>
              </section>
            </section>
          </details>
          <small role="alert" id="error"></small>
        </ha-card>`;
      const el = this.$;
      el("test").onclick = () => show(this.camera, true, true);
      el("live").onclick = () => show(this.camera, false);
      el("photos").ontoggle = () => this.photo();
      el("older").onclick = () => this.photo(1);
      el("newer").onclick = () => this.photo(-1);
      el("capture").onclick = () => this.fetch("capture", { enabled: !this.data.saving });
      el("clear").onclick = () => {
        if (window.confirm("Delete all Home Assistant snapshots saved by this intercom?")) this.fetch("clear");
      };
      el("monitor").onclick = () => this.monitor(!this.data.monitoring);
      el("apply").onclick = () => this.monitor(this.data.monitoring);
      el("chime").onclick = () => this.service("media_player", "play_media", {
        media_content_type: "music", media_content_id: "tuya-intercom://speaker-test"
      });
      el("level").onchange = e => this.service("media_player", "volume_set", { volume_level: +e.target.value / 100 });
      el("halt").onclick = () => this.service("media_player", "media_stop");
      el("announce").onclick = () => {
        const message = el("announceText").value.trim();
        if (message && el("voice").value)
          this.service("tts", "speak", { entity_id: el("voice").value, message, media_player_entity_id: this.data.speaker });
      };
      this.refresh();
      if (this.isConnected) this.fetch();
    }
    connectedCallback() {
      this.fetch();
      this.timer = setInterval(() => { if (!document.hidden) { this.refresh(); this.fetch(); } }, 8000);
    }
    disconnectedCallback() {
      clearInterval(this.timer);
      this.version++;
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
    }
    async service(domain, action, values = {}) {
      try {
        this.$("error").textContent = "";
        await this._hass.callService(domain, action, { entity_id: this.data.speaker, ...values });
        this.fetch();
      } catch { this.$("error").textContent = "Speaker action failed. Check permissions and the go2rtc connection."; }
    }
    monitor(enabled) {
      const sounds = [...this.$("labels").querySelectorAll("input:checked")].map(box => box.value);
      const threshold = +this.$("threshold").value;
      if (enabled && (!sounds.length || threshold < 0.01 || threshold > 1)) {
        this.$("error").textContent = "Choose sounds and a score between 0.01 and 1.";
        return;
      }
      this.fetch("monitor", enabled ? { enabled, sounds, threshold } : { enabled });
    }
    async fetch(action = "status", fields) {
      if (!this._hass || !this.camera || !current()) return;
      const version = ++this.version;
      const el = this.$;
      try {
        const data = await command(this.camera, action, fields);
        if (this.version !== version || !this.isConnected) return;
        this.data = data;
        if (action !== "status") el("error").textContent = "";
        const { storage, images, last } = data;
        el("storage").textContent = "SD · " + storage.state +
          (storage.recording == null ? "" : storage.recording ? " · Recording enabled" : " · Recording off");
        el("count").textContent = images.length + " saved";
        el("photosInfo").textContent = data.motion ? data.photo_status : "Motion picture reports unavailable";
        el("capture").hidden = !data.admin || (!data.motion && !data.saving);
        el("capture").textContent = data.saving ? "Stop saving" : "Save motion snapshots";
        el("clear").hidden = !data.admin || !images.length;
        this.photo();
        el("sentinel").textContent = data.sentinel;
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
        el("speakerInfo").textContent = ready ? "Plays at the door. Test at low volume." :
          "Needs a matched two-way Tuya stream in go2rtc.";
        el("player").hidden = !ready;
        if (ready) {
          if (this.shadowRoot.activeElement !== el("level")) el("level").value = player.attributes.volume_level * 100;
          const voices = Object.keys(this._hass.states).filter(id => id.startsWith("tts."));
          if (el("voice").length !== voices.length) el("voice").replaceChildren(
            ...voices.map(id => new Option(this._hass.states[id].attributes.friendly_name || id, id)));
          for (const id of ["voice", "announceText", "announce"]) el(id).hidden = !voices.length;
        }
      } catch {
        el("storage").textContent = "Linked doorbell unavailable";
        el("photo").removeAttribute("src");
        this.stamp = null;
        if (action !== "status") el("error").textContent = "Action unavailable. Check doorbell access.";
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
