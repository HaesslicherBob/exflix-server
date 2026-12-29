// Symbole als Inline-SVG (24er-Raster, Linien in Schriftfarbe). In der TV-App: gleiche Namen als Vektorgrafik.
const PATHS = {
  home: '<path d="M4 11l8-7 8 7v9h-5.5v-6h-5v6H4z"/>',
  film: '<rect x="3" y="4.5" width="18" height="15" rx="2"/><path d="M8 4.5v15M16 4.5v15M3 9.5h5M3 14.5h5M16 9.5h5M16 14.5h5"/>',
  tv: '<rect x="3" y="7" width="18" height="12.5" rx="2"/><path d="M8 3l4 4 4-4"/>',
  live: '<rect x="3" y="7" width="18" height="12.5" rx="2"/><path fill="currentColor" d="M10 11.5l4.5 2.5-4.5 2.5z"/>',
  heart: '<path d="M12 20s-8-5-8-10.8A4.4 4.4 0 0 1 12 7a4.4 4.4 0 0 1 8 2.2C20 15 12 20 12 20z"/>',
  heartFull: '<path fill="currentColor" d="M12 20s-8-5-8-10.8A4.4 4.4 0 0 1 12 7a4.4 4.4 0 0 1 8 2.2C20 15 12 20 12 20z"/>',
  bookmark: '<path d="M7 4h10v16l-5-3.8L7 20z"/>',
  bookmarkFull: '<path fill="currentColor" d="M7 4h10v16l-5-3.8L7 20z"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/>',
  dice: '<rect x="4" y="4" width="16" height="16" rx="3"/><path fill="currentColor" stroke="none" d="M8.5 8.5h.1v.1h-.1zM15.5 8.5h.1v.1h-.1zM12 12h.1v.1H12zM8.5 15.5h.1v.1h-.1zM15.5 15.5h.1v.1h-.1z"/><path d="M8.5 8.5h.01M15.5 8.5h.01M12 12h.01M8.5 15.5h.01M15.5 15.5h.01" stroke-width="2.4" stroke-linecap="round"/>',
  send: '<path d="M4 12l16-7-6 15-2.5-6z"/><path d="M11.5 14L20 5"/>',
  gift: '<rect x="4" y="9" width="16" height="11" rx="1.5"/><path d="M3 9h18M12 9v11M12 9c-3 0-4.5-1-4.5-2.5S9 4 10.5 5 12 9 12 9zM12 9c3 0 4.5-1 4.5-2.5S15 4 13.5 5 12 9 12 9z"/>',
  search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5L21 21"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 20.5c.8-4 4-6 8-6s7.2 2 8 6"/>',
  trailer: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M10 9.5v5l4.5-2.5z"/>',
  play: '<path fill="currentColor" d="M7 4.5v15l12.5-7.5z"/>',
  pause: '<path fill="currentColor" stroke="none" d="M6 4.5h4v15H6zM14 4.5h4v15h-4z"/>',
  next: '<path fill="currentColor" d="M5 5v14l10.5-7z"/><path d="M19 5v14"/>',
  download: '<path d="M12 4v11"/><path d="M7 11l5 5 5-5"/><path d="M5 20h14"/>',
  restart: '<path d="M4.5 4v5h5"/><path d="M5 9a8 8 0 1 1-1 4.5"/>',
  forward: '<path d="M19.5 3v5h-5"/><path d="M19 8a8.3 8.3 0 1 0 1.3 4.5"/><text x="12" y="15.6">10</text>',
  rewind: '<path d="M4.5 3v5h5"/><path d="M5 8a8.3 8.3 0 1 1-1.3 4.5"/><text x="12" y="15.6">10</text>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5.5M12 7.5v.1"/>',
  check: '<circle cx="12" cy="12" r="9"/><path d="M8 12.3l2.8 2.8L16 9.5"/>',
  checkFull: '<circle cx="12" cy="12" r="9" fill="currentColor"/><path class="cut" d="M8 12.3l2.8 2.8L16 9.5"/>',
  back: '<path d="M15 5l-7 7 7 7"/>',
  close: '<path d="M6 6l12 12M18 6L6 18"/>',
  grid: '<rect x="4" y="4" width="6.5" height="6.5" rx="1"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1"/><rect x="4" y="13.5" width="6.5" height="6.5" rx="1"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1"/>',
  sort: '<path d="M8 4.5v15M8 19.5l-3.5-3.5M8 19.5l3.5-3.5M16 19.5v-15M16 4.5L12.5 8M16 4.5L19.5 8"/>',
  filter: '<path d="M4 5h16l-6.2 7.5V19l-3.6-2v-4.5z"/>',
  sliders: '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
  tracks: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M6.5 11.5h4M13 11.5h4.5M6.5 15h7M16 15h1.5"/>',
  versions: '<path d="M12 4l8.5 4.5L12 13 3.5 8.5z"/><path d="M3.5 12.5L12 17l8.5-4.5M3.5 16.2l8.5 4.5 8.5-4.5"/>',
  palette: '<path d="M12 4a8 8 0 1 0 0 16c1.4 0 2-.8 2-1.7 0-1.3-1-1.5-1-2.6 0-1 .8-1.7 1.8-1.7H17a3 3 0 0 0 3-3C20 6.9 16.4 4 12 4z"/><path d="M8 11h.01M11 8h.01M15 9h.01" stroke-width="2.4"/>',
  more: '<path d="M5 12h.01M12 12h.01M19 12h.01" stroke-width="3.2"/>',
  full: '<path d="M9 4H4v5M15 4h5v5M9 20H4v-5M15 20h5v-5"/>',
  window: '<path d="M4 9h5V4M20 9h-5V4M4 15h5v5M20 15h-5v5"/>',
};

export function icon(name) {
  const box = document.createElement("template");
  box.innerHTML = `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">${PATHS[name]}</svg>`;
  return box.content.firstChild;
}
