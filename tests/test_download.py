"""The network side, without a network."""
import urllib.error
import pytest
from cuneiload import core, oracc


class Stop(Exception): pass


@pytest.fixture
def calls(monkeypatch):
    seen = []
    class Conn:
        def __init__(self, host, **k): seen.append(("to", host))
        def set_tunnel(self, host, port): seen.append(("tunnel", host, port))
        def connect(self): raise Stop
    monkeypatch.setattr(core.http.client, "HTTPSConnection", Conn); monkeypatch.setattr(core, "_CTX", {}); return seen


@pytest.mark.parametrize("proxy, bypass, want", [("http://me:pw@proxy:8080", False, [("to", "proxy:8080"), ("tunnel", "x.org", 443)]), ("http://proxy:8080", True, [("to", "x.org")]), (None, False, [("to", "x.org")])])
def test_the_certificate_is_read_the_way_the_download_goes(calls, monkeypatch, proxy, bypass, want):
    monkeypatch.setattr(core.urllib.request, "getproxies", lambda: {"https": proxy} if proxy else {}); monkeypatch.setattr(core.urllib.request, "proxy_bypass", lambda h: bypass)
    with pytest.raises(Stop): core._context_with_intermediate("https://x.org/a")
    assert calls == want


def test_project_list(monkeypatch):
    monkeypatch.setattr(core, "get_text", lambda url: '<a href="saao-saa01.zip"> <a href="adsd.zip"> <a href="x.txt">'); assert oracc.available() == ["adsd", "saao/saa01"]
    def down(url):
        if url == oracc.PROJECTS_URL: return '{"public": ["saao/saa01", "adsd"]}'
        raise urllib.error.HTTPError(url, 500, "Internal Server Error", None, None)
    monkeypatch.setattr(core, "get_text", down)
    with pytest.warns(UserWarning, match="leaves some out"): assert oracc.available() == ["adsd", "saao/saa01"]
