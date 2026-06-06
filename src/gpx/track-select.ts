import type { GpxTrack } from '../types';

export function populateTrackSelect(
  select: HTMLSelectElement,
  section: HTMLElement,
  tracks: GpxTrack[],
  onSelect: (trackId: string) => void,
): string | null {
  select.innerHTML = '';
  if (tracks.length <= 1) {
    section.hidden = true;
    if (tracks.length === 1) {
      onSelect(tracks[0].id);
      return tracks[0].id;
    }
    return null;
  }

  section.hidden = false;
  for (const track of tracks) {
    const opt = document.createElement('option');
    opt.value = track.id;
    opt.textContent = `${track.name} (${track.pointCount} pts)`;
    select.appendChild(opt);
  }

  const initial = tracks[0].id;
  select.value = initial;
  onSelect(initial);
  return initial;
}
