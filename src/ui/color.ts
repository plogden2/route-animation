/** Build an rgba() string from a #rrggbb picker value and 0–100 opacity. */
export function rgbaFromHexAndOpacity(hex: string, opacityPercent: number): string {
  const h = hex.replace('#', '');
  if (h.length !== 6) return hex;
  const r = parseInt(h.slice(0, 2), 16);
  const g = parseInt(h.slice(2, 4), 16);
  const b = parseInt(h.slice(4, 6), 16);
  const a = Math.round(Math.max(0, Math.min(100, opacityPercent))) / 100;
  return `rgba(${r}, ${g}, ${b}, ${a})`;
}

export interface ColorPickerValues {
  hex: string;
  opacityPercent: number;
}

/** Parse stored CSS color into picker-friendly hex + opacity. */
export function parseColorForPickers(color: string): ColorPickerValues {
  const hex8 = color.match(/^#([0-9a-f]{8})$/i);
  if (hex8) {
    const raw = hex8[1];
    const a = parseInt(raw.slice(6, 8), 16) / 255;
    return {
      hex: `#${raw.slice(0, 6)}`,
      opacityPercent: Math.round(a * 100),
    };
  }

  const rgba = color.match(
    /^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)(?:\s*,\s*([\d.]+))?\s*\)$/i,
  );
  if (rgba) {
    const r = Number(rgba[1]);
    const g = Number(rgba[2]);
    const b = Number(rgba[3]);
    const a = rgba[4] !== undefined ? Number(rgba[4]) : 1;
    return {
      hex: `#${[r, g, b].map((c) => c.toString(16).padStart(2, '0')).join('')}`,
      opacityPercent: Math.round(a * 100),
    };
  }

  const hex = color.startsWith('#') ? color : '#000000';
  return { hex: hex.slice(0, 7), opacityPercent: 100 };
}

import type { AppearanceSettings } from '../types';

export function effectiveHeadColor(appearance: AppearanceSettings): string {
  return appearance.headUseRiddenColor ? appearance.riddenColor : appearance.headColor;
}

/** Opaque variant of a stored color (for head stroke ring). */
export function opaqueColor(color: string): string {
  const { hex } = parseColorForPickers(color);
  return rgbaFromHexAndOpacity(hex, 100);
}

export function updateSwatchPreview(swatch: HTMLElement, rgba: string): void {
  swatch.style.background = `linear-gradient(${rgba}, ${rgba}),
    repeating-conic-gradient(#666 0% 25%, #444 0% 50%) 50% / 10px 10px`;
}

export interface ColorPickerElements {
  swatch: HTMLButtonElement;
  colorInput: HTMLInputElement;
  opacitySlider: HTMLInputElement;
  opacityLabel: HTMLElement;
}

export function applyColorToPickers(els: ColorPickerElements, color: string): void {
  const parsed = parseColorForPickers(color);
  els.colorInput.value = parsed.hex;
  els.opacitySlider.value = String(parsed.opacityPercent);
  els.opacityLabel.textContent = `${parsed.opacityPercent}%`;
  updateSwatchPreview(els.swatch, color);
}

export function wireColorPicker(
  els: ColorPickerElements,
  getColor: () => string,
  setColor: (rgba: string) => void,
  onChange: () => void,
): void {
  const syncFromAppearance = () => {
    const parsed = parseColorForPickers(getColor());
    els.colorInput.value = parsed.hex;
    els.opacitySlider.value = String(parsed.opacityPercent);
    els.opacityLabel.textContent = `${parsed.opacityPercent}%`;
    updateSwatchPreview(els.swatch, getColor());
  };

  const syncToAppearance = () => {
    const rgba = rgbaFromHexAndOpacity(els.colorInput.value, Number(els.opacitySlider.value));
    setColor(rgba);
    els.opacityLabel.textContent = `${els.opacitySlider.value}%`;
    updateSwatchPreview(els.swatch, rgba);
    onChange();
  };

  els.swatch.addEventListener('click', () => {
    els.colorInput.click();
  });

  els.colorInput.addEventListener('input', syncToAppearance);
  els.opacitySlider.addEventListener('input', syncToAppearance);

  syncFromAppearance();
}
