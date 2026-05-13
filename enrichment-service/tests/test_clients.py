import pytest
import respx
import httpx
from clients.apollo import ApolloClient
from clients.hunter import HunterClient
from clients.receita_federal import ReceitaFederalClient


@respx.mock
@pytest.mark.asyncio
async def test_apollo_returns_contact_for_domain():
    respx.post("https://api.apollo.io/v1/mixed_people/search").mock(
        return_value=httpx.Response(200, json={
            "people": [{
                "first_name": "Ana",
                "last_name": "Lima",
                "title": "CTO",
                "linkedin_url": "linkedin.com/in/analima",
                "email": "ana@acme.com",
                "email_status": "verified",
            }]
        })
    )
    client = ApolloClient(api_key="test_key")
    result = await client.find_contact(domain="acme.com", target_roles=["CTO"])
    assert result["name"] == "Ana Lima"
    assert result["role"] == "CTO"
    assert result["email"] == "ana@acme.com"


@respx.mock
@pytest.mark.asyncio
async def test_apollo_returns_none_when_no_people():
    respx.post("https://api.apollo.io/v1/mixed_people/search").mock(
        return_value=httpx.Response(200, json={"people": []})
    )
    client = ApolloClient(api_key="test_key")
    result = await client.find_contact(domain="acme.com", target_roles=["CTO"])
    assert result is None


@respx.mock
@pytest.mark.asyncio
async def test_hunter_returns_email_for_domain():
    respx.get("https://api.hunter.io/v2/domain-search").mock(
        return_value=httpx.Response(200, json={
            "data": {
                "emails": [
                    {"value": "cto@acme.com", "type": "personal", "confidence": 90}
                ]
            }
        })
    )
    client = HunterClient(api_key="test_key")
    result = await client.find_email(domain="acme.com", name="Ana Lima")
    assert result["email"] == "cto@acme.com"
    assert result["confidence"] == 0.9


@respx.mock
@pytest.mark.asyncio
async def test_receita_federal_returns_company_data():
    respx.get("https://brasilapi.com.br/api/cnpj/v1/12345678000199").mock(
        return_value=httpx.Response(200, json={
            "cnpj": "12345678000199",
            "razao_social": "ACME LTDA",
            "data_inicio_atividade": "2020-03-01",
            "situacao_cadastral": "ATIVA",
            "porte": "DEMAIS",
        })
    )
    client = ReceitaFederalClient()
    result = await client.lookup_cnpj("12345678000199")
    assert result["status"] == "ATIVA"
    assert result["registered_name"] == "ACME LTDA"
    assert result["opening_year"] == 2020


@respx.mock
@pytest.mark.asyncio
async def test_gupy_returns_job_list_for_company():
    respx.get("https://api.gupy.io/api/v1/jobs").mock(
        return_value=httpx.Response(200, json={
            "data": [
                {"name": "Analista de Dados", "id": 1},
                {"name": "Backend Engineer", "id": 2},
            ]
        })
    )
    from clients.gupy import GupyClient
    client = GupyClient()
    result = await client.find_jobs("Acme Corp")
    assert len(result) == 2
    assert result[0]["name"] == "Analista de Dados"
