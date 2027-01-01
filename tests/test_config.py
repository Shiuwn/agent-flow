import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import flow_config as cfg


class ConfigTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(cfg, "HOME", Path(tmp.name)))

    def test_all_presets(self):
        for path in (cfg.ROOT / "workflows").glob("*.yaml"):
            plan = cfg.compile_flow(path.stem, "demo")
            self.assertEqual(plan["steps"][-1], "owner")
        self.assertIsNone(cfg.compile_flow("research", "other")["write"])
        self.assertIn(
            "RLS", cfg.compile_flow("plan", "demo")["roles"]["reviewer"]["prompt"]
        )

    def test_invalid(self):
        (cfg.HOME / "workflows").mkdir()
        for steps in (
            "[pm, developer, qa, {approval: owner}]",
            "[pm, {parallel: [qa,developer]}, {approval: owner}]",
            "[pm]",
            "[pm, {approval: plan}, {approval: owner}]",
        ):
            (cfg.HOME / "workflows/a.yaml").write_text("steps: " + steps)
            with self.assertRaises(ValueError):
                cfg.compile_flow("a", "demo")
        with self.assertRaises(ValueError):
            cfg.compile_flow("../a", "demo")
