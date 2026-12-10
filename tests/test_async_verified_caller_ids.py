"""The mirror of tests/test_verified_caller_ids.py, for `AsyncRingivo`.

The async methods are siblings of the sync ones rather than wrappers, so
the path, the method and the body each one sends are their own code and get
their own assertions here. The body builders, the key header and the answer
readers are the halves the two share, and test_verified_caller_ids.py
covers their edges.
"""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
import respx

from ringivo import ApiError, AsyncRingivo, is_retryable

BASE_URL = "https://api.yourprovider.example"
TOKEN_URL = f"{BASE_URL}/oauth/token"
TENANT = "0198c4a1-3d4e-7f50-a1b2-c3d4e5f6a7b8"
CALLER_ID = "9c2d1a44-6e0b-5f3a-8b17-42d0c9e5a731"
CUSTOMER_ID = "0198c4a1-2b3c-7d4e-8f50-1a2b3c4d5e6f"
COLLECTION_URL = f"{BASE_URL}/v1/verified-caller-ids"
ONE_URL = f"{COLLECTION_URL}/{CALLER_ID}"
JSONAPI = "application/vnd.api+json"

SCOPES = ["caller-ids:read", "caller-ids:write"]

COLLECTION = "/v1/verified-caller-ids"
SUBSCRIBERS = "/v1/verified-caller-ids/{verifiedCallerId}/subscribers"
SEND_CODE = "/v1/verified-caller-ids/{verifiedCallerId}/send-code"
VERIFY = "/v1/verified-caller-ids/{verifiedCallerId}/verify"


@pytest.fixture(autouse=True)
def _token(respx_mock: respx.MockRouter) -> None:
    """Every test here needs a credential to have been minted, not tested."""
    respx_mock.post(TOKEN_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "token_type": "Bearer",
                "access_token": "tok",
                "expires_in": 900,
                "scope": " ".join(SCOPES),
                "scopes": SCOPES,
            },
        )
    )


@pytest.fixture
def client() -> AsyncRingivo:
    return AsyncRingivo(
        base_url=BASE_URL,
        client_id="cid",
        client_secret="csecret",
        tenant=TENANT,
        scopes=SCOPES,
    )


def _answer(spec: dict[str, Any], path: str, method: str, status: str) -> dict[str, Any]:
    """One response example of the vendored spec, as the server would send it."""
    return spec["paths"][path][method]["responses"][status]["content"][JSONAPI]["example"]


@pytest.mark.anyio
async def test_list_sends_its_filters(
    respx_mock: respx.MockRouter, client: AsyncRingivo, openapi_spec: dict[str, Any]
) -> None:
    answer = _answer(openapi_spec, COLLECTION, "get", "200")
    route = respx_mock.get(COLLECTION_URL).mock(return_value=httpx.Response(200, json=answer))

    async with client:
        page = await client.verified_caller_ids.list(customer=CUSTOMER_ID, state="unverified")

    params = route.calls.last.request.url.params
    assert params["filter[customer]"] == CUSTOMER_ID
    assert params["filter[state]"] == "unverified"
    assert page[0].id == answer["data"][0]["id"]


@pytest.mark.anyio
async def test_get_reads_one_caller_id(
    respx_mock: respx.MockRouter, client: AsyncRingivo, openapi_spec: dict[str, Any]
) -> None:
    answer = _answer(openapi_spec, COLLECTION, "post", "201")
    route = respx_mock.get(ONE_URL).mock(return_value=httpx.Response(200, json=answer))

    async with client:
        caller_id = await client.verified_caller_ids.get(CALLER_ID)

    assert route.called
    assert caller_id.id == CALLER_ID
    assert caller_id.customer_id == CUSTOMER_ID


@pytest.mark.anyio
async def test_create_sends_the_document_and_no_key(
    respx_mock: respx.MockRouter, client: AsyncRingivo, openapi_spec: dict[str, Any]
) -> None:
    answer = _answer(openapi_spec, COLLECTION, "post", "201")
    route = respx_mock.post(COLLECTION_URL).mock(return_value=httpx.Response(201, json=answer))

    async with client:
        caller_id = await client.verified_caller_ids.create(
            customer=CUSTOMER_ID,
            e164="+15105550119",
            label="Oakland office",
            right_to_use_confirmed=True,
        )

    request = route.calls.last.request
    assert json.loads(request.content) == {
        "data": {
            "type": "verified-caller-ids",
            "attributes": {
                "e164": "+15105550119",
                "label": "Oakland office",
                "rightToUseConfirmed": True,
            },
            "relationships": {"customer": {"data": {"type": "customers", "id": CUSTOMER_ID}}},
        }
    }
    assert request.headers["content-type"] == JSONAPI
    assert "idempotency-key" not in request.headers
    assert caller_id.state == "unverified"


@pytest.mark.anyio
async def test_update_sends_the_label(respx_mock: respx.MockRouter, client: AsyncRingivo) -> None:
    route = respx_mock.patch(ONE_URL).mock(
        return_value=httpx.Response(
            200, json={"data": {"type": "verified-caller-ids", "id": CALLER_ID}}
        )
    )

    async with client:
        await client.verified_caller_ids.update(CALLER_ID, label="Front desk")

    assert json.loads(route.calls.last.request.content) == {
        "data": {
            "type": "verified-caller-ids",
            "id": CALLER_ID,
            "attributes": {"label": "Front desk"},
        }
    }


@pytest.mark.anyio
async def test_delete_removes_the_caller_id(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    route = respx_mock.delete(ONE_URL).mock(return_value=httpx.Response(204))

    async with client:
        assert await client.verified_caller_ids.delete(CALLER_ID) is None

    assert route.called


@pytest.mark.anyio
async def test_subscribers_reads_the_users(
    respx_mock: respx.MockRouter, client: AsyncRingivo, openapi_spec: dict[str, Any]
) -> None:
    answer = _answer(openapi_spec, SUBSCRIBERS, "get", "200")
    route = respx_mock.get(f"{ONE_URL}/subscribers").mock(
        return_value=httpx.Response(200, json=answer)
    )

    async with client:
        page = await client.verified_caller_ids.subscribers(CALLER_ID, page_size=5)

    assert route.calls.last.request.url.params["page[size]"] == "5"
    assert page[0].caller_id_number == "+14155550142"


@pytest.mark.anyio
async def test_send_code_sends_flat_json_a_key_and_reads_a_replay(
    respx_mock: respx.MockRouter, client: AsyncRingivo, openapi_spec: dict[str, Any]
) -> None:
    answer = _answer(openapi_spec, SEND_CODE, "post", "200")
    route = respx_mock.post(f"{ONE_URL}/send-code").mock(
        side_effect=[
            httpx.Response(200, json=answer),
            httpx.Response(200, json=answer, headers={"Idempotent-Replay": "true"}),
        ]
    )

    async with client:
        fresh = await client.verified_caller_ids.send_code(CALLER_ID, code_method="text")
        replayed = await client.verified_caller_ids.send_code(
            CALLER_ID, code_method="text", idempotency_key="job-77-code-1"
        )

    first, second = (call.request for call in route.calls)
    assert json.loads(first.content) == {"codeMethod": "text"}
    assert first.headers["content-type"] == "application/json"
    assert first.headers["Idempotency-Key"]
    assert second.headers["Idempotency-Key"] == "job-77-code-1"
    assert fresh.idempotent_replay is False
    assert replayed.idempotent_replay is True


@pytest.mark.anyio
async def test_verify_sends_the_code_with_no_key(
    respx_mock: respx.MockRouter, client: AsyncRingivo, openapi_spec: dict[str, Any]
) -> None:
    answer = _answer(openapi_spec, VERIFY, "post", "200")
    route = respx_mock.post(f"{ONE_URL}/verify").mock(return_value=httpx.Response(200, json=answer))

    async with client:
        verified = await client.verified_caller_ids.verify(CALLER_ID, code="407193")

    request = route.calls.last.request
    assert json.loads(request.content) == {"code": "407193"}
    assert "idempotency-key" not in request.headers
    assert verified.state == "verified"


@pytest.mark.anyio
async def test_a_refusal_is_an_api_error(
    respx_mock: respx.MockRouter, client: AsyncRingivo, openapi_spec: dict[str, Any]
) -> None:
    refusal = _answer(openapi_spec, VERIFY, "post", "422")
    respx_mock.post(f"{ONE_URL}/verify").mock(return_value=httpx.Response(422, json=refusal))

    async with client:
        with pytest.raises(ApiError) as caught:
            await client.verified_caller_ids.verify(CALLER_ID, code="000000")

    assert caught.value.code == "verification_code_wrong"
    assert is_retryable(caught.value) is False
