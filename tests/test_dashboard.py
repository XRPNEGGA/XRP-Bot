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
        self.assertIn("document.getElementById('activate').disabled=!connected",html)

    def test_paper_pnl_renders_signed_values_and_unavailable_open_mark(self):
        html = Path("mobile_frontend/index.html").read_text()
        self.assertLess(html.index('id="chart"'), html.index('id="chartPnl"'))
        script = html[html.index("function renderPaper("):html.index("const set=")]
        harness = """
const assert = require('node:assert/strict');
const fields = {};
const set = (name, value) => fields[name] = value;
const document = { getElementById: () => ({}), querySelectorAll: () => [] };
let connected, pending, active, values, spent;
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

    def test_three_pages_keep_modes_and_paper_performance(self):
        html = Path("mobile_frontend/index.html").read_text()
        sections = dict(re.findall(r'<section class="screen" id="([^"]+)"[^>]*>(.*?)</section>', html, re.S))
        self.assertEqual(set(sections), {"Control", "Performance", "Markets"})
        self.assertIn("<h1>Bot Control</h1>", sections["Control"])
        self.assertIn("Demo Mode", sections["Control"])
        self.assertIn('id="newSession"', sections["Control"])
        self.assertIn("<h1>Live Trading</h1>", sections["Performance"])
        self.assertIn('id="chartPnl"', sections["Performance"])
        self.assertIn('id="history"', sections["Performance"])
        self.assertIn("<h1>Market Comparison</h1>", sections["Markets"])
        self.assertIn('id="comparisonPrice"', sections["Markets"])
        self.assertIn('id="marketQuote"', sections["Markets"])
