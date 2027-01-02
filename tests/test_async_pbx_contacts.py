"""Shared contacts again, awaited, and asserted on the WIRE.

The mirror of tests/test_pbx_contacts.py. `AsyncPbxContacts` shares the request
builders with `PbxContacts`, but the method and the path it sends them to are
its own code and get their own assertions.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

import httpx
import pytest
import respx

from ringivo import ApiError, AsyncRingivo, is_retryable

BASE_URL = "https://api.yourprovider.example"
TOKEN_URL = f"{BASE_URL}/oauth/token"
CONTACTS_URL = f"{BASE_URL}/v1/pbx/contacts"
CONTACT_ID = "9f2c1b7a-e04d-4f5f-8c3b-2a1d0e9f8a7b"
CONTACT_URL = f"{CONTACTS_URL}/{CONTACT_ID}"
CUSTOMER_ID = "0198c4a1-5e6f-7071-b283-4d5e6f708192"
TENANT = "0198c4a1-3d4e-7f50-a1b2-c3d4e5f6a7b8"
JSONAPI = "application/vnd.api+json"

SCOPES = ["pbx-contacts:read", "pbx-contacts:write"]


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


def _resource(**attributes: Any) -> dict[str, Any]:
    return {
        "type": "contacts",
        "id": CONTACT_ID,
        "attributes": {
            "firstName": "Ada",
            "lastName": "Lovelace",
            "email": "ada@example.com",
            "workNumber": "+15105550119",
            "mobileNumber": None,
            "homeNumber": None,
            "faxNumber": None,
            "updatedAt": "2027-01-02T08:00:05Z",
            **attributes,
        },
        "relationships": {"customer": {"data": {"type": "customers", "id": CUSTOMER_ID}}},
    }


@pytest.mark.anyio
async def test_create_names_the_customer_as_a_relationship_and_reads_the_answer(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    route = respx_mock.post(CONTACTS_URL).mock(
        return_value=httpx.Response(201, json={"data": _resource()})
    )

    contact = await client.pbx.contacts.create(
        customer=CUSTOMER_ID,
        first_name="Ada",
        last_name="Lovelace",
        work_number="+15105550119",
    )

    request = route.calls.last.request
    assert request.headers["content-type"] == JSONAPI
    assert json.loads(request.content) == {
        "data": {
            "type": "contacts",
            "attributes": {
                "firstName": "Ada",
                "lastName": "Lovelace",
                "workNumber": "+15105550119",
            },
            "relationships": {"customer": {"data": {"type": "customers", "id": CUSTOMER_ID}}},
        }
    }
    assert contact.id == CONTACT_ID
    assert (contact.first_name, contact.last_name) == ("Ada", "Lovelace")
    assert contact.email == "ada@example.com"
    assert contact.work_number == "+15105550119"
    assert (contact.mobile_number, contact.home_number, contact.fax_number) == (None, None, None)
    assert contact.updated_at == datetime(2027, 1, 2, 8, 0, 5, tzinfo=timezone.utc)
    assert contact.customer_id == CUSTOMER_ID


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("status", "code", "send_again"),
    [
        (409, "contact_exists", False),
        (500, "internal_error", False),
        (504, "destination_not_confirmed", True),
    ],
)
async def test_a_refused_create_carries_its_code_and_is_sent_once(
    respx_mock: respx.MockRouter, client: AsyncRingivo, status: int, code: str, send_again: bool
) -> None:
    route = respx_mock.post(CONTACTS_URL).mock(
        return_value=httpx.Response(
            status, json={"errors": [{"status": str(status), "code": code, "title": "Refused"}]}
        )
    )

    with pytest.raises(ApiError) as caught:
        await client.pbx.contacts.create(customer=CUSTOMER_ID, last_name="Lovelace")

    assert caught.value.code == code
    assert is_retryable(caught.value) is send_again
    assert route.call_count == 1


@pytest.mark.anyio
async def test_a_create_sends_the_callers_key_or_a_new_one_for_each_call(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    route = respx_mock.post(CONTACTS_URL).mock(
        return_value=httpx.Response(201, json={"data": _resource()})
    )

    await client.pbx.contacts.create(
        customer=CUSTOMER_ID, last_name="Lovelace", idempotency_key="clinic-7-contact-8812"
    )
    await client.pbx.contacts.create(customer=CUSTOMER_ID, last_name="Lovelace", idempotency_key="")
    await client.pbx.contacts.create(customer=CUSTOMER_ID, last_name="Lovelace")
    await client.pbx.contacts.create(customer=CUSTOMER_ID, last_name="Lovelace")

    given, empty, first, second = (call.request.headers["idempotency-key"] for call in route.calls)
    assert given == "clinic-7-contact-8812"
    assert b"clinic-7-contact-8812" not in route.calls[0].request.content
    # An empty key is the caller's: the API refuses it, and it never becomes a new one.
    assert empty == ""
    assert str(uuid.UUID(first)) == first
    assert first != second


@pytest.mark.anyio
async def test_update_sends_only_the_named_fields_and_keeps_a_none(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    route = respx_mock.patch(CONTACT_URL).mock(
        return_value=httpx.Response(
            200, json={"data": _resource(email=None, mobileNumber="+15105550142")}
        )
    )

    changed = await client.pbx.contacts.update(CONTACT_ID, email=None, mobile_number="+15105550142")

    request = route.calls.last.request
    assert request.headers["content-type"] == JSONAPI
    assert json.loads(request.content) == {
        "data": {
            "type": "contacts",
            "id": CONTACT_ID,
            "attributes": {"email": None, "mobileNumber": "+15105550142"},
        }
    }
    assert changed.email is None
    assert changed.mobile_number == "+15105550142"


@pytest.mark.anyio
async def test_an_update_that_names_no_field_is_refused_before_any_request(
    client: AsyncRingivo,
) -> None:
    with pytest.raises(ValueError, match="at least one field"):
        await client.pbx.contacts.update(CONTACT_ID)


@pytest.mark.anyio
async def test_list_sends_every_filter_and_reads_the_page(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    next_url = f"{CONTACTS_URL}?page%5Bafter%5D=c2"
    route = respx_mock.get(CONTACTS_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "data": [_resource()],
                "links": {"next": next_url},
                "meta": {"page": {"size": 1, "nextCursor": "c2"}},
            },
        )
    )

    page = await client.pbx.contacts.list(
        customer=CUSTOMER_ID,
        search="ada love",
        number="+15105550119",
        after="c1",
        page_size=1,
    )

    assert dict(route.calls.last.request.url.params) == {
        "page[after]": "c1",
        "page[size]": "1",
        "filter[customer]": CUSTOMER_ID,
        "filter[search]": "ada love",
        "filter[number]": "+15105550119",
    }
    assert [contact.last_name for contact in page] == ["Lovelace"]
    assert page.next_cursor == "c2"
    assert page.next_url == next_url


@pytest.mark.anyio
async def test_get_reads_one_and_delete_returns_none(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    respx_mock.get(CONTACT_URL).mock(return_value=httpx.Response(200, json={"data": _resource()}))
    removed = respx_mock.delete(CONTACT_URL).mock(return_value=httpx.Response(204))

    contact = await client.pbx.contacts.get(CONTACT_ID)
    await client.pbx.contacts.delete(CONTACT_ID)

    assert contact.last_name == "Lovelace"
    assert removed.call_count == 1
