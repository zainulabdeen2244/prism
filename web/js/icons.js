// Icons: Phosphor (regular) path data rendered as inline SVG, 16px by default.
import { ICON_PATHS } from "./icon-paths.js";

export function iconSvg(name, size = 16) {
  const d = ICON_PATHS[name] || ICON_PATHS.file;
  return `<svg class="icon" width="${size}" height="${size}" viewBox="0 0 256 256" fill="currentColor" aria-hidden="true"><path d="${d}"/></svg>`;
}

/** Replaces every <i data-icon="name"> inside `root` with its SVG. */
export function hydrateIcons(root = document) {
  root.querySelectorAll("i[data-icon]").forEach((el) => {
    el.outerHTML = iconSvg(el.dataset.icon, Number(el.dataset.size) || 16);
  });
}
