"""Search Crossref by title and save the results in a local SQLite library."""

import argparse
import json
import sqlite3
import sys
from contextlib import closing
from http.client import HTTPException
from pathlib import Path
from typing import NamedTuple
from urllib.error import HTTPError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen


DEFAULT_DB = Path(__file__).with_name("papers.db")


class Paper(NamedTuple):
    doi: str
    title: str
    year: int | None
    venue: str
    kind: str

    @property
    def url(self):
        return f"https://doi.org/{quote(self.doi)}"


class SearchError(Exception):
    """A Crossref request failed or returned an unexpected response."""


def search(topic, limit):
    params = urlencode({
        "query.title": topic,
        "filter": "type:journal-article,type:proceedings-article",
        "select": "DOI,title,published,type,container-title",
        "rows": limit,
    })
    request = Request("https://api.crossref.org/works?" + params,
                      headers={"User-Agent": "PaperFinder/1.0"})
    try:
        with urlopen(request, timeout=20) as response:
            items = json.load(response)["message"]["items"]
    except HTTPError as error:
        raise SearchError(f"Crossref returned HTTP {error.code}.") from error
    except (OSError, HTTPException) as error:
        raise SearchError("Could not reach Crossref.") from error
    except (ValueError, KeyError, TypeError) as error:
        raise SearchError("Invalid response from Crossref.") from error
    if not isinstance(items, list):
        raise SearchError("Invalid response from Crossref.")

    # Keep the first occurrence of each DOI in Crossref relevance order.
    papers = {}
    for item in items:
        if isinstance(item, dict) and isinstance(item.get("DOI"), str):
            paper = parse_paper(item)
            if paper.doi:
                papers.setdefault(paper.doi, paper)
    return list(papers.values())


def first_text(values, fallback):
    if isinstance(values, list) and values and isinstance(values[0], str):
        return " ".join(values[0].split()) or fallback
    return fallback


def parse_paper(item):
    try:
        year = item["published"]["date-parts"][0][0]
    except (KeyError, IndexError, TypeError):
        year = None
    kind = item.get("type")
    return Paper(
        item["DOI"].strip().lower(),
        first_text(item.get("title"), "Untitled"),
        year if type(year) is int and 1 <= year <= 9999 else None,
        first_text(item.get("container-title"), "Unknown venue"),
        kind if isinstance(kind, str) and kind else "unknown",
    )


def library(db, papers, limit, since=None):
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS papers (
            doi TEXT PRIMARY KEY, title TEXT, year INTEGER, venue TEXT, kind TEXT
        )""")
        db.executemany("""INSERT INTO papers VALUES (?, ?, ?, ?, ?)
                          ON CONFLICT(doi) DO UPDATE SET
                          title=excluded.title, year=excluded.year,
                          venue=excluded.venue, kind=excluded.kind""", papers)
    total = db.execute("SELECT COUNT(*) FROM papers").fetchone()[0]
    saved = db.execute("""
        SELECT doi, title, year, venue, kind FROM papers
        WHERE :since IS NULL OR year >= :since
        ORDER BY year DESC, title, doi
        LIMIT :limit
    """, {"since": since, "limit": limit}).fetchall()
    return total, [Paper(*row) for row in saved]


def find_papers(db_path, topic=None, limit=5, since=None):
    """Search and save in relevance order, or read the library newest first."""
    results = search(topic.strip(), limit) if topic is not None else []
    with closing(sqlite3.connect(db_path)) as db:
        total, saved = library(db, results, limit, since)
    return total, saved if topic is None else results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("topic", nargs="?", help="words to search in paper titles")
    mode.add_argument("--saved", action="store_true", help="read the library offline")
    parser.add_argument("--limit", type=int, default=5, help="result count, 1 to 50")
    parser.add_argument("--since", type=int, default=None, metavar="YEAR",
                        help="with --saved, show papers published in or after YEAR")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="SQLite library path")
    args = parser.parse_args()
    if args.since is not None and not args.saved:
        parser.error("--since requires --saved")
    if args.since is not None and not 1 <= args.since <= 9999:
        parser.error("--since must be a year from 1 to 9999")
    if not 1 <= args.limit <= 50 or (not args.saved and not args.topic.strip()):
        parser.error("Use a nonempty topic or --saved, and a limit from 1 to 50.")

    try:
        total, rows = find_papers(args.db, args.topic, args.limit, args.since)
    except SearchError as error:
        sys.exit(f"{error} Try again later or use --saved.")
    except sqlite3.Error as error:
        sys.exit(f"Library error at {args.db}: {error}")

    noun = "paper" if total == 1 else "papers"
    print(f"{len(rows)} shown | {total} unique {noun} in your library")
    for index, paper in enumerate(rows, 1):
        print(f"\n{index}. {paper.title} ({paper.year or 'year unknown'})")
        print(f"   {paper.venue} [{paper.kind}]\n   {paper.url}")
    if not rows:
        if not args.saved:
            print("No matches. Try fewer title words.")
        elif total == 0:
            print("Library empty. Search for a topic first.")
        else:
            print(f"No saved papers published in or after {args.since}. Try an earlier year.")


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")
    main()
