from abc import ABC, abstractmethod
from agent import OllamaAgent
from browser import BrowserSession


class BaseAdapter(ABC):
    def __init__(self, config: dict, agent: OllamaAgent, session: BrowserSession):
        self._config = config
        self._agent = agent
        self._session = session
        self._max_results = config["scraping"].get("max_results_per_source", 50)

    @abstractmethod
    async def run(self) -> list[dict]:
        """Execute the adapter and return a list of raw extracted dicts."""
        ...

    def _build_search_query(self) -> str:
        niches = " OR ".join(self._config["icp"]["niches"])
        country = self._config["icp"]["geography"]["country"]
        headcount = f"{self._config['icp']['company_size']['headcount_min']}-{self._config['icp']['company_size']['headcount_max']} employees"
        return f"{niches} startup {country} {headcount}"
