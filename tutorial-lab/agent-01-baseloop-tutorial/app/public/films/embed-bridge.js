// tutorial-embed-bridge 1.0.0
//
// Injected by scripts/tutorial.py right after <script src=".../lib/engine.js"></script> in every
// mirrored chapter page. The engine is a classic script whose top-level const aliases (seek, P,
// SND, progress, ...) are global lexical bindings: an injected classic script can read and call
// them by name, but they are not properties of window and so a parent page cannot reach them.
// This bridge therefore lives inside the film iframe and talks over postMessage.
//
// The header above is the only top-level statement before the IIFE. Every declaration lives
// inside it: lint.py rejects a top-level name that clashes with a name the engine declares.
//
// BEATS is a chapter const, so it is in its temporal dead zone while this script runs. Every
// reference to it is inside an event handler or a timer, and every access is wrapped: the bridge
// must never make a chapter fail to load.
'use strict';
(function () {
  var READY_SENT = false;
  var LAST_KEY = '';
  var LAST_SENT = 0;

  function beats() {
    try {
      return typeof BEATS !== 'undefined' && BEATS && BEATS.length ? BEATS : null;
    } catch (e) {
      return null;                       // BEATS is still in its TDZ
    }
  }

  function beatAt(i) {
    var bs = beats();
    return bs && i >= 0 && i < bs.length ? bs[i] : null;
  }

  function beatId(i) {
    var b = beatAt(i);
    if (!b) return null;
    return b.id !== undefined ? b.id : b[0];
  }

  function beatPre(i) {
    var b = beatAt(i);
    if (!b) return 0;
    var pre = b.pre !== undefined ? b.pre : b[3] && b[3].pre;
    return typeof pre === 'number' && isFinite(pre) ? pre : 0;
  }

  function clampIndex(n) {
    var bs = beats() || [];
    return Math.max(0, Math.min(bs.length - 1, Math.floor(n)));
  }

  function findBeat(x) {
    var bs = beats();
    if (!bs) return -1;
    if (typeof x === 'number' && isFinite(x)) return clampIndex(x);
    if (typeof x === 'string') {
      for (var i = 0; i < bs.length; i++) {
        var b = bs[i];
        var id = b && (b.id !== undefined ? b.id : b[0]);
        if (String(id) === x) return i;
      }
      if (/^\d+$/.test(x)) return clampIndex(+x);
    }
    return -1;
  }

  function post(msg) {
    try {
      if (parent && parent !== window) parent.postMessage(msg, location.origin);
    } catch (e) { /* a frame that is gone, or a parent that refused us: nothing to do */ }
  }

  // How long each beat really lasts on screen. A normal boot() only runs beat 0, so SND.len
  // holds one entry; the rest are filled from TIMINGS plus the engine's HOLD (0.6 s). Pass
  // ?lengths to the page to fill SND.len for every beat. durationsExact says which happened.
  function durations() {
    var bs = beats() || [];
    var out = [];
    for (var i = 0; i < bs.length; i++) {
      var v = 0;
      try { v = SND && SND.len && SND.len[i] != null ? +SND.len[i] : 0; } catch (e) { v = 0; }
      if (!v) {
        var tm = null;
        try { tm = typeof TIMINGS !== 'undefined' && TIMINGS ? TIMINGS[beatId(i)] : null; } catch (e) { tm = null; }
        var hold = .6;
        try { if (typeof HOLD === 'number') hold = HOLD; } catch (e) { /* keep .6 */ }
        v = (beatPre(i) + (tm && typeof tm.dur === 'number' ? tm.dur : 0)) + hold;
      }
      out.push(+v.toFixed(3));
    }
    return out;
  }

  function exact() {
    var bs = beats() || [];
    for (var i = 0; i < bs.length; i++) {
      try { if (!(SND && SND.len && SND.len[i] != null)) return false; } catch (e) { return false; }
    }
    return bs.length > 0;
  }

  function sendReady() {
    if (READY_SENT) return;
    var bs = beats();
    if (!bs) return;
    READY_SENT = true;
    post({
      source: 'tutorial-film',
      evt: 'ready',
      beats: bs.map(function (b, i) {
        return {
          id: b && (b.id !== undefined ? b.id : b[0]),
          title: b && (b.title !== undefined ? b.title : b[1]) || '',
          pre: beatPre(i)
        };
      }),
      durations: durations(),
      durationsExact: exact()
    });
  }

  function ctxState() {
    try { return SND && SND.ctx ? SND.ctx.state : 'none'; } catch (e) { return 'none'; }
  }

  function snapshot() {
    var bs = beats();
    if (!bs) return null;
    var i = clampIndex(P.i || 0);
    return {
      i: i,
      id: beatId(i),
      t: +(P.t || 0).toFixed(3),
      end: +(P.end || 0).toFixed(3),
      playing: !!P.playing,
      started: !!P.started,
      done: !!P.done,
      afail: !!P.afail,
      ctx: ctxState()
    };
  }

  function sendState(force) {
    var s = snapshot();
    if (!s) return;
    var now = Date.now();
    // t and end drift every animation frame; they are not "a change" on their own or the host
    // would receive ten messages a second. A beat change, play/pause/end, a sound failure or a
    // context change goes out at once; otherwise the 1 Hz heartbeat carries t and end along.
    var key = [s.i, s.id, s.playing, s.started, s.done, s.afail, s.ctx].join('|');
    if (!force && key === LAST_KEY && now - LAST_SENT < 1000) return;
    LAST_KEY = key;
    LAST_SENT = now;
    var msg = { source: 'tutorial-film', evt: 'state' };
    for (var k in s) msg[k] = s[k];
    post(msg);
  }

  function seekTo(beat, t) {
    var i = findBeat(beat);
    if (i < 0) return false;
    var secs = typeof t === 'number' && isFinite(t) ? Math.max(0, t) : 0;
    hideCover();
    seek(i, false);                       // the ?beat=N&t=S branch: a paused still of that moment
    P.t = secs;
    evalTo(secs);
    if (P.audio) P.audio.currentTime = Math.max(0, secs - beatPre(i));
    return true;
  }

  function unlock() {
    // soundUnlock is a capture listener on window and never checks isTrusted, so a synthetic
    // click builds the AudioContext and resumes it. The cover and stage listeners are element
    // level and bubble from the stage; a click whose target is document never reaches them.
    try {
      document.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, view: window }));
    } catch (e) {
      try {
        var ev = document.createEvent('MouseEvents');
        ev.initEvent('click', true, true);
        document.dispatchEvent(ev);
      } catch (e2) { /* the engine falls back to a silent film */ }
    }
  }

  addEventListener('message', function (e) {
    if (e.origin !== location.origin) return;
    var d = e.data;
    if (!d || d.source !== 'tutorial-host') return;
    try {
      if (d.cmd === 'seek') {
        seekTo(d.beat, d.t);
      } else if (d.cmd === 'play') {
        unlock();
        hideCover();
        setPlaying(true);
      } else if (d.cmd === 'pause') {
        setPlaying(false);
      } else {
        return;
      }
      requestAnimationFrame(function () { sendState(true); });
    } catch (err) {
      // A page that is not a beat chapter has no P/seek/hideCover. Leave it alone; the host
      // falls back to ?beat=N&t=S when no ready arrives.
    }
  });

  // boot() calls progress() once, after BEATS is normalized and before the first frame. It is a
  // function declaration, so it can be replaced; wrapping it gives the host a ready signal once
  // the cover and segments are built and the first seek has run.
  try {
    if (typeof progress === 'function') {
      var own = progress;
      progress = function (f) {
        own(f);
        setTimeout(sendReady, 0);          // after boot's synchronous tail: SND.len[0] is filled
      };
    }
  } catch (e) { /* an engine without progress(): the timer below still tries */ }

  setTimeout(sendReady, 0);                // fallback for a chapter that does not call progress()
  setInterval(function () { sendState(false); }, 200);   // a beat change goes out promptly
  setInterval(function () { sendReady(); sendState(false); }, 1000);   // heartbeat: t and end
  setTimeout(function () { sendState(true); }, 0);
})();