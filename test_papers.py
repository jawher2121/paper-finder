import io
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from papers import SearchError, library, main, parse_paper, search


class FinderTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)

    def test_empty_library(self):
        self.assertEqual(library(self.db, [], 5), (0, []))

    def test_missing_metadata(self):
        self.assertEqual(parse_paper({"DOI": "10.1234/A", "title": []}),
                         ("10.1234/a", "Untitled", None, "Unknown venue", "unknown"))

    def test_repeat_search_refreshes_one_record(self):
        first = parse_paper({"DOI": "10.1234/A"})
        updated = parse_paper({"DOI": "10.1234/a", "title": ["New title"]})
        library(self.db, [first], 3)
        self.assertEqual(library(self.db, [updated], 3), (1, [updated]))

    def test_saved_limit_does_not_delete_older_results(self):
        old = parse_paper({"DOI": "10.1234/a", "published": {"date-parts": [[2016]]}})
        new = parse_paper({"DOI": "10.1234/b", "published": {"date-parts": [[2021]]}})
        self.assertEqual(library(self.db, [old, new], 1), (2, [new]))
        self.assertEqual(library(self.db, [], 5), (2, [new, old]))

    def test_since_includes_cutoff_and_preserves_library(self):
        old = parse_paper({"DOI": "10.1234/a", "published": {"date-parts": [[2016]]}})
        cutoff = parse_paper({"DOI": "10.1234/b", "published": {"date-parts": [[2020]]}})
        new = parse_paper({"DOI": "10.1234/c", "published": {"date-parts": [[2021]]}})
        unknown = parse_paper({"DOI": "10.1234/d"})
        library(self.db, [old, cutoff, new, unknown], 5)
        self.assertEqual(library(self.db, [], 5, since=2020), (4, [new, cutoff]))
        self.assertEqual(library(self.db, [], 1, since=2020), (4, [new]))
        self.assertEqual(library(self.db, [], 5, since=2022), (4, []))
        self.assertEqual(library(self.db, [], 5), (4, [new, cutoff, old, unknown]))

    def test_cli_since_distinguishes_no_matches_from_empty_library(self):
        with TemporaryDirectory() as folder:
            path = str(Path(folder) / "test.db")
            paper = parse_paper({"DOI": "10.1234/a", "published": {"date-parts": [[2016]]}})
            with closing(sqlite3.connect(path)) as db:
                library(db, [paper], 5)
            argv = ["papers.py", "--saved", "--since", "2020", "--db", path]
            with patch("sys.argv", argv), patch("sys.stdout", new_callable=io.StringIO) as output:
                main()
            self.assertIn("0 shown", output.getvalue())
            self.assertIn("2020", output.getvalue())
            self.assertNotIn("Library empty", output.getvalue())

    @patch("papers.search")
    def test_cli_rejects_invalid_since_before_search(self, search_api):
        for mode, year in [("--saved", "abc"), ("--saved", "10000"), ("robotics", "2020")]:
            with self.subTest(mode=mode, year=year):
                argv = ["papers.py", mode, "--since", year]
                with patch("sys.argv", argv), patch("sys.stderr", new_callable=io.StringIO) as errors:
                    with self.assertRaises(SystemExit) as error:
                        main()
                self.assertEqual(error.exception.code, 2)
                self.assertIn("--since", errors.getvalue())
        search_api.assert_not_called()

    @patch("papers.urlopen")
    def test_topic_encoding_and_response(self, open_url):
        open_url.return_value = io.BytesIO(b'{"message":{"items":[{},{"DOI":"10.1234/x"}]}}')
        rows = search("PCA & UMAP", 2)
        params = parse_qs(urlsplit(open_url.call_args.args[0].full_url).query)
        self.assertEqual(params["query.title"], ["PCA & UMAP"])
        self.assertEqual(params["rows"], ["2"])
        self.assertEqual([row[0] for row in rows], ["10.1234/x"])

    @patch("papers.urlopen")
    def test_duplicate_and_incomplete_items(self, open_url):
        open_url.return_value = io.BytesIO(b"""{"message":{"items":[
            {"DOI":" 10.1234/A ", "published":null, "title":["First"]},
            {"DOI":"10.1234/a", "title":["Duplicate"]}, null, {"DOI":" "},
            {"DOI":"10.1234/b", "title":null, "published":{"date-parts":[[]]}}
        ]}}""")
        records = search("PCA", 5)
        self.assertEqual([p.title for p in records], ["First", "Untitled"])
        self.assertEqual(records[0].url, "https://doi.org/10.1234/a")
        self.assertIsNone(records[1].year)

    @patch("papers.urlopen")
    def test_invalid_response_is_distinct_from_no_matches(self, open_url):
        for payload in (b"invalid", b"{}", b'{"message":{"items":null}}'):
            with self.subTest(payload=payload):
                open_url.return_value = io.BytesIO(payload)
                with self.assertRaises(SearchError):
                    search("PCA", 5)
        open_url.return_value = io.BytesIO(b'{"message":{"items":[]}}')
        self.assertEqual(search("PCA", 5), [])

    @patch("papers.urlopen")
    def test_cli_search_persists_for_offline_use(self, open_url):
        open_url.return_value = io.BytesIO(
            b'{"message":{"items":[{"DOI":"10.1234/sample","title":["A paper"]}]}}'
        )
        with TemporaryDirectory() as folder:
            path = str(Path(folder) / "papers.db")
            for option in ("PCA", "--saved"):
                argv = ["papers.py", option, "--db", path]
                with patch("sys.argv", argv), patch("sys.stdout", new_callable=io.StringIO) as output:
                    main()
                self.assertIn("A paper", output.getvalue())
                self.assertIn("https://doi.org/10.1234/sample", output.getvalue())
        open_url.assert_called_once()


if __name__ == "__main__":
    unittest.main()
