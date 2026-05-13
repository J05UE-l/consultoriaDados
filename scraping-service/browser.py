from playwright.async_api import async_playwright, Browser, Page


class BrowserSession:
    def __init__(self, obscura_host: str, obscura_port: int):
        self._cdp_url = f"ws://{obscura_host}:{obscura_port}"
        self._browser: Browser | None = None

    async def __aenter__(self) -> "BrowserSession":
        self._playwright_ctx = async_playwright()
        self._pw = await self._playwright_ctx.__aenter__()
        self._browser = await self._pw.chromium.connect_over_cdp(self._cdp_url)
        return self

    async def __aexit__(self, *args):
        if self._browser:
            await self._browser.close()
        await self._playwright_ctx.__aexit__(*args)

    async def new_page(self) -> Page:
        return await self._browser.new_page()

    async def navigate_and_get_content(self, page: Page, url: str) -> str:
        await page.goto(url, wait_until="domcontentloaded", timeout=30000)
        return await page.content()
