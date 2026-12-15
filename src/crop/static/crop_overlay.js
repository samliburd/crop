/**
 * Interactive SVG crop box controller with pointer capture, 8 resize handles,
 * Photoshop-style Shift (1:1 / axis-lock) and Option/Alt (center-anchor) modifiers,
 * aspect-ratio locking, even-pixel snapping, and keyboard arrow nudging.
 */

const MIN_SIZE = 16;

export function parseAspectRatio(value) {
  if (!value || value === 'free') return null;
  const parts = String(value).split(':').map(Number);
  if (parts.length !== 2 || !parts[0] || !parts[1]) return null;
  return parts[0] / parts[1];
}

function snapEven(value, minVal = 2) {
  const rounded = Math.round(value);
  return Math.max(minVal, rounded & ~1);
}

export class CropOverlay {
  constructor({ svg, box, maskHole, handlesGroup, thirdsGrid, pill, onChange, onAnnounce }) {
    this.svg = svg;
    this.box = box;
    this.maskHole = maskHole;
    this.handlesGroup = handlesGroup;
    this.thirdsGrid = thirdsGrid;
    this.pill = pill;
    this.onChange = onChange;
    this.onAnnounce = onAnnounce;

    this.frameWidth = 0;
    this.frameHeight = 0;
    this.crop = { x: 0, y: 0, w: 0, h: 0 };
    this.aspectRatio = null;
    this.evenSnap = true;
    this.dragState = null;
    this.lastPointerPoint = null;
    this.modifiers = { shift: false, alt: false };

    this._bindEvents();
  }

  setDimensions(width, height, resetCrop = true) {
    this.frameWidth = Math.max(2, Math.round(width));
    this.frameHeight = Math.max(2, Math.round(height));
    this.svg.setAttribute('viewBox', `0 0 ${this.frameWidth} ${this.frameHeight}`);
    if (resetCrop || this.crop.w <= 0 || this.crop.h <= 0) {
      this.reset();
    } else {
      this.setCrop(this.crop, { notify: true });
    }
  }

  reset() {
    this.setCrop(
      { x: 0, y: 0, w: this.frameWidth, h: this.frameHeight },
      { notify: true },
    );
  }

  setEvenSnap(enabled) {
    this.evenSnap = Boolean(enabled);
    if (this.frameWidth > 0) {
      this.setCrop(this.crop, { notify: true });
    }
  }

  setAspectRatio(ratio) {
    this.aspectRatio = ratio;
    if (!ratio || this.frameWidth <= 0) return;

    const cx = this.crop.x + this.crop.w / 2;
    const cy = this.crop.y + this.crop.h / 2;
    let w = this.crop.w;
    let h = Math.round(w / ratio);

    if (h > this.frameHeight) {
      h = this.frameHeight;
      w = Math.round(h * ratio);
    }
    if (w > this.frameWidth) {
      w = this.frameWidth;
      h = Math.round(w / ratio);
    }

    const x = Math.round(cx - w / 2);
    const y = Math.round(cy - h / 2);
    this.setCrop({ x, y, w, h }, { notify: true });
  }

  setCrop(next, { notify = false, aspectOverride } = {}) {
    if (this.frameWidth < 2 || this.frameHeight < 2) return;
    const ratio = aspectOverride !== undefined ? aspectOverride : this.aspectRatio;
    const clamped = this._clampCrop(next, ratio);
    this.crop = clamped;
    this._render();
    if (notify) {
      this.onChange({ ...clamped });
    }
  }

  _clampCrop(raw, ratio = this.aspectRatio) {
    const minW = Math.min(MIN_SIZE, this.frameWidth);
    const minH = Math.min(MIN_SIZE, this.frameHeight);

    let x = Math.round(Number(raw.x) || 0);
    let y = Math.round(Number(raw.y) || 0);
    let w = Math.round(Number(raw.w) || minW);
    let h = Math.round(Number(raw.h) || minH);

    w = Math.max(minW, Math.min(w, this.frameWidth));
    h = Math.max(minH, Math.min(h, this.frameHeight));

    if (ratio) {
      const targetW = Math.round(h * ratio);
      const targetH = Math.round(w / ratio);
      if (targetH <= this.frameHeight && Math.abs(targetH - h) <= Math.abs(targetW - w)) {
        h = Math.max(minH, targetH);
      } else {
        w = Math.max(minW, Math.min(targetW, this.frameWidth));
        h = Math.max(minH, Math.min(Math.round(w / ratio), this.frameHeight));
      }
    }

    if (this.evenSnap) {
      w = Math.min(snapEven(w, 2), (this.frameWidth & ~1) || 2);
      h = Math.min(snapEven(h, 2), (this.frameHeight & ~1) || 2);
    }

    x = Math.max(0, Math.min(x, this.frameWidth - w));
    y = Math.max(0, Math.min(y, this.frameHeight - h));

    return { x, y, w, h };
  }

  _render() {
    const { x, y, w, h } = this.crop;

    for (const el of [this.box, this.maskHole]) {
      el.setAttribute('x', x);
      el.setAttribute('y', y);
      el.setAttribute('width', w);
      el.setAttribute('height', h);
    }

    const lines = this.thirdsGrid.querySelectorAll('line');
    if (lines.length === 4) {
      const [v1, v2, h1, h2] = lines;
      v1.setAttribute('x1', x + w / 3);
      v1.setAttribute('x2', x + w / 3);
      v1.setAttribute('y1', y);
      v1.setAttribute('y2', y + h);

      v2.setAttribute('x1', x + (2 * w) / 3);
      v2.setAttribute('x2', x + (2 * w) / 3);
      v2.setAttribute('y1', y);
      v2.setAttribute('y2', y + h);

      h1.setAttribute('x1', x);
      h1.setAttribute('x2', x + w);
      h1.setAttribute('y1', y + h / 3);
      h1.setAttribute('y2', y + h / 3);

      h2.setAttribute('x1', x);
      h2.setAttribute('x2', x + w);
      h2.setAttribute('y1', y + (2 * h) / 3);
      h2.setAttribute('y2', y + (2 * h) / 3);
    }

    const rect = this.svg.getBoundingClientRect();
    const scaleX = rect.width > 0 ? this.frameWidth / rect.width : 1;
    const handleSize = Math.max(8 * scaleX, 6);
    const half = handleSize / 2;

    const coords = {
      nw: [x - half, y - half],
      n: [x + w / 2 - half, y - half],
      ne: [x + w - half, y - half],
      e: [x + w - half, y + h / 2 - half],
      se: [x + w - half, y + h - half],
      s: [x + w / 2 - half, y + h - half],
      sw: [x - half, y + h - half],
      w: [x - half, y + h / 2 - half],
    };

    for (const handle of this.handlesGroup.querySelectorAll('.handle')) {
      const key = handle.dataset.handle;
      const [hx, hy] = coords[key];
      handle.setAttribute('x', hx);
      handle.setAttribute('y', hy);
      handle.setAttribute('width', handleSize);
      handle.setAttribute('height', handleSize);
    }

    let badge = `${w} × ${h} @ (${x}, ${y})`;
    if (this.dragState) {
      const tags = [];
      if (this.modifiers.shift) {
        tags.push(this.dragState.mode === 'move' ? 'Axis' : '1:1');
      }
      if (this.modifiers.alt && this.dragState.mode !== 'move') {
        tags.push('Center');
      }
      if (tags.length) {
        badge += ` • ${tags.join(' + ')}`;
      }
    }
    this.pill.textContent = badge;
  }

  renderHandles() {
    if (this.frameWidth > 0) {
      this._render();
    }
  }

  _clientToSource(clientX, clientY) {
    const rect = this.svg.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return { px: 0, py: 0 };
    const px = ((clientX - rect.left) / rect.width) * this.frameWidth;
    const py = ((clientY - rect.top) / rect.height) * this.frameHeight;
    return {
      px: Math.max(0, Math.min(this.frameWidth, px)),
      py: Math.max(0, Math.min(this.frameHeight, py)),
    };
  }

  _bindEvents() {
    this.svg.addEventListener('pointerdown', (event) => {
      if (event.button !== 0 || this.frameWidth < 2) return;
      const point = this._clientToSource(event.clientX, event.clientY);
      const handleEl = event.target.closest('.handle');

      this.modifiers = { shift: event.shiftKey, alt: event.altKey };
      this.lastPointerPoint = point;

      if (handleEl) {
        this.dragState = {
          mode: 'resize',
          handle: handleEl.dataset.handle,
          startPoint: point,
          startCrop: { ...this.crop },
        };
      } else if (event.target === this.box) {
        this.dragState = {
          mode: 'move',
          startPoint: point,
          startCrop: { ...this.crop },
        };
      } else {
        this.dragState = {
          mode: 'draw',
          startPoint: point,
        };
      }

      this.svg.setPointerCapture(event.pointerId);
      event.preventDefault();
    });

    this.svg.addEventListener('pointermove', (event) => {
      if (!this.dragState || !this.svg.hasPointerCapture(event.pointerId)) return;
      const point = this._clientToSource(event.clientX, event.clientY);
      this.modifiers = { shift: event.shiftKey, alt: event.altKey };
      this.lastPointerPoint = point;
      this._applyPointerDrag(point);
    });

    const syncModifiersMidDrag = (event) => {
      if (!this.dragState || !this.lastPointerPoint) return;
      if (event.key !== 'Shift' && event.key !== 'Alt') return;
      const nextMods = { shift: event.shiftKey, alt: event.altKey };
      if (
        nextMods.shift === this.modifiers.shift &&
        nextMods.alt === this.modifiers.alt
      ) {
        return;
      }
      this.modifiers = nextMods;
      this._applyPointerDrag(this.lastPointerPoint);
    };

    window.addEventListener('keydown', syncModifiersMidDrag);
    window.addEventListener('keyup', syncModifiersMidDrag);

    const endDrag = () => {
      if (!this.dragState) return;
      this.dragState = null;
      this.lastPointerPoint = null;
      this.modifiers = { shift: false, alt: false };
      this._render();
      this.onAnnounce?.(`Crop updated to ${this.crop.w} by ${this.crop.h} pixels`);
    };

    this.svg.addEventListener('lostpointercapture', endDrag);
    this.svg.addEventListener('pointerup', endDrag);

    this.box.addEventListener('keydown', (event) => {
      const step = event.shiftKey ? 10 : (this.evenSnap ? 2 : 1);
      let dx = 0;
      let dy = 0;
      if (event.key === 'ArrowLeft') dx = -step;
      else if (event.key === 'ArrowRight') dx = step;
      else if (event.key === 'ArrowUp') dy = -step;
      else if (event.key === 'ArrowDown') dy = step;
      else return;

      event.preventDefault();
      this.setCrop(
        {
          x: this.crop.x + dx,
          y: this.crop.y + dy,
          w: this.crop.w,
          h: this.crop.h,
        },
        { notify: true },
      );
    });
  }

  _fitRatioInBounds(w, h, ratio, maxW, maxH, minW, minH) {
    if (!ratio) {
      return {
        w: Math.max(minW, Math.min(w, maxW)),
        h: Math.max(minH, Math.min(h, maxH)),
      };
    }

    let nextW = Math.max(minW, w);
    let nextH = nextW / ratio;
    if (h / ratio > 0 && h * ratio > nextW) {
      nextW = h * ratio;
      nextH = h;
    }

    if (nextW > maxW) {
      nextW = maxW;
      nextH = nextW / ratio;
    }
    if (nextH > maxH) {
      nextH = maxH;
      nextW = nextH * ratio;
    }
    return { w: Math.max(minW, nextW), h: Math.max(minH, nextH) };
  }

  _applyPointerDrag(point) {
    const state = this.dragState;
    const { shift, alt } = this.modifiers;
    const activeRatio = shift ? 1 : this.aspectRatio;

    if (state.mode === 'move') {
      let dx = point.px - state.startPoint.px;
      let dy = point.py - state.startPoint.py;
      if (shift) {
        if (Math.abs(dx) >= Math.abs(dy)) dy = 0;
        else dx = 0;
      }
      this.setCrop(
        {
          x: state.startCrop.x + dx,
          y: state.startCrop.y + dy,
          w: state.startCrop.w,
          h: state.startCrop.h,
        },
        { notify: true },
      );
      return;
    }

    if (state.mode === 'draw') {
      if (alt) {
        // Option/Alt: draw symmetrically from startPoint as center
        const cx = state.startPoint.px;
        const cy = state.startPoint.py;
        const maxHalfW = Math.max(MIN_SIZE / 2, Math.min(cx, this.frameWidth - cx));
        const maxHalfH = Math.max(MIN_SIZE / 2, Math.min(cy, this.frameHeight - cy));
        const rawW = Math.max(MIN_SIZE, Math.abs(point.px - cx) * 2);
        const rawH = Math.max(MIN_SIZE, Math.abs(point.py - cy) * 2);
        const fitted = this._fitRatioInBounds(
          rawW,
          rawH,
          activeRatio,
          maxHalfW * 2,
          maxHalfH * 2,
          MIN_SIZE,
          MIN_SIZE,
        );
        this.setCrop(
          {
            x: cx - fitted.w / 2,
            y: cy - fitted.h / 2,
            w: fitted.w,
            h: fitted.h,
          },
          { notify: true, aspectOverride: activeRatio },
        );
        return;
      }

      const dx = point.px - state.startPoint.px;
      const dy = point.py - state.startPoint.py;
      const rightDir = dx >= 0 ? 1 : -1;
      const downDir = dy >= 0 ? 1 : -1;
      const maxW = rightDir > 0 ? this.frameWidth - state.startPoint.px : state.startPoint.px;
      const maxH = downDir > 0 ? this.frameHeight - state.startPoint.py : state.startPoint.py;
      const fitted = this._fitRatioInBounds(
        Math.abs(dx),
        Math.abs(dy),
        activeRatio,
        Math.max(MIN_SIZE, maxW),
        Math.max(MIN_SIZE, maxH),
        MIN_SIZE,
        MIN_SIZE,
      );

      const x = rightDir > 0 ? state.startPoint.px : state.startPoint.px - fitted.w;
      const y = downDir > 0 ? state.startPoint.py : state.startPoint.py - fitted.h;
      this.setCrop(
        { x, y, w: fitted.w, h: fitted.h },
        { notify: true, aspectOverride: activeRatio },
      );
      return;
    }

    // Resize mode
    const s = state.startCrop;
    const handle = state.handle;

    if (alt) {
      // Option/Alt: resize symmetrically around startCrop center
      const cx = s.x + s.w / 2;
      const cy = s.y + s.h / 2;
      const maxW = Math.max(MIN_SIZE, Math.min(cx, this.frameWidth - cx) * 2);
      const maxH = Math.max(MIN_SIZE, Math.min(cy, this.frameHeight - cy) * 2);

      let rawW = s.w;
      let rawH = s.h;
      if (handle.includes('w') || handle.includes('e')) {
        rawW = Math.max(MIN_SIZE, Math.abs(point.px - cx) * 2);
      }
      if (handle.includes('n') || handle.includes('s')) {
        rawH = Math.max(MIN_SIZE, Math.abs(point.py - cy) * 2);
      }

      if (activeRatio) {
        if (handle === 'n' || handle === 's') rawW = rawH * activeRatio;
        else if (handle === 'e' || handle === 'w') rawH = rawW / activeRatio;
      }

      const fitted = this._fitRatioInBounds(
        rawW,
        rawH,
        activeRatio,
        maxW,
        maxH,
        MIN_SIZE,
        MIN_SIZE,
      );
      this.setCrop(
        {
          x: cx - fitted.w / 2,
          y: cy - fitted.h / 2,
          w: fitted.w,
          h: fitted.h,
        },
        { notify: true, aspectOverride: activeRatio },
      );
      return;
    }

    // Standard edge/corner-anchored resize
    let left = s.x;
    let top = s.y;
    let right = s.x + s.w;
    let bottom = s.y + s.h;

    if (handle.includes('w')) left = Math.min(point.px, right - MIN_SIZE);
    if (handle.includes('e')) right = Math.max(point.px, left + MIN_SIZE);
    if (handle.includes('n')) top = Math.min(point.py, bottom - MIN_SIZE);
    if (handle.includes('s')) bottom = Math.max(point.py, top + MIN_SIZE);

    let w = right - left;
    let h = bottom - top;

    if (activeRatio) {
      if (handle === 'n' || handle === 's') {
        w = h * activeRatio;
      } else if (handle === 'e' || handle === 'w') {
        h = w / activeRatio;
      } else {
        const sizeW = Math.max(w, h * activeRatio);
        w = sizeW;
        h = sizeW / activeRatio;
      }

      const maxW = handle.includes('w') ? right : this.frameWidth - left;
      const maxH = handle.includes('n') ? bottom : this.frameHeight - top;
      const fitted = this._fitRatioInBounds(
        w,
        h,
        activeRatio,
        Math.max(MIN_SIZE, maxW),
        Math.max(MIN_SIZE, maxH),
        MIN_SIZE,
        MIN_SIZE,
      );
      w = fitted.w;
      h = fitted.h;

      if (handle.includes('w')) left = right - w;
      if (handle.includes('n')) top = bottom - h;
    }

    this.setCrop(
      { x: left, y: top, w, h },
      { notify: true, aspectOverride: activeRatio },
    );
  }
}
