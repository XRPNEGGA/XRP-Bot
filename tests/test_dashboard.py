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
