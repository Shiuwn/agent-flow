import unittest

import execution as ex


class Gates(unittest.TestCase):
    def setUp(self):
        self.job = {
            "cfg": {
                "steps": [
                    ["pm"],
                    ["architect", "designer"],
                    "plan",
                    ["developer"],
                    ["reviewer", "qa"],
                    "owner",
                ]
            },
            "step": 0,
        }
        self.data = {
            "report": "B01、B02 已确认，无新增待决策事项。\nAC01 交付标准",
            "status": "pass",
            "evidence": ["需求与代码已核对"],
            "unverified": ["实现后再做迁移演练"],
        }

    def test_preapproval_only(self):
        for index, role in [(0, "pm"), (1, "architect"), (1, "designer")]:
            self.job["step"] = index
            with self.subTest(role=role):
                self.assertEqual(ex.validate_result(self.job, role, self.data), self.data)
        for role in (
            "developer",
            "qa",
            "reviewer",
            "acceptance",
            "cost-auditor",
            "performance",
            "researcher",
            "other",
        ):
            with self.subTest(role=role):
                self.assertEqual(
                    ex.validate_result(self.job, role, self.data)["status"], "blocked"
                )
        self.job["step"] = 4
        self.assertEqual(ex.validate_result(self.job, "pm", self.data)["status"], "blocked")
        self.job["cfg"]["steps"] = [["architect"], ["developer"], ["qa", "reviewer"], "owner"]
        self.job["step"] = 0
        self.assertEqual(
            ex.validate_result(self.job, "architect", self.data)["status"], "blocked"
        )

    def test_do_not_override_blockers(self):
        for status in ("blocked", "rework"):
            result = {**self.data, "status": status}
            self.assertEqual(ex.validate_result(self.job, "pm", result), result)
        for extra in (
            {"evidence": []},
            {"report": "## 待决策\nB01 blocked。定价规则待确认", "unverified": []},
        ):
            self.assertEqual(
                ex.validate_result(self.job, "pm", {**self.data, **extra})["status"],
                "blocked",
            )
