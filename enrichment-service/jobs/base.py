from abc import ABC, abstractmethod


class BaseJob(ABC):
    @abstractmethod
    async def run(self, record: dict, config: dict) -> object:
        ...
