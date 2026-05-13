import asyncio
from adapters.base import BaseAdapter


class LinkedInAdapter(BaseAdapter):
    _BASE_URL = "https://www.linkedin.com"

    async def run(self) -> list[dict]:
        results = []
        page = await self._session.new_page()
        query = self._build_search_query()
        search_url = f"{self._BASE_URL}/search/results/companies/?keywords={query.replace(' ', '%20')}"

        try:
            html = await self._session.navigate_and_get_content(page, search_url)
            company_urls = await self._extract_company_urls(page)

            for url in company_urls[: self._max_results]:
                company_html = await self._session.navigate_and_get_content(page, url)
                response = await self._agent.extract(company_html)
                if response.confidence_score > 0 and response.data:
                    response.data["profile_url"] = url
                    response.data["_confidence"] = response.confidence_score
                    results.append(response.data)
                await asyncio.sleep(0.1)
        finally:
            await page.close()

        return results

    async def _extract_company_urls(self, page) -> list[str]:
        return await page.evaluate(
            """() => Array.from(document.querySelectorAll('a[href*="/company/"]'))
                .map(a => a.href).slice(0, 100)"""
        )
