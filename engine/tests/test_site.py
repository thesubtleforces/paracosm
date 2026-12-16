"""The app's web build, served beside the API from the same address."""

from __future__ import annotations

import errno
import http.client
import os
import socket
from collections.abc import Iterator
from pathlib import Path

import pytest

from helpers import make_bench
from paracosm.api.front import AppFrontend
from paracosm.api.server import ADDRESS_PER_MINUTE, ApiServer, site_for
from paracosm.api.site import CHECK_EACH_TIME, FOREVER, Site, SiteError
from paracosm.app import Services, build_services
from paracosm.clock import FakeClock
from paracosm.config import load_config
from paracosm.net import port_free, port_state

SCRIPT = "/_expo/static/js/web/entry-0123abcd.js"


def build(folder: Path) -> Path:
    """A web build in miniature: three pages, a script named by its contents, an icon."""
    (folder / "_expo/static/js/web").mkdir(parents=True)
    (folder / "assets").mkdir()
    (folder / "index.html").write_text("<!doctype html><title>Paracosm</title>the front page")
    (folder / "story.html").write_text("<!doctype html>the story page")
    (folder / "+not-found.html").write_text("<!doctype html>nothing is here")
    (folder / SCRIPT.lstrip("/")).write_text("console.log('the app')")
    (folder / "assets" / "icon@2x.png").write_bytes(b"\x89PNG an icon")
    (folder / "favicon.ico").write_bytes(b"\x00\x00\x01\x00")
    (folder / "notes.md").write_text("left here by mistake")  # not a kind a site is made of
    return folder


class Browser:
    def __init__(self, port: int) -> None:
        self.port = port

    def ask(
        self, path: str, method: str = "GET", headers: dict[str, str] | None = None
    ) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        try:
            # ``putrequest`` sends the path as written: nothing tidies ``..`` away first.
            conn.putrequest(method, path, skip_accept_encoding=True)
            for name, value in (headers or {}).items():
                conn.putheader(name, value)
            conn.endheaders()
            answer = conn.getresponse()
            return answer.status, {k.lower(): v for k, v in answer.getheaders()}, answer.read()
        finally:
            conn.close()


@pytest.fixture
def svc(tmp_path: Path, home: Path, clock: FakeClock) -> Iterator[Services]:
    path = tmp_path / "paracosm.toml"
    path.write_text('[access]\nmode = "open"\n')
    services = build_services(load_config(path, home=home), clock)
    yield services
    services.close()


@pytest.fixture
def served(svc: Services, tmp_path: Path) -> Iterator[Browser]:
    (tmp_path / "secret.txt").write_text("a key that must never leave")
    site = Site.load(build(tmp_path / "site"))
    assert site is not None
    api = ApiServer(AppFrontend(svc, make_bench(svc).engine), site=site).start()
    yield Browser(api.port)
    api.stop()


def test_the_game_knows_who_holds_a_port_of_its_machine(served: Browser, svc: Services) -> None:
    """The game has one port for its site and its app. One that another program holds
    cannot be shared, and the game has to be able to tell that program from itself."""
    assert port_state(served.port) == "game"  # it answers as the game does

    other = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    other.bind(("127.0.0.1", 0))
    other.listen()
    port = int(other.getsockname()[1])
    try:
        assert not port_free(port) and port_state(port) == "other"
        # The game asked to listen there says why it cannot, and is not left half-made.
        with pytest.raises(OSError) as held:
            ApiServer(AppFrontend(svc, make_bench(svc).engine), port=port)
        assert held.value.errno == errno.EADDRINUSE
    finally:
        other.close()
    assert port_free(port) and port_state(port) == "free"


def test_a_taken_port_is_said_in_words_the_maker_can_act_on(
    tmp_path: Path, home: Path, clock: FakeClock
) -> None:
    from paracosm.admin import doctor as doctoring
    from paracosm.admin.cli import api_shut

    def game(settings: str) -> Services:
        path = tmp_path / "ported.toml"
        path.write_text('[access]\nmode = "open"\n' + settings)
        return build_services(load_config(path, home=home), clock)

    busy = OSError(errno.EADDRINUSE, "Address already in use")
    with_site = game('[api]\nport = 8787\nsite = "https://play.example.com"\n')
    try:
        words = api_shut(with_site, busy)
        assert "port 8787 on this machine could not be opened (Address already in use)" in words
        assert "Play in Telegram is not affected." in words
        assert "`paracosm site play.example.com` moves the game to a free port" in words
        checks = doctoring.Doctor(with_site, None, env={}, ports=lambda port: "other").run()
        (told,) = [c for c in checks if c.name == "app" and "held by another program" in c.detail]
        assert told.status == doctoring.WARN and "paracosm site play.example.com" in told.detail
        for holder in ("free", "game"):
            checks = doctoring.Doctor(with_site, None, env={}, ports=lambda port, h=holder: h).run()
            assert not [c for c in checks if "held by another program" in c.detail]
    finally:
        with_site.close()
    alone = game("[api]\nport = 8790\n")
    try:
        assert "`paracosm set api.port <a free port>` moves it." in api_shut(alone, busy)
    finally:
        alone.close()


def test_a_folder_is_read_once_and_only_what_a_site_is_made_of_is_kept(tmp_path: Path) -> None:
    assert Site.load(tmp_path) is None  # no front page: there is no site here
    folder = build(tmp_path / "site")
    os.symlink(tmp_path, folder / "out")  # a link out of the folder
    os.symlink(folder / "index.html", folder / "copy.html")  # and a link to a page
    site = Site.load(folder)
    assert site is not None and len(site) == 6
    assert sorted(site.pages) == [
        "/", "/+not-found", "/+not-found.html", SCRIPT, "/assets/icon@2x.png",
        "/favicon.ico", "/index", "/index.html", "/story", "/story.html",
    ]  # fmt: skip
    assert site.find("/story/") is site.find("/story.html")
    assert site.find("/assets/icon%402x.png") is site.find("/assets/icon@2x.png")
    assert site.find(SCRIPT).cache == FOREVER  # type: ignore[union-attr]
    assert site.find("/").cache == CHECK_EACH_TIME  # type: ignore[union-attr]
    for path in ("/notes.md", "/out/secret.txt", "/copy.html", "/../secret.txt", "/%ff"):
        assert site.find(path) is None
    # The folder is gone, and the site is still whole: nothing is read after the start.
    (folder / "story.html").unlink()
    assert site.find("/story").body == b"<!doctype html>the story page"  # type: ignore[union-attr]
    (folder / "big.js").write_bytes(b"x" * (41 * 1024 * 1024))
    with pytest.raises(SiteError, match="too large"):
        Site.load(folder)


def test_pages_are_served_beside_the_api_from_one_address(served: Browser) -> None:
    status, headers, body = served.ask("/")
    assert status == 200 and body.endswith(b"the front page")
    assert headers["content-type"] == "text/html; charset=utf-8"
    assert headers["cache-control"] == "no-cache"
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["referrer-policy"] == "same-origin"
    # A start code rides in the address and changes nothing about which page it is.
    assert served.ask("/?s=inv-abc123")[2] == body
    assert served.ask("/story")[2] == b"<!doctype html>the story page"
    assert served.ask("/story/")[2] == b"<!doctype html>the story page"
    # A browser that has the page is told so, and sent nothing.
    status, again, nothing = served.ask("/", headers={"If-None-Match": headers["etag"]})
    assert (status, nothing) == (304, b"") and again["etag"] == headers["etag"]
    # What is named by its own contents is kept for good.
    status, headers, body = served.ask(SCRIPT)
    assert status == 200 and body == b"console.log('the app')"
    assert headers["content-type"] == "text/javascript; charset=utf-8"
    assert headers["cache-control"] == "public, max-age=31536000, immutable"
    assert served.ask("/assets/icon@2x.png")[1]["content-type"] == "image/png"
    # HEAD says everything but the page itself.
    status, headers, body = served.ask("/story", "HEAD")
    assert (status, body) == (200, b"") and headers["content-length"] == "29"
    # The API is where it was.
    status, headers, body = served.ask("/v1/health")
    assert status == 200 and headers["content-type"].startswith("application/json")
    assert b'"ok": true' in body
    assert served.ask("/v1/home")[0] == 401
    assert served.ask("/v1/health", "HEAD")[2] == b""


def test_an_address_with_nothing_at_it_gets_the_sites_own_page_and_never_a_file(
    served: Browser,
) -> None:
    for path in (
        "/nowhere",
        "/notes.md",
        "/../secret.txt",
        "/..%2fsecret.txt",
        "/%2e%2e/secret.txt",
        "/assets/../../secret.txt",
        "/assets/..%5c..%5csecret.txt",
        "//etc/passwd",
        "/%00",
        "/%ff%fe",
        "/story.html/../../secret.txt",
    ):
        status, headers, body = served.ask(path)
        assert status == 404, path
        assert body == b"<!doctype html>nothing is here", path
        assert headers["cache-control"] == "no-store"
    # A page is read, never written to.
    status, _, body = served.ask("/story", "POST")
    assert status == 404 and b"not_found" in body


def test_pages_do_not_use_up_what_the_api_allows_one_address(served: Browser) -> None:
    for _ in range(80):
        assert served.ask(SCRIPT)[0] == 200
    assert served.ask("/v1/health")[0] == 200
    for _ in range(ADDRESS_PER_MINUTE - 1):
        served.ask("/v1/health")
    assert served.ask("/v1/health")[0] == 429  # the API's own limit is its own
    assert served.ask("/")[0] == 200


def test_which_folder_is_served_is_a_setting_and_none_is_a_choice(tmp_path: Path) -> None:
    folder = build(tmp_path / "site")
    assert site_for({"pages": ""}) is None
    chosen = site_for({"pages": str(folder)})
    assert chosen is not None and chosen.find("/story") is not None
    assert site_for({"pages": str(tmp_path / "not-there")}) is None


def test_without_a_site_every_other_address_is_refused_as_before(
    svc: Services, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("paracosm.api.server.SITE_DIR", tmp_path / "no-site-here")
    api = ApiServer(AppFrontend(svc, make_bench(svc).engine)).start()
    try:
        status, headers, body = Browser(api.port).ask("/")
        assert status == 404 and headers["content-type"].startswith("application/json")
        assert b"there is nothing at that address" in body
    finally:
        api.stop()
