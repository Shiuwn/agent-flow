import json
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

import board


class BoardTest(unittest.TestCase):
    def test_read_only(self):
        http, url = board.server()
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(http.server_close)
        self.addCleanup(http.shutdown)
        base, token = url.split("#")
        opener = build_opener(ProxyHandler({}))

        def get(path, method="GET", **headers):
            with opener.open(
                Request(base + path, headers=headers, method=method), timeout=3
            ) as response:
                self.assertEqual(response.headers["Cache-Control"], "no-store")
                return response.read()

        auth = {"Authorization": "Bearer " + token}
        self.assertNotIn(token.encode(), get(""))
        with patch("engine.status", return_value=[]) as query:
            for path, method, headers in [
                ("runs", "GET", {}),
                ("runs", "GET", dict(auth, Host="invalid")),
                ("runs", "POST", auth),
                ("runs/../../config", "GET", auth),
            ]:
                with self.assertRaises(HTTPError):
                    get(path, method, **headers)
            query.assert_not_called()
            self.assertEqual(json.loads(get("runs", **auth)), [])
            get("runs/af-0123456789ab", **auth)
            query.assert_called_with("af-0123456789ab", True)
