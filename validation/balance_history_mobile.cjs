const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');

const server = http.createServer((req, res) => {
  res.setHeader('Content-Type', 'text/html; charset=utf-8');
  res.end(fs.readFileSync('mobile_frontend/index.html'));
});

server.listen(0, '127.0.0.1', async () => {
  let browser;
  try {
    browser = await chromium.launch({executablePath: '/usr/bin/chromium', args: ['--no-sandbox']});
    const page = await browser.newPage({viewport: {width: 390, height: 844}, isMobile: true, hasTouch: true});
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.addInitScript(() => {
      const trade = (ticker, id) => ({
        ticker, record_id: id, side: 'YES', net: 100, cost: 100, proceeds: 200, exit_fee: 0,
        entry_fee: 1, reason: 'settlement', exit_observed_at: 1700000000 + id,
      });
      let options = {owner: true, cash: 8123, count: 1, active: false, net: 125, percent: 2.5};
      const rows = () => Array.from({length: options.count}, (_, i) => trade('PAPER-' + (i + 1), i + 1)).reverse();
      function emit(reply) {
        const paper = {
          cash: 10000, budget: 500, limit: 500, active: options.active, real_mode_locked: true,
          history: rows(), worker: {phase: options.active ? 'active' : 'standby'},
          portfolio: {cash: 10000, equity: 10000, history_version: [options.count, options.count, 0]},
        };
        const portfolio = {
          status: 'connected', as_of: 1700000000, reported_value: 99999,
          realized_performance: options.net === null ? null : {net_cents: options.net, return_percent: options.percent},
        };
        window.postMessage({type: 'streamlit:render', args: {
          paper, history_reply: reply, can_view_kalshi_balance: options.owner,
          kalshi_balance_cents: options.cash, kalshi_portfolio: portfolio,
        }}, '*');
      }
      window.fixture = changes => { options = {...options, ...changes}; emit(); };
      window.pendingHistory = [];
      window.respond = () => {
        const event = window.pendingHistory.shift();
        emit({id: event.id, result: event.source==='session' ? {report:{session_id:'fixture',total_spent_cents:500}}
          : {rows: event.source === 'real' ? [trade('REAL-TRADE', 1)] : rows(), next: null}});
      };
      window.addEventListener('message', e => {
        if (e.data?.type === 'streamlit:componentReady') emit();
        if (e.data?.type === 'streamlit:setComponentValue' && e.data.value.read === 'history') {
          window.pendingHistory.push(e.data.value);
        }
      });
    });
    await page.goto('http://127.0.0.1:' + server.address().port);
    const click = name => page.getByRole('button', {name, exact: true}).click();
    const text = (selector, expected) => page.waitForFunction(([id, value]) => document.querySelector(id).textContent.includes(value), [selector, expected]);
    async function deliver() {
      await page.waitForFunction(() => window.pendingHistory.length);
      await page.evaluate(() => window.respond());
    }
    const amount=page.locator('#amount');
    await amount.fill('-1234');
    assert.ok(await amount.evaluate(el=>!el.checkValidity()));
    await amount.fill('123450');
    assert.equal(await amount.inputValue(),'1,234.50');
    await amount.fill('');
    await amount.pressSequentially('500');
    assert.equal(await amount.inputValue(),'5.00');
    await click('Balance');
    await deliver();
    await text('#portfolioRows', 'PAPER-1');
    await page.getByText('Filter and sort',{exact:true}).click();
    await page.locator('#exportSessionReport').click();
    const downloading=page.waitForEvent('download');
    await deliver();
    const download=await downloading;
    assert.equal(download.suggestedFilename(),'paper-session.json');
    assert.equal(JSON.parse(fs.readFileSync(await download.path(),'utf8')).total_spent_cents,500);
    await page.evaluate(() => fixture({count: 2, active: true}));
    await page.waitForFunction(() => window.pendingHistory.length);
    await text('#portfolioRows', 'PAPER-1');
    await deliver();
    await text('#portfolioRows', 'PAPER-2');
    await page.evaluate(() => fixture({active: false}));
    await text('#portfolioRows', 'PAPER-1');
    await page.evaluate(() => fixture({active: true}));
    await text('#portfolioRows', 'PAPER-2');
    await page.reload();
    await deliver();
    await text('#portfolioRows', 'PAPER-1');
    await page.evaluate(() => fixture({active: false}));
    await click('Modes');
    await page.locator('#viewReal').click();
    await click('Balance');
    await deliver();
    await text('#portfolioRows', 'REAL-TRADE');
    assert.ok(!(await page.locator('#portfolioRows').textContent()).includes('PAPER-'));
    for (const selector of ['#balance', '#portfolioEquity', '#portfolioCash']) await text(selector, '$81.23');
    for (const [net, percent, dollars, color] of [[125,2.5,'+$1.25','gain'],[-125,-2.5,'−$1.25','loss'],[0,0,'$0.00','muted'],[null,null,'Unavailable','muted']]) {
      await page.evaluate(([net,percent]) => fixture({net,percent}), [net,percent]);
      await text('#portfolioChange', dollars);
      assert.equal(await page.locator('#portfolioChange').getAttribute('class'), color);
    }
    await page.evaluate(() => fixture({owner: false, cash: null}));
    await text('#portfolioEquity', 'Unavailable');
    await page.waitForFunction(() => !document.querySelector('#portfolioRows').textContent.includes('REAL-TRADE'));
    assert.deepEqual(errors, []);
    console.log('PASS mobile balance, paper history refresh/persistence, owner isolation and performance colors');
  } catch (error) {
    console.error(error);
    process.exitCode = 1;
  } finally {
    await browser?.close();
    server.close();
  }
});
