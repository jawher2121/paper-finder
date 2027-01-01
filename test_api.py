"""Install requirements-api.txt to exercise the optional HTTP interface."""

import io
import json
import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

if not (find_spec("fastapi") and find_spec("httpx")):
    raise unittest.SkipTest("Optional API dependencies are not installed")

import httpx

from api import create_app


class ApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        app = create_app(Path(folder.name) / "library.db")
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        )
        self.addAsyncCleanup(self.client.aclose)

    @patch("papers.urlopen")
    async def test_search_then_read_offline(self, request):
        items = [
            {"DOI": "10.1234/A", "published": {"date-parts": [[2019]]}},
            {"DOI": "10.1234/B", "published": {"date-parts": [[2021]]}},
        ]
        request.return_value = io.BytesIO(json.dumps({"message": {"items": items}}).encode())
        found = await self.client.post("/search", json={"topic": "PCA", "limit": 2})
        self.assertEqual(found.status_code, 200)
        self.assertEqual([p["year"] for p in found.json()["papers"]], [2019, 2021])
        saved = await self.client.get("/papers?since=2021")
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.json()["total_saved"], 2)
        self.assertEqual([p["url"] for p in saved.json()["papers"]], ["https://doi.org/10.1234/b"])
        request.assert_called_once()

    @patch("papers.urlopen")
    async def test_reject_invalid_input(self, request):
        for payload in ({"topic": " "}, {"topic": "trees", "limit": 51}, {"topic": "a", "since": 2020}):
            result = await self.client.post("/search", json=payload)
            self.assertEqual(result.status_code, 422)
        self.assertEqual((await self.client.get("/papers?since=0")).status_code, 422)
        request.assert_not_called()

    @patch("papers.urlopen", side_effect=TimeoutError)
    async def test_crossref_unavailable(self, request):
        result = await self.client.post("/search", json={"topic": "PCA"})
        self.assertEqual(result.status_code, 502)
        saved = await self.client.get("/papers")
        self.assertEqual(saved.json(), {"total_saved": 0, "papers": []})

    async def test_library_home(self):
        home = await self.client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertIn("Search Crossref", home.text)
        self.assertIn("Export page", home.text)

    async def test_docs(self):
        schema = await self.client.get("/openapi.json")
        self.assertEqual(set(schema.json()["paths"]), {"/search", "/papers", "/papers.ris"})
        self.assertEqual((await self.client.get("/docs")).status_code, 200)

    @patch("papers.urlopen")
    async def test_export_matches_filtered_page(self, request):
        items = [{"DOI": f"10.1/{i}", "title": [f"Étude 100% {i}"]} for i in range(3)]
        request.return_value = io.BytesIO(json.dumps({"message": {"items": items}}).encode())
        await self.client.post("/search", json={"topic": "data"})
        params = {"q": "étude 100%", "offset": 1, "limit": 1}
        row = (await self.client.get("/papers", params=params)).json()["papers"][0]
        self.assertEqual(row["doi"], "10.1/1")
        exported = await self.client.get("/papers.ris", params=params)
        self.assertIn("DO  - 10.1/1", exported.text)
        self.assertEqual(exported.text.count("ER  -"), 1)
        self.assertEqual((await self.client.get("/papers?q=_")).json()["papers"], [])
        self.assertEqual((await self.client.get("/papers?offset=-1")).status_code, 422)
        request.assert_called_once()
