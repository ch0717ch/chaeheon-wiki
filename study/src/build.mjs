// 몰입과 분산 마법서 PDF 빌드
// 사용법: cd study/src && npm i && node build.mjs [--shots <dir>]
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import fs from 'node:fs';

const here = path.dirname(fileURLToPath(import.meta.url));
// 전역 설치된 playwright 도 찾도록 require 사용
const { chromium } = createRequire(import.meta.url)('playwright');
const src = path.join(here, 'grimoire.html');
const out = path.join(here, '..', '몰입과-분산-공부-마법서.pdf');
const shotIdx = process.argv.indexOf('--shots');
const shotDir = shotIdx > -1 ? process.argv[shotIdx + 1] : null;

const browser = await chromium.launch();
const page = await browser.newPage();
await page.goto('file://' + src, { waitUntil: 'networkidle' });
await page.evaluate(() => document.fonts.ready);

// 페이지마다 본문이 넘치는지 검사
const overflow = await page.evaluate(() =>
  [...document.querySelectorAll('.page')].map((p, i) => {
    const c = p.querySelector('.content');
    if (!c) return null;
    const box = c.getBoundingClientRect();
    let bottom = 0;
    c.querySelectorAll('*').forEach((el) => { bottom = Math.max(bottom, el.getBoundingClientRect().bottom); });
    return { page: i + 1, spare_px: Math.round(box.bottom - bottom) };
  }).filter(Boolean));
console.table(overflow);

// 실제로 쓰인 글꼴 확인
const fonts = await page.evaluate(() => [...document.fonts].filter((f) => f.status === 'loaded').map((f) => f.family));
console.log('loaded font faces:', [...new Set(fonts)].join(', '));

if (shotDir) {
  fs.mkdirSync(shotDir, { recursive: true });
  const pages = await page.$$('.page');
  for (let i = 0; i < pages.length; i++) {
    await pages[i].screenshot({ path: path.join(shotDir, `p${String(i + 1).padStart(2, '0')}.png`) });
  }
}

await page.pdf({ path: out, preferCSSPageSize: true, printBackground: true });
await browser.close();
console.log('PDF →', out);
