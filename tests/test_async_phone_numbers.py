"""The outbound caller name again, awaited, and asserted on the WIRE.

The mirror of tests/test_phone_numbers.py. `AsyncPhoneNumbers` is a sibling of
`PhoneNumbers` rather than a wrapper around it, so the path it builds and the
body it sends are its own code and get their own assertions.
"""

from __future__ import annotations

import json

import httpx
import pytest
import respx

from ringivo import ApiError, AsyncRingivo

BASE_URL = "https://api.yourprovider.example"
TOKEN_URL = f"{BASE_URL}/oauth/token"
NUMBER_ID = "0198c4a1-8b20-7a4f-9e35-6a7b8c9d0e1f"
NAME_URL = f"{BASE_URL}/v1/phone-numbers/{NUMBER_ID}/outbound-caller-name"
TENANT = "0198c4a1-3d4e-7f50-a1b2-c3d4e5f6a7b8"

SCOPES = ["numbers:update"]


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


@pytest.mark.anyio
async def test_set_sends_the_name_as_one_flat_json_member(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    route = respx_mock.post(NAME_URL).mock(return_value=httpx.Response(204))

    await client.phone_numbers.set_outbound_caller_name(NUMBER_ID, name="Harbor Dental")

    request = route.calls.last.request
    assert json.loads(request.content) == {"name": "Harbor Dental"}
    assert request.headers["content-type"] == "application/json"


@pytest.mark.anyio
async def test_a_number_that_cannot_have_a_name_is_a_409_with_its_code(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    respx_mock.post(NAME_URL).mock(
        return_value=httpx.Response(
            409,
            json={
                "errors": [
                    {
                        "status": "409",
                        "code": "outbound_caller_name_not_available",
                        "title": "Conflict",
                    }
                ]
            },
        )
    )

    with pytest.raises(ApiError) as caught:
        await client.phone_numbers.set_outbound_caller_name(NUMBER_ID, name="Harbor Dental")

    assert caught.value.status_code == 409
    assert caught.value.code == "outbound_caller_name_not_available"


@pytest.mark.anyio
async def test_remove_sends_a_delete_with_no_body(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    route = respx_mock.delete(NAME_URL).mock(return_value=httpx.Response(204))

    await client.phone_numbers.remove_outbound_caller_name(NUMBER_ID)

    assert route.call_count == 1
    assert route.calls.last.request.content == b""
