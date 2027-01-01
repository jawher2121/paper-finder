"""Local HTTP interface to the Paper Finder library."""

import asyncio
import sqlite3

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from papers import DEFAULT_DB, SearchError, find_papers


class SearchRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    topic: str = Field(min_length=1, max_length=300)
    limit: int = Field(default=5, ge=1, le=50)


class PaperResult(BaseModel):
    doi: str
    title: str
    year: int | None
    venue: str
    kind: str
    url: str


class Results(BaseModel):
    total_saved: int
    papers: list[PaperResult]


def create_app(db_path=DEFAULT_DB):
    app = FastAPI(title="Paper Finder", version="1.0.0")

    async def collect(**options):
        # Crossref and SQLite are blocking. Open and close SQLite in the same thread.
        try:
            total, papers = await asyncio.to_thread(find_papers, db_path, **options)
        except SearchError as error:
            raise HTTPException(502, str(error)) from error
        except sqlite3.Error as error:
            raise HTTPException(503, "The library is unavailable.") from error
        return Results(
            total_saved=total,
            papers=[PaperResult(**paper._asdict(), url=paper.url) for paper in papers],
        )

    @app.post("/search")
    async def search(request: SearchRequest) -> Results:
        """Search Crossref, save the papers, and return them in relevance order."""
        return await collect(topic=request.topic, limit=request.limit)

    @app.get("/papers")
    async def saved(
        limit: int = Query(5, ge=1, le=50),
        since: int | None = Query(None, ge=1, le=9999),
    ) -> Results:
        """Read saved papers newest first. The year cutoff is inclusive."""
        return await collect(limit=limit, since=since)

    return app


app = create_app()
