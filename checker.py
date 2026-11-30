import time

import requests


def check_site(url, timeout=5):
    """Visit one website and report whether it is up."""
    start = time.time()
    try:
        response = requests.get(url, timeout=timeout)
    except requests.RequestException:
        # no answer at all: wrong address, no internet, or too slow
        return {"url": url, "up": False, "status": None, "ms": None}

    ms = round((time.time() - start) * 1000)
    return {
        "url": url,
        "up": response.status_code < 400,
        "status": response.status_code,
        "ms": ms,
    }