export function prefersReducedMotion(): boolean {
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

export function applyReducedMotionNote(noteEl: HTMLElement): void {
  if (prefersReducedMotion()) {
    noteEl.textContent =
      'Reduced motion: camera automation disabled. Video export uses minimal motion.';
  }
}
