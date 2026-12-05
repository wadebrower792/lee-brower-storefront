/* Tiny-Voca read-aloud engine — Lee's Library v2.7.
 *
 * What this is: the Tiny-Voca English TTS model (n4ze3m/tiny-voca,
 * Apache-2.0, 4.5M params, 21 MB ONNX, voices F2=0 female / M2=1 male,
 * 24 kHz mono) running fully offline inside the app's WebView via
 * onnxruntime-web 1.18.0 (WebAssembly, single-thread SIMD build — the
 * 1.19+ releases ship threaded-only wasm, which needs SharedArrayBuffer
 * and cannot run from a file:// WebView, so 1.18.0 is the newest that
 * works here).
 *
 * How it reads a book: the book text is static, so the dizione phonemizer
 * (the exact one the 2026-11-23 scan tested) ran at BUILD time over every
 * sentence the reader's own splitSentences() produces, and the resulting
 * token/stress ids were packed into tiny-voca/phonemes.bin — one byte per
 * phoneme (byte = token_id + 76 * stress; vocab < 76, stress 0..2).
 * At runtime this file only looks the sentence's phonemes up by
 * (book id, page index, sentence index) and runs the ONNX model live in
 * the WebView; the audio is synthesized live, nothing is prerecorded.
 * A sentence with no cache entry falls back to the phone's own voice
 * (the existing NativeTTS / speechSynthesis path) for that sentence.
 *
 * Interface used by index.html:
 *   TinyVoca.speakSentence(bookId, pageIdx, sentIdx, voice, speed)
 *       -> Promise<'done' | 'stopped' | 'fallback'>
 *   TinyVoca.prefetch(bookId, pageIdx, sentIdx, voice, speed)
 *   TinyVoca.preview(voice, speed, bookId, pageIdx)
 *       -> Promise<'done' | 'stopped' | 'fallback'> (reads the first
 *          sentence of the given page, for the Preview voice button)
 *   TinyVoca.stop()            — stop all narration audio immediately
 *   TinyVoca.addVoiceOptions() — prepend the two in-app voices to the
 *          reader's #voiceSelect (idempotent; also restores a saved
 *          Tiny-Voca choice after the device-voice populate runs)
 *   TinyVoca.noteForVoice(v)   — update #voiceNote for the in-app voice
 *   TinyVoca.lookup(bookId, pageIdx, sentIdx) — chunk byte-lengths or
 *          null (test hook; also used by the coverage sweep)
 *   window.__tinyVoca.diag()  — live diagnostics for tests
 *   window.__tinyVoca.getLastAudio() — last synthesized Float32Array as
 *          a plain array (test hook: envelope / loudness analysis)
 */
(function () {
  "use strict";

  var CACHE_URL = "tiny-voca/phonemes.bin";
  var MODEL_URL = "tiny-voca/model.onnx";
  var ORT_URL = "tiny-voca/ort.wasm.min.js";
  var WASM_DIR = "tiny-voca/";
  var SAMPLE_RATE = 24000;
  var VOICE_KEY = "library.voice.v1";

  var cache = null; // parsed: [{id, pages: [[chunks...]]}]
  var cachePromise = null;
  var session = null;
  var sessionPromise = null;
  var loadError = "";
  var audioCtx = null;
  var curSources = [];
  var gen = 0; // engine generation: bumped by stop(); in-flight work checks it
  var prefetchMap = {};
  var lastAudio = null;

  var stats = {
    cacheHits: 0,
    cacheMisses: 0,
    lastPeak: 0,
    lastRms: 0,
    lastDuration: 0,
    lastInferenceMs: 0,
    lastChunks: 0,
    lastText: "",
    sourcesStarted: 0,
    modelLoadMs: 0,
    fallbackCount: 0,
  };

  function setStatus(text) {
    try {
      var el = document.getElementById("listenStatus");
      if (el) el.textContent = text;
    } catch (e) {}
  }

  function setNote(text) {
    try {
      var el = document.getElementById("voiceNote");
      if (el) el.textContent = text;
    } catch (e) {}
  }

  /* ---------------- phoneme cache ---------------- */

  function parseCache(buf) {
    var dv = new DataView(buf);
    var p = 0;
    function u8() {
      return dv.getUint8(p++);
    }
    function u16() {
      var v = dv.getUint16(p, true);
      p += 2;
      return v;
    }
    function u32() {
      var v = dv.getUint32(p, true);
      p += 4;
      return v;
    }
    var magic = "";
    for (var i = 0; i < 5; i++) magic += String.fromCharCode(u8());
    if (magic !== "TVPH1") throw new Error("bad phoneme cache magic: " + magic);
    var ver = u8();
    if (ver !== 1) throw new Error("bad phoneme cache version: " + ver);
    var nBooks = u32();
    var books = [];
    var dec = new TextDecoder();
    for (var b = 0; b < nBooks; b++) {
      var idLen = u16();
      var id = dec.decode(new Uint8Array(buf, p, idLen));
      p += idLen;
      var nPages = u32();
      var pages = [];
      for (var pg = 0; pg < nPages; pg++) {
        var nSents = u32();
        var sents = [];
        for (var s = 0; s < nSents; s++) {
          var nChunks = u8();
          var chunks = [];
          for (var c = 0; c < nChunks; c++) {
            var nBytes = u32();
            chunks.push(new Uint8Array(buf, p, nBytes));
            p += nBytes;
          }
          sents.push(chunks);
        }
        pages.push(sents);
      }
      books.push({ id: id, pages: pages });
    }
    return books;
  }

  function ensureCache() {
    if (cache) return Promise.resolve(cache);
    if (cachePromise) return cachePromise;
    cachePromise = fetch(CACHE_URL)
      .then(function (r) {
        if (!r.ok) throw new Error("phoneme cache fetch failed: HTTP " + r.status);
        return r.arrayBuffer();
      })
      .then(function (ab) {
        cache = parseCache(ab);
        return cache;
      });
    return cachePromise;
  }

  function lookupChunks(bookId, pageIdx, sentIdx) {
    if (!cache) return null;
    for (var i = 0; i < cache.length; i++) {
      if (cache[i].id !== bookId) continue;
      var pages = cache[i].pages;
      if (pageIdx < 0 || pageIdx >= pages.length) return null;
      var sents = pages[pageIdx];
      if (sentIdx < 0 || sentIdx >= sents.length) return null;
      return sents[sentIdx];
    }
    return null;
  }

  /* ---------------- onnxruntime-web ---------------- */

  function ensureOrt() {
    if (window.ort) return Promise.resolve();
    return new Promise(function (resolve, reject) {
      var s = document.createElement("script");
      s.src = ORT_URL;
      s.onload = function () {
        resolve();
      };
      s.onerror = function () {
        reject(new Error("onnxruntime script failed to load: " + ORT_URL));
      };
      document.head.appendChild(s);
    });
  }

  function ensureSession() {
    if (session) return Promise.resolve(session);
    if (sessionPromise) return sessionPromise;
    var t0 = (typeof performance !== "undefined" && performance.now) ? performance.now() : 0;
    sessionPromise = ensureCache()
      .then(ensureOrt)
      .then(function () {
        // Single-thread SIMD wasm: no SharedArrayBuffer, so this works
        // from a file:// WebView. The wasm file is fetched from WASM_DIR.
        ort.env.wasm.wasmPaths = WASM_DIR;
        ort.env.wasm.numThreads = 1;
        ort.env.wasm.simd = true;
        return ort.InferenceSession.create(MODEL_URL, {
          executionProviders: ["wasm"],
        });
      })
      .then(function (sess) {
        session = sess;
        if (t0) stats.modelLoadMs = Math.round(performance.now() - t0);
        return session;
      })
      .catch(function (e) {
        loadError = String((e && e.message) || e);
        sessionPromise = null;
        setNote(
          "In-app voice could not start (" + loadError + "). " +
          "Reading with your phone's voice instead for now."
        );
        throw e;
      });
    return sessionPromise;
  }

  /* ---------------- synthesis + playback ---------------- */

  function unpackChunk(bytes) {
    var n = bytes.length;
    var tokens = new BigInt64Array(n);
    var stress = new BigInt64Array(n);
    for (var i = 0; i < n; i++) {
      var b = bytes[i];
      tokens[i] = BigInt(b % 76);
      stress[i] = BigInt((b / 76) | 0);
    }
    return { tokens: tokens, stress: stress };
  }

  function runChunk(bytes, voice, speed) {
    var t0 = (typeof performance !== "undefined" && performance.now) ? performance.now() : 0;
    var u = unpackChunk(bytes);
    var feeds = {
      tokens: new ort.Tensor("int64", u.tokens, [1, u.tokens.length]),
      stress: new ort.Tensor("int64", u.stress, [1, u.stress.length]),
      voice: new ort.Tensor("int64", new BigInt64Array([BigInt(voice)]), [1]),
      speed: new ort.Tensor("float32", new Float32Array([speed]), [1]),
      pitch_shift: new ort.Tensor("float32", new Float32Array([0]), [1]),
      pitch_range: new ort.Tensor("float32", new Float32Array([1]), [1]),
    };
    return session.run(feeds).then(function (out) {
      var audio = out.audio.data; // Float32Array, 24 kHz mono
      if (t0) stats.lastInferenceMs = Math.round((performance.now() - t0) * 10) / 10;
      var peak = 0;
      for (var i = 0; i < audio.length; i++) {
        var a = Math.abs(audio[i]);
        if (a > peak) peak = a;
      }
      var g = peak > 0 ? Math.min(1, 0.99 / peak) : 1;
      var buf = new Float32Array(audio.length);
      var sum = 0;
      for (var j = 0; j < audio.length; j++) {
        buf[j] = audio[j] * g;
        sum += buf[j] * buf[j];
      }
      stats.lastPeak = Math.round(peak * g * 1000) / 1000;
      stats.lastRms = Math.round(Math.sqrt(sum / Math.max(1, audio.length)) * 1000) / 1000;
      stats.lastDuration = Math.round((audio.length / SAMPLE_RATE) * 100) / 100;
      lastAudio = buf;
      return buf;
    });
  }

  function synthChunks(chunks, voice, speed, myGen) {
    // Synthesize chunks one by one; returns Promise<Float32Array[] |
    // 'STOPPED'>. Any inference error rejects (caller falls back).
    var bufs = [];
    var chain = Promise.resolve();
    chunks.forEach(function (chunk) {
      chain = chain.then(function () {
        if (myGen !== gen) return "STOPPED";
        return runChunk(chunk, voice, speed).then(function (buf) {
          bufs.push(buf);
        });
      });
    });
    return chain.then(function () {
      if (myGen !== gen) return "STOPPED";
      return bufs;
    });
  }

  function getCtx() {
    if (!audioCtx) {
      audioCtx = new (window.AudioContext || window.webkitAudioContext)();
    }
    if (audioCtx.state === "suspended") {
      try {
        audioCtx.resume();
      } catch (e) {}
    }
    return audioCtx;
  }

  function playBuffers(bufs, myGen) {
    return new Promise(function (resolve) {
      if (!bufs.length) {
        resolve("done");
        return;
      }
      var ctx = getCtx();
      var t = ctx.currentTime + 0.05;
      var last = null;
      bufs.forEach(function (samples) {
        var ab = ctx.createBuffer(1, samples.length, SAMPLE_RATE);
        ab.getChannelData(0).set(samples);
        var src = ctx.createBufferSource();
        src.buffer = ab;
        src.connect(ctx.destination);
        src.start(t);
        t += ab.duration;
        curSources.push(src);
        stats.sourcesStarted++;
        last = src;
      });
      var done = false;
      last.onended = function () {
        if (done) return;
        done = true;
        resolve(myGen === gen ? "done" : "stopped");
      };
    });
  }

  function synthAndPlay(bookId, pageIdx, sentIdx, voice, speed, myGen) {
    var chunks = lookupChunks(bookId, pageIdx, sentIdx);
    if (!chunks || !chunks.length) {
      stats.cacheMisses++;
      stats.fallbackCount++;
      return Promise.resolve("fallback");
    }
    stats.cacheHits++;
    stats.lastChunks = chunks.length;
    stats.lastText = bookId + " p" + (pageIdx + 1) + " s" + sentIdx;
    return synthChunks(chunks, voice, speed, myGen).then(function (bufs) {
      if (bufs === "STOPPED" || myGen !== gen) return "stopped";
      return playBuffers(bufs, myGen);
    });
  }

  function speakSentence(bookId, pageIdx, sentIdx, voice, speed) {
    var myGen = gen;
    // Prefetch key includes voice + speed: a voice change must never
    // play buffers synthesized for the other voice.
    var key = bookId + "|" + pageIdx + "|" + sentIdx + "|" + voice + "|" + speed;
    if (!session && !sessionPromise) {
      setStatus("Loading in-app voice — first use takes a few seconds…");
    }
    if (prefetchMap[key]) {
      var bufsP = prefetchMap[key];
      delete prefetchMap[key];
      return bufsP.then(function (bufs) {
        if (myGen !== gen) return "stopped";
        if (!bufs) {
          stats.cacheMisses++;
          stats.fallbackCount++;
          return "fallback";
        }
        if (bufs === "STOPPED") return "stopped";
        stats.cacheHits++;
        stats.lastChunks = bufs.length;
        stats.lastText = bookId + " p" + (pageIdx + 1) + " s" + sentIdx;
        return playBuffers(bufs, myGen);
      }).catch(function () {
        if (myGen !== gen) return "stopped";
        stats.fallbackCount++;
        return "fallback";
      });
    }
    return ensureSession()
      .then(function () {
        return synthAndPlay(bookId, pageIdx, sentIdx, voice, speed, myGen);
      })
      .catch(function () {
        if (myGen !== gen) return "stopped";
        stats.fallbackCount++;
        return "fallback";
      });
  }

  function prefetch(bookId, pageIdx, sentIdx, voice, speed) {
    var key = bookId + "|" + pageIdx + "|" + sentIdx + "|" + voice + "|" + speed;
    if (prefetchMap[key]) return;
    var myGen = gen;
    // Keep only the newest prefetch: a stale one is dropped, never played.
    Object.keys(prefetchMap).forEach(function (k) {
      if (k !== key) delete prefetchMap[k];
    });
    prefetchMap[key] = ensureSession()
      .then(function () {
        var chunks = lookupChunks(bookId, pageIdx, sentIdx);
        if (!chunks || !chunks.length) return null;
        return synthChunks(chunks, voice, speed, myGen);
      })
      .catch(function () {
        return null;
      });
  }

  function stop() {
    gen++;
    curSources.forEach(function (s) {
      try {
        s.stop();
      } catch (e) {}
    });
    curSources = [];
    prefetchMap = {};
  }

  /* ---------------- UI glue ---------------- */

  function noteForVoice(v) {
    setNote(
      "In-app voice: Tiny-Voca " + (v === 1 ? "M2 (male)" : "F2 (female)") +
      " — reads offline inside this app, no phone voice needed. " +
      "The voice is synthetic; quality is for Lee's ear to judge."
    );
  }

  function addVoiceOptions() {
    var sel = document.getElementById("voiceSelect");
    if (!sel) return false;
    // Insert F2 first, then M2 before it, so the order reads M2, F2.
    var defs = [
      ["tiny-voca:f2", "Tiny-Voca F2 — female (in-app voice)"],
      ["tiny-voca:m2", "Tiny-Voca M2 — male (in-app voice)"],
    ];
    defs.forEach(function (def) {
      var exists = false;
      for (var i = 0; i < sel.options.length; i++) {
        if (sel.options[i].value === def[0]) {
          exists = true;
          break;
        }
      }
      if (!exists) {
        var o = document.createElement("option");
        o.value = def[0];
        o.textContent = def[1];
        sel.insertBefore(o, sel.firstChild);
      }
    });
    // Restore a saved Tiny-Voca choice (the device-voice populate may
    // have picked a device voice instead). Dispatching 'change' runs the
    // reader's own handler, which sets the engine state.
    var saved = null;
    try {
      saved = localStorage.getItem(VOICE_KEY);
    } catch (e) {}
    if ((saved === "tiny-voca:m2" || saved === "tiny-voca:f2") && sel.value !== saved) {
      sel.value = saved;
      try {
        sel.dispatchEvent(new Event("change"));
      } catch (e) {}
    }
    return true;
  }

  function lookup(bookId, pageIdx, sentIdx) {
    if (!cache) return null;
    var chunks = lookupChunks(bookId, pageIdx, sentIdx);
    if (!chunks) return null;
    return chunks.map(function (c) {
      return c.length;
    });
  }

  function diag() {
    return {
      loaded: !!session,
      loading: !!sessionPromise && !session,
      loadError: loadError,
      cacheBooks: cache ? cache.length : 0,
      audioState: audioCtx ? audioCtx.state : "none",
      cacheHits: stats.cacheHits,
      cacheMisses: stats.cacheMisses,
      fallbackCount: stats.fallbackCount,
      lastPeak: stats.lastPeak,
      lastRms: stats.lastRms,
      lastDuration: stats.lastDuration,
      lastInferenceMs: stats.lastInferenceMs,
      lastChunks: stats.lastChunks,
      lastText: stats.lastText,
      sourcesStarted: stats.sourcesStarted,
      modelLoadMs: stats.modelLoadMs,
      lastAudioSamples: lastAudio ? lastAudio.length : 0,
    };
  }

  window.TinyVoca = {
    speakSentence: speakSentence,
    prefetch: prefetch,
    preview: function (voice, speed, bookId, pageIdx) {
      // Preview reads the first sentence of the given page.
      return speakSentence(bookId, pageIdx, 0, voice, speed);
    },
    stop: stop,
    addVoiceOptions: addVoiceOptions,
    noteForVoice: noteForVoice,
    lookup: lookup,
    diag: diag,
  };

  window.__tinyVoca = {
    diag: diag,
    getLastAudio: function () {
      return lastAudio ? Array.from(lastAudio) : null;
    },
    lookup: lookup,
  };

  // Add the in-app voices to the picker as soon as this script loads.
  try {
    addVoiceOptions();
  } catch (e) {}
})();
