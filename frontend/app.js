(() => {
  const state = {
    track: null,
    analysis: null,
    startSec: 0,
    endSec: 30,
    dragMode: null, // 'start' | 'end' | 'new'
    dragAnchorSec: 0,
    selectedChordIdx: null,
    categories: {},
    animFrame: null,
  };

  // DOM refs
  const $ = (sel) => document.querySelector(sel);
  const navBtns = document.querySelectorAll(".nav-btn");
  const tabAnalyzer = $("#tab-analyzer");
  const tabDatabase = $("#tab-database");
  const youtubeInput = $("#youtube-url");
  const btnLoadYoutube = $("#btn-load-youtube");
  const fileUpload = $("#file-upload");
  const dropzone = $("#dropzone");
  const recentTracksEl = $("#recent-tracks");
  const ingestStatus = $("#ingest-status");

  const sectionPanel = $("#section-panel");
  const trackMetaInline = $("#track-meta-inline");
  const canvas = $("#waveform-canvas");
  const ctx = canvas.getContext("2d");
  const audio = $("#audio-player");
  const btnPlayPause = $("#btn-play-pause");
  const btnPlaySection = $("#btn-play-section");
  const chkLoop = $("#chk-loop-section");
  const playheadReadout = $("#playhead-readout");
  const inputStart = $("#input-start");
  const inputEnd = $("#input-end");
  const btnSelectFull = $("#btn-select-full");
  const selectKeyOverride = $("#select-key-override");
  const selectSensitivity = $("#select-sensitivity");
  const btnRunAnalyze = $("#btn-run-analyze");

  const resultArea = $("#result-area");
  const stageTrackLabel = $("#stage-track-label");
  const stageChordSymbol = $("#stage-chord-symbol");
  const stageChordRoman = $("#stage-chord-roman");
  const stageCategoryPill = $("#stage-category-pill");
  const stageTagline = $("#stage-tagline");
  const stageLegend = $("#stage-legend");
  const metricsRow = $("#metrics-row");
  const summaryText = $("#summary-text");
  const emotionChips = $("#emotion-chips");
  const patternsBlock = $("#patterns-block");
  const patternsList = $("#patterns-list");
  const magicMomentsBlock = $("#magic-moments-block");
  const magicMomentsList = $("#magic-moments-list");
  const chordTimeline = $("#chord-timeline");
  const chordInspector = $("#chord-inspector");

  const dbCountBadge = $("#db-count-badge");
  const dbSearch = $("#db-search");
  const dbFilterMode = $("#db-filter-mode");
  const dbFilterCategory = $("#db-filter-category");
  const dbGrid = $("#db-grid");
  const chordDialog = $("#chord-dialog");
  const chordForm = $("#chord-form");
  const btnOpenAddChord = $("#btn-open-add-chord");
  const btnCancelDialog = $("#btn-cancel-dialog");

  function fmtTime(sec) {
    const s = Math.max(0, Number(sec) || 0);
    const m = Math.floor(s / 60);
    const rem = (s % 60).toFixed(1).padStart(4, "0");
    return `${m}:${rem}`;
  }

  function showStatus(msg, isError = false) {
    ingestStatus.hidden = false;
    ingestStatus.textContent = msg;
    ingestStatus.classList.toggle("is-error", isError);
  }

  function hideStatus() {
    ingestStatus.hidden = true;
  }

  // ==================== TABS ====================
  navBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.tab;
      navBtns.forEach((b) => b.classList.toggle("is-active", b === btn));
      tabAnalyzer.hidden = target !== "analyzer";
      tabDatabase.hidden = target !== "database";
      if (target === "database") {
        loadChordDatabase();
      }
    });
  });

  // ==================== API HELPERS ====================
  async function apiJson(url, options = {}) {
    const res = await fetch(url, options);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || `HTTP ${res.status}`);
    }
    return data;
  }

  async function initApp() {
    try {
      const [catData, tracksData, chordsData] = await Promise.all([
        apiJson("/api/categories"),
        apiJson("/api/tracks"),
        apiJson("/api/chords"),
      ]);
      state.categories = catData.categories || {};
      dbCountBadge.textContent = String((chordsData.chords || []).length);
      renderLegend();
      renderRecentTracks(tracksData.tracks || []);
    } catch (err) {
      console.error("Init error:", err);
    }
  }

  function renderLegend() {
    stageLegend.innerHTML = Object.values(state.categories)
      .map(
        (c) =>
          `<span class="legend-item"><span class="legend-dot" style="background:${c.color}"></span>${c.label}</span>`
      )
      .join("");
  }

  function renderRecentTracks(tracks) {
    if (!tracks.length) {
      recentTracksEl.innerHTML = `<span class="muted">YouTube URLを貼り付けるか、MP3をアップロードしてください</span>`;
      return;
    }
    recentTracksEl.innerHTML =
      `<span class="muted">読み込み済み:</span>` +
      tracks
        .slice(0, 5)
        .map(
          (t) =>
            `<button type="button" class="track-chip" data-track-id="${t.id}" title="${escapeHtml(t.title)}">${escapeHtml(t.title)}</button>`
        )
        .join("");

    recentTracksEl.querySelectorAll(".track-chip").forEach((chip) => {
      chip.addEventListener("click", async () => {
        try {
          showStatus("トラックを読み込み中...");
          const { track } = await apiJson(`/api/tracks/${chip.dataset.trackId}`);
          setActiveTrack(track);
          hideStatus();
        } catch (err) {
          showStatus(err.message, true);
        }
      });
    });
  }

  function escapeHtml(str) {
    return String(str || "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  }

  // ==================== INGEST ====================
  btnLoadYoutube.addEventListener("click", async () => {
    const url = youtubeInput.value.trim();
    if (!url) {
      showStatus("YouTube URLを入力してください。", true);
      return;
    }
    btnLoadYoutube.disabled = true;
    showStatus("YouTubeから音声を取得・波形を生成しています（数秒〜十数秒かかります）...");
    try {
      const { track } = await apiJson("/api/tracks/youtube", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url }),
      });
      setActiveTrack(track);
      const { tracks } = await apiJson("/api/tracks");
      renderRecentTracks(tracks || []);
      showStatus(`読み込み完了: ${track.title}（${fmtTime(track.duration)}）`);
    } catch (err) {
      showStatus(`読み込みエラー: ${err.message}`, true);
    } finally {
      btnLoadYoutube.disabled = false;
    }
  });

  async function handleFileUpload(file) {
    if (!file) return;
    showStatus(`音声ファイル「${file.name}」をアップロード・解析準備中...`);
    const formData = new FormData();
    formData.append("file", file);
    try {
      const { track } = await apiJson("/api/tracks/upload", {
        method: "POST",
        body: formData,
      });
      setActiveTrack(track);
      const { tracks } = await apiJson("/api/tracks");
      renderRecentTracks(tracks || []);
      showStatus(`アップロード完了: ${track.title}（${fmtTime(track.duration)}）`);
    } catch (err) {
      showStatus(`アップロードエラー: ${err.message}`, true);
    }
  }

  fileUpload.addEventListener("change", (e) => {
    if (e.target.files?.[0]) handleFileUpload(e.target.files[0]);
  });

  dropzone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropzone.classList.add("is-dragover");
  });
  dropzone.addEventListener("dragleave", () => dropzone.classList.remove("is-dragover"));
  dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropzone.classList.remove("is-dragover");
    const file = e.dataTransfer?.files?.[0];
    if (file) handleFileUpload(file);
  });

  // ==================== ACTIVE TRACK & WAVEFORM ====================
  function setActiveTrack(track) {
    state.track = track;
    state.analysis = null;
    state.selectedChordIdx = null;
    state.startSec = 0;
    state.endSec = Math.min(track.duration, Math.max(20, Math.min(45, track.duration)));

    sectionPanel.hidden = false;
    resultArea.hidden = true;
    trackMetaInline.textContent = `${track.title}${track.artist ? " — " + track.artist : ""} (${fmtTime(track.duration)})`;

    inputStart.max = track.duration;
    inputEnd.max = track.duration;
    syncRangeInputs();

    audio.src = `/api/tracks/${track.id}/audio`;
    audio.load();
    playheadReadout.textContent = `0:00.0 / ${fmtTime(track.duration)}`;
    drawWaveform();
  }

  function syncRangeInputs() {
    inputStart.value = state.startSec.toFixed(1);
    inputEnd.value = state.endSec.toFixed(1);
  }

  inputStart.addEventListener("change", () => {
    if (!state.track) return;
    const v = Math.max(0, Math.min(Number(inputStart.value) || 0, state.endSec - 1.5));
    state.startSec = v;
    syncRangeInputs();
    drawWaveform();
  });

  inputEnd.addEventListener("change", () => {
    if (!state.track) return;
    const v = Math.min(state.track.duration, Math.max(Number(inputEnd.value) || 1.5, state.startSec + 1.5));
    state.endSec = v;
    syncRangeInputs();
    drawWaveform();
  });

  btnSelectFull.addEventListener("click", () => {
    if (!state.track) return;
    state.startSec = 0;
    state.endSec = state.track.duration;
    syncRangeInputs();
    drawWaveform();
  });

  function xToSec(clientX) {
    const rect = canvas.getBoundingClientRect();
    const ratio = Math.max(0, Math.min(1, (clientX - rect.left) / rect.width));
    return ratio * state.track.duration;
  }

  canvas.addEventListener("pointerdown", (e) => {
    if (!state.track) return;
    canvas.setPointerCapture(e.pointerId);
    const sec = xToSec(e.clientX);
    const tol = Math.max(state.track.duration * 0.02, 0.8);
    if (Math.abs(sec - state.startSec) < tol) {
      state.dragMode = "start";
    } else if (Math.abs(sec - state.endSec) < tol) {
      state.dragMode = "end";
    } else {
      state.dragMode = "new";
      state.dragAnchorSec = sec;
      state.startSec = sec;
      state.endSec = Math.min(state.track.duration, sec + 1.5);
    }
    syncRangeInputs();
    drawWaveform();
  });

  canvas.addEventListener("pointermove", (e) => {
    if (!state.dragMode || !state.track) return;
    const sec = xToSec(e.clientX);
    if (state.dragMode === "start") {
      state.startSec = Math.max(0, Math.min(sec, state.endSec - 1.5));
    } else if (state.dragMode === "end") {
      state.endSec = Math.min(state.track.duration, Math.max(sec, state.startSec + 1.5));
    } else if (state.dragMode === "new") {
      const a = Math.min(state.dragAnchorSec, sec);
      const b = Math.max(state.dragAnchorSec, sec);
      state.startSec = a;
      state.endSec = Math.min(state.track.duration, Math.max(b, a + 1.5));
    }
    syncRangeInputs();
    drawWaveform();
  });

  canvas.addEventListener("pointerup", () => {
    state.dragMode = null;
  });

  function drawWaveform() {
    if (!state.track) return;
    const w = canvas.width;
    const h = canvas.height;
    const peaks = state.track.waveform_peaks || [];
    const dur = state.track.duration || 1;

    ctx.clearRect(0, 0, w, h);
    ctx.fillStyle = "#08090f";
    ctx.fillRect(0, 0, w, h);

    const startX = (state.startSec / dur) * w;
    const endX = (state.endSec / dur) * w;

    // Selected region highlight
    ctx.fillStyle = "rgba(196, 181, 253, 0.14)";
    ctx.fillRect(startX, 0, Math.max(2, endX - startX), h);

    // Waveform bars
    const barW = w / Math.max(peaks.length, 1);
    peaks.forEach((p, i) => {
      const x = i * barW;
      const barH = Math.max(3, p * (h * 0.78));
      const y = (h - barH) / 2;
      const inSel = x >= startX && x <= endX;
      ctx.fillStyle = inSel ? "#c4b5fd" : "#303652";
      ctx.fillRect(x + 1, y, Math.max(1.5, barW - 2), barH);
    });

    // Handles
    ctx.fillStyle = "#f5d061";
    ctx.fillRect(startX - 2, 0, 4, h);
    ctx.fillRect(endX - 2, 0, 4, h);

    // Time labels on handles
    ctx.font = "bold 12px -apple-system, sans-serif";
    ctx.fillStyle = "#f5d061";
    ctx.fillText(fmtTime(state.startSec), Math.min(startX + 6, w - 55), 16);
    ctx.fillText(fmtTime(state.endSec), Math.max(4, endX - 48), h - 8);

    // Playhead
    if (audio.currentTime > 0 || !audio.paused) {
      const px = (audio.currentTime / dur) * w;
      ctx.fillStyle = "#7dd3fc";
      ctx.fillRect(px - 1, 0, 2.5, h);
    }
  }

  // ==================== AUDIO PLAYBACK & LIVE STAGE SYNC ====================
  btnPlayPause.addEventListener("click", () => {
    if (audio.paused) {
      audio.play();
    } else {
      audio.pause();
    }
  });

  btnPlaySection.addEventListener("click", () => {
    audio.currentTime = state.startSec;
    audio.play();
  });

  audio.addEventListener("play", () => {
    btnPlayPause.textContent = "⏸ 一時停止";
    tickPlayback();
  });

  audio.addEventListener("pause", () => {
    btnPlayPause.textContent = "▶ 再生";
    if (state.animFrame) cancelAnimationFrame(state.animFrame);
    drawWaveform();
  });

  function tickPlayback() {
    if (!state.track) return;
    if (chkLoop.checked && audio.currentTime >= state.endSec) {
      audio.currentTime = state.startSec;
    }
    playheadReadout.textContent = `${fmtTime(audio.currentTime)} / ${fmtTime(state.track.duration)}`;
    drawWaveform();
    updateLiveStage(audio.currentTime);
    if (!audio.paused) {
      state.animFrame = requestAnimationFrame(tickPlayback);
    }
  }

  function updateLiveStage(currentTime) {
    if (!state.analysis || !state.analysis.chords?.length) return;
    const chords = state.analysis.chords;
    const active = chords.find((c) => currentTime >= c.start && currentTime < c.end);
    if (!active) return;

    stageChordSymbol.textContent = active.symbol;
    stageChordSymbol.style.color = active.color;
    stageChordRoman.textContent = active.roman;
    stageCategoryPill.textContent = `${active.category_label} · ${active.function_role}`;
    stageCategoryPill.style.borderColor = active.color;
    stageCategoryPill.style.color = active.color;
    stageTagline.textContent = active.short_tagline;

    chordTimeline.querySelectorAll(".chord-card").forEach((card, idx) => {
      card.classList.toggle("is-playing", idx === active.index);
    });
  }

  // ==================== ANALYZE ====================
  btnRunAnalyze.addEventListener("click", async () => {
    if (!state.track) return;
    btnRunAnalyze.disabled = true;
    btnRunAnalyze.textContent = "解析中... (CQTクロマ & 和声DB照合)";
    try {
      let key_override_root = null;
      let key_override_mode = null;
      const ov = selectKeyOverride.value;
      if (ov !== "auto") {
        const [r, m] = ov.split(":");
        key_override_root = Number(r);
        key_override_mode = m;
      }

      const { analysis } = await apiJson("/api/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          track_id: state.track.id,
          start_sec: state.startSec,
          end_sec: state.endSec,
          key_override_root,
          key_override_mode,
          sensitivity: selectSensitivity.value,
        }),
      });
      state.analysis = analysis;
      renderAnalysis(analysis);
      resultArea.hidden = false;
      resultArea.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (err) {
      showStatus(`解析エラー: ${err.message}`, true);
    } finally {
      btnRunAnalyze.disabled = false;
      btnRunAnalyze.textContent = "✦ この区間を和声マジック解析する";
    }
  });

  function renderAnalysis(an) {
    stageTrackLabel.textContent = `${an.track.title}（${fmtTime(an.section.start)} - ${fmtTime(an.section.end)}）`;

    // Initialize live stage with first chord
    if (an.chords.length) {
      const first = an.chords[0];
      stageChordSymbol.textContent = first.symbol;
      stageChordSymbol.style.color = first.color;
      stageChordRoman.textContent = first.roman;
      stageCategoryPill.textContent = `${first.category_label} · ${first.function_role}`;
      stageCategoryPill.style.borderColor = first.color;
      stageCategoryPill.style.color = first.color;
      stageTagline.textContent = first.short_tagline;
    }

    metricsRow.innerHTML = `
      <div class="metric-card">
        <div class="metric-label">推定キー</div>
        <div class="metric-value" style="color:var(--accent-gold)">${escapeHtml(an.key_display)}</div>
      </div>
      <div class="metric-card">
        <div class="metric-label">推定BPM</div>
        <div class="metric-value">${an.bpm}</div>
      </div>
      <div class="metric-card">
        <div class="metric-label">検出コード数</div>
        <div class="metric-value">${an.chord_count}</div>
      </div>
      <div class="metric-card">
        <div class="metric-label">和声マジック比率</div>
        <div class="metric-value" style="color:var(--accent)">${an.magic_ratio}%</div>
      </div>
    `;

    // Render bold markdown cleanly
    summaryText.innerHTML = escapeHtml(an.summary).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");

    emotionChips.innerHTML = (an.top_emotions || [])
      .map((e) => `<span class="chip"># ${escapeHtml(e)}</span>`)
      .join("");

    // Patterns
    if (an.patterns?.length) {
      patternsBlock.hidden = false;
      patternsList.innerHTML = an.patterns
        .map(
          (p) => `
          <div class="pattern-item" style="border-left-color:${p.color}" data-seek="${p.start}">
            <div class="pattern-head">
              <span>${escapeHtml(p.name)}</span>
              <span class="muted">${fmtTime(p.start)} - ${fmtTime(p.end)}</span>
            </div>
            <div class="pattern-seq">${escapeHtml(p.matched_chords.join(" → "))} (${escapeHtml(p.matched_romans.join(" → "))})</div>
            <div class="pattern-tag">${escapeHtml(p.tagline)}</div>
          </div>`
        )
        .join("");
      patternsList.querySelectorAll(".pattern-item").forEach((el) => {
        el.addEventListener("click", () => {
          audio.currentTime = Number(el.dataset.seek);
          audio.play();
        });
      });
    } else {
      patternsBlock.hidden = true;
    }

    // Magic moments
    if (an.magic_moments?.length) {
      magicMomentsBlock.hidden = false;
      magicMomentsList.innerHTML = an.magic_moments
        .slice(0, 5)
        .map(
          (m) => `
          <div class="magic-item" style="border-left-color:${m.color}" data-idx="${m.index}">
            <div class="pattern-head">
              <span style="color:${m.color}">${escapeHtml(m.symbol)} (${escapeHtml(m.roman)}) — ${escapeHtml(m.category_label)}</span>
              <span class="muted">${fmtTime(m.start)}</span>
            </div>
            <div class="pattern-tag">${escapeHtml(m.short_tagline)}</div>
          </div>`
        )
        .join("");
      magicMomentsList.querySelectorAll(".magic-item").forEach((el) => {
        el.addEventListener("click", () => selectChord(Number(el.dataset.idx), true));
      });
    } else {
      magicMomentsBlock.hidden = true;
    }

    // Timeline cards
    chordTimeline.innerHTML = an.chords
      .map(
        (c) => `
        <button type="button" class="chord-card" style="--chord-color:${c.color}" data-idx="${c.index}">
          <div class="chord-card-top">
            <span class="chord-card-symbol">${escapeHtml(c.symbol)}</span>
            <span class="chord-card-time">${fmtTime(c.start)}</span>
          </div>
          <div class="chord-card-roman">${escapeHtml(c.roman)} · ${escapeHtml(c.category_label)}</div>
          <div class="chord-card-tagline">${escapeHtml(c.short_tagline)}</div>
        </button>`
      )
      .join("");

    chordTimeline.querySelectorAll(".chord-card").forEach((card) => {
      card.addEventListener("click", () => selectChord(Number(card.dataset.idx), true));
    });

    if (an.chords.length) {
      selectChord(0, false);
    }
  }

  function selectChord(idx, seekAudio = false) {
    if (!state.analysis) return;
    const c = state.analysis.chords[idx];
    if (!c) return;
    state.selectedChordIdx = idx;

    chordTimeline.querySelectorAll(".chord-card").forEach((card, i) => {
      card.classList.toggle("is-selected", i === idx);
    });

    chordInspector.hidden = false;
    $("#ins-symbol").textContent = c.symbol;
    $("#ins-symbol").style.color = c.color;
    $("#ins-roman").textContent = c.roman;
    $("#ins-role").textContent = `${c.category_label} / ${c.function_role}`;
    $("#ins-time").textContent = `${fmtTime(c.start)} – ${fmtTime(c.end)} (${c.duration}s)`;
    $("#ins-tagline").textContent = c.short_tagline;
    $("#ins-detail").textContent = c.meaning_detail;
    $("#ins-tip").textContent = c.voice_leading_tip || "—";
    $("#ins-tags").innerHTML = (c.emotional_tags || [])
      .map((t) => `<span class="chip">${escapeHtml(t)}</span>`)
      .join("");
    $("#ins-bass").textContent = c.bass_motion ? `前のコードからのベース進行: ${c.bass_motion}` : "";
    $("#ins-examples").textContent = c.example_tracks?.length
      ? `参考楽曲: ${c.example_tracks.join(" / ")}`
      : "";

    // Also update live stage when clicked
    stageChordSymbol.textContent = c.symbol;
    stageChordSymbol.style.color = c.color;
    stageChordRoman.textContent = c.roman;
    stageCategoryPill.textContent = `${c.category_label} · ${c.function_role}`;
    stageCategoryPill.style.borderColor = c.color;
    stageCategoryPill.style.color = c.color;
    stageTagline.textContent = c.short_tagline;

    if (seekAudio) {
      audio.currentTime = c.start;
      audio.play();
    }
  }

  // ==================== CHORD DATABASE TAB ====================
  async function loadChordDatabase() {
    const params = new URLSearchParams();
    if (dbFilterMode.value) params.set("key_mode", dbFilterMode.value);
    if (dbFilterCategory.value) params.set("category", dbFilterCategory.value);
    if (dbSearch.value.trim()) params.set("search", dbSearch.value.trim());

    try {
      const { chords } = await apiJson(`/api/chords?${params.toString()}`);
      dbGrid.innerHTML = chords
        .map(
          (c) => `
          <article class="db-card" style="--chord-color:${c.color}">
            <div class="db-card-head">
              <span class="db-roman">${escapeHtml(c.roman)}</span>
              <span class="db-mode">${c.key_mode === "minor" ? "Minor Key" : "Major Key"}</span>
            </div>
            <div class="db-role">${escapeHtml(c.category_label)} · ${escapeHtml(c.function_role)}</div>
            <div class="db-tagline">${escapeHtml(c.short_tagline)}</div>
            <p class="db-detail">${escapeHtml(c.meaning_detail)}</p>
            <div class="emotion-chips">
              ${(c.emotional_tags || []).map((t) => `<span class="chip">${escapeHtml(t)}</span>`).join("")}
            </div>
          </article>`
        )
        .join("");
    } catch (err) {
      dbGrid.innerHTML = `<p class="muted">読み込みエラー: ${escapeHtml(err.message)}</p>`;
    }
  }

  dbSearch.addEventListener("input", loadChordDatabase);
  dbFilterMode.addEventListener("change", loadChordDatabase);
  dbFilterCategory.addEventListener("change", loadChordDatabase);

  // Native <dialog> modal with closedby="any" fallback for Safari
  if (!("closedBy" in HTMLDialogElement.prototype)) {
    const outside = (e, dialog) => {
      const r = dialog.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    let pressedOutside = false;
    chordDialog.addEventListener("pointerdown", (e) => {
      pressedOutside = outside(e, chordDialog);
    });
    chordDialog.addEventListener("pointerup", (e) => {
      if (pressedOutside && outside(e, chordDialog)) chordDialog.close();
    });
  }

  btnOpenAddChord.addEventListener("click", () => {
    chordForm.reset();
    chordDialog.showModal();
  });

  btnCancelDialog.addEventListener("click", () => {
    chordDialog.close();
  });

  chordDialog.addEventListener("close", () => {
    chordDialog.returnValue = "";
  });

  chordForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(chordForm);
    const tags = String(fd.get("emotional_tags") || "")
      .split(/[,、]/)
      .map((s) => s.trim())
      .filter(Boolean);

    try {
      await apiJson("/api/chords", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          roman: String(fd.get("roman") || "").trim(),
          key_mode: String(fd.get("key_mode") || "major"),
          category: String(fd.get("category") || "diatonic"),
          function_role: String(fd.get("function_role") || "").trim(),
          short_tagline: String(fd.get("short_tagline") || "").trim(),
          emotional_tags: tags,
          meaning_detail: String(fd.get("meaning_detail") || "").trim(),
          voice_leading_tip: String(fd.get("voice_leading_tip") || "").trim(),
        }),
      });
      chordDialog.close("save");
      const { chords } = await apiJson("/api/chords");
      dbCountBadge.textContent = String(chords.length);
      loadChordDatabase();
    } catch (err) {
      alert(`保存エラー: ${err.message}`);
    }
  });

  initApp();
})();
