import { DEFAULT_MAP_STYLE, isMapStyleUrl, normalizeMapStyleUrl } from '../map/map-style';

export function wireMapStyle(
  getUrl: () => string,
  setUrl: (url: string) => void,
  onApply: (url: string, done: (error?: string) => void) => void,
  els: {
    input: HTMLInputElement;
    apply: HTMLButtonElement;
    reset: HTMLButtonElement;
    status: HTMLElement;
  },
): { syncInput: () => void } {
  const setStatus = (msg: string, isError = false) => {
    els.status.textContent = msg;
    els.status.style.color = isError ? '#f87171' : '';
  };

  const syncInput = () => {
    els.input.value = getUrl();
  };

  syncInput();

  els.apply.addEventListener('click', () => {
    const normalized = normalizeMapStyleUrl(els.input.value);
    if (!normalized) {
      setStatus('Paste a mapbox:// or api.mapbox.com style URL', true);
      return;
    }
    els.input.value = normalized;
    els.apply.disabled = true;
    setStatus('Loading style…');
    onApply(normalized, (error) => {
      els.apply.disabled = false;
      if (error) {
        setStatus(error, true);
        return;
      }
      setUrl(normalized);
      setStatus('Style applied');
    });
  });

  els.reset.addEventListener('click', () => {
    els.apply.disabled = true;
    setStatus('Loading style…');
    onApply(DEFAULT_MAP_STYLE, (error) => {
      els.apply.disabled = false;
      if (error) {
        setStatus(error, true);
        return;
      }
      setUrl(DEFAULT_MAP_STYLE);
      els.input.value = DEFAULT_MAP_STYLE;
      setStatus('Reset to default style');
    });
  });

  return { syncInput };
}

export function validateMapStyleInput(value: string): string | null {
  if (!value.trim()) return null;
  return isMapStyleUrl(value) ? normalizeMapStyleUrl(value) : null;
}
