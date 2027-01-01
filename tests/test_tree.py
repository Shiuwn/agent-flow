import unittest
from tracking import project, tree


class GateTests(unittest.TestCase):
    def test_old_run_needs_no_migration(self):
        run = {
            "id": "af-demo",
            "step": 0,
            "cycle": 1,
            "attempt": 2,
            "task": "task",
            "workflow": "plan",
            "state": "blocked",
            "cfg": {
                "steps": [
                    ["pm"],
                    ["architect"],
                    "plan",
                    ["developer"],
                    ["reviewer", "qa"],
                    "owner",
                ]
            },
            "reports": [
                {
                    "role": "pm",
                    "attempt": 2,
                    "step": 0,
                    "report": "AC01 计价\nB01 确认\nT01 查表",
                    "status": "blocked",
                }
            ],
        }
        result = project(run)
        text = tree({**run, **result})
        self.assertIn("B01", text)
        self.assertEqual(result["pipeline"][0]["members"][0]["state"], "blocked")
        self.assertEqual(len(result["items"]), 3)
        self.assertEqual(result["pipeline"][4]["members"][1]["state"], "pending")
