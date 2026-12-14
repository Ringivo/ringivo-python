"""The PBX surface again, awaited, and asserted on the WIRE.

The mirror of tests/test_pbx.py. `AsyncPbx` is a sibling of `Pbx` rather
than a wrapper around it, so the query strings and the request body it
writes are its own code and get their own assertions — the imported page
readers are the only halves the two share.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, cast

import httpx
import pytest
import respx

from ringivo import (
    ApiError,
    AsyncRingivo,
    CallRecord,
    CallRecordPage,
    PbxCall,
    PbxDevice,
    PbxSubscriber,
    PbxSubscriberPage,
    Recording,
    RecordingAudioMissingError,
    Transcript,
    TranscriptionCappedError,
    TranscriptChannel,
    TranscriptRequestLimitedError,
    TranscriptSegment,
)

BASE_URL = "https://api.yourprovider.example"
TOKEN_URL = f"{BASE_URL}/oauth/token"
USERS_URL = f"{BASE_URL}/v1/pbx/subscribers"
DEVICES_URL = f"{BASE_URL}/v1/pbx/devices"
CALL_RECORDS_URL = f"{BASE_URL}/v1/pbx/call-records"
USER_ID = "6f98cc5d-5248-5100-9967-8606e2993077"
USER_URL = f"{USERS_URL}/{USER_ID}"
CALLS_URL = f"{USER_URL}/calls"
DEVICE_ID = "92e7c8b3-9d9f-5286-86ac-f0d0c035e6c0"
DEVICE_URL = f"{DEVICES_URL}/{DEVICE_ID}"
CALL_RECORD_ID = "e4837703-48c1-5c9e-8699-bbaafb17bb84"
CALL_RECORD_URL = f"{CALL_RECORDS_URL}/{CALL_RECORD_ID}"
CALL_RECORD_RECORDINGS_URL = f"{CALL_RECORD_URL}/recordings"
CALL_RECORD_TRANSCRIPTS_URL = f"{CALL_RECORD_URL}/transcripts"
RECORDING_ID = "0198c9aa-1111-7000-8000-0000000000b1"
CALL_ID = "0198c7f2-1111-7000-8000-000000000001"
CUSTOMER_ID = "0198c4a1-2b3c-7d4e-8f50-1a2b3c4d5e6f"
TENANT = "0198c4a1-3d4e-7f50-a1b2-c3d4e5f6a7b8"
JSONAPI = "application/vnd.api+json"

SCOPES = ["pbx-users:read", "pbx-call-records:read", "pbx-transcripts:read", "pbx-calls:write"]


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


def _user_resource(*, attributes: dict[str, object] | None = None) -> dict[str, object]:
    """One resource object, with any attribute replaced.

    The overrides come in as a DICT rather than as `**kwargs`, unlike the
    fax suites' builders: a `**dict[str, object]` splat would read to a type
    checker as something that could also fill `relationships`.
    """
    merged: dict[str, object] = {
        "user": "101",
        "domain": "acme.example",
        "displayName": "Ann Perkins",
        "firstName": "Ann",
        "lastName": "Perkins",
        "email": "ann@acme.example",
        "scope": "Basic User",
        "group": "sales",
        "site": "HQ",
        "presence": "open",
        "callerIdNumber": "+14075550101",
        "callerIdName": "Ann Perkins",
        "timeZone": "US/Eastern",
        "createdAt": "2026-01-02 03:04:05",
        "updatedAt": "2026-09-01 10:00:00",
        "kind": "auto_attendant",
    }
    merged.update(attributes or {})
    return {
        "type": "subscribers",
        "id": USER_ID,
        "attributes": merged,
        "relationships": {
            "customer": {"data": {"type": "customers", "id": CUSTOMER_ID}},
            "devices": {"data": [{"type": "devices", "id": DEVICE_ID}]},
        },
    }


def _device_resource(*, attributes: dict[str, object] | None = None) -> dict[str, object]:
    merged: dict[str, object] = {
        "aor": "sip:101@acme.example",
        "user": "101",
        "domain": "acme.example",
        "mode": "register",
        "userAgent": "Polycom/6.4.2",
        "contact": "sip:101@198.51.100.7:5060",
        "transport": "udp",
        "receivedFrom": "198.51.100.7:5060",
        "registeredAt": "2026-09-14 08:00:00",
        "registrationExpiresAt": "2026-09-14 09:00:00",
        "registered": True,
        "autoAnswer": False,
        "createdAt": "2026-01-02 03:04:05",
    }
    merged.update(attributes or {})
    return {
        "type": "devices",
        "id": DEVICE_ID,
        "attributes": merged,
        "relationships": {
            "customer": {"data": {"type": "customers", "id": CUSTOMER_ID}},
            "subscriber": {"data": {"type": "subscribers", "id": USER_ID}},
        },
    }


def _call_record_resource(*, attributes: dict[str, object] | None = None) -> dict[str, object]:
    """One resource object, STANDARD TIER ONLY — no extended member present
    at all, the way the real API omits them when `fields[call-records]` was
    never sent.
    """
    merged: dict[str, object] = {
        "direction": "outbound",
        "disposition": "answered",
        "tenantId": TENANT,
        "domain": "acme.example",
        "territory": "acme-reseller",
        "fromNumber": "+14075550101",
        "fromExtension": "101",
        "fromName": "Ann Perkins",
        "toNumber": "+13025556789",
        "dialedNumber": "+13025556789",
        "routedByExtension": None,
        "answeringExtension": None,
        "startedAt": "2026-09-12T14:00:00Z",
        "answeredAt": "2026-09-12T14:00:04Z",
        "releasedAt": "2026-09-12T14:01:04Z",
        "durationSeconds": 64,
        "talkSeconds": 60,
        "releaseCode": "end",
        "releaseText": "Orig: Bye",
        "hasRecording": False,
        "recordingStatus": "processing",
        "transcriptStatus": None,
        "hidden": False,
    }
    merged.update(attributes or {})
    return {
        "type": "call-records",
        "id": CALL_RECORD_ID,
        "attributes": merged,
        "relationships": {
            "customer": {"data": {"type": "customers", "id": CUSTOMER_ID}},
            "fromSubscriber": {"data": {"type": "subscribers", "id": USER_ID}},
            "toSubscriber": {"data": None},
        },
    }


#: The EXTENDED tier's own values, layered onto `_call_record_resource()`'s
#: `attributes=` to simulate a response that named every one of them in
#: `fields[call-records]`.
_EXTENDED_ATTRIBUTES: dict[str, object] = {
    "vendorId": "20260912000000000001c0ffee0123456789abcdef",
    "origCallId": "orig-call-id-0001",
    "termCallId": "term-call-id-0001",
    "byAction": "ForwardNoAns",
    "terminatedTo": "sip:106@acme.example",
    "codec": "PCMU",
    "hostname": "sw-use1-03",
    "rawFromUri": "sip:101@acme.example",
    "rawFromUser": "101",
    "rawToUser": "13025556789",
    "rawRequestUser": "13025556789",
}


def _call_resource(*, attributes: dict[str, object] | None = None) -> dict[str, object]:
    merged: dict[str, object] = {
        "destination": "+13025046250",
        "callerId": None,
        "autoAnswer": False,
        "device": None,
        "status": "requested",
        "requestedAt": "2026-09-15T09:30:00+00:00",
    }
    merged.update(attributes or {})
    return {"type": "calls", "id": CALL_ID, "attributes": merged}


def _recording_resource(
    *, resource_id: str = RECORDING_ID, attributes: dict[str, object] | None = None
) -> dict[str, object]:
    """One `recordings` resource object, camelCase attributes and all."""
    merged: dict[str, object] = {
        "duration": 64,
        "byteSize": 512000,
        "sha256": "a" * 64,
        "superseded": False,
        "contentUrl": f"{BASE_URL}/v1/pbx/recordings-content/signed-token",
        "expiresAt": "2026-09-12T15:00:00Z",
        "contentType": "audio/wav",
        "recordingStatus": "available",
        "callRecordId": CALL_RECORD_ID,
    }
    merged.update(attributes or {})
    return {"type": "recordings", "id": resource_id, "attributes": merged}


def _transcript_resource(
    *, resource_id: str = RECORDING_ID, attributes: dict[str, object] | None = None
) -> dict[str, object]:
    """One `transcripts` resource object in the `ready` state."""
    merged: dict[str, object] = {
        "status": "ready",
        "language": "en-US",
        "duration": 64,
        "transcriptStatus": "available",
        "callRecordId": None,
    }
    merged.update(attributes or {})
    return {"type": "transcripts", "id": resource_id, "attributes": merged}


# -- subscribers -----------------------------------------------------------


@pytest.mark.anyio
async def test_subscribers_list_builds_the_filter_and_page_query(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    route = respx_mock.get(USERS_URL).mock(return_value=httpx.Response(200, json={"data": []}))

    async with client:
        page = await client.pbx.subscribers.list(
            customer=CUSTOMER_ID, user="101", search="perkins", page_size=100
        )

    request = route.calls.last.request
    params = request.url.params

    assert isinstance(page, PbxSubscriberPage)
    assert request.url.path == "/v1/pbx/subscribers"
    assert params["filter[customer]"] == CUSTOMER_ID
    assert params["filter[user]"] == "101"
    assert params["filter[search]"] == "perkins"
    assert params["page[size]"] == "100"
    assert "page[after]" not in params
    assert "filter[kind]" not in params
    assert "filter[hasDevices]" not in params
    assert request.headers["accept"] == JSONAPI


@pytest.mark.anyio
async def test_subscribers_list_sends_kind_and_has_devices(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    route = respx_mock.get(USERS_URL).mock(return_value=httpx.Response(200, json={"data": []}))

    async with client:
        await client.pbx.subscribers.list(kind=["user", "ai_agent"], has_devices=False)

    params = route.calls.last.request.url.params
    assert params["filter[kind]"] == "user,ai_agent"
    assert params["filter[hasDevices]"] == "false"


@pytest.mark.anyio
async def test_subscribers_list_walks_the_cursor_to_the_last_page(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    route = respx_mock.get(USERS_URL).mock(
        side_effect=[
            httpx.Response(
                200,
                json={
                    "data": [_user_resource()],
                    "meta": {"page": {"size": 1, "nextCursor": "cursor-2"}},
                },
            ),
            httpx.Response(
                200,
                json={
                    "data": [_user_resource(attributes={"user": "102"})],
                    "meta": {"page": {"size": 1, "nextCursor": None}},
                },
            ),
        ]
    )

    async with client:
        collected: list[PbxSubscriber] = []
        after: str | None = None
        while True:
            page = await client.pbx.subscribers.list(after=after)
            collected.extend(page)
            if page.next_cursor is None:
                break
            after = page.next_cursor

    assert [user.user for user in collected] == ["101", "102"]
    assert route.call_count == 2
    assert route.calls[1].request.url.params["page[after]"] == "cursor-2"


@pytest.mark.anyio
async def test_subscribers_get_reads_a_jsonapi_document_into_the_public_dataclass(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    respx_mock.get(USER_URL).mock(return_value=httpx.Response(200, json={"data": _user_resource()}))

    async with client:
        user = await client.pbx.subscribers.get(USER_ID)

    assert isinstance(user, PbxSubscriber)
    assert user.id == USER_ID
    assert user.user == "101"
    assert user.display_name == "Ann Perkins"
    assert user.presence == "open"
    assert user.customer_id == CUSTOMER_ID
    assert user.device_ids == (DEVICE_ID,)
    assert user.kind == "auto_attendant"
    # Text, not a `datetime`: the phone system has never published what
    # format it writes these in, so a parse here would be a guess.
    assert user.created_at == "2026-01-02 03:04:05"
    assert user.updated_at == "2026-09-01 10:00:00"


@pytest.mark.anyio
async def test_a_pbx_user_id_stays_inside_its_own_path_segment(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    route = respx_mock.route(host="api.yourprovider.example").mock(
        return_value=httpx.Response(200, json={"data": _user_resource()})
    )

    async with client:
        await client.pbx.subscribers.get("../../faxes/secret")

    assert route.calls.last.request.url.raw_path == b"/v1/pbx/subscribers/..%2F..%2Ffaxes%2Fsecret"


@pytest.mark.anyio
async def test_an_empty_pbx_user_id_is_refused_by_its_own_name(client: AsyncRingivo) -> None:
    async with client:
        with pytest.raises(ValueError, match="a PBX subscriber id is required"):
            await client.pbx.subscribers.get("")


@pytest.mark.anyio
async def test_a_pbx_user_outside_your_customers_domains_raises_a_typed_404(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    respx_mock.get(USER_URL).mock(
        return_value=httpx.Response(
            404,
            json={"errors": [{"status": "404", "title": "Not found", "code": "not_found"}]},
        )
    )

    async with client:
        with pytest.raises(ApiError) as caught:
            await client.pbx.subscribers.get(USER_ID)

    assert caught.value.status_code == 404
    assert caught.value.code == "not_found"


# -- devices ---------------------------------------------------------------


@pytest.mark.anyio
async def test_devices_list_builds_the_filter_and_page_query(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    route = respx_mock.get(DEVICES_URL).mock(return_value=httpx.Response(200, json={"data": []}))

    async with client:
        await client.pbx.devices.list(
            customer=CUSTOMER_ID,
            subscriber=USER_ID,
            registered=True,
            before="0198c4a1",
            page_size=50,
        )

    request = route.calls.last.request
    params = request.url.params

    assert request.url.path == "/v1/pbx/devices"
    assert params["filter[customer]"] == CUSTOMER_ID
    assert params["filter[subscriber]"] == USER_ID
    assert params["filter[registered]"] == "true"
    assert params["page[before]"] == "0198c4a1"
    assert params["page[size]"] == "50"
    assert "page[after]" not in params


@pytest.mark.anyio
async def test_devices_list_sends_registered_false_rather_than_dropping_it(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    # `False` is falsy and "not asked for" is not — the drop would turn
    # "what has expired" into "everything".
    route = respx_mock.get(DEVICES_URL).mock(return_value=httpx.Response(200, json={"data": []}))

    async with client:
        await client.pbx.devices.list(registered=False)

    assert route.calls.last.request.url.params["filter[registered]"] == "false"


@pytest.mark.anyio
async def test_devices_get_reads_a_jsonapi_document_into_the_public_dataclass(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    respx_mock.get(DEVICE_URL).mock(
        return_value=httpx.Response(200, json={"data": _device_resource()})
    )

    async with client:
        device = await client.pbx.devices.get(DEVICE_ID)

    assert isinstance(device, PbxDevice)
    assert device.id == DEVICE_ID
    assert device.aor == "sip:101@acme.example"
    assert device.user_agent == "Polycom/6.4.2"
    assert device.received_from == "198.51.100.7:5060"
    assert device.registered is True
    assert device.auto_answer is False
    assert device.registered_at == "2026-09-14 08:00:00"
    assert device.customer_id == CUSTOMER_ID
    assert device.subscriber_id == USER_ID


@pytest.mark.anyio
async def test_an_empty_pbx_device_id_is_refused_by_its_own_name(client: AsyncRingivo) -> None:
    async with client:
        with pytest.raises(ValueError, match="a PBX device id is required"):
            await client.pbx.devices.get("")


# -- call records ----------------------------------------------------------


@pytest.mark.anyio
async def test_call_records_list_builds_every_filter_and_the_page_query(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    route = respx_mock.get(CALL_RECORDS_URL).mock(
        return_value=httpx.Response(200, json={"data": []})
    )

    async with client:
        page = await client.pbx.call_records.list(
            customer=CUSTOMER_ID,
            started_after="2026-09-01T00:00:00Z",
            started_before="2026-09-30T23:59:59Z",
            direction="outbound",
            fields=["direction", "startedAt", "vendorId"],
            subscriber=USER_ID,
            call_id=CALL_ID,
            include_hidden=True,
            after="0198c4a1",
            page_size=100,
        )

    request = route.calls.last.request
    params = request.url.params

    assert isinstance(page, CallRecordPage)
    assert request.url.path == "/v1/pbx/call-records"
    assert params["filter[customer]"] == CUSTOMER_ID
    assert params["filter[startedAfter]"] == "2026-09-01T00:00:00Z"
    assert params["filter[startedBefore]"] == "2026-09-30T23:59:59Z"
    assert params["filter[direction]"] == "outbound"
    assert params["fields[call-records]"] == "direction,startedAt,vendorId"
    assert params["filter[subscriber]"] == USER_ID
    assert params["filter[callId]"] == CALL_ID
    assert params["filter[includeHidden]"] == "true"
    assert params["page[after]"] == "0198c4a1"
    assert params["page[size]"] == "100"
    assert "page[before]" not in params


@pytest.mark.anyio
async def test_call_records_list_refuses_a_bare_string_of_fields(client: AsyncRingivo) -> None:
    async with client:
        with pytest.raises(ValueError, match="fields must be a list of field names"):
            await cast(Any, client.pbx.call_records).list(fields="type")


@pytest.mark.anyio
async def test_call_records_list_no_longer_sends_a_disposition_filter(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    # The mirror of the sync test: the wire first, then the refusal.
    route = respx_mock.get(CALL_RECORDS_URL).mock(
        return_value=httpx.Response(200, json={"data": []})
    )

    refused = False
    async with client:
        try:
            await cast(Any, client.pbx.call_records).list(disposition="missed")
        except TypeError:
            refused = True

    sent = [call.request.url.params for call in route.calls]
    assert not any("filter[disposition]" in params for params in sent), (
        f"filter[disposition] reached the wire: {sent}"
    )
    assert refused, "list() accepted disposition= instead of refusing it"


@pytest.mark.anyio
async def test_call_records_list_sends_include_hidden_false_rather_than_dropping_it(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    route = respx_mock.get(CALL_RECORDS_URL).mock(
        return_value=httpx.Response(200, json={"data": []})
    )

    async with client:
        await client.pbx.call_records.list(include_hidden=False)

    assert route.calls.last.request.url.params["filter[includeHidden]"] == "false"


@pytest.mark.anyio
async def test_call_records_get_reads_the_standard_tier_and_the_three_instants(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    respx_mock.get(CALL_RECORD_URL).mock(
        return_value=httpx.Response(200, json={"data": _call_record_resource()})
    )

    async with client:
        record = await client.pbx.call_records.get(CALL_RECORD_ID)

    assert isinstance(record, CallRecord)
    assert record.id == CALL_RECORD_ID
    assert record.direction == "outbound"
    assert record.disposition == "answered"
    assert record.tenant_id == TENANT
    assert record.from_number == "+14075550101"
    assert record.to_number == "+13025556789"
    assert record.duration_seconds == 64
    assert record.talk_seconds == 60
    assert record.recording_status == "processing"
    assert record.transcript_status is None
    with pytest.warns(DeprecationWarning, match="read recording_status"):
        assert record.has_recording is False
    assert record.started_at == datetime(2026, 9, 12, 14, 0, 0, tzinfo=timezone.utc)
    assert record.answered_at == datetime(2026, 9, 12, 14, 0, 4, tzinfo=timezone.utc)
    assert record.released_at == datetime(2026, 9, 12, 14, 1, 4, tzinfo=timezone.utc)
    # The outbound leg resolves to a subscriber; the far end does not.
    assert record.from_subscriber_id == USER_ID
    assert record.to_subscriber_id is None
    # No `fields[call-records]` was sent, so the extended tier is untouched.
    assert record.vendor_id is None
    assert record.orig_call_id is None


@pytest.mark.anyio
async def test_call_records_get_reads_every_extended_field_when_the_server_sent_them(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    respx_mock.get(CALL_RECORD_URL).mock(
        return_value=httpx.Response(
            200, json={"data": _call_record_resource(attributes=_EXTENDED_ATTRIBUTES)}
        )
    )

    async with client:
        record = await client.pbx.call_records.get(CALL_RECORD_ID)

    assert record.vendor_id == "20260912000000000001c0ffee0123456789abcdef"
    assert record.orig_call_id == "orig-call-id-0001"
    assert record.term_call_id == "term-call-id-0001"
    assert record.by_action == "ForwardNoAns"
    assert record.terminated_to == "sip:106@acme.example"
    assert record.codec == "PCMU"
    assert record.hostname == "sw-use1-03"
    assert record.raw_from_uri == "sip:101@acme.example"
    assert record.raw_from_user == "101"
    assert record.raw_to_user == "13025556789"
    assert record.raw_request_user == "13025556789"


@pytest.mark.parametrize(
    ("call_direction", "disposition"),
    [
        ("inbound", "answered"),
        ("inbound", "missed"),
        ("outbound", "answered"),
        ("internal", "answered"),
    ],
)
@pytest.mark.anyio
async def test_every_type_and_its_disposition_round_trip(
    respx_mock: respx.MockRouter, client: AsyncRingivo, call_direction: str, disposition: str
) -> None:
    respx_mock.get(CALL_RECORD_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "data": _call_record_resource(
                    attributes={"direction": call_direction, "disposition": disposition}
                )
            },
        )
    )

    async with client:
        record = await client.pbx.call_records.get(CALL_RECORD_ID)

    assert record.direction == call_direction
    assert record.disposition == disposition


@pytest.mark.anyio
async def test_a_number_field_is_e164_or_null_never_an_extension_or_a_dial_code(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    # The async client's own version of the sync suite's assertion — a
    # sibling implementation rather than a wrapper, so it gets its own case.
    respx_mock.get(CALL_RECORD_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "data": _call_record_resource(
                    attributes={
                        "direction": "internal",
                        "fromNumber": None,
                        "fromExtension": "300",
                        "toNumber": None,
                        "dialedNumber": None,
                    }
                )
            },
        )
    )

    async with client:
        record = await client.pbx.call_records.get(CALL_RECORD_ID)

    assert record.from_number is None
    assert record.to_number is None
    assert record.dialed_number is None
    assert record.from_extension == "300"


@pytest.mark.anyio
async def test_a_range_wider_than_the_ceiling_is_the_servers_refusal_to_make(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    respx_mock.get(CALL_RECORDS_URL).mock(
        return_value=httpx.Response(
            400,
            json={
                "errors": [
                    {
                        "status": "400",
                        "code": "invalid_query",
                        "title": "Bad query",
                        "detail": "The date range may not be wider than 13 months.",
                        "meta": {"filter": {"maxMonths": 13}},
                    }
                ]
            },
        )
    )

    async with client:
        with pytest.raises(ApiError) as caught:
            await client.pbx.call_records.list(
                started_after="2020-01-01T00:00:00Z", started_before="2026-09-01T00:00:00Z"
            )

    assert caught.value.status_code == 400
    assert caught.value.errors[0].meta == {"filter": {"maxMonths": 13}}


@pytest.mark.anyio
async def test_an_empty_call_record_id_is_refused_by_its_own_name(client: AsyncRingivo) -> None:
    async with client:
        with pytest.raises(ValueError, match="a call record id is required"):
            await client.pbx.call_records.get("")


# -- call_records.recordings ------------------------------------------------


@pytest.mark.anyio
async def test_call_records_recordings_reads_every_field_into_the_public_dataclass(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    respx_mock.get(CALL_RECORD_RECORDINGS_URL).mock(
        return_value=httpx.Response(200, json={"data": [_recording_resource()]})
    )

    async with client:
        recordings = await client.pbx.call_records.recordings(CALL_RECORD_ID)

    assert isinstance(recordings, tuple)
    assert len(recordings) == 1
    recording = recordings[0]
    assert isinstance(recording, Recording)
    assert recording.id == RECORDING_ID
    assert not hasattr(recording, "ccc_id")
    assert recording.duration == 64
    assert recording.byte_size == 512000
    assert recording.sha256 == "a" * 64
    assert recording.superseded is False
    assert recording.content_url == f"{BASE_URL}/v1/pbx/recordings-content/signed-token"
    assert recording.expires_at == datetime(2026, 9, 12, 15, 0, tzinfo=timezone.utc)
    assert recording.content_type == "audio/wav"
    assert recording.recording_status == "available"
    assert recording.call_record_id == CALL_RECORD_ID


@pytest.mark.anyio
async def test_call_records_recordings_with_no_captures_is_an_empty_tuple_not_an_error(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    respx_mock.get(CALL_RECORD_RECORDINGS_URL).mock(
        return_value=httpx.Response(200, json={"data": []})
    )

    async with client:
        recordings = await client.pbx.call_records.recordings(CALL_RECORD_ID)

    assert recordings == ()


@pytest.mark.anyio
async def test_an_empty_call_record_id_is_refused_by_recordings(client: AsyncRingivo) -> None:
    async with client:
        with pytest.raises(ValueError, match="a call record id is required"):
            await client.pbx.call_records.recordings("")


@pytest.mark.anyio
async def test_a_call_record_outside_your_customers_domains_raises_a_typed_404_on_recordings(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    # 404 rather than 403, the same posture get() has: telling the two apart
    # would tell a caller that the call exists somewhere on the platform.
    respx_mock.get(CALL_RECORD_RECORDINGS_URL).mock(
        return_value=httpx.Response(
            404,
            json={"errors": [{"status": "404", "title": "Not found", "code": "not_found"}]},
        )
    )

    async with client:
        with pytest.raises(ApiError) as caught:
            await client.pbx.call_records.recordings(CALL_RECORD_ID)

    assert caught.value.status_code == 404
    assert caught.value.code == "not_found"


# -- call_records.transcripts ------------------------------------------------


@pytest.mark.anyio
async def test_call_records_transcripts_reads_the_ready_state_into_the_public_dataclass(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    respx_mock.get(CALL_RECORD_TRANSCRIPTS_URL).mock(
        return_value=httpx.Response(200, json={"data": [_transcript_resource()]})
    )

    async with client:
        transcripts = await client.pbx.call_records.transcripts(CALL_RECORD_ID)

    assert isinstance(transcripts, tuple)
    assert len(transcripts) == 1
    transcript = transcripts[0]
    assert isinstance(transcript, Transcript)
    assert transcript.id == RECORDING_ID
    assert transcript.language == "en-US"
    assert transcript.duration == 64
    assert transcript.transcript_status == "available"
    # The list does not serve the channels, like the segments.
    assert transcript.channels is None
    assert transcript.call_record_id is None


@pytest.mark.anyio
async def test_call_records_transcripts_reads_the_pending_state_with_every_other_field_none(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    respx_mock.get(CALL_RECORD_TRANSCRIPTS_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "data": [
                    _transcript_resource(
                        attributes={
                            "status": "pending",
                            "language": None,
                            "duration": None,
                            "transcriptStatus": "requested",
                        }
                    )
                ]
            },
        )
    )

    async with client:
        transcripts = await client.pbx.call_records.transcripts(CALL_RECORD_ID)

    transcript = transcripts[0]
    assert transcript.transcript_status == "requested"
    assert transcript.language is None
    assert transcript.channels is None


@pytest.mark.anyio
async def test_call_records_transcripts_with_no_captures_is_an_empty_tuple_not_an_error(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    respx_mock.get(CALL_RECORD_TRANSCRIPTS_URL).mock(
        return_value=httpx.Response(200, json={"data": []})
    )

    async with client:
        transcripts = await client.pbx.call_records.transcripts(CALL_RECORD_ID)

    assert transcripts == ()


@pytest.mark.anyio
async def test_an_empty_call_record_id_is_refused_by_transcripts(client: AsyncRingivo) -> None:
    async with client:
        with pytest.raises(ValueError, match="a call record id is required"):
            await client.pbx.call_records.transcripts("")


@pytest.mark.anyio
async def test_a_call_record_outside_your_customers_domains_raises_a_typed_404_on_transcripts(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    # 404 rather than 403, the same posture get() and recordings() have.
    respx_mock.get(CALL_RECORD_TRANSCRIPTS_URL).mock(
        return_value=httpx.Response(
            404,
            json={"errors": [{"status": "404", "title": "Not found", "code": "not_found"}]},
        )
    )

    async with client:
        with pytest.raises(ApiError) as caught:
            await client.pbx.call_records.transcripts(CALL_RECORD_ID)

    assert caught.value.status_code == 404
    assert caught.value.code == "not_found"


# -- call_records.transcript / request_transcript -----------------------------

CALL_RECORD_TRANSCRIPT_URL = f"{CALL_RECORD_TRANSCRIPTS_URL}/{RECORDING_ID}"


def _refusal(status: int, code: str, *, retry_after: str | None = None) -> httpx.Response:
    return httpx.Response(
        status,
        headers={"Retry-After": retry_after} if retry_after is not None else None,
        json={"errors": [{"status": str(status), "title": "Refused", "code": code}]},
    )


@pytest.mark.anyio
async def test_call_records_transcript_reads_one_transcript_with_its_segments(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    segments = [{"speaker": "Speaker 1", "channel": 1, "start": 0.08, "end": 2, "text": "Hello."}]
    respx_mock.get(CALL_RECORD_TRANSCRIPT_URL).mock(
        return_value=httpx.Response(
            200, json={"data": _transcript_resource(attributes={"segments": segments})}
        )
    )

    async with client:
        transcript = await client.pbx.call_records.transcript(CALL_RECORD_ID, RECORDING_ID)

    assert transcript.id == RECORDING_ID
    assert transcript.transcript_status == "available"
    assert transcript.segments == (
        TranscriptSegment(
            speaker="Speaker 1", channel=1, start=0.08, end=2.0, text="Hello.", raw=segments[0]
        ),
    )


@pytest.mark.anyio
async def test_call_records_transcript_reads_the_channels_with_and_without_a_role(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    channels = [
        {"channel": 0, "party": "1001", "role": "caller"},
        {"channel": 1, "party": "+14075550100", "role": "callee"},
    ]
    respx_mock.get(CALL_RECORD_TRANSCRIPT_URL).mock(
        return_value=httpx.Response(
            200, json={"data": _transcript_resource(attributes={"channels": channels})}
        )
    )

    async with client:
        transcript = await client.pbx.call_records.transcript(CALL_RECORD_ID, RECORDING_ID)

    assert transcript.channels == (
        TranscriptChannel(channel=0, party="1001", role="caller", raw=channels[0]),
        TranscriptChannel(channel=1, party="+14075550100", role="callee", raw=channels[1]),
    )


@pytest.mark.anyio
async def test_a_channel_with_no_role_on_the_wire_reads_none(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    respx_mock.get(CALL_RECORD_TRANSCRIPT_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "data": _transcript_resource(
                    attributes={"channels": [{"channel": 0, "party": "1001"}]}
                )
            },
        )
    )

    async with client:
        transcript = await client.pbx.call_records.transcript(CALL_RECORD_ID, RECORDING_ID)

    assert transcript.channels is not None
    (channel,) = transcript.channels
    assert (channel.channel, channel.party, channel.role) == (0, "1001", None)


@pytest.mark.anyio
async def test_a_mono_recording_has_an_empty_channels_tuple(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    respx_mock.get(CALL_RECORD_TRANSCRIPT_URL).mock(
        return_value=httpx.Response(
            200, json={"data": _transcript_resource(attributes={"channels": []})}
        )
    )

    async with client:
        transcript = await client.pbx.call_records.transcript(CALL_RECORD_ID, RECORDING_ID)

    assert transcript.channels == ()


@pytest.mark.anyio
async def test_request_transcript_posts_no_body_and_reads_the_pending_answer(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    route = respx_mock.post(CALL_RECORD_TRANSCRIPT_URL).mock(
        return_value=httpx.Response(
            202,
            json={
                "data": _transcript_resource(
                    attributes={"status": "pending", "transcriptStatus": "requested"}
                )
            },
        )
    )

    async with client:
        transcript = await client.pbx.call_records.request_transcript(CALL_RECORD_ID, RECORDING_ID)

    request = route.calls.last.request
    assert request.method == "POST"
    assert request.content == b""
    assert transcript.transcript_status == "requested"


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("status", "code", "retry_after", "expected_type", "expected_wait"),
    [
        (409, "recording_audio_missing", None, RecordingAudioMissingError, None),
        (429, "transcription_capped", "3600", TranscriptionCappedError, 3600),
        (429, "transcript_request_limited", "120", TranscriptRequestLimitedError, 120),
    ],
)
async def test_request_transcript_refusals_are_typed(
    respx_mock: respx.MockRouter,
    client: AsyncRingivo,
    status: int,
    code: str,
    retry_after: str | None,
    expected_type: type[ApiError],
    expected_wait: int | None,
) -> None:
    respx_mock.post(CALL_RECORD_TRANSCRIPT_URL).mock(
        return_value=_refusal(status, code, retry_after=retry_after)
    )

    async with client:
        with pytest.raises(expected_type) as caught:
            await client.pbx.call_records.request_transcript(CALL_RECORD_ID, RECORDING_ID)

    assert caught.value.status_code == status
    assert caught.value.code == code
    assert caught.value.retry_after == expected_wait


@pytest.mark.anyio
async def test_an_empty_recording_id_is_refused_by_its_own_name(client: AsyncRingivo) -> None:
    async with client:
        with pytest.raises(ValueError, match="a recording id is required"):
            await client.pbx.call_records.transcript(CALL_RECORD_ID, "")
        with pytest.raises(ValueError, match="a recording id is required"):
            await client.pbx.call_records.request_transcript(CALL_RECORD_ID, "")


# -- subscribers.call (click-to-dial) --------------------------------------


@pytest.mark.anyio
async def test_call_posts_a_jsonapi_document_under_the_users_own_path(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    route = respx_mock.post(CALLS_URL).mock(
        return_value=httpx.Response(202, json={"data": _call_resource()})
    )

    async with client:
        placed = await client.pbx.subscribers.call(USER_ID, destination="+13025046250")

    request = route.calls.last.request
    body = json.loads(request.content)

    assert request.url.path == f"/v1/pbx/subscribers/{USER_ID}/calls"
    assert request.headers["content-type"] == JSONAPI
    assert body["data"]["type"] == "calls"
    assert body["data"]["attributes"]["destination"] == "+13025046250"
    assert body["data"]["attributes"]["autoAnswer"] is False
    # Absent, not null — there is nothing to clear on a create.
    assert "callerId" not in body["data"]["attributes"]
    assert "device" not in body["data"]["attributes"]
    assert isinstance(placed, PbxCall)
    assert placed.status == "requested"


@pytest.mark.anyio
async def test_call_sends_every_optional_attribute_it_was_given(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    route = respx_mock.post(CALLS_URL).mock(
        return_value=httpx.Response(
            202,
            json={
                "data": _call_resource(
                    attributes={
                        # AS THE PLATFORM STORES IT — E.164 without the plus,
                        # which is not the spelling the request used.
                        "callerId": "14075550101",
                        "autoAnswer": True,
                        "device": DEVICE_ID,
                    }
                )
            },
        )
    )

    async with client:
        placed = await client.pbx.subscribers.call(
            USER_ID,
            destination="1002",
            caller_id="+14075550101",
            auto_answer=True,
            device=DEVICE_ID,
        )

    attributes = json.loads(route.calls.last.request.content)["data"]["attributes"]

    assert attributes == {
        "destination": "1002",
        "autoAnswer": True,
        "callerId": "+14075550101",
        "device": DEVICE_ID,
    }
    # The request went out WITH the plus; the answer is what the switch was
    # sent, which this platform stores as E.164 WITHOUT it.
    assert placed.caller_id == "14075550101"
    assert placed.id == CALL_ID
    assert placed.device == DEVICE_ID
    assert placed.auto_answer is True
    assert placed.requested_at == datetime(2026, 9, 15, 9, 30, 0, tzinfo=timezone.utc)


@pytest.mark.anyio
async def test_call_always_carries_an_idempotency_key_and_honours_the_one_given(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    # Required by the server (a 400 without one); generated fresh per call
    # when the caller passes none, sent as given when they do.
    route = respx_mock.post(CALLS_URL).mock(
        return_value=httpx.Response(202, json={"data": _call_resource()})
    )

    async with client:
        await client.pbx.subscribers.call(USER_ID, destination="+13025046250")
        await client.pbx.subscribers.call(USER_ID, destination="+13025046250")
        await client.pbx.subscribers.call(
            USER_ID, destination="+13025046250", idempotency_key="crm-task-8812-dial"
        )

    keys = [call.request.headers.get("Idempotency-Key") for call in route.calls]

    assert all(keys)
    assert keys[0] != keys[1], "a generated key must not repeat across calls"
    assert keys[2] == "crm-task-8812-dial"


@pytest.mark.anyio
async def test_call_sends_an_empty_key_as_given_rather_than_replacing_it(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    # AN EMPTY KEY IS SENT AS GIVEN, not swapped for a fresh one. The API
    # reads a blank key as a refusal (400 `idempotency_key_required`), never
    # as "no key"; a retry key that came out blank — a column defaulting to
    # "" — must fail loudly, not turn into a new key that does the act again.
    route = respx_mock.post(CALLS_URL).mock(
        return_value=httpx.Response(
            400, json={"errors": [{"status": "400", "code": "idempotency_key_required"}]}
        )
    )

    async with client:
        with pytest.raises(ApiError) as caught:
            await client.pbx.subscribers.call(
                USER_ID, destination="+13025046250", idempotency_key=""
            )

    assert route.calls.last.request.headers.get("Idempotency-Key") == ""
    assert caught.value.code == "idempotency_key_required"


@pytest.mark.anyio
async def test_a_key_reused_for_another_call_is_a_typed_422_naming_the_header(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    respx_mock.post(CALLS_URL).mock(
        return_value=httpx.Response(
            422,
            json={
                "errors": [
                    {
                        "status": "422",
                        "code": "idempotency_key_reused",
                        "title": "Idempotency-Key reused",
                        "source": {"header": "Idempotency-Key"},
                    }
                ]
            },
        )
    )

    async with client:
        with pytest.raises(ApiError) as caught:
            await client.pbx.subscribers.call(
                USER_ID, destination="+13025550000", idempotency_key="crm-task-8812-dial"
            )

    assert caught.value.status_code == 422
    assert caught.value.code == "idempotency_key_reused"
    assert caught.value.errors[0].source == {"header": "Idempotency-Key"}


@pytest.mark.anyio
async def test_call_sends_the_same_key_again_on_the_401_retry(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    # The 401 retry (async_auth.py) is the one request this client repeats by
    # itself, and a fresh key there would be a second phone call.
    route = respx_mock.post(CALLS_URL).mock(
        side_effect=[
            httpx.Response(401, json={"errors": [{"status": "401", "title": "Unauthorized"}]}),
            httpx.Response(202, json={"data": _call_resource()}),
        ]
    )

    async with client:
        placed = await client.pbx.subscribers.call(USER_ID, destination="+13025046250")

    keys = [call.request.headers.get("Idempotency-Key") for call in route.calls]

    assert route.call_count == 2
    assert keys[0]
    assert keys[0] == keys[1]
    assert placed.id == CALL_ID


@pytest.mark.anyio
async def test_call_reports_whether_the_server_replayed_an_earlier_call(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    route = respx_mock.post(CALLS_URL).mock(
        side_effect=[
            httpx.Response(
                202, json={"data": _call_resource()}, headers={"Idempotent-Replay": "true"}
            ),
            httpx.Response(202, json={"data": _call_resource()}),
        ]
    )

    async with client:
        replayed = await client.pbx.subscribers.call(
            USER_ID, destination="+13025046250", idempotency_key="crm-task-8812-dial"
        )
        fresh = await client.pbx.subscribers.call(USER_ID, destination="+13025046250")

    assert route.call_count == 2
    assert replayed.idempotent_replay is True
    assert fresh.idempotent_replay is False


@pytest.mark.anyio
async def test_a_device_that_is_not_this_users_is_refused_with_a_pointer(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    respx_mock.post(CALLS_URL).mock(
        return_value=httpx.Response(
            422,
            json={
                "errors": [
                    {
                        "status": "422",
                        "code": "validation_failed",
                        "title": "Unprocessable",
                        "detail": "The selected device is invalid.",
                        "source": {"pointer": "/data/attributes/device"},
                    }
                ]
            },
        )
    )

    async with client:
        with pytest.raises(ApiError) as caught:
            await client.pbx.subscribers.call(
                USER_ID, destination="+13025046250", device="0198c7f2-dead-7000-8000-000000000000"
            )

    assert caught.value.status_code == 422
    assert caught.value.errors[0].source == {"pointer": "/data/attributes/device"}


@pytest.mark.anyio
async def test_a_switch_that_refuses_the_call_arrives_as_a_502(
    respx_mock: respx.MockRouter, client: AsyncRingivo
) -> None:
    # The phone system's own refusal, relayed rather than translated: the
    # platform could not carry out a request it had already accepted as
    # well-formed, and the vendor's status is in `meta`.
    respx_mock.post(CALLS_URL).mock(
        return_value=httpx.Response(
            502,
            json={
                "errors": [
                    {
                        "status": "502",
                        "title": "Bad gateway",
                        "detail": "The phone system refused the call.",
                        "meta": {"vendor_status": 400},
                    }
                ]
            },
        )
    )

    async with client:
        with pytest.raises(ApiError) as caught:
            await client.pbx.subscribers.call(USER_ID, destination="+13025046250")

    assert caught.value.status_code == 502
    assert caught.value.errors[0].meta == {"vendor_status": 400}


@pytest.mark.anyio
async def test_an_empty_pbx_user_id_is_refused_before_a_phone_can_ring(
    client: AsyncRingivo,
) -> None:
    async with client:
        with pytest.raises(ValueError, match="a PBX subscriber id is required"):
            await client.pbx.subscribers.call("", destination="+13025046250")
