const { chromium } = require('playwright');
(async () => { const b = await chromium.launch(); const p = await b.newPage({ viewport: { width: 1600, height: 900 }, deviceScaleFactor: 2 });
  await p.goto('file://' + __dirname + '/architecture.html'); await p.waitForTimeout(300);
  await p.screenshot({ path: process.argv[2] || '../../docs/img/architecture.png' }); await b.close(); })();
