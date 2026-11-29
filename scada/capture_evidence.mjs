import { createServer } from 'node:http';
import { readFile, readdir } from 'node:fs/promises';
import { resolve } from 'node:path';
import puppeteer from 'puppeteer';

const source = resolve('dist');
const archive = JSON.parse(await readFile(resolve(source, 'experiment-archive.json'), 'utf8'));
const known = new Map([
  ['/historian', ['index.html', 'text/html']],
  ['/experiment-archive.json', ['experiment-archive.json', 'application/json']],
]);
for (const name of await readdir(resolve(source, 'assets'))) {
  known.set('/assets/' + name, ['assets/' + name, name.endsWith('.css') ? 'text/css' : 'text/javascript']);
}
const server = createServer(async (req, res) => {
  const match = known.get(new URL(req.url, 'http://localhost').pathname);
  if (!match) { res.writeHead(404).end(); return; }
  res.writeHead(200, { 'Content-Type': match[1] });
  res.end(await readFile(resolve(source, match[0])));
});
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
let browser;
try {
  browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    headless: true,
  });
  const page = await browser.newPage();
  await page.setViewport({ width: 1380, height: 810, deviceScaleFactor: 1.5 });
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(`http://127.0.0.1:${server.address().port}/historian`, { waitUntil: 'networkidle0' });
  await page.waitForSelector('#experiment-case');
  const figures = process.argv[2];
  const actual = await page.$eval('#experiment-case', select => select.options.length);
  if (actual !== 128) throw new Error(`Expected 128 selector options, saw ${actual}`);
  for (const [name, key] of [
    ['gradual_up', 'PCW01-01/stationary'],
    ['gradual_down', 'PCW01-02/stationary'],
    ['abrupt_up', 'PCW01-03/stationary'],
    ['abrupt_down', 'PCW01-04/stationary'],
    ['stationary', 'PCW02-01/stationary'],
    ['cyclic', 'PCW01-01/cyclic'],
    ['step_load', 'PCW01-02/step_load'],
    ['slow_load', 'PCW01-01/slow_load'],
    ['no_warning', (() => {
      const miss = archive.experiments.find(c => c.kind === 'gradual' && c.crossing !== null
        && !c.rows.some(r => r.minute >= 0 && r.minute < c.crossing
          && r.direction === c.expected && r.forecast !== null));
      return `${miss.id}/${miss.profile}`;
    })()],
  ]) {
    const item = archive.experiments.find(r => `${r.id}/${r.profile}` === key);
    await page.select('#experiment-case', key);
    await page.waitForSelector('.recharts-line-curve');
    const screen = await page.$eval('.scada-workspace', node => node.innerText);
    const outcome = item.crossing === null ? 'First crossing: none' : `First crossing: +${item.crossing} min`;
    const first = item.rows.find(r => r.minute >= 0 && r.minute < (item.crossing ?? item.duration)
      && r.direction === item.expected && r.forecast !== null);
    const forecast = first ? `First matching trend: +${first.minute} min / TTL ${first.forecast.toFixed(2)} min`
      : 'First matching trend: none';
    if (!screen.includes(item.tag) || !screen.includes(outcome) || !screen.includes(forecast)
        || !screen.includes(archive.sha256)) throw new Error(`Evidence check failed for ${key}`);
    await page.screenshot({ path: resolve(figures, `scada-${name}.png`), fullPage: true });
    const chart = await page.$('#experiment-trend-chart');
    if (!chart) throw new Error('Trend chart panel is missing');
    await chart.screenshot({ path: resolve(figures, `trend-${name}.png`) });
    process.stdout.write(`${key} ${item.tag} | ${outcome} | ${forecast}\n`);
  }
  if (errors.length) throw new Error(errors.join('\n'));
} finally {
  await browser?.close();
  server.close();
}
