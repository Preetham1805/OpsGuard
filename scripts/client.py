"""HTTP helper shared by the optional collectors."""
import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def request(base_url, route, data=None):
    url = base_url.rstrip("/") + route
    body = json.dumps(data).encode("utf-8") if data is not None else None
    req = Request(url, data=body, headers={"Content-Type": "application/json"})
    try:
        with urlopen(req, timeout=10) as response:
            return json.load(response)
    except HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code}: {exc.read().decode('utf-8', errors='replace')}") from exc
    except URLError as exc:
        raise RuntimeError(f"Could not connect to {url}: {exc.reason}") from exc
