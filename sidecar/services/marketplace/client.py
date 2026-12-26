from __future__ import annotations

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

USER_AGENT = "PhantomXLauncher/1.3.0 (hoanglonggg79/PhantomXLauncher)"

_SESSION = requests.Session()
_SESSION.mount(
    "https://",
    HTTPAdapter(
        pool_connections=10,
        pool_maxsize=24,
        max_retries=Retry(
            total=2,
            backoff_factor=0.4,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=frozenset(["GET"]),
        ),
    ),
)
_SESSION.mount(
    "http://",
    HTTPAdapter(pool_connections=10, pool_maxsize=24, max_retries=2),
)
