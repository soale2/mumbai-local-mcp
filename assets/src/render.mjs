// Render the README poster images to PNG with Playwright (Chromium).
// Usage, from assets/src: npm install, npx playwright install chromium, npm run render
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
import sharp from "sharp";

const here = dirname(fileURLToPath(import.meta.url));
const outDir = join(here, "..");

// [family, @fontsource package, weight, subsets]
const fonts = [
  ["Anton", "anton", 400, ["latin"]],
  ["Bangers", "bangers", 400, ["latin"]],
  ["Permanent Marker", "permanent-marker", 400, ["latin"]],
  ["Special Elite", "special-elite", 400, ["latin"]],
  ["Noto Sans Devanagari", "noto-sans-devanagari", 800, ["devanagari", "latin"]],
];

const boards = ["header", "tools"];

// Embed fonts as base64 so the render needs no network.
function fontFaceCss() {
  return fonts
    .flatMap(([family, pkg, weight, subsets]) =>
      subsets.map((subset) => {
        const file = join(here, "node_modules", "@fontsource", pkg, "files",
          `${pkg}-${subset}-${weight}-normal.woff2`);
        const data = readFileSync(file).toString("base64");
        return `@font-face { font-family: "${family}"; font-weight: ${weight}; ` +
          `font-style: normal; src: url(data:font/woff2;base64,${data}) format("woff2"); }`;
      }),
    )
    .join("\n");
}

function pageHtml(name, styles) {
  const html = readFileSync(join(here, `${name}.html`), "utf8");
  return html.replace("<!-- STYLES -->", `<style>\n${styles}\n</style>`);
}

const styles = `${fontFaceCss()}\n${readFileSync(join(here, "board.css"), "utf8")}`;
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1300, height: 900 }, deviceScaleFactor: 1.5 });

for (const name of boards) {
  await page.setContent(pageHtml(name, styles), { waitUntil: "load" });
  // Load every face that the page uses, then fail if one did not load.
  const missing = await page.evaluate(async () => {
    await document.fonts.ready;
    const faces = [...document.fonts];
    await Promise.all(faces.map((f) => f.load().catch(() => null)));
    return faces.filter((f) => f.status !== "loaded").map((f) => f.family);
  });
  if (missing.length) throw new Error(`${name}: fonts not loaded: ${missing.join(", ")}`);
  const out = join(outDir, `${name}.png`);
  const png = await page.locator("#board").screenshot();
  // A 256 colour palette keeps the files small enough for a README.
  await sharp(png).png({ palette: true, compressionLevel: 9, effort: 10 }).toFile(out);
  console.log(`wrote ${out}`);
}

await browser.close();
