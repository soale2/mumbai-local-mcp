// Render the README board images to PNG with Playwright (Chromium).
// Usage, from assets/src: npm install, npx playwright install chromium, npm run render
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const here = dirname(fileURLToPath(import.meta.url));
const outDir = join(here, "..");

const fonts = [
  ["Bricolage Grotesque", "bricolage-grotesque", [600, 800]],
  ["Caveat", "caveat", [700]],
  ["Inter", "inter", [400, 600, 700]],
];

const boards = ["header", "tools"];

// Embed fonts as base64 so the render needs no network.
function fontFaceCss() {
  return fonts
    .flatMap(([family, pkg, weights]) =>
      weights.map((weight) => {
        const file = join(here, "node_modules", "@fontsource", pkg, "files",
          `${pkg}-latin-${weight}-normal.woff2`);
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
const page = await browser.newPage({ viewport: { width: 1300, height: 900 }, deviceScaleFactor: 2 });

for (const name of boards) {
  await page.setContent(pageHtml(name, styles), { waitUntil: "load" });
  await page.evaluate(() => document.fonts.ready);
  const out = join(outDir, `${name}.png`);
  await page.locator("#board").screenshot({ path: out, omitBackground: true });
  console.log(`wrote ${out}`);
}

await browser.close();
