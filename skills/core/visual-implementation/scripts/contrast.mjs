// WCAG relative luminance for two sampled, opaque sRGB colors.
import { realpathSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

function luminance(hex) {
  if (typeof hex !== 'string' || !/^#[\da-f]{6}$/i.test(hex)) {
    throw new Error('Supply a sampled opaque sRGB color in #RRGGBB format.');
  }
  const channels = hex.slice(1).match(/../g).map(pair => {
    const value = Number.parseInt(pair, 16) / 255;
    return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  });
  return channels[0] * 0.2126 + channels[1] * 0.7152 + channels[2] * 0.0722;
}

export function contrast(foreground, background) {
  const first = luminance(foreground);
  const second = luminance(background);
  const ratio = (Math.max(first, second) + 0.05) / (Math.min(first, second) + 0.05);
  return { ratio, meets4_5: ratio >= 4.5, meets3: ratio >= 3 };
}

function isEntryPoint() {
  if (import.meta.main !== undefined) return import.meta.main;
  // On older Node, argv can name the installed directory link while ESM resolves the target.
  if (!process.argv[1]) return false;
  try { return realpathSync(process.argv[1]) === realpathSync(fileURLToPath(import.meta.url)); }
  catch { return false; }
}

function main(args) {
  if (args.length === 1 && ['--help', '-h'].includes(args[0])) {
    console.log(`Usage (from the skill directory):
  node scripts/contrast.mjs "#RRGGBB" "#RRGGBB" [--minimum 3|4.5]
Use two sampled, opaque sRGB colors. Quote both colors.
Exit 0: calculated (or help). Exit 1: invalid input. Exit 2: below the requested minimum.
A valid calculation prints JSON, including when below the minimum.`);
    return;
  }
  const colors = [];
  let minimum;
  for (let i = 0; i < args.length; i += 1) {
    if (args[i] !== '--minimum') {
      colors.push(args[i]);
      continue;
    }
    if (minimum !== undefined || !['3', '4.5'].includes(args[i + 1])) {
      throw new Error('Use --minimum once with 3 or 4.5.');
    }
    minimum = Number(args[++i]);
  }
  if (colors.length !== 2) throw new Error('Expected a foreground and a background color.');
  const result = contrast(...colors);
  console.log(JSON.stringify(result));
  if (minimum !== undefined && result.ratio < minimum) process.exitCode = 2;
}

if (isEntryPoint()) {
  try {
    main(process.argv.slice(2));
  } catch (error) {
    console.error(error.message);
    process.exitCode = 1;
  }
}
