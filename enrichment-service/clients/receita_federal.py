import httpx
from typing import Optional


class ReceitaFederalClient:
    _URL = "https://brasilapi.com.br/api/cnpj/v1"

    async def lookup_cnpj(self, cnpj: str) -> Optional[dict]:
        clean = "".join(c for c in cnpj if c.isdigit())
        async with httpx.AsyncClient() as client:
            response = await client.get(f"{self._URL}/{clean}", timeout=10.0)

        if response.status_code != 200:
            return None

        data = response.json()
        opening_date = data.get("data_inicio_atividade", "")
        opening_year = int(opening_date[:4]) if opening_date else None

        return {
            "cnpj": clean,
            "registered_name": data.get("razao_social"),
            "opening_date": opening_date,
            "opening_year": opening_year,
            "status": data.get("situacao_cadastral"),
            "porte": data.get("porte"),
            "source": "receita_federal",
        }
