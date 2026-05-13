import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from browser import BrowserSession


@pytest.mark.asyncio
async def test_browser_session_connects_to_obscura_cdp():
    mock_page = AsyncMock()
    mock_browser = AsyncMock()
    mock_browser.new_page = AsyncMock(return_value=mock_page)
    mock_playwright = MagicMock()
    mock_playwright.chromium.connect_over_cdp = AsyncMock(return_value=mock_browser)

    with patch("browser.async_playwright") as mock_pw_ctx:
        mock_pw_ctx.return_value.__aenter__ = AsyncMock(return_value=mock_playwright)
        mock_pw_ctx.return_value.__aexit__ = AsyncMock(return_value=False)

        async with BrowserSession(obscura_host="obscura", obscura_port=9222) as session:
            page = await session.new_page()

    mock_playwright.chromium.connect_over_cdp.assert_called_once_with(
        "ws://obscura:9222"
    )
    assert page == mock_page


@pytest.mark.asyncio
async def test_browser_session_navigate_returns_html():
    mock_page = AsyncMock()
    mock_page.content = AsyncMock(return_value="<html>hello</html>")
    mock_browser = AsyncMock()
    mock_browser.new_page = AsyncMock(return_value=mock_page)
    mock_playwright = MagicMock()
    mock_playwright.chromium.connect_over_cdp = AsyncMock(return_value=mock_browser)

    with patch("browser.async_playwright") as mock_pw_ctx:
        mock_pw_ctx.return_value.__aenter__ = AsyncMock(return_value=mock_playwright)
        mock_pw_ctx.return_value.__aexit__ = AsyncMock(return_value=False)

        async with BrowserSession(obscura_host="obscura", obscura_port=9222) as session:
            html = await session.navigate_and_get_content(mock_page, "https://example.com")

    assert html == "<html>hello</html>"
