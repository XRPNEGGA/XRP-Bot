import re
import shutil
import subprocess
import unittest
from pathlib import Path

class DashboardTests(unittest.TestCase):
    def test_script_syntax(self):
        html=Path("mobile_frontend/index.html").read_text()
        script=re.search(r"<script>(.*?)</script>",html,re.S).group(1)
        self.assertIsNotNone(shutil.which("node"),"Node required for dashboard syntax verification")
        subprocess.run(["node","--check"],input=script,text=True,check=True)
    def test_interface_contract(self):
        html=Path("mobile_frontend/index.html").read_text()
        for name in ("balance","activate","status","pnl","wins","trades","position","entry","bid","target","activity","history"):
            self.assertEqual(html.count('id="'+name+'"'),1)
        self.assertIn("streamlit:setComponentValue",html)
        self.assertIn("renderPaper(e.data.args.paper)",html)
        self.assertNotIn("PAPER_SERVICE_TOKEN",html)
        self.assertIn("document.getElementById('activate').disabled=realView||!connected||pending",html)

    def test_paper_pnl_renders_signed_values_and_unavailable_open_mark(self):
        html = Path("mobile_frontend/index.html").read_text()
        self.assertLess(html.index('id="chart"'), html.index('id="marketQuote"'))
        self.assertLess(html.index('Current Trade (Live)'), html.index('id="chartPnl"'))
        self.assertLess(html.index('id="chartPnl"'), html.index('Trade Activity (Live)'))
        script = html[html.index("function renderPaper("):html.index("const set=")]
        harness = """
const assert = require('node:assert/strict');
const fields = {};
const set = (name, value) => fields[name] = value;
const document = { getElementById: () => ({}), querySelectorAll: () => [] };
let connected, pending, active, values, spent;
const updateContract = () => {};
const renderAccountMode = () => {};
const position = { ticker: 'A', side: 'YES', quantity: 1, cost: 51, entry_fee: 1 };
renderPaper({ cash: 9949, position, realized_pnl: -25, unrealized_pnl: 50, position_bid: 75 });
assert.equal(fields.chartPnl, '+$0.25');
assert.equal(fields.realizedPnl, '−$0.25');
assert.equal(fields.unrealizedPnl, '+$0.50');
renderPaper({ cash: 9949, position, realized_pnl: -25, unrealized_pnl: null });
assert.equal(fields.chartPnl, '—');
assert.equal(fields.unrealizedPnl, '—');
renderPaper({ cash: 9975, realized_pnl: -25 });
assert.equal(fields.chartPnl, '−$0.25');
renderPaper(null);
assert.equal(fields.chartPnl, '—');
"""
        subprocess.run(["node"], input=script + harness, text=True, check=True)

    def test_binance_chart_rejects_stale_candles(self):
        html = Path("mobile_frontend/index.html").read_text()
        script = html[html.index("function binanceCloses("):html.index("async function refresh(")]
        harness = """
const assert = require('node:assert/strict');
const candles = [[0, 0, 0, 0, '1.25'], [60000, 0, 0, 0, '1.26']];
assert.deepEqual(binanceCloses(candles, 61000), [1.25, 1.26]);
assert.throws(() => binanceCloses(candles, 120000), /stale/);
assert.throws(() => binanceCloses(candles, 59999), /stale/);
"""
        subprocess.run(["node"], input=script + harness, text=True, check=True)

    def test_five_pages_keep_modes_and_paper_performance(self):
        html = Path("mobile_frontend/index.html").read_text()
        sections = dict(re.findall(r'<section class="screen" id="([^"]+)"[^>]*>(.*?)</section>', html, re.S))
        self.assertEqual(set(sections), {"Control", "Performance", "Markets", "Modes", "Balance"})
        self.assertIn("<h1>Control</h1>", sections["Control"])
        self.assertIn("Demo Mode", sections["Modes"])
        self.assertIn("Real-money trading is disabled", sections["Modes"])
        self.assertNotIn('id="newSession"', sections["Control"])
        self.assertIn("Session Budget Used", sections["Control"])
        self.assertIn('id="logout"', sections["Modes"])
        self.assertIn("<h1>Performance</h1>", sections["Performance"])
        self.assertIn('id="chartPnl"', sections["Performance"])
        self.assertIn('id="history"', sections["Performance"])
        self.assertIn("<h1>Markets <small>(View Only)</small></h1>", sections["Markets"])
        self.assertIn('id="price"', sections["Markets"])
        self.assertIn('id="marketQuote"', sections["Markets"])

    def test_watch_live_uses_only_the_matching_fresh_contract_quotes(self):
        html = Path("mobile_frontend/index.html").read_text()
        script = html[html.index("function contractQuote"):html.index("function renderContract")]
        harness = """
const assert = require('node:assert/strict');
const now = Date.parse('2026-12-09T17:10:00Z');
const market = {ticker:'A', open_time:'2026-12-09T17:00:00Z', close_time:'2026-12-09T17:15:00Z',
                yes_bid_dollars:'.52', yes_ask_dollars:'.55', no_bid:45, no_ask:48};
const feed = {fetched_at:now, markets:[market]};
const trade = {ticker:'A', side:'NO'};
assert.deepEqual(contractQuote(feed,trade,now),{time:now,bid:45,ask:48});
assert.deepEqual(contractQuote(feed,{...trade,side:'YES'},now),{time:now,bid:52,ask:55});
assert.equal(contractQuote(feed,{...trade,ticker:'B'},now),null);
assert.equal(contractQuote(feed,trade,now+15001),null);
assert.equal(contractQuote(feed,trade,now-1),null);
assert.equal(contractQuote({fetched_at:now+300000,markets:[market]},trade,now+300000),null);
"""
        subprocess.run(["node"], input=script + harness, text=True, check=True)
        self.assertIn('id="watchLive" type="button" hidden', html)
        self.assertIn('id="contractView" hidden', html)

    def test_market_stream_stays_connected_across_tabs(self):
        html = Path("mobile_frontend/index.html").read_text()
        script = html[html.index("function syncMarketView()"):html.index("function send(type")]
        harness = """
const assert = require('node:assert/strict');
let marketsRequested = null, calls = [], refreshes = 0;
const document = {hidden:false, getElementById:()=>({hidden:true})};
const setLiveVisibility = v=>calls.push(v);
const send = ()=>{};
const refresh = ()=>refreshes++;
syncMarketView();
syncMarketView();
assert.deepEqual(calls,[true]);
document.hidden=true;
syncMarketView();
document.hidden=false;
syncMarketView();
assert.deepEqual(calls,[true,false,true]);
assert.equal(refreshes,3);
"""
        subprocess.run(["node"], input=script+harness, text=True, check=True)

    def test_exchange_trade_parsing(self):
        html = Path("mobile_frontend/index.html").read_text()
        script = html[html.index("function parseExchangeTrades("):html.index("function collectExchangeTrades(")]
        harness = """
const assert=require('node:assert/strict');
const now=Date.parse('2026-12-10T21:00:00Z');
const c={type:'match',product_id:'XRP-USD',price:'2.12345',time:new Date(now).toISOString(),trade_id:1};
assert.equal(parseExchangeTrades('Coinbase',c,now)[0].value,2.12345);
assert.equal(parseExchangeTrades('Coinbase',c,now+13000).length,0);
assert.equal(parseExchangeTrades('Coinbase',{...c,product_id:'BTC-USD'},now).length,0);
const k={channel:'trade',type:'update',data:[{symbol:'XRP/USD',price:2.12346,timestamp:c.time,trade_id:2}]};
assert.equal(parseExchangeTrades('Kraken',k,now)[0].value,2.12346);
assert.equal(parseExchangeTrades('Kraken',{...k,type:'snapshot'},now).length,0);
"""
        subprocess.run(["node"], input=script+harness, text=True, check=True)
