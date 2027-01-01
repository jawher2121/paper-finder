"""Start a disposable container and verify its public HTTP contract."""
import json
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import Request, ProxyHandler, build_opener


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


def check(host):
    opener = build_opener(ProxyHandler({}))

    def read(path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = Request(host + path, data=data, headers={"Content-Type": "application/json"})
        with opener.open(req, timeout=8) as response:
            return response.read()

    for _ in range(60):
        try:
            assert json.loads(read("/healthz")) == {"status": "ok"}
            break
        except (URLError, ConnectionError):
            time.sleep(0.5)
    else:
        raise RuntimeError("App did not become healthy")
    assert b"<html" in read("/").lower()
    assert json.loads(read("/papers")) == {"total_saved": 0, "papers": []}
    assert read("/papers.ris") == b""
    assert b'http_requests_total{status="2xx"}' in read("/metrics")
    print("Container checks passed")


if __name__ == "__main__":
    container = docker("run", "--rm", "-d", "--read-only", "--cap-drop=ALL",
                       "-p", "127.0.0.1::8000", sys.argv[1])
    try:
        check("http://" + docker("port", container, "8000/tcp"))
    finally:
        docker("stop", "--time", "3", container)
