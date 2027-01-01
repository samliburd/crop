/**
 * Unified NLE-style timeline scrubber with integrated draggable In/Out trim brackets.
 */

export function formatTime(seconds) {
  // Round to whole milliseconds first so 59.9996 becomes 01:00.000, not 00:60.000.
  const totalMs = Math.round(Math.max(0, Number(seconds) || 0) * 1000);
  const mins = Math.floor(totalMs / 60000);
  const secs = (totalMs - mins * 60000) / 1000;
  return `${String(mins).padStart(2, '0')}:${secs.toFixed(3).padStart(6, '0')}`;
}

export class TrimBar {
  constructor({
    scrollEl,
    track,
    dimLeft,
    dimRight,
    trimActiveSpan,
    handleIn,
    handleOut,
    playheadMarker,
    hoverGuide,
    hoverTimeEl,
    timeCurrentEl,
    timeDurationEl,
    trimDurationEl,
    inputTrimStart,
    inputTrimEnd,
    onSeek,
    onTrimChange,
    onZoomChange,
  }) {
    this.scrollEl = scrollEl;
    this.track = track;
    this.dimLeft = dimLeft;
    this.dimRight = dimRight;
    this.trimActiveSpan = trimActiveSpan;
    this.handleIn = handleIn;
    this.handleOut = handleOut;
    this.playheadMarker = playheadMarker;
    this.hoverGuide = hoverGuide;
    this.hoverTimeEl = hoverTimeEl;
    this.timeCurrentEl = timeCurrentEl;
    this.timeDurationEl = timeDurationEl;
    this.trimDurationEl = trimDurationEl;
    this.inputTrimStart = inputTrimStart;
    this.inputTrimEnd = inputTrimEnd;
    this.onSeek = onSeek;
    this.onTrimChange = onTrimChange;
    this.onZoomChange = onZoomChange;

    this.duration = 0;
    this.fps = 30;
    this.currentTime = 0;
    this.trimStart = 0;
    this.trimEnd = 0;
    this.zoom = 1;
    this.dragTarget = null;

    this._bindEvents();
  }

  setZoom(nextZoom, { anchorFraction } = {}) {
    const clamped = Math.max(1, Math.min(20, Number(nextZoom) || 1));
    const rounded = Math.round(clamped * 10) / 10;
    const prevZoom = this.zoom;
    this.zoom = rounded;
    this.track.style.setProperty('--timeline-zoom', String(rounded));
    if (this.scrollEl && prevZoom !== rounded) {
      const frac =
        anchorFraction !== undefined
          ? Math.max(0, Math.min(1, anchorFraction))
          : this.duration > 0
            ? this.currentTime / this.duration
            : 0;
      const viewW = this.scrollEl.clientWidth;
      const trackW = this.track.clientWidth;
      this.scrollEl.scrollLeft = Math.max(0, frac * trackW - viewW / 2);
    }
    this.onZoomChange?.(this.zoom);
  }

  setDuration(duration, fps = 30) {
    this.duration = Math.max(0.05, Number(duration) || 0.05);
    this.fps = Math.max(1, Number(fps) || 30);
    this.currentTime = 0;
    this.trimStart = 0;
    this.trimEnd = this.duration;

    this.track.classList.remove('is-disabled');
    for (const handle of [this.handleIn, this.handleOut]) {
      handle.setAttribute('aria-disabled', 'false');
      handle.tabIndex = 0;
    }

    this.inputTrimStart.disabled = false;
    this.inputTrimEnd.disabled = false;

    this.timeDurationEl.textContent = formatTime(this.duration);
    this.setZoom(1);
    this._syncUI();
  }

  resetTrim() {
    if (this.duration <= 0) return;
    this.setTrim(0, this.duration, { notify: true });
  }

  setCurrentTime(seconds) {
    this.currentTime = Math.max(0, Math.min(this.duration, Number(seconds) || 0));
    this.timeCurrentEl.textContent = formatTime(this.currentTime);
    const pct = this.duration > 0 ? (this.currentTime / this.duration) * 100 : 0;
    this.playheadMarker.style.left = `${pct}%`;
  }

  /** Set the kept length in seconds, keeping the start and moving the end (clamped to the clip). */
  setClipLength(length) {
    if (this.duration <= 0) return;
    this.setTrim(this.trimStart, this.trimStart + (Number(length) || 0), { notify: true });
  }

  setTrim(start, end, { notify = false } = {}) {
    if (this.duration <= 0) return;
    const minGap = Math.min(0.05, this.duration / 2);
    const nextStart = Math.max(0, Math.min(Number(start) || 0, this.duration - minGap));
    const nextEnd = Math.max(nextStart + minGap, Math.min(Number(end) || this.duration, this.duration));

    this.trimStart = Number(nextStart.toFixed(3));
    this.trimEnd = Number(nextEnd.toFixed(3));
    this._syncUI();

    if (notify) {
      this.onTrimChange({ start: this.trimStart, end: this.trimEnd });
    }
  }

  _syncUI() {
    const startPct = this.duration > 0 ? (this.trimStart / this.duration) * 100 : 0;
    const endPct = this.duration > 0 ? (this.trimEnd / this.duration) * 100 : 100;
    const widthPct = Math.max(0, endPct - startPct);

    this.dimLeft.style.width = `${startPct}%`;
    this.dimRight.style.width = `${Math.max(0, 100 - endPct)}%`;

    this.trimActiveSpan.style.left = `${startPct}%`;
    this.trimActiveSpan.style.width = `${widthPct}%`;

    this.handleIn.style.left = `${startPct}%`;
    this.handleOut.style.left = `${endPct}%`;

    this.handleIn.setAttribute('aria-valuemin', '0');
    this.handleIn.setAttribute('aria-valuemax', this.trimEnd.toFixed(3));
    this.handleIn.setAttribute('aria-valuenow', this.trimStart.toFixed(3));
    this.handleIn.setAttribute('aria-valuetext', formatTime(this.trimStart));

    this.handleOut.setAttribute('aria-valuemin', this.trimStart.toFixed(3));
    this.handleOut.setAttribute('aria-valuemax', this.duration.toFixed(3));
    this.handleOut.setAttribute('aria-valuenow', this.trimEnd.toFixed(3));
    this.handleOut.setAttribute('aria-valuetext', formatTime(this.trimEnd));

    this.inputTrimStart.value = this.trimStart.toFixed(3);
    this.inputTrimEnd.value = this.trimEnd.toFixed(3);
    if (this.trimDurationEl) {
      this.trimDurationEl.textContent = `${Math.max(0, this.trimEnd - this.trimStart).toFixed(3)}s`;
    }
    this.setCurrentTime(this.currentTime);
  }

  _clientXToTime(clientX) {
    const rect = this.track.getBoundingClientRect();
    if (rect.width <= 0 || this.duration <= 0) return 0;
    const ratio = Math.max(0, Math.min(1, (clientX - rect.left) / rect.width));
    return ratio * this.duration;
  }

  _bindEvents() {
    this.track.addEventListener('pointerdown', (event) => {
      if (event.button !== 0 || this.duration <= 0) return;

      if (event.target.closest('#trim-handle-in')) {
        this.dragTarget = 'in';
        this.handleIn.classList.add('is-dragging');
      } else if (event.target.closest('#trim-handle-out')) {
        this.dragTarget = 'out';
        this.handleOut.classList.add('is-dragging');
      } else {
        this.dragTarget = 'seek';
      }

      this.track.setPointerCapture(event.pointerId);
      this._applyPointerTime(this._clientXToTime(event.clientX));
      event.preventDefault();
    });

    this.track.addEventListener('pointermove', (event) => {
      if (this.duration <= 0) return;
      const t = this._clientXToTime(event.clientX);

      if (this.hoverGuide) {
        const pct = (t / this.duration) * 100;
        this.hoverGuide.style.left = `${pct}%`;
        this.hoverGuide.hidden = false;
        if (this.hoverTimeEl) {
          this.hoverTimeEl.textContent = formatTime(t);
          const scrollRect = (this.scrollEl || this.track).getBoundingClientRect();
          this.hoverGuide.classList.toggle('is-near-left', event.clientX - scrollRect.left < 56);
          this.hoverGuide.classList.toggle('is-near-right', scrollRect.right - event.clientX < 56);
        }
      }

      if (!this.dragTarget || !this.track.hasPointerCapture(event.pointerId)) return;
      this._applyPointerTime(t);
    });

    this.track.addEventListener('pointerleave', () => {
      if (this.hoverGuide) this.hoverGuide.hidden = true;
    });

    this.track.addEventListener(
      'wheel',
      (event) => {
        if (this.duration <= 0 || !(event.altKey || event.ctrlKey || event.metaKey)) return;
        event.preventDefault();
        const factor = event.deltaY < 0 ? 1.35 : 1 / 1.35;
        const rect = this.track.getBoundingClientRect();
        const anchor = rect.width > 0 ? (event.clientX - rect.left) / rect.width : 0.5;
        this.setZoom(this.zoom * factor, { anchorFraction: anchor });
      },
      { passive: false },
    );

    const endDrag = () => {
      this.dragTarget = null;
      this.handleIn.classList.remove('is-dragging');
      this.handleOut.classList.remove('is-dragging');
    };

    this.track.addEventListener('lostpointercapture', endDrag);
    this.track.addEventListener('pointerup', endDrag);

    const bindHandleKeys = (handle, which) => {
      handle.addEventListener('keydown', (event) => {
        if (this.duration <= 0) return;
        const deltaBase = event.shiftKey ? 1.0 : Math.max(1 / this.fps, 0.05);
        let delta = 0;
        if (event.key === 'ArrowLeft') delta = -deltaBase;
        else if (event.key === 'ArrowRight') delta = deltaBase;
        else if (event.key === 'Home') delta = -this.duration;
        else if (event.key === 'End') delta = this.duration;
        else return;

        event.preventDefault();
        if (which === 'in') {
          this.setTrim(this.trimStart + delta, this.trimEnd, { notify: true });
          this.setCurrentTime(this.trimStart);
          this.onSeek(this.trimStart);
        } else {
          this.setTrim(this.trimStart, this.trimEnd + delta, { notify: true });
          this.setCurrentTime(this.trimEnd);
          this.onSeek(this.trimEnd);
        }
      });
    };

    bindHandleKeys(this.handleIn, 'in');
    bindHandleKeys(this.handleOut, 'out');

    this.inputTrimStart.addEventListener('change', () => {
      this.setTrim(Number(this.inputTrimStart.value), this.trimEnd, { notify: true });
    });

    this.inputTrimEnd.addEventListener('change', () => {
      this.setTrim(this.trimStart, Number(this.inputTrimEnd.value), { notify: true });
    });
  }

  _applyPointerTime(t) {
    if (this.dragTarget === 'in') {
      this.setTrim(t, this.trimEnd, { notify: true });
      this.setCurrentTime(this.trimStart);
      this.onSeek(this.trimStart);
    } else if (this.dragTarget === 'out') {
      this.setTrim(this.trimStart, t, { notify: true });
      this.setCurrentTime(this.trimEnd);
      this.onSeek(this.trimEnd);
    } else {
      this.setCurrentTime(t);
      this.onSeek(t);
    }
  }
}
