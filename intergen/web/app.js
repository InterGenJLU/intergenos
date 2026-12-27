// InterGen Web UI — app.js
// Preceding-project patterns: WebSocket client, streaming token-by-token,
// inline provenance gate, session sidebar, HUD stats bar, keyboard shortcuts.
// Zero dependencies — vanilla JavaScript, one protocol, one backend.

(function () {
  'use strict';

  // ── Constants ──────────────────────────────────────────────────────────
  // The socket goes to the server that served this page, on whatever
  // address it was configured to serve (web_server.host and .port).
  const WS_URL = (location.protocol === 'https:' ? 'wss://' : 'ws://') +
    location.host + '/ws';
  const STATIC_URL = '/static/';
  const RECONNECT_DELAYS = [1000, 2000, 4000, 8000, 16000, 30000];
  const MARK_THINKING_ANIM = 'mark-pulse 1.2s ease-in-out infinite';
  const THINKING_DEFAULT = 'InterGen is thinking…';
  // G3-17: a sent message must reach a terminal state. If no server activity
  // (stream_start / response / error) arrives within this window the socket is
  // almost certainly half-open — the send was lost. We clear thinking, tell the
  // user plainly, and force a reconnect. Generous enough never to false-positive
  // on a legitimately slow first response (the daemon emits stream_start within
  // seconds of routing, even on a cold model).
  const RESPONSE_TIMEOUT_MS = 30000;
  // Once the server acknowledges a turn (turn_ack) the send demonstrably
  // arrived, so the failsafe above has done its job and would now be measuring
  // the wrong thing. A longer one takes over until the first content frame, so
  // a server that dies partway through a turn is still surfaced rather than
  // leaving the indicator spinning forever. Comfortably longer than the
  // server's own routing deadline, which is in turn strictly shorter than
  // RESPONSE_TIMEOUT_MS — an invariant checked against this file by
  // intergen/tests/test_turn_lifecycle_contract.py.
  const POST_ACK_TIMEOUT_MS = 120000;

  // ── State ──────────────────────────────────────────────────────────────
  const state = {
    ws: null,
    connected: false,
    clientId: '',
    sourceInterface: 'web',
    sessionId: 'default',
    switchingTo: '',
    messages: [],
    streaming: false,
    streamingContent: '',
    turnId: '',
    typeTimer: null,
    pendingGate: null,
    modelTier: 'medium',
    systemStatus: {},
    governance: {},
    reconnectIdx: 0,
    reconnectTimer: null,
    imageData: null,
    imageName: '',
    inputHistory: [],
    historyIndex: null,
    historyDraft: '',
    pendingResponseTimer: null,
    // True from the moment a message is sent until a frame ends its turn. The
    // liveness failsafe watches turns; a card a command raised (/file) is not
    // part of one.
    turnInFlight: false,
    // Characters of pasted text and chosen files the server has put in this
    // conversation (file_loaded), for the buffer indicator.
    loadedChars: 0,
    // Turns a /clear ended. The server ends a turn in flight before it says
    // the buffer is empty; a frame of that turn already on its way belongs to
    // the buffer that was emptied and is not shown.
    endedTurns: new Set(),
    // The work under way the pill is counting for (handleWorkUnderWay): its
    // line, its seconds when the frame was sent and when it arrived; and the
    // one-second timer that moves the count.
    work: null,
    workTimer: null,
  };

  // ── DOM refs ───────────────────────────────────────────────────────────
  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => document.querySelectorAll(sel);
  const dom = {
    messages: $('#messages'),
    streamingContainer: $('#streaming-container'),
    streamingContent: $('#streaming-content'),
    thinking: $('#thinking-indicator'),
    thinkingText: $('#thinking-indicator .thinking-text'),
    userInput: $('#user-input'),
    btnSend: $('#btn-send'),
    btnStop: $('#btn-stop'),
    btnForceStop: $('#btn-force-stop'),
    // The header thinking-mark was retired — the brand now lives in the window
    // titlebar and the in-chat thinking pill is the activity indicator. Stub it
    // so the existing mark-glow calls are harmless no-ops (no element to glow).
    headerMark: $('#header-mark') || { style: {} },
    connectionStatus: $('#connection-status'),
    hudModel: $('#hud-model .hud-value'),
    hudTier: $('#hud-tier .hud-value'),
    hudContext: $('#hud-context .hud-value'),
    hudUptime: $('#hud-uptime .hud-value'),
    sessionList: $('#session-list'),
    sidebar: $('#sidebar'),
    sidebarToggle: $('#sidebar-toggle'),
    modalOverlay: $('#modal-overlay'),
    modalTitle: $('#modal-title'),
    modalContent: $('#modal-content'),
    modalClose: $('#modal-close'),
    bannerContainer: $('#banner-container'),
    bufferIndicator: $('#buffer-indicator'),
    bufferTokens: $('#buffer-tokens'),
    btnNewSession: $('#btn-new-session'),
    btnGovernance: $('#btn-governance'),
    btnMetrics: $('#btn-metrics'),
    btnHealth: $('#btn-health'),
    btnEscalation: $('#btn-escalation'),
    btnPaste: $('#btn-paste'),

    btnFile: $('#btn-file'),

    fileInput: $('#file-input'),

    btnImage: $('#btn-image'),

    imageInput: $('#image-input'),

    imageIndicator: $('#image-indicator'),

    imageName: $('#image-name'),

    imageClear: $('#image-clear'),

    btnScreenshot: $('#btn-screenshot'),
  };

  // ── Auth token ─────────────────────────────────────────────────────────
  // The real token is set as window.__INTERGEN_TOKEN__ by the panel's
  // document-start user script, the one path that sets it: the server writes
  // no script into the page, and the page's policy refuses inline script.
  //
  // A browser holds a session instead, and only when the shell extension's
  // Open in Browser item opened it. The item puts a one-time sign-in in the
  // address's fragment, which the browser sends to no server; the page takes
  // it from there, strips it from the address and the history before it asks
  // the server anything, and exchanges it once for a session (browserSession).
  // The session is kept in sessionStorage, which belongs to this origin (its
  // port included) and this tab, so a reload keeps it, the dashboard reads it
  // from there, and no other server on the machine is ever sent it. It ends
  // when InterGen restarts or its token changes, and the page then says how to
  // sign in again.
  //
  // With neither, the client has NO valid credential — fabricating a random
  // one only produces an endless 401 reconnect loop that hides the real
  // cause. connect() FAILS LOUD instead, naming both ways a page ends up
  // without one: opened in a browser directly, or an account not set up yet.
  const CREDENTIAL_KEY = 'intergen_web_token';
  let signInWords = null;  // why this browser holds no session, when known

  function getAuthToken() {
    const token = window.__INTERGEN_TOKEN__ || null;
    // Hand the real token off to same-origin sub-pages (the dashboard is served
    // static, so it gets no server-side injection — it reads this). sessionStorage
    // is per-tab and cleared on close; on the single-user loopback panel this only
    // mirrors a token already in this page's JS.
    if (token) {
      try { sessionStorage.setItem(CREDENTIAL_KEY, token); } catch (e) {}
    }
    return token;
  }

  // The item's one-time sign-in from the address's fragment, or null. The
  // address and the history keep no credential once the page has read it.
  function takeSignIn() {
    const fragment = (location.hash || '').replace(/^#/, '');
    if (!fragment.startsWith('bootstrap=')) return null;
    history.replaceState(null, '', location.pathname + location.search);
    try {
      return decodeURIComponent(fragment.slice('bootstrap='.length)) || null;
    } catch (e) {
      return null;  // not a sign-in the item wrote
    }
  }

  // Exchange the sign-in, once, for this tab's session: a POST to this page's
  // own origin, the sign-in in the body, nothing kept by the browser itself.
  async function exchangeSignIn(bootstrap) {
    try {
      const response = await fetch('/api/panel-session', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ bootstrap }),
        credentials: 'omit',
        cache: 'no-store',
      });
      const answer = await response.json();
      if (response.ok && answer.session) return answer.session;
      signInWords = answer.message || ('InterGen answered ' + response.status);
    } catch (e) {
      signInWords = 'InterGen could not be asked to sign this browser in: '
        + e.message;
    }
    return null;
  }

  // Whether InterGen still honours this tab's session. A page cannot read
  // why a socket was refused, so it asks over HTTP before it opens one; a
  // server that does not answer leaves the session to the socket's retries.
  async function sessionStillHonoured(session) {
    try {
      const response = await fetch('/api/status', {
        headers: { 'Authorization': 'Bearer ' + session },
        credentials: 'omit',
        cache: 'no-store',
      });
      return response.status !== 401;
    } catch (e) {
      return true;
    }
  }

  // This tab's session: exchanged for the item's sign-in when the address
  // carries one, otherwise the one kept, once InterGen says it still honours
  // it. A promise of it, or null when there is nothing to ask the server.
  function browserSession() {
    const bootstrap = takeSignIn();
    if (bootstrap) {
      return exchangeSignIn(bootstrap).then((session) => {
        if (session) {
          try { sessionStorage.setItem(CREDENTIAL_KEY, session); } catch (e) {}
        }
        return session;
      });
    }
    let kept = null;
    try { kept = sessionStorage.getItem(CREDENTIAL_KEY); } catch (e) {}
    if (!kept) return null;
    return sessionStillHonoured(kept).then((honoured) => {
      if (honoured) return kept;
      try { sessionStorage.removeItem(CREDENTIAL_KEY); } catch (e) {}
      signInWords = 'This browser\'s InterGen session has ended: InterGen '
        + 'restarted or its token changed. Choose Open in Browser in the '
        + 'InterGen icon\'s menu again.';
      return null;
    });
  }

  // ── WebSocket ──────────────────────────────────────────────────────────
  // The socket opens at once with the panel window's token, and when there is
  // nothing to ask the server; with a browser's session, once the server has
  // answered for it.
  function connect() {
    const token = getAuthToken();
    const pending = token ? null : browserSession();
    if (pending) {
      pending.then(openSocket);
      return;
    }
    openSocket(token);
  }

  function openSocket(token) {
    if (!token) {
      updateConnectionStatus('disconnected');
      showBanner(signInWords || ('This page has no InterGen credential — a '
        + 'browser opened on it directly is not given one. Open InterGen from '
        + 'its app; if InterGen is not set up on this account yet, run '
        + '`intergen setup` in a terminal first.'), 'error');
      return;  // no credential → do not open a doomed socket or reconnect-loop
    }
    const url = `${WS_URL}?source_interface=web`;
    state.ws = new WebSocket(url, ['intergen', 'bearer.' + token]);

    state.ws.onopen = () => {
      state.connected = true;
      state.reconnectIdx = 0;
      updateConnectionStatus('connected');
    };

    state.ws.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data);
        handleServerMessage(msg);
      } catch (e) {
        console.debug('WS parse error:', e);
      }
    };

    state.ws.onclose = () => {
      state.connected = false;
      if (state.turnInFlight || state.streaming) {
        if (state.streamingContent) addMessage('assistant', state.streamingContent, '');
        addMessage('system', 'Connection to InterGen was lost before the reply finished.', '');
      }
      stopThinking();
      updateConnectionStatus('disconnected');
      scheduleReconnect();
    };

    state.ws.onerror = () => {
      updateConnectionStatus('reconnecting');
    };
  }

  function scheduleReconnect() {
    if (state.reconnectTimer) return;
    const delay = RECONNECT_DELAYS[state.reconnectIdx] || 30000;
    state.reconnectIdx = Math.min(state.reconnectIdx + 1, RECONNECT_DELAYS.length - 1);
    updateConnectionStatus('reconnecting');
    state.reconnectTimer = setTimeout(() => {
      state.reconnectTimer = null;
      connect();
    }, delay);
  }

  function send(msg) {
    if (state.ws && state.ws.readyState === WebSocket.OPEN) {
      state.ws.send(JSON.stringify(msg));
    }
  }

  // ── Message dispatch ───────────────────────────────────────────────────
  function handleServerMessage(msg) {
    const type = msg.type;
    if (msg.turn_id && state.endedTurns.has(msg.turn_id)) return;
    switch (type) {
      case 'connected':     handleConnected(msg); break;
      case 'turn_ack':     handleTurnAck(msg); break;
      case 'stream_start':  handleStreamStart(msg); break;
      case 'tool_ack':      handleToolFiller(msg); break;
      case 'tool_progress': handleToolFiller(msg); break;
      case 'work_under_way': handleWorkUnderWay(msg); break;
      case 'winding_down': handleWindingDown(msg); break;
      case 'stream_token':  handleStreamToken(msg); break;
      case 'stream_end':    handleStreamEnd(msg); break;
      case 'gate_prompt':   handleGatePrompt(msg); break;
      case 'gate_resolved': handleGateResolved(msg); break;
      case 'tool_executed': handleToolExecuted(msg); break;
      case 'system_status': handleSystemStatus(msg); break;
      case 'health_report': handleHealthReport(msg); break;
      case 'governance_report': handleGovernanceReport(msg); break;
      case 'tier_status':   handleTierStatus(msg); break;
      case 'metrics_report': handleMetricsReport(msg); break;
      case 'session_list':  handleSessionList(msg); break;
      case 'session_switched': handleSessionSwitched(msg); break;
      case 'session_created': handleSessionCreated(msg); break;
      case 'file_loaded':   handleFileLoaded(msg); break;
      case 'buffer_cleared': handleBufferCleared(msg); break;
      case 'response':      handleResponse(msg); break;
      case 'frontier_response': handleFrontierResponse(msg); break;
      case 'model_changed': handleModelChanged(msg); break;
      case 'error':         handleError(msg); break;
    }
  }

  // ── Handlers ───────────────────────────────────────────────────────────
  function handleConnected(msg) {
    state.clientId = msg.client_id || '';
    state.systemStatus = msg.system_status || {};
    state.governance = msg.system_status?.governance || {};
    // Clear the transient "Connecting to InterGen..." line now that the socket
    // is up. It was previously appended as a permanent transcript line and
    // never removed on the connected frame, so it lingered forever even after
    // a successful connect (exactly the stuck message the operator saw).
    if (state.connectingMsgEl) {
      state.connectingMsgEl.remove();
      state.connectingMsgEl = null;
    }
    // Surface an engine-down state: the daemon + transport can be fully up
    // while no local model/inference server is loaded, in which case a sent
    // message would fail with an opaque error. Tell the user how to fix it.
    const engine = state.systemStatus.engine;
    if (engine && engine.ready === false) {
      if (engine.model_present) {
        // Setup HAS run (the model is on disk) — the inference server just
        // hasn't finished loading the model yet. Normal on first launch / right
        // after login; no user action is needed.
        showBanner("InterGen's model is still starting up — this can take a "
          + 'moment on first launch. It will be ready shortly; no action needed.',
          'warning');
      } else {
        // No model on disk — setup genuinely has not been run.
        showBanner('No local model is set up yet — run `intergen setup` in a '
          + 'terminal to download and start it.', 'error');
      }
    }
    updateHUD();
  }

  function handleStreamStart(msg) {
    clearResponseTimeout();  // server is responding — disarm the failsafe
    clearWorkCount();
    state.streaming = true;
    state.streamingContent = '';
    state.turnId = msg.turn_id || '';
    // Hold the thinking pill until the FIRST token actually arrives (the swap
    // happens in handleStreamToken). The model frequently goes straight to a
    // tool call with no leading text, and the tool can take many seconds to
    // run; previously we hid the pill here and revealed the still-empty
    // streaming container, leaving an empty "InterGen" bubble with no activity
    // indicator during that gap (dock arc item 1a, .241 2026-06-10). Keep the
    // pill up and the container hidden until there's real content to show.
    // Reset the pill label to the neutral default; a tool turn replaces it
    // with a hop-1 ack the moment it commits to the tool path (tool_ack).
    if (state.typeTimer) { clearInterval(state.typeTimer); state.typeTimer = null; }
    if (dom.thinkingText) dom.thinkingText.textContent = THINKING_DEFAULT;
    dom.thinking.classList.remove('hidden');
    dom.streamingContainer.classList.add('hidden');
    dom.streamingContent.textContent = '';
    dom.headerMark.style.animation = MARK_THINKING_ANIM;
    scrollToBottom();
  }

  // Perceived-latency fillers (hop-1 ack + hop-2 progress): the thinking
  // indicator SPEAKS the line. Both reuse the pill — make sure it's visible
  // (a hop-2 may arrive after leading text already hid it) and set its text.
  // Any real stream_token hides the pill again (see handleStreamToken).
  function handleToolFiller(msg) {
    if (!msg.text || !dom.thinkingText) return;
    // Type the filler out too — this is the "Let me check on that" line the
    // operator mistook for a timestamp because it appeared instantly. Cancel
    // any in-flight type-out first (a hop-2 nudge replacing a hop-1 ack).
    if (state.typeTimer) { clearInterval(state.typeTimer); state.typeTimer = null; }
    clearWorkCount();
    dom.thinking.classList.remove('hidden');
    dom.headerMark.style.animation = MARK_THINKING_ANIM;
    state.typeTimer = typeText(dom.thinkingText, msg.text, {
      onDone: () => { state.typeTimer = null; },
    });
    scrollToBottom();
  }

  function handleStreamToken(msg) {
    const token = msg.token || '';
    // Any real content token ends the filler stage — always hide the pill (it
    // may have been re-shown by a hop-2 nudge after leading text) and cancel an
    // in-flight filler type-out so it can't keep ticking on the hidden pill.
    if (state.typeTimer) { clearInterval(state.typeTimer); state.typeTimer = null; }
    clearWorkCount();
    dom.thinking.classList.add('hidden');
    // First token of the stream — reveal the streaming bubble. The container's
    // hidden state is the "first token" flag (set hidden at stream_start).
    if (dom.streamingContainer.classList.contains('hidden')) {
      dom.streamingContainer.classList.remove('hidden');
    }
    state.streamingContent += token;
    dom.streamingContent.textContent = state.streamingContent;
    scrollToBottom();
  }

  function handleStreamEnd(msg) {
    state.streaming = false;
    const full = msg.full_response || state.streamingContent;
    const source = msg.source || '';
    // Terminal for this turn: clear both the streaming bubble and the pill (the
    // latter guarantees no stuck "thinking" if the stream ended without ever
    // emitting a token), and disarm the failsafe. A card answered during the
    // turn re-armed it, and left armed it reported this completed turn as one
    // that stopped responding and forced a reconnect.
    stopThinking();
    dom.streamingContainer.classList.add('hidden');
    dom.streamingContent.textContent = '';
    addMessage('assistant', full, source);
    // The kept answer is not always the text that arrived token by token: a
    // screen on the server can rewrite it after the tokens were sent, and this
    // handler replaces what was on the screen with it. When that happens the
    // server says so on the final frame and gives the reason in plain language,
    // and the reason is shown here — the text a person watched arrive is never
    // quietly exchanged for a different one.
    if (msg.replaced_streamed_text) addReplacementNote(msg.replacement_reason);
    if (msg.stats) addStatsRow(msg.stats, msg.confidence);
    if (msg.escalation_offer) addFrontierOffer(msg.escalation_offer);
    state.streamingContent = '';
  }

  // Phone-a-friend OFFER (decision #4): render an "Ask my frontier model" affordance
  // under the local answer. Clicking it sends a frontier_escalate for the LAST user
  // message; the daemon shows a show-before-send consent dialog (the user reviews the
  // exact outbound content) before anything leaves the machine. Clicking NEVER sends
  // on its own — consent is still required at the modal.
  function addFrontierOffer(offerText) {
    if (!state.lastUserMessage) return;
    const el = document.createElement('div');
    el.className = 'message assistant frontier-offer';
    const btn = document.createElement('button');
    btn.className = 'frontier-offer-btn';
    btn.textContent = 'Ask my frontier model';
    btn.addEventListener('click', () => {
      btn.disabled = true;
      sendFrontierEscalate(state.lastUserMessage);
    });
    const note = document.createElement('div');
    note.className = 'content';
    note.textContent = offerText;
    el.appendChild(note);
    el.appendChild(btn);
    dom.messages.appendChild(el);
    scrollToBottom();
  }

  function sendFrontierEscalate(content) {
    if (state.ws && state.ws.readyState === WebSocket.OPEN) {
      showBanner('Review the send in the consent dialog…', 'info');
      send({ type: 'frontier_escalate', content });
    } else {
      showBanner('Not connected to InterGen. Check if the daemon is running.', 'error');
    }
  }

  function handleFrontierResponse(msg) {
    // An answer is shown as the model's turn only when the server says the
    // send produced one. A send the model answered with nothing, and every
    // send that did not happen, is a notice in the banner instead: neither is
    // something the model said.
    if (msg.sent && msg.answered !== false) {
      const src = msg.provider ? 'frontier:' + msg.provider : 'frontier';
      addMessage('assistant', msg.content, src, { typewriter: true });
      return;
    }
    const fallback = msg.sent
      ? 'Your frontier model returned no answer.'
      : 'Nothing was sent to the frontier model.';
    showBanner(msg.content || fallback, 'info');
  }

  function handleGatePrompt(msg) {
    state.pendingGate = msg;
    // The server is now waiting on THIS PERSON, and they may take as long as
    // they like. Disarm the liveness failsafe: firing it here would force-close
    // the socket while the card is still on screen and lose the decision with
    // it. handleGateResolved re-arms once the answer is back with the server.
    clearResponseTimeout();
    clearWorkCount();
    state.streaming = false;
    dom.streamingContainer.classList.add('hidden');
    dom.headerMark.style.animation = '';
    const gateEl = document.createElement('div');
    gateEl.className = 'message assistant gate-card';
    gateEl.innerHTML = buildGateCard(msg);
    dom.messages.appendChild(gateEl);
    scrollToBottom();
  }

  function handleGateResolved(msg) {
    state.pendingGate = null;
    state.streamingContent = '';
    // The decision is back with the server and the turn is its responsibility
    // again, so the liveness failsafe disarmed in handleGatePrompt comes back —
    // for a turn. A card a command raised (/file) is ended by the command's
    // tool_executed line and no terminal frame follows it, so re-arming there
    // reported a server that had finished as one that stopped responding, and
    // forced a reconnect.
    if (state.turnInFlight) {
      armResponseTimeout(
        POST_ACK_TIMEOUT_MS,
        'InterGen stopped responding partway through that — reconnecting…');
    }
    // single-gate review: the user-facing outcome of a deny is now the deterministic honest
    // handoff (streamed as tokens by the server) — advising the real path
    // forward, not a bare "action denied" system line. So nothing extra is
    // rendered here; the resolved event just clears the pending-gate state.
  }

  function handleToolExecuted(msg) {
    const icon = msg.success ? '✓' : '✗';
    const summary = (msg.summary || '').trim();
    const el = document.createElement('div');
    el.className = 'message system tool';
    let html = `<div class="tool-line">${icon} <strong>${escapeHTML(msg.tool_name)}</strong>: ${escapeHTML(summary)}</div>`;
    // "Show full output" expander — only present when the server sent the full
    // payload (i.e. it differs from the summary line). Toggled by a delegated
    // click handler (see below); the full output is escaped into a <pre>.
    if (typeof msg.full_output === 'string' && msg.full_output.length) {
      html += `<button class="tool-toggle" type="button" aria-expanded="false">▸ show full output</button>`;
      html += `<pre class="tool-full" hidden>${escapeHTML(msg.full_output)}</pre>`;
    }
    el.innerHTML = html;
    dom.messages.appendChild(el);
    scrollToBottom();
  }

  // The switch is rendered from the SERVER's reply, never optimistically. The
  // transcript that arrives is what the server actually loaded, so what the
  // user sees and the message_count it reports come from the same load.
  function handleSessionSwitched(msg) {
    stopThinking();
    dom.messages.innerHTML = '';
    clearLoadedIndicator();
    const messages = Array.isArray(msg.messages) ? msg.messages : [];
    for (const m of messages) {
      addMessage(m.role || 'assistant', m.content || '', '');
    }
    const label = state.switchingTo || msg.session_id || '';
    state.switchingTo = '';
    if (!messages.length) {
      // An empty session is a real state and says so — distinct from the
      // failure this replaced, where a session WITH history rendered blank.
      addMessage('system', `Switched to session: ${label} (no messages yet)`, '');
    }
    scrollToBottom();
  }

  // The server has emptied the model's buffer and withdrawn the offers staged
  // in it. The pane is emptied on this frame and not before, so it never shows
  // a cleared conversation the model is still reading.
  function handleBufferCleared() {
    // The server ended the turn in flight before it emptied the buffer, so
    // that turn is over here too, and nothing more of it is shown.
    if (state.turnId) state.endedTurns.add(state.turnId);
    stopThinking();
    state.streaming = false;
    state.streamingContent = '';
    dom.streamingContainer.classList.add('hidden');
    dom.streamingContent.textContent = '';
    dom.messages.innerHTML = '';
    state.messages.length = 0;
    clearLoadedIndicator();
  }

  // The new conversation exists once the server has made it: the old one's
  // cards, offers and buffer are ended there. Painted from this frame, as a
  // switch is painted from session_switched, so the pane never announces a
  // conversation the server did not start.
  function handleSessionCreated() {
    // The server cancelled the work of the conversation it ended, so nothing
    // more will arrive for a turn that was in flight in it.
    stopThinking();
    dom.messages.innerHTML = '';
    state.messages.length = 0;
    clearLoadedIndicator();
    addMessage('system', 'New conversation started.', '');
  }

  // /new and the New-session button. send() drops a frame on a socket that is
  // not open, so the connection is checked here and the person told.
  function requestNewConversation() {
    if (state.ws && state.ws.readyState === WebSocket.OPEN) {
      send({ type: 'new_session' });
    } else {
      showBanner('Not connected to InterGen. Check if the daemon is running.', 'error');
    }
  }

  // The server has put a chosen file or pasted text in the conversation. The
  // page says so, and lights the buffer indicator, on this frame and not
  // before.
  function handleFileLoaded(msg) {
    const chars = msg.chars || 0;
    addMessage('system',
      `File loaded: ${msg.filename || 'file'} (${chars} chars)`, '');
    state.loadedChars += chars;
    dom.bufferTokens.textContent = Math.round(state.loadedChars / 4);
    dom.bufferIndicator.classList.remove('hidden');
  }

  // What was loaded belonged to the conversation the server has emptied, ended
  // or left, so the indicator goes out with it.
  function clearLoadedIndicator() {
    state.loadedChars = 0;
    dom.bufferIndicator.classList.add('hidden');
  }

  // Pasted text goes where a chosen file goes: the server's /file content path
  // puts it in the conversation and answers file_loaded. "Buffer loaded" used
  // to be printed here over nothing sent.
  function loadPastedText(text) {
    if (state.ws && state.ws.readyState === WebSocket.OPEN) {
      send({ type: 'slash_command', command: '/file',
             filename: 'pasted text', content: text });
    } else {
      showBanner('Not connected to InterGen. Check if the daemon is running.', 'error');
    }
  }

  function handleSystemStatus(msg) {
    state.systemStatus = msg;
    state.governance = msg.governance || {};
    updateHUD();
  }

  function handleHealthReport(msg) {
    const el = document.createElement('div');
    el.className = 'message assistant';
    el.innerHTML = `<span class="sender">Health Report</span><div class="content">${buildHealthCard(msg)}</div>`;
    dom.messages.appendChild(el);
    scrollToBottom();
  }

  function handleGovernanceReport(msg) {
    const el = document.createElement('div');
    el.className = 'message assistant';
    el.innerHTML = `<span class="sender">Governance</span><div class="content">${buildGovernanceCard(msg)}</div>`;
    dom.messages.appendChild(el);
    scrollToBottom();
  }

  // The server's answer to /tier: the governance engine's snapshot, or
  // "unavailable" when no engine is running. Shown, and the HUD's tier follows
  // it; /tier used to answer with nothing on the page.
  function handleTierStatus(msg) {
    const snap = msg.tier;
    if (snap && typeof snap === 'object') {
      const name = snap.autonomy_tier_name || '?';
      const num = (snap.autonomy_tier ?? '?');
      addMessage('system', `Autonomy tier: ${name} (tier ${num})`, '');
      state.governance = { ...state.governance, ...snap };
      updateHUD();
    } else {
      addMessage('system',
        'The autonomy tier is not available: no governance engine is running.', '');
    }
  }

  function handleMetricsReport(msg) {
    const el = document.createElement('div');
    el.className = 'message assistant';
    const req = msg.requests || 0;
    const llm = msg.llm_calls || 0;
    const esc = msg.escalations || 0;
    el.innerHTML = `<span class="sender">Metrics</span><div class="content">
      <p>Requests: ${req} | LLM calls: ${llm} | Escalations: ${esc}</p>
    </div>`;
    dom.messages.appendChild(el);
    scrollToBottom();
  }

  function handleSessionList(msg) {
    if (msg.current_session_id) state.sessionId = msg.current_session_id;
    renderSessions(msg.sessions || []);
  }

  function handleResponse(msg) {
    // Fast-path (cache/keyword/semantic/identity/memory) answer — non-streaming.
    // This previously never cleared the thinking indicator, leaving the mark
    // glowing until the next interaction (G3-17 sibling). Clear it here.
    stopThinking();
    if (msg.content) {
      // Type the reply out rather than landing it instantly. The "show full
      // output" expander is attached once typing finishes so it doesn't pop in
      // above the still-typing text (the delegated handler toggles
      // button.nextElementSibling, so the <pre> must follow the button).
      const el = addMessage('assistant', msg.content, msg.source || '', {
        typewriter: true,
        onTyped: () => {
          if (el && typeof msg.full_output === 'string' && msg.full_output.length) {
            const btn = document.createElement('button');
            btn.className = 'tool-toggle';
            btn.type = 'button';
            btn.setAttribute('aria-expanded', 'false');
            btn.textContent = '▸ show full output';
            const pre = document.createElement('pre');
            pre.className = 'tool-full';
            pre.hidden = true;
            pre.textContent = msg.full_output;
            el.appendChild(btn);
            el.appendChild(pre);
          }
        },
      });
    }
  }

  function handleModelChanged(msg) {
    state.modelTier = msg.tier;
    dom.hudModel.textContent = msg.tier;
  }

  function handleError(msg) {
    const code = msg.code || 'unknown';
    // Busy refuses another send; the original request still owns its activity.
    if (code !== 'busy') stopThinking();
    const message = msg.message || 'An error occurred';
    console.error(`InterGen error [${code}]: ${message}`);
    addMessage('system', message, '');
  }

  // ── Message rendering ──────────────────────────────────────────────────
  // Type text into an element a few characters per tick so InterGen's replies
  // "type out" instead of landing all at once (operator: an instant fast-path
  // reply read like a stray timestamp — he didn't register it as a reply). The
  // streaming path already animates via real tokens; this is for the instant
  // paths (fast-path responses, frontier replies, the thinking-pill filler).
  // Total duration is capped so long answers don't crawl. textContent is set
  // incrementally (auto-escaped — no HTML injection). Returns the interval id
  // so callers that reuse one target (the pill) can cancel an in-flight run.
  const TYPE_CHAR_MS = 16;   // per-tick cadence
  const TYPE_MAX_MS = 1400;  // cap total type-out for long replies
  function typeText(targetEl, text, opts) {
    opts = opts || {};
    const full = String(text == null ? '' : text);
    targetEl.textContent = '';
    const ticks = Math.max(1, Math.round(TYPE_MAX_MS / TYPE_CHAR_MS));
    const perTick = Math.max(1, Math.ceil(full.length / ticks));
    let i = 0;
    const timer = setInterval(() => {
      i += perTick;
      targetEl.textContent = full.slice(0, i);
      if (opts.scroll !== false) scrollToBottom();
      if (i >= full.length) {
        clearInterval(timer);
        targetEl.textContent = full;
        if (opts.onDone) opts.onDone();
      }
    }, TYPE_CHAR_MS);
    return timer;
  }

  function addMessage(role, content, source, opts) {
    opts = opts || {};
    const el = document.createElement('div');
    el.className = `message ${role}`;
    let senderHTML = '';
    if (role === 'user') senderHTML = '<span class="sender">You</span>';
    else if (role === 'assistant') senderHTML = '<span class="sender">InterGen</span>';
    el.innerHTML = senderHTML + `<div class="content"></div><span class="timestamp">${timeNow()}</span>`;
    const contentEl = el.querySelector('.content');
    dom.messages.appendChild(el);
    // Assistant replies render a safe markdown subset (escape-first); user and
    // system text stays literal so a stray backtick never becomes markup.
    const renderFinal = () => {
      if (role === 'assistant') contentEl.innerHTML = renderMarkdownSafe(content);
      else contentEl.textContent = content;
    };
    if (opts.typewriter) {
      // Type the raw text out, then resolve it into rendered markdown.
      typeText(contentEl, content, { onDone: () => { renderFinal(); if (opts.onTyped) opts.onTyped(); } });
    } else {
      renderFinal();
      if (opts.onTyped) opts.onTyped();
    }
    state.messages.push({ role, content, source, timestamp: timeNow() });
    if (state.messages.length > 200) {
      state.messages.splice(0, 50);
      const keep = dom.messages.children;
      for (let i = 0; i < 50 && i < keep.length; i++) {
        keep[i].remove();
      }
    }
    scrollToBottom();
    return el;
  }

  // Why the kept answer differs from the text that was streamed. The reason is
  // server-authored plain language; it is set as TEXT, never as markup.
  function addReplacementNote(reason) {
    const el = document.createElement('div');
    el.className = 'message system replacement-note';
    el.textContent = 'This answer was rewritten before it was kept: '
      + (reason || 'the server did not give a reason.');
    dom.messages.appendChild(el);
  }

  function addStatsRow(stats, confidence) {
    const el = document.createElement('div');
    el.className = 'message system stats-panel';
    // Every cell is numeric BY CONSTRUCTION: a non-number collapses to 0 (or n/a
    // for the optional confidence), so no daemon/route/model text can reach the
    // assigned innerHTML as live markup. The counters are daemon-computed numbers
    // today; coercing at the sink makes the whole row safe-by-construction rather
    // than safe-because-the-producer-sends-numbers (escape-first posture).
    const num = (v) => (typeof v === 'number') ? v : 0;
    const conf = (typeof confidence === 'number') ? confidence.toFixed(2) : 'n/a';
    el.innerHTML = `
      <span>⏱ ${num(stats.total_ms)}ms</span> |
      <span>tokens: ${num(stats.tokens)}</span> |
      <span>tools: ${num(stats.tool_calls_count)}</span> |
      <span>conf: ${conf}</span>
    `;
    dom.messages.appendChild(el);
  }

  // ── Permission prompt ──────────────────────────────────────────────────
  // This is NOT an error and NOT "blocked" — the action is simply paused for
  // the user's OK (it needs administrator rights). Keep it plain and friendly:
  // what InterGen wants to do, and the choice. No jargon (provenance, gate
  // internals, raw JSON) a normal person shouldn't have to read.
  function buildGateCard(msg) {
    const tcId = escapeHTML(msg.tool_call_id || '');
    const tool = msg.tool_name || '?';
    // the review card: the server now sends a `card` object translated to plain
    // user language (what / command / classification / footer / optional egress
    // reason). Render it as a trust surface — the concrete command shown for
    // transparency, the computed classification in a user sentence (never the raw
    // "privileged_state_changing" label), and the administrator-boundary note up
    // front. v1 buttons are Approve / Deny per ruling 1c. Falls back to the
    // legacy phrasing when an old server sends no card object.
    const card = msg.card;
    let html = `<span class="sender">Permission needed — ${escapeHTML(tool)}</span>`;
    if (card && typeof card === 'object') {
      html += `<div class="content">`;
      html += `<p>InterGen would like to <strong>${escapeHTML(card.what || 'do this')}</strong></p>`;
      // A file write: what was read from outside before it, and the text that
      // will stand in the file, whole, in a box that scrolls. It has no command
      // line; its sentence stands above. (The line break after <pre> is the one
      // HTML drops, so a text that begins with an empty line keeps it.)
      const text = typeof card.text === 'string' ? card.text : null;
      if (card.read_before) {
        html += `<p class="gate-read-before">${escapeHTML(card.read_before)}</p>`;
      }
      if (text !== null) {
        html += `<p class="gate-text-heading">${escapeHTML(card.text_heading || '')}</p>`;
        if (text) {
          html += `<pre class="gate-text" tabindex="0" aria-label="The text to be written">\n${escapeHTML(text)}</pre>`;
        }
      }
      if (card.command && text === null) {
        html += `<p class="gate-command"><code>${escapeHTML(card.command)}</code></p>`;
      }
      if (card.classification) {
        html += `<p class="gate-classification">${escapeHTML(card.classification)}</p>`;
      }
      // The egress-scan reason, when the outbound content was flagged for review
      // (folded in by the registry) — surfaced, never silently dropped.
      if (card.reason) {
        html += `<p class="gate-reason">${escapeHTML(card.reason)}</p>`;
      }
      if (card.footer) {
        html += `<p class="gate-footer">${escapeHTML(card.footer)}</p>`;
      }
      html += `<div class="gate-actions">
        <button class="gate-btn allow" data-tcid="${tcId}" data-decision="allow">Approve</button>
        <button class="gate-btn deny" data-tcid="${tcId}" data-decision="deny">Deny</button>
      </div></div>`;
      return html;
    }
    // Legacy fallback (older server sent no card): describe from raw action + provenance.
    const provLabel = (msg.provenance || {}).classification || 'user_direct';
    const provClass = { user_direct: 'direct', user_implied: 'implied', ingress_derived: 'ingress' }[provLabel] || 'direct';
    const what = describeGateAction(tool, msg.action || '');
    html += `<span class="provenance-badge ${provClass}">${escapeHTML(provLabel)}</span>`;
    html += `<div class="content"><p>InterGen would like to <strong>${escapeHTML(what)}</strong>. This needs administrator rights — allow it?</p>`;
    html += `<div class="gate-actions">
      <button class="gate-btn allow" data-tcid="${tcId}" data-decision="allow">Allow once</button>
      <button class="gate-btn deny" data-tcid="${tcId}" data-decision="deny">Not now</button>
    </div></div>`;
    return html;
  }

  // Translate a tool call into a plain-language phrase for the permission prompt.
  function describeGateAction(tool, actionJson) {
    let a = {};
    try { a = JSON.parse(actionJson); } catch (e) { a = {}; }
    const act = (a.action || '').toLowerCase();
    const svc = a.service || a.unit || '';
    const pkg = a.package || '';
    if (tool === 'manage_services' && svc) {
      const verb = { restart: 'restart', stop: 'stop', start: 'start', enable: 'enable', disable: 'disable', reload: 'reload' }[act] || act || 'change';
      return `${verb} the ${svc} service`;
    }
    if (tool === 'manage_packages' && pkg) {
      const verb = { install: 'install', remove: 'remove', uninstall: 'remove', update: 'update', upgrade: 'update' }[act] || act || 'manage';
      return `${verb} the ${pkg} package`;
    }
    if (tool === 'write_file' && a.path) return `save changes to ${a.path}`;
    if (tool === 'run_command' && a.command) return `run: ${String(a.command).slice(0, 80)}`;
    return act ? `${act} (${tool})` : `use ${tool}`;
  }

  // ── Health card builder ────────────────────────────────────────────────
  function buildHealthCard(msg) {
    const layers = msg.layers || [];
    let html = '';
    for (const layer of layers) {
      html += `<p style="color:var(--accent);font-weight:600;margin-top:8px">${escapeHTML(layer.name || '')}</p>`;
      for (const check of layer.checks || []) {
        const dot = { green: '●', yellow: '●', red: '●' }[check.status] || '○';
        const color = { green: 'var(--success)', yellow: 'var(--warning)', red: 'var(--destructive)' }[check.status] || 'var(--text-ghost)';
        html += `<p style="color:${color};font-size:13px;margin:2px 0">${dot} ${escapeHTML(check.name)}: ${escapeHTML(check.summary || '')}</p>`;
      }
    }
    return html;
  }

  // ── Governance card builder ─────────────────────────────────────────────
  // A report from a server with no governance engine has no tier, hash or
  // cooldown field: an absent one reads as not available, in the words of
  // /tier, and a present one is drawn as it was sent. The hash state is read
  // by its type: the alarm is drawn only for a mismatch the daemon states
  // (false).
  function buildGovernanceCard(msg) {
    const noEngine = 'not available: no governance engine is running.';
    const absent = (value) => value === undefined || value === null;
    const name = msg.autonomy_tier_name;
    const hashOk = msg.hash_verified;
    const cooldowns = msg.active_cooldowns;
    const cmds = msg.commandments || [];

    let html;
    if (absent(name)) {
      html = `<p style="color:var(--text-dim)">The autonomy tier is ${noEngine}</p>`;
    } else {
      const tier = typeof name === 'string' && name !== '' ? name : '?';
      html = `<p style="font-weight:600;color:var(--accent)">Tier: ${escapeHTML(tier)}</p>`;
    }
    if (hashOk === true) {
      html += `<p style="color:var(--success)">Hash: ✓ VERIFIED</p>`;
    } else if (hashOk === false) {
      html += `<p style="color:var(--destructive)">Hash: ✗ UNVERIFIED — TAMPER DETECTED</p>`;
    } else {
      html += `<p style="color:var(--text-dim)">The hash check is ${noEngine}</p>`;
    }
    html += absent(cooldowns)
      ? `<p style="color:var(--text-dim)">Cooldowns are ${noEngine}</p>`
      : `<p style="color:var(--text-dim)">Active cooldowns: ${escapeHTML(String(cooldowns))}</p>`;
    html += '<p style="font-weight:600;color:var(--accent);margin-top:8px">The Ten Commandments:</p>';
    for (const c of cmds) {
      const enf = c.enforcement === 'code_enforced' ? '[code]' : '[prompt]';
      html += `<p style="font-size:13px;margin:2px 0;padding-left:8px;border-left:2px solid var(--accent)">${c.num}. ${escapeHTML(c.title)} <span style="color:var(--text-ghost);font-size:10px">${enf}</span></p>`;
    }
    return html;
  }

  // ── HUD ────────────────────────────────────────────────────────────────
  function updateHUD() {
    const ss = state.systemStatus;
    dom.hudModel.textContent = ss.model?.tier || state.modelTier;
    dom.hudTier.textContent = state.governance?.autonomy_tier_name || '--';
    // CTX: real context window from system_status (was hardcoded '--'). Compact
    // form (e.g. 16384 -> "16K"); '--' only when no model/context is up.
    const cs = ss.context_size || 0;
    dom.hudContext.textContent = cs >= 1000 ? Math.round(cs / 1000) + 'K'
                               : (cs > 0 ? String(cs) : '--');
    dom.hudUptime.textContent = fmtUptime(ss.uptime_seconds || 0);
  }

  function updateConnectionStatus(status) {
    dom.connectionStatus.className = 'hud-dot ' + status;
    dom.connectionStatus.title = status.charAt(0).toUpperCase() + status.slice(1);
  }

  // ── Sessions ───────────────────────────────────────────────────────────
  function renderSessions(sessions) {
    dom.sessionList.innerHTML = '';
    const localTime = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' });
    for (const s of sessions) {
      const el = document.createElement('div');
      el.className = 'session-item' + (s.session_id === state.sessionId ? ' active' : '');
      const updated = typeof s.updated === 'string' ? Date.parse(s.updated) : NaN;
      const when = Number.isFinite(updated) ? localTime.format(updated) : 'Time unavailable';
      el.innerHTML = `${s.is_live ? '<span class="session-badge"></span>' : ''}<div class="session-title">${escapeHTML(s.title || 'Untitled')}</div><div class="session-meta">${escapeHTML(when)} · ${escapeHTML(s.category || 'general')}</div>`;
      el.addEventListener('click', () => {
        state.sessionId = s.session_id;
        state.switchingTo = s.title || s.session_id;
        // The pane is repainted when the server's session_switched arrives with
        // the transcript. Clearing and announcing the switch here would assert
        // an outcome the server has not confirmed — and when the transcript
        // never came, that optimistic notice was the whole of what the user saw.
        send({ type: 'switch_session', session_id: s.session_id });
      });
      dom.sessionList.appendChild(el);
    }
  }

  // ── Input ──────────────────────────────────────────────────────────────
  // ── Thinking-state failsafe (G3-17) ──────────────────────────────────────
  function clearResponseTimeout() {
    if (state.pendingResponseTimer) {
      clearTimeout(state.pendingResponseTimer);
      state.pendingResponseTimer = null;
    }
  }

  // Hide the thinking indicator and stop the mark glow, disarm the
  // response-timeout and mark the turn ended. Use for a server message that
  // ends a turn.
  function stopThinking() {
    state.turnInFlight = false;
    state.streaming = false;
    state.streamingContent = '';
    dom.streamingContainer.classList.add('hidden');
    dom.streamingContent.textContent = '';
    dom.btnStop.disabled = true;
    dom.btnStop.classList.add('hidden');
    offerForceStop(false);
    state.windingDown = false;
    if (dom.thinkingText) dom.thinkingText.setAttribute('aria-live', 'off');
    clearResponseTimeout();
    clearWorkCount();
    if (state.typeTimer) { clearInterval(state.typeTimer); state.typeTimer = null; }
    dom.headerMark.style.animation = '';
    dom.thinking.classList.add('hidden');
  }

  // Armed when a message is sent, and re-armed (longer, with wording that fits)
  // once the server acknowledges the turn. If it fires, the server has gone
  // quiet: clear thinking, surface it honestly, force a reconnect.
  function armResponseTimeout(waitMs, notice) {
    clearResponseTimeout();
    const wait = waitMs || RESPONSE_TIMEOUT_MS;
    const message = notice || "InterGen didn't respond — reconnecting…";
    state.pendingResponseTimer = setTimeout(() => {
      state.pendingResponseTimer = null;
      if (state.streaming) return;  // tokens are flowing — the socket is alive
      if (state.pendingGate) return;  // a consent card is up — the wait is ours
      dom.headerMark.style.animation = '';
      dom.thinking.classList.add('hidden');
      dom.streamingContainer.classList.add('hidden');
      showBanner(message, 'warning');
      // Force the (likely half-open) socket closed; onclose → scheduleReconnect.
      try { if (state.ws) state.ws.close(); } catch (e) { /* already gone */ }
    }, wait);
  }

  // A part of a tool's work is under way on the server — the tool itself, the
  // check of a picture it took, or the model putting its result into words —
  // or, for a message queued behind another request, that request's. The
  // server sends the frame at once and every few seconds while the work runs
  // (web_server._WORK_PROGRESS_INTERVAL_S), so each one re-arms the liveness
  // failsafe at its own window, RESPONSE_TIMEOUT_MS: the server is
  // demonstrably there, and once the work ends its own deadline still runs out
  // first (test_turn_lifecycle_contract.py). The pill shows the one line the
  // server names and a count of seconds kept here, beside its moving dots;
  // nothing is added to the conversation.
  function handleWorkUnderWay(msg) {
    if (!state.turnInFlight || !dom.thinkingText) return;
    armResponseTimeout(
      RESPONSE_TIMEOUT_MS,
      'InterGen stopped responding partway through that — reconnecting…');
    // A command that was told to end says how it stands itself (handleWindingDown).
    if (state.windingDown) return;
    if (state.typeTimer) { clearInterval(state.typeTimer); state.typeTimer = null; }
    state.work = {
      text: msg.text || THINKING_DEFAULT,
      seconds: Number(msg.elapsed_s) || 0,
      at: Date.now(),
    };
    dom.thinking.classList.remove('hidden');
    dom.headerMark.style.animation = MARK_THINKING_ANIM;
    renderWorkCount();
    if (!state.workTimer) state.workTimer = setInterval(renderWorkCount, 1000);
    scrollToBottom();
  }

  // The request's command was told to end and has not ended yet: the server says how
  // it stands, at each change and every few seconds. Force stop is a button of its
  // own, there only while the server offers it; it takes no press it did not offer.
  function handleWindingDown(msg) {
    if (!state.turnInFlight || !dom.thinkingText) return;
    armResponseTimeout(
      RESPONSE_TIMEOUT_MS,
      'InterGen stopped responding partway through that — reconnecting…');
    state.windingDown = true;
    if (state.typeTimer) { clearInterval(state.typeTimer); state.typeTimer = null; }
    clearWorkCount();
    dom.btnStop.disabled = true;
    dom.btnStop.textContent = 'Stopping…';
    offerForceStop(Boolean(msg.force_stop));
    // These words are spoken at each change; a running command's line counts seconds
    // and is not.
    dom.thinkingText.setAttribute('aria-live', 'polite');
    if (dom.thinkingText.textContent !== msg.text) dom.thinkingText.textContent = msg.text;
    dom.thinking.classList.remove('hidden');
    scrollToBottom();
  }

  function offerForceStop(offered) {
    dom.btnForceStop.textContent = 'Force stop';
    dom.btnForceStop.disabled = !offered;
    if (offered) dom.btnForceStop.classList.remove('hidden');
    else dom.btnForceStop.classList.add('hidden');
  }

  function renderWorkCount() {
    if (!state.work || !dom.thinkingText) return;
    const seconds = Math.floor(
      state.work.seconds + (Date.now() - state.work.at) / 1000);
    dom.thinkingText.textContent = `${state.work.text} · ${seconds} s`;
  }

  function clearWorkCount() {
    if (state.workTimer) { clearInterval(state.workTimer); state.workTimer = null; }
    state.work = null;
  }

  // The server received the turn and has started work on it. Swap the "did the
  // send even arrive" failsafe for the longer "is the server still there" one.
  // The thinking indicator deliberately stays up: nothing has been answered
  // yet, and this frame carries no content — it only proves arrival.
  function handleTurnAck(msg) {
    if (msg.turn_id) state.turnId = msg.turn_id;
    armResponseTimeout(
      POST_ACK_TIMEOUT_MS,
      'InterGen stopped responding partway through that — reconnecting…');
  }

  function sendMessage() {
    const text = dom.userInput.value.trim();
    if (!text) return;
    // Record in input history for arrow-up recall (most-recent last; skip an
    // immediate repeat of the previous entry).
    if (state.inputHistory[state.inputHistory.length - 1] !== text) {
      state.inputHistory.push(text);
      if (state.inputHistory.length > 100) state.inputHistory.shift();
    }
    state.historyIndex = null;
    state.historyDraft = '';
    if (text.startsWith('/')) {
      handleSlashCommand(text);
    } else {
      if (state.ws && state.ws.readyState === WebSocket.OPEN) {
        addMessage('user', text);
        state.lastUserMessage = text;
        const msg = { type: 'message', content: text };
        if (state.imageData) {
          msg.image_data = state.imageData;
          msg.image_name = state.imageName;
          state.imageData = null;
          state.imageName = '';
          dom.imageIndicator.classList.add('hidden');
        }
        send(msg);
        // A second send can be refused as busy. Keep the original request's
        // indicator, partial text, Stop state and timeout until it ends.
        if (!state.turnInFlight) {
          state.turnInFlight = true;
          dom.btnStop.textContent = 'Stop';
          dom.btnStop.disabled = false;
          dom.btnStop.classList.remove('hidden');
          if (state.typeTimer) { clearInterval(state.typeTimer); state.typeTimer = null; }
          clearWorkCount();
          if (dom.thinkingText) dom.thinkingText.textContent = THINKING_DEFAULT;
          dom.headerMark.style.animation = MARK_THINKING_ANIM;
          dom.thinking.classList.remove('hidden');
          armResponseTimeout();
        }
        scrollToBottom();
      } else {
        showBanner('Not connected to InterGen. Check if the daemon is running.', 'error');
      }
    }
    dom.userInput.value = '';
    dom.userInput.style.height = 'auto';
    updateSendButton();
  }

  function handleSlashCommand(text) {
    const parts = text.split(/\s+/);
    const cmd = parts[0].toLowerCase();
    const arg = parts.slice(1).join(' ');

    if (cmd === '/new') {
      requestNewConversation();
    } else if (cmd === '/clear') {
      // The model's buffer and the offers staged in it live on the server, so
      // /clear goes there; the pane follows on buffer_cleared. Emptying only
      // the pane left the model reading the old conversation, and a bare
      // "yes" still took up an offer it held.
      if (state.ws && state.ws.readyState === WebSocket.OPEN) {
        send({ type: 'slash_command', command: '/clear' });
      } else {
        showBanner('Not connected to InterGen. Check if the daemon is running.', 'error');
      }
    } else if (cmd === '/health') {
      send({ type: 'request_health' });
    } else if (cmd === '/governance') {
      send({ type: 'request_governance' });
    } else if (cmd === '/metrics') {
      send({ type: 'request_metrics' });
    } else if (cmd === '/status') {
      send({ type: 'slash_command', command: '/status' });
    } else if (cmd === '/tier') {
      send({ type: 'slash_command', command: '/tier' });
    } else if (cmd === '/model') {
      const tier = ['small', 'medium', 'large'].includes(arg) ? arg : 'medium';
      send({ type: 'switch_model', tier });
      state.modelTier = tier;
      dom.hudModel.textContent = tier;
    } else if (cmd === '/paste') {
      openModal('Paste Text', '<textarea id="modal-textarea" style="width:100%;min-height:200px;background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);color:var(--text);padding:12px;font-family:var(--font-mono);font-size:13px;resize:vertical"></textarea><button class="primary-btn" style="margin-top:8px" id="modal-paste-btn">Load into Buffer</button>');
      setTimeout(() => {
        const btn = $('#modal-paste-btn');
        if (btn) btn.addEventListener('click', () => {
          const ta = $('#modal-textarea');
          if (ta && ta.value.trim()) loadPastedText(ta.value);
          closeModal();
        });
      }, 0);
    } else if (cmd === '/file') {
      if (arg) {
        // A path the user named for the ASSISTANT to read — that is an ingress
        // read of this machine, so the server routes it through the registered
        // read_file tool and its gate rather than opening it directly.
        send({ type: 'slash_command', command: '/file', path: arg });
      } else {
        // No path given: offer the real chooser instead of asking the user to
        // type one blind.
        dom.fileInput.click();
      }
    } else if (cmd === '/quit') {
      if (state.ws) state.ws.close();
    } else if (cmd === '/help') {
      addMessage('system', `Slash commands:
/new           Start new conversation
/clear         Clear chat
/model         Switch tier (small/medium/large)
/health        System health report
/governance    Governance dashboard
/metrics       Performance metrics
/status        Daemon status
/tier          Autonomy tier
/paste         Paste text into buffer
/file [path]   Load a file — no path opens a chooser
/screenshot    Capture the screen for analysis
/quit          Disconnect
/help          This help`, 'help');
    } else {
      addMessage('system', `Unknown command: ${cmd}. Type /help for commands.`, '');
    }
    dom.userInput.value = '';
  }

  // ── Modals ─────────────────────────────────────────────────────────────
  function openModal(title, html) {
    dom.modalTitle.textContent = title;
    dom.modalContent.innerHTML = html;
    dom.modalOverlay.classList.remove('hidden');
  }

  function closeModal() {
    dom.modalOverlay.classList.add('hidden');
  }

  // ── Banners ────────────────────────────────────────────────────────────
  function showBanner(message, type) {
    const el = document.createElement('div');
    el.className = `banner ${type || ''}`;
    el.textContent = message;
    dom.bannerContainer.appendChild(el);
    setTimeout(() => {
      el.style.opacity = '0';
      el.style.transition = 'opacity 0.3s ease';
      setTimeout(() => el.remove(), 300);
    }, 10000);
  }

  // ── Helpers ────────────────────────────────────────────────────────────
  function escapeHTML(str) {
    const div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
  }

  // Render a SAFE subset of markdown for InterGen's replies. ESCAPE-FIRST per
  // Glasswing: the raw model text is HTML-escaped BEFORE any markup is applied,
  // so the only tags in the output are the ones we add here — the model's own
  // text can never become live HTML. Supports fenced ```code``` blocks (with a
  // copy button), inline `code`, **bold**, and "- " bullet lists. Anything else
  // stays plain text. Returns an HTML string safe to assign via innerHTML.
  function renderMarkdownSafe(raw) {
    const esc = escapeHTML(String(raw == null ? '' : raw));
    const blocks = [];
    // Code is put away, and a private-use sign on each side of its number keeps its
    // place, so that no later rule touches it. A sign of that kind in the text is put
    // away first, so that no text can name a place.
    const SENT = String.fromCharCode(0xE000);
    const putAway = (markup) => SENT + (blocks.push(markup) - 1) + SENT;
    const restored = (t) => t.replace(/\uE000(\d+)\uE000/g, (_m, i) => restored(blocks[Number(i)]));
    // 1. Fenced code blocks first.
    // A block ends at a row of marks at least as long as the one it began with, so a
    // printed file that holds ``` of its own stays in one.
    let s = esc.replace(/\uE000/g, putAway).replace(/(?<!`)(`{3,})[^`\n]*\n([\s\S]*?)\1`*/g, (_m, _fence, code) =>
      putAway(
        '<pre><button class="copy-btn" type="button" aria-label="Copy code">Copy</button>' +
        '<code>' + code.replace(/\n$/, '') + '</code></pre>'
      ));
    // 2. Inline code, 3. bold (markers survive escaping — only < > & are escaped).
    s = s.replace(/(?<!`)(`+)(?!`)([^\n]+?)(?<!`)\1(?!`)/g, (_m, _marks, code) =>
      putAway('<code>' + code + '</code>'));
    s = s.replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>');
    // 3.5 Verified-citation links: [text](url) -> anchor, but ONLY for the two
    // allow-listed citation targets — the locally installed wiki page and the
    // canonical wiki host. The string is already HTML-escaped and the scheme+host
    // are pinned here, so an assistant answer cannot smuggle an arbitrary link;
    // any other [text](url) stays literal text exactly as before. Code that was put
    // away is no part of an address: its markup would end the attribute.
    s = s.replace(
      /\[([^\]\n]+)\]\((https:\/\/wiki\.intergenos\.org\/[^)\s"'<>\uE000]*|file:\/\/\/usr\/share\/doc\/intergenos\/wiki\/[^)\s"'<>\uE000]*)\)/g,
      (_m, text, url) =>
        '<a href="' + url + '" target="_blank" rel="noopener noreferrer">' + text + '</a>'
    );
    // 4. Bullet lists: runs of consecutive "- " lines become a <ul>.
    s = s.replace(/(?:^|\n)((?:- .*(?:\n|$))+)/g, (_m, list) => {
      const items = list.replace(/\s+$/, '').split('\n')
        .map((l) => '<li>' + l.replace(/^- /, '').replace(/\s+$/, '') + '</li>').join('');
      return '\n<ul>' + items + '</ul>';
    });
    // 5. Remaining newlines → <br> (lists/blocks are already block-level).
    s = s.replace(/\n/g, '<br>');
    // 6. Restore the code, then tidy stray <br> around block elements.
    s = restored(s);
    s = s.replace(/<br>\s*(<(?:ul|pre))/g, '$1').replace(/(<\/(?:ul|pre)>)\s*<br>/g, '$1');
    return s;
  }

  function timeNow() {
    return new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  }

  function fmtUptime(s) {
    s = Math.floor(s);
    const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
    if (h > 0) return `${h}h${m}m`;
    if (m > 0) return `${m}m${sec}s`;
    return `${sec}s`;
  }

  function scrollToBottom() {
    requestAnimationFrame(() => {
      const chat = $('#chat');
      if (chat) chat.scrollTop = chat.scrollHeight;
    });
  }

  function updateSendButton() {
    dom.btnSend.disabled = !dom.userInput.value.trim();
  }

  // ── Event listeners ────────────────────────────────────────────────────
  dom.userInput.addEventListener('input', () => {
    dom.userInput.style.height = 'auto';
    dom.userInput.style.height = Math.min(dom.userInput.scrollHeight, 160) + 'px';
    updateSendButton();
  });

  dom.userInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
      return;
    }
    // Shell-style prompt recall. ArrowUp walks back through prior prompts when
    // the caret is at the very start of the box (so multi-line editing isn't
    // hijacked); ArrowDown walks forward and restores the in-progress draft at
    // the bottom.
    if (e.key === 'ArrowUp' && dom.userInput.selectionStart === 0 && dom.userInput.selectionEnd === 0) {
      if (state.inputHistory.length === 0) return;
      if (state.historyIndex === null) {
        state.historyDraft = dom.userInput.value;
        state.historyIndex = state.inputHistory.length - 1;
      } else if (state.historyIndex > 0) {
        state.historyIndex--;
      }
      e.preventDefault();
      const v = state.inputHistory[state.historyIndex];
      dom.userInput.value = v;
      dom.userInput.dispatchEvent(new Event('input'));
      requestAnimationFrame(() => { dom.userInput.selectionStart = dom.userInput.selectionEnd = v.length; });
      return;
    }
    if (e.key === 'ArrowDown' && state.historyIndex !== null) {
      e.preventDefault();
      if (state.historyIndex < state.inputHistory.length - 1) {
        state.historyIndex++;
        const v = state.inputHistory[state.historyIndex];
        dom.userInput.value = v;
        requestAnimationFrame(() => { dom.userInput.selectionStart = dom.userInput.selectionEnd = v.length; });
      } else {
        state.historyIndex = null;
        dom.userInput.value = state.historyDraft || '';
      }
      dom.userInput.dispatchEvent(new Event('input'));
      return;
    }
    if (e.key === 'Escape') {
      if (state.pendingGate) {
        send({ type: 'gate_decision', tool_call_id: state.pendingGate.tool_call_id, decision: 'deny' });
        state.pendingGate = null;
      }
    }
  });

  dom.btnSend.addEventListener('click', sendMessage);
  dom.btnStop.addEventListener('click', () => {
    if (state.turnInFlight && state.ws && state.ws.readyState === WebSocket.OPEN) {
      send({ type: 'stop' });
      dom.btnStop.disabled = true;
      dom.btnStop.textContent = 'Stopping…';
    }
  });
  dom.btnForceStop.addEventListener('click', () => {
    if (state.turnInFlight && state.ws && state.ws.readyState === WebSocket.OPEN) {
      send({ type: 'force_stop' });
      dom.btnForceStop.disabled = true;
      dom.btnForceStop.textContent = 'Ending…';
    }
  });
  dom.sidebarToggle.addEventListener('click', () => {
    dom.sidebar.classList.toggle('collapsed');
  });

  // ── Sidebar resize ─────────────────────────────────────────────────────
  // The SESSIONS sidebar is width-adjustable (drag the handle on its right
  // edge) in addition to collapsible (the ☰ toggle). Width persists in
  // localStorage; double-clicking the handle resets to the default.
  (function initSidebarResize() {
    const MIN = 180, MAX = 480, DEFAULT = 260, KEY = 'intergen_sidebar_width';
    const resizer = document.getElementById('sidebar-resizer');
    if (!resizer || !dom.sidebar) return;

    const saved = parseInt(localStorage.getItem(KEY), 10);
    if (saved >= MIN && saved <= MAX) dom.sidebar.style.width = saved + 'px';

    let dragging = false, startX = 0, startW = 0;

    resizer.addEventListener('pointerdown', (e) => {
      if (dom.sidebar.classList.contains('collapsed')) return;
      dragging = true;
      startX = e.clientX;
      startW = dom.sidebar.getBoundingClientRect().width;
      dom.sidebar.classList.add('resizing');
      resizer.setPointerCapture(e.pointerId);
      e.preventDefault();
    });

    resizer.addEventListener('pointermove', (e) => {
      if (!dragging) return;
      const w = Math.max(MIN, Math.min(MAX, startW + (e.clientX - startX)));
      dom.sidebar.style.width = w + 'px';
    });

    function endDrag(e) {
      if (!dragging) return;
      dragging = false;
      dom.sidebar.classList.remove('resizing');
      try { resizer.releasePointerCapture(e.pointerId); } catch (_) {}
      localStorage.setItem(KEY, String(Math.round(dom.sidebar.getBoundingClientRect().width)));
    }
    resizer.addEventListener('pointerup', endDrag);
    resizer.addEventListener('pointercancel', endDrag);

    resizer.addEventListener('dblclick', () => {
      dom.sidebar.style.width = DEFAULT + 'px';
      localStorage.setItem(KEY, String(DEFAULT));
    });
  })();
  dom.modalClose.addEventListener('click', closeModal);
  dom.modalOverlay.addEventListener('click', (e) => {
    if (e.target === dom.modalOverlay) closeModal();
  });

  // Gate button delegation
  // Tool-output expander toggle (D-2). Delegated so it covers every
  // tool_executed card without per-card listeners.
  dom.messages.addEventListener('click', (e) => {
    const toggle = e.target.closest('.tool-toggle');
    if (!toggle) return;
    const pre = toggle.nextElementSibling;
    if (!pre || !pre.classList.contains('tool-full')) return;
    const show = pre.hidden;
    pre.hidden = !show;
    toggle.setAttribute('aria-expanded', show ? 'true' : 'false');
    toggle.textContent = (show ? '▾ hide full output' : '▸ show full output');
  });

  dom.messages.addEventListener('click', (e) => {
    const btn = e.target.closest('.gate-btn');
    if (!btn) return;
    const tcId = btn.dataset.tcid;
    const decision = btn.dataset.decision;
    send({ type: 'gate_decision', tool_call_id: tcId, decision });
    state.pendingGate = null;
    // Remove all gate buttons from this card
    const card = btn.closest('.gate-card');
    if (card) {
      const actions = card.querySelector('.gate-actions');
      if (actions) {
        const label = decision === 'deny'
          ? 'Okay — I\'ll leave that alone.'
          : 'Thanks — authenticating…';
        actions.innerHTML = `<span style="color:var(--text-dim)">${label}</span>`;
      }
    }
  });

  // Copy-to-clipboard for rendered code blocks (delegated — covers every
  // assistant code block without per-block listeners).
  dom.messages.addEventListener('click', (e) => {
    const btn = e.target.closest('.copy-btn');
    if (!btn) return;
    const pre = btn.closest('pre');
    const code = pre && pre.querySelector('code');
    if (!code) return;
    navigator.clipboard.writeText(code.textContent || '').then(() => {
      btn.textContent = 'Copied';
      btn.classList.add('copied');
      setTimeout(() => { btn.textContent = 'Copy'; btn.classList.remove('copied'); }, 1200);
    }).catch(() => {
      btn.textContent = 'Copy failed';
      setTimeout(() => { btn.textContent = 'Copy'; }, 1200);
    });
  });

  // Header buttons
  dom.btnNewSession.addEventListener('click', requestNewConversation);
  dom.btnGovernance.addEventListener('click', () => send({ type: 'request_governance' }));
  dom.btnMetrics.addEventListener('click', () => send({ type: 'request_metrics' }));
  dom.btnHealth.addEventListener('click', () => send({ type: 'request_health' }));
  // Phone — open the escalation (phone-a-friend) provider config on the
  // dashboard. The panel window's getAuthToken() mirrors its token to
  // sessionStorage; a browser page's sign-in path has already stored its session
  // under the same key. The #providers hash opens the Providers tab.
  if (dom.btnEscalation) {
    dom.btnEscalation.addEventListener('click', () => {
      getAuthToken();  // store the panel-window token; a browser session is already stored
      window.location.href = '/dashboard.html#providers';
    });
  }
  dom.btnPaste.addEventListener('click', () => {
    openModal('Paste Text', '<textarea id="modal-textarea" style="width:100%;min-height:200px;background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);color:var(--text);padding:12px;font-family:var(--font-mono);font-size:13px;resize:vertical"></textarea><button class="primary-btn" style="margin-top:8px" id="modal-paste-btn">Load into Buffer</button>');
    setTimeout(() => {
      const btn = $('#modal-paste-btn');
      if (btn) btn.addEventListener('click', () => {
        const ta = $('#modal-textarea');
        if (ta && ta.value.trim()) loadPastedText(ta.value);
        closeModal();
      });
    }, 0);
  });
  // A real chooser, the same pattern the adjacent image button already uses.
  // The browser's own picker is the file surface the user knows; a raw JS
  // prompt() asks a person to type an absolute path from memory, cannot browse,
  // cannot validate, and reveals nothing about what it will do with the answer.
  dom.btnFile.addEventListener('click', () => {
    dom.fileInput.click();
  });

  dom.fileInput.addEventListener('change', () => {
    const file = dom.fileInput.files[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = (e) => {
      send({
        type: 'slash_command',
        command: '/file',
        filename: file.name,
        content: e.target.result,
      });
      dom.fileInput.value = '';
    };
    reader.onerror = () => {
      addMessage('system', `Could not read ${file.name}.`, '');
      dom.fileInput.value = '';
    };
    reader.readAsText(file);
  });

  // Image attachment
  dom.btnImage.addEventListener('click', () => {
    dom.imageInput.click();
  });

  dom.imageInput.addEventListener('change', () => {
    const file = dom.imageInput.files[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = (e) => {
      state.imageData = e.target.result;
      state.imageName = file.name;
      dom.imageName.textContent = `${file.name} (${Math.round(file.size/1024)}KB)`;
      dom.imageIndicator.classList.remove('hidden');
      addMessage('system', `Image attached: ${file.name} (${Math.round(file.size/1024)}KB)`, '');
    };
    reader.readAsDataURL(file);
  });

  dom.imageClear.addEventListener('click', () => {
    state.imageData = null;
    state.imageName = '';
    dom.imageIndicator.classList.add('hidden');
    dom.imageInput.value = '';
  });

  // No optimistic "Capturing screenshot..." line: the server acks the request
  // (tool_ack) and reports the outcome (tool_executed), success or failure. A
  // line printed before anything happened claimed a capture that, until this
  // command was registered, never occurred at all.
  dom.btnScreenshot.addEventListener('click', () => {
    send({ type: 'slash_command', command: '/screenshot' });
  });

  // Image lightbox: click on embedded images in messages
  dom.messages.addEventListener('click', (e) => {
    const img = e.target.closest('img.message-image');
    if (!img) return;
    const overlay = document.createElement('div');
    overlay.className = 'lightbox-overlay';
    overlay.innerHTML = `<img src="${img.src}" style="max-width:90vw;max-height:90vh;border-radius:var(--radius-card);box-shadow:0 0 40px rgba(0,153,255,0.2)">`;
    overlay.addEventListener('click', () => overlay.remove());
    document.body.appendChild(overlay);
  });

  // Also use Escape to close lightbox
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      const lb = document.querySelector('.lightbox-overlay');
      if (lb) lb.remove();
    }
  });


  // ── Init ───────────────────────────────────────────────────────────────
  // Hold a ref to the transient connecting line so handleConnected can remove
  // it once the socket is up (it used to linger forever as a transcript line).
  state.connectingMsgEl = addMessage('system', 'Connecting to InterGen...', '');
  connect();
})();
