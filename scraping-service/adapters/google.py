import asyncio
from adapters.base import BaseAdapter


class GoogleAdapter(BaseAdapter):
    _BASE_URL = "https://www.google.com"

    async def run(self) -> list[dict]:
        results = []
        page = await self._session.new_page()
        query = f'site:linkedin.com/company {self._build_search_query()}'
        search_url = f"{self._BASE_URL}/search?q={query.replace(' ', '+')}"

        try:
            html = await self._session.navigate_and_get_content(page, search_url)
            company_urls = await self._extract_linkedin_urls(page)

            for url in company_urls[: self._max_results]:
                company_html = await self._session.navigate_and_get_content(page, url)
                response = await self._agent.extract(company_html)
                if response.confidence_score > 0 and response.data:
                    response.data["linkedin_url"] = url
                    response.data["_confidence"] = response.confidence_score
                    results.append(response.data)
                await asyncio.sleep(0.1)
        finally:
            await page.close()

        return results

    async def _extract_linkedin_urls(self, page) -> list[str]:
        return await page.evaluate(
            """() => Array.from(document.querySelectorAll('a'))
                .map(a => a.href)
                .filter(h => h.includes('linkedin.com/company'))
                .slice(0, 50)"""
        )
