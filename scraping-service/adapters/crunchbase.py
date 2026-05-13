import asyncio
from adapters.base import BaseAdapter


class CrunchbaseAdapter(BaseAdapter):
    _BASE_URL = "https://www.crunchbase.com"

    async def run(self) -> list[dict]:
        results = []
        page = await self._session.new_page()
        query = self._build_search_query()
        search_url = f"{self._BASE_URL}/search/companies?q={query.replace(' ', '+')}"

        try:
            html = await self._session.navigate_and_get_content(page, search_url)
            company_urls = await self._extract_company_urls(page, html)

            for url in company_urls[: self._max_results]:
                company_html = await self._session.navigate_and_get_content(page, url)
                response = await self._agent.extract(company_html)
                if response.confidence_score > 0 and response.data:
                    response.data["_source_url"] = url
                    response.data["_confidence"] = response.confidence_score
                    results.append(response.data)
                await asyncio.sleep(0.1)
        finally:
            await page.close()

        return results

    async def _extract_company_urls(self, page, html: str) -> list[str]:
        links = await page.evaluate(
            """() => Array.from(document.querySelectorAll('a[href*="/organization/"]'))
                .map(a => a.href).slice(0, 100)"""
        )
        return [l for l in links if "/organization/" in l]
