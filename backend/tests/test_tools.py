import pytest

from app.tools import host_matches, run_test

SNAPSHOT = (
    "<div id='app'><a class='short' href='/shorts/1'>s1</a>"
    "<a class='short' href='/shorts/2'>s2</a><div class='video'>keep</div></div>"
)


def test_host_matches_strips_www():
    assert host_matches("https://www.youtube.com/watch?v=x") == ["*://*.youtube.com/*"]
    assert host_matches("https://mail.google.com/mail/u/0") == ["*://*.mail.google.com/*"]


def test_host_matches_fallback():
    assert host_matches("not a url") == ["*://*/*"]


async def _chromium_ok() -> bool:
    try:
        from playwright.async_api import async_playwright

        async with async_playwright() as p:
            b = await p.chromium.launch(headless=True)
            await b.close()
        return True
    except Exception:
        return False


@pytest.mark.asyncio
async def test_run_test_valid_script_passes():
    if not await _chromium_ok():
        pytest.skip("Playwright chromium not installed")
    css = ".short{display:none}"
    js = "document.querySelectorAll('.short').forEach(e => e.remove());"
    result = await run_test(SNAPSHOT, css, js)
    assert result.ok, result.errors


@pytest.mark.asyncio
async def test_run_test_broken_script_fails():
    if not await _chromium_ok():
        pytest.skip("Playwright chromium not installed")
    js = "document.querySelectorAll('.short').forEach(e => e.notAMethod());"
    result = await run_test(SNAPSHOT, "", js)
    assert not result.ok
    assert result.errors


@pytest.mark.asyncio
async def test_failed_image_load_is_not_an_error():
    if not await _chromium_ok():
        pytest.skip("Playwright chromium not installed")
    snap = "<div><img src='https://invalid.invalid/x.png'></div>"
    result = await run_test(snap, "", "document.body.dataset.ok = '1';")
    assert result.ok, result.errors


@pytest.mark.asyncio
async def test_missing_playwright_is_not_a_pass(monkeypatch):
    import builtins

    real = builtins.__import__

    def fake(name, *a, **k):
        if name.startswith("playwright"):
            raise ImportError("nope")
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", fake)
    result = await run_test("<div></div>", "", "")
    assert not result.ok and result.skipped


@pytest.mark.asyncio
async def test_apify_token_in_header_and_error_is_generic(monkeypatch):
    import httpx
    from app import tools

    monkeypatch.setenv("APIFY_TOKEN", "secret-token-123")
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(500)

    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient",
        lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw),
    )
    with pytest.raises(tools.DataSourceError) as ei:
        await tools.fetch_widget_data({"kind": "apify", "actorId": "apify/x"})
    assert "secret-token-123" not in str(ei.value)
    assert "secret-token-123" not in seen["url"]
    assert seen["auth"] == "Bearer secret-token-123"


@pytest.mark.asyncio
async def test_http_source_blocks_private_hosts():
    from app import tools

    with pytest.raises(tools.DataSourceError):
        await tools.fetch_widget_data({"kind": "http", "url": "http://127.0.0.1:8000/health"})
