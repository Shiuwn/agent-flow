import unittest
from unittest.mock import patch
import bridge
import tracking


class TrackingTests(unittest.TestCase):
    def test_items(self):
        rows = tracking.extract(
            "## 方案\n- **T01** 保存\n  依赖 T02\nAC01: 验证\nB01 blocked。口径\n正文 AC03"
        )
        self.assertEqual([r["code"] for r in rows], ["T01", "AC01", "B01"])
        self.assertIn("依赖", rows[0]["text"])

    def test_cross_origin_reads_only(self):
        with patch("bridge.engine.status", return_value=[]) as status:
            bridge.invoke("flow_status", {"id": ""}, lease="/example")
            status.assert_called_once_with(origin=None)
        with patch("bridge.engine.status", return_value={"project": "demo"}) as status:
            bridge.invoke("flow_show", {"id": "af-1"}, lease="/example")
            status.assert_called_once_with("af-1", full=True, origin=None)
        with (
            patch("bridge.engine.status", side_effect=ValueError) as status,
            patch("bridge.engine.decide") as mutate,
        ):
            with self.assertRaises(ValueError):
                bridge.invoke(
                    "flow_retry", {"id": "af-1", "message": "retry"}, lease="/example"
                )
            status.assert_called_once_with("af-1", full=False, origin="mc")
            mutate.assert_not_called()

    def test_parallel_and_history(self):
        j = dict(
            cfg=dict(steps=[["pm"], ["reviewer", "qa"], "owner"]),
            attempt=2,
            step=1,
            state="running",
            reports=[dict(role="pm", step=0, attempt=1, status="pass", report="AC01 abc")],
            activity={
                r: dict(step=1, attempt=2, state=s)
                for r, s in [("reviewer", "submitted"), ("qa", "running")]
            },
        )
        result = tracking.project(j)
        self.assertEqual(len(result["items"]), 1)
        self.assertEqual(
            [r["state"] for r in result["pipeline"][1]["members"]], ["submitted", "running"]
        )
        j.update(step=0, state="queued")
        result = tracking.project(j)
        self.assertEqual(result["items"], [])
        self.assertEqual(result["pipeline"][0]["members"][0]["history"], [0])
        self.assertEqual(result["pipeline"][1]["state"], "pending")
