import unittest
from importlib.util import find_spec

if not (find_spec("fastapi") and find_spec("httpx")):
    raise unittest.SkipTest("Install the HTTP dependencies")

import httpx
from fastapi import FastAPI

from operations import instrument


class OperationTests(unittest.IsolatedAsyncioTestCase):
    async def test_counts_without_identifiers(self):
        app = FastAPI()
        instrument(app)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://test") as client:
            self.assertEqual((await client.get("/healthz")).json(), {"status": "ok"})
            await client.get("/private-key?subject=private-text")
            report = (await client.get("/metrics")).text
            self.assertIn('status="4xx"} 1', report)
            self.assertIn('status="2xx"} 0', report)
            self.assertNotIn("private", report)
