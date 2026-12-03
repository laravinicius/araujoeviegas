import os
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

origin = urlsplit(os.environ.get("APP_ORIGIN", "http://localhost:8080"))
request = Request(
    "http://127.0.0.1:8000/health/",
    headers={"Host": origin.netloc, "X-Forwarded-Proto": origin.scheme},
)
with urlopen(request, timeout=3) as response:
    if response.status != 200 or response.read() != b"ok":
        raise SystemExit(1)
