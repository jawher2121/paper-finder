# Paper Finder

Search journal and conference paper titles through [Crossref](https://www.crossref.org/documentation/retrieve-metadata/rest-api/) and keep a personal SQLite library. Use the Python command line for quick searches or the optional FastAPI app to get the same records as JSON.

![Filtered library with ten saved papers](preview.png)

## Browser walkthrough

Start the [local API](#optional-local-api) and open [Paper Finder](http://127.0.0.1:8000/). Search for `hyperparameter optimization` twice. With unchanged results, the saved count stays the same because the normalized DOI is the primary key. Choose **Saved papers**, enter a year and select **Filter**, then **Export page · RIS**. Import the file in a reference manager and check the DOI.

Each page shows up to ten papers. Offline search matches literal text in the title, venue or DOI and ignores case. RIS includes the title, DOI, URL, publication type and any known year and venue. The current Crossref query omits authors, so refresh the record by DOI before citing it.

## Docker demo

Run these commands from the checkout with Docker running. The smoke test uses a disposable container and a random loopback port.

```sh
docker build -t paper-finder:local .
python smoke.py paper-finder:local
docker run --rm --read-only --cap-drop=ALL -p 127.0.0.1:8000:8000 -v papers-library:/library paper-finder:local
```

Open [the app](http://127.0.0.1:8000/). The named volume keeps the SQLite library between runs. It is independent of the host CLI database. Set `PAPER_DB` to change the native API database location. Stop the demo with Ctrl+C.

[Health](http://127.0.0.1:8000/healthz) checks that the app responds. [Metrics](http://127.0.0.1:8000/metrics) exposes Prometheus counters for HTTP status groups and cumulative seconds until response headers. Both probes are excluded. Counters reset on restart and contain no paths, request bodies or user identifiers. The health check does not test external dependencies.

## Quick start

Use Python 3.12. The CLI needs only the standard library. From a terminal, run

```sh
git clone https://github.com/jawher2121/paper-finder.git
cd paper-finder
python papers.py "hyperparameter optimization" --limit 3
python papers.py --saved --since 2020
```

The first search contacts Crossref and saves the results. The second command runs offline. For example, a search that saved papers from 2021, 2016 and 2015 produced this filtered view.

```text
1 shown | 3 unique papers in your library

1. Reproducible Hyperparameter Optimization (2021)
   Journal of Computational and Graphical Statistics [journal-article]
   https://doi.org/10.1080/10618600.2021.1950004
```

Live rankings can change. The DOI links to the publication page. Paper Finder stores bibliographic metadata only. A publication type alone does not establish peer review or full-text access.

## Command line

| Goal | Command |
| --- | --- |
| Find papers and save the results | `python papers.py "dimensionality reduction" --limit 10` |
| Browse the most recent papers | `python papers.py --saved` |
| Show up to 20 papers from 2019 onward | `python papers.py --saved --since 2019 --limit 20` |
| Keep a separate library | `python papers.py "PCA" --db methods.db` |
| Read that library offline | `python papers.py --saved --db methods.db` |
| See all options | `python papers.py --help` |

- A fresh clone starts empty. The app creates `papers.db` beside `papers.py` on first use. Git ignores local databases. Back up the file separately if you want to keep it.
- Searches send your title terms to Crossref. Results follow Crossref's relevance order. Records with no usable DOI are skipped, and repeated searches update existing records by normalized DOI.
- The default limit is 5, with a range of 1 to 50. Offline results are sorted newest first. SQLite applies the inclusive year cutoff before the limit. Undated papers appear only when no cutoff is set. The total counts every saved paper.
- If Crossref is unavailable, try `--saved`. A failed request leaves previously saved records intact.

To export up to 20 matches without contacting Crossref, run `python papers.py --saved --query optimization --limit 20 --ris reading.ris`. Choose a new filename each time. The HTTP equivalents are `GET /papers?q=optimization&limit=20&offset=0` and `GET /papers.ris` with the same parameters.

## Optional local API

The API shares the default library with the CLI. It is intended for a single user on localhost and has no authentication. Keep it bound to the loopback address.

**Windows PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-api.txt
.\.venv\Scripts\python.exe -m uvicorn api:app --host 127.0.0.1 --port 8000
```

**macOS or Linux**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-api.txt
.venv/bin/python -m uvicorn api:app --host 127.0.0.1 --port 8000
```

Open [Swagger UI](http://127.0.0.1:8000/docs). Expand **POST /search**, choose **Try it out**, and execute this JSON request.

```json
{
  "topic": "hyperparameter optimization",
  "limit": 3
}
```

Then open [GET /papers?since=2020](http://127.0.0.1:8000/papers?since=2020). Compare the filtered `papers` array with `total_saved`. Stop the server with Ctrl+C.

| Endpoint | Behavior |
| --- | --- |
| `POST /search` | Searches Crossref and saves matches. Accepts a topic of 1–300 characters and an optional limit. |
| `GET /papers` | Reads local records with optional `since` and `limit` query parameters. |
| `GET /openapi.json` | Returns the machine-readable API schema. |

The API returns HTTP 422 for invalid input, 502 for a failed Crossref request, and 503 if SQLite is unavailable.

## Code and tests

Both entry points call `find_papers()` in [papers.py](papers.py). It fetches metadata before opening SQLite, so the network request never holds a database connection. [api.py](api.py) uses `asyncio.to_thread` to keep blocking HTTP and SQLite work off the event loop.

Run the CLI tests with `python -S -m unittest -v test_papers`. For the full suite, run the following in a second terminal after installing the optional dependencies.

```powershell
.\.venv\Scripts\python.exe -m unittest -v
```

On macOS or Linux use `.venv/bin/python -m unittest -v`. Tests use temporary libraries and simulated Crossref responses. They run offline and leave your personal library untouched. [GitHub Actions](.github/workflows/tests.yml) runs the CLI and API checks on pushes and pull requests.
