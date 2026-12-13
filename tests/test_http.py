import httpx
import pytest

from pipeline.http import BlockedError, PoliteFetcher

ROBOTS = "User-agent: *\nDisallow: /private\n"


def make_fetcher(routes, sleeps=None):
    def handler(request: httpx.Request):
        key = str(request.url)
        status, body = routes.get(key, (404, ""))
        return httpx.Response(status, text=body)

    clock = {"t": 0.0}
    sleeps = sleeps if sleeps is not None else []

    def fake_sleep(s):
        sleeps.append(s)
        clock["t"] += s

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return PoliteFetcher(client=client, min_interval=3.0, sleep=fake_sleep, clock=lambda: clock["t"])


def test_allowed_page_fetched():
    f = make_fetcher({"https://s.com/robots.txt": (200, ROBOTS), "https://s.com/jobs": (200, "<html>ok</html>")})
    assert "ok" in f.get_text("https://s.com/jobs")


def test_robots_disallow_raises_blocked():
    f = make_fetcher({"https://s.com/robots.txt": (200, ROBOTS), "https://s.com/private/x": (200, "secret")})
    with pytest.raises(BlockedError):
        f.get_text("https://s.com/private/x")


def test_missing_robots_means_allowed():
    f = make_fetcher({"https://s.com/jobs": (200, "fine")})
    assert f.get_text("https://s.com/jobs") == "fine"


def test_forbidden_robots_means_disallow_all():
    f = make_fetcher({"https://s.com/robots.txt": (403, ""), "https://s.com/jobs": (200, "x")})
    with pytest.raises(BlockedError):
        f.get_text("https://s.com/jobs")


@pytest.mark.parametrize("status", [403, 429])
def test_block_statuses_raise(status):
    f = make_fetcher({"https://s.com/robots.txt": (200, ""), "https://s.com/jobs": (status, "")})
    with pytest.raises(BlockedError):
        f.get_text("https://s.com/jobs")


def test_captcha_page_raises():
    f = make_fetcher({"https://s.com/jobs": (200, "<title>Please complete the CAPTCHA</title>")})
    with pytest.raises(BlockedError):
        f.get_text("https://s.com/jobs")


def test_per_host_rate_limit():
    sleeps = []
    f = make_fetcher({"https://s.com/a": (200, "a"), "https://s.com/b": (200, "b")}, sleeps)
    f.get_text("https://s.com/a")  # robots + page
    f.get_text("https://s.com/b")
    # robots.txt -> /a -> /b : two waits of 3s each on the same host
    assert sleeps == [3.0, 3.0]
