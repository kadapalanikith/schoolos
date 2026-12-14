// The SchoolOS "Day Grid" symbol on a 64-unit grid.
// Three rounded cells (the timetable / the system) + one marigold circle
// (the individual learner, "present"). Mirrors packages/ui/src/components/logo.tsx.
export const C = {
  chalk600: "#1B6A5A",
  chalk700: "#175647",
  chalk800: "#15463B",
  chalk300: "#71BFAD",
  marigold: "#F5A524",
  paper: "#FBFAF7",
  ink900: "#1D1C1A",
  inkDarkText: "#ECEFEA",
  night: "#0E1412",
};

/** Symbol body (no <svg> wrapper) in 64-unit space. */
export function symbolBody({ cell, dot }) {
  return [
    `<rect x="6" y="6" width="24" height="24" rx="7" fill="${cell}"/>`,
    `<rect x="6" y="34" width="24" height="24" rx="7" fill="${cell}"/>`,
    `<rect x="34" y="34" width="24" height="24" rx="7" fill="${cell}"/>`,
    `<circle cx="46" cy="18" r="12.5" fill="${dot}"/>`,
  ].join("");
}

/**
 * App icon on a `size` square. `glyphScale` = fraction of the canvas the 64-unit
 * symbol spans. iOS: full-bleed background (system applies the mask).
 */
export function appIconSvg({
  size = 1024,
  bg = C.chalk700,
  cell = C.paper,
  dot = C.marigold,
  glyphScale = 0.58,
  rounded = false,
  transparent = false,
}) {
  const g = size * glyphScale;
  const off = (size - g) / 2;
  const s = g / 64;
  const back = transparent
    ? ""
    : rounded
      ? `<rect width="${size}" height="${size}" rx="${size * 0.225}" fill="${bg}"/>`
      : `<rect width="${size}" height="${size}" fill="${bg}"/>`;
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${size}" height="${size}" viewBox="0 0 ${size} ${size}">${back}<g transform="translate(${off} ${off}) scale(${s})">${symbolBody({ cell, dot })}</g></svg>`;
}
