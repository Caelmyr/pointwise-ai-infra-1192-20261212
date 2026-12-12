"""Run the standalone executable regression (real CLI processes + HTTP)."""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "regression_delivery.py"


class TestExecutableRegressionScript(unittest.TestCase):
    def test_regression_script_passes(self):
        completed = subprocess.run(
            [sys.executable, str(SCRIPT)], cwd=str(ROOT),
            capture_output=True, text=True, timeout=300)
        if completed.returncode != 0:
            self.fail(
                f"regression script failed rc={completed.returncode}\n"
                f"STDOUT:\n{completed.stdout[-4000:]}\nSTDERR:\n{completed.stderr[-4000:]}")
        self.assertIn("全部回归检查通过", completed.stdout)


if __name__ == "__main__":
    unittest.main()
