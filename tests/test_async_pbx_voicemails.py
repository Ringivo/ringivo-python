"""A subscriber's voicemail again, awaited, and asserted on the WIRE.

The mirror of tests/test_pbx_voicemails.py. `AsyncPbxVoicemails` is a
sibling of `PbxVoicemails`, not a wrapper around it, so the request it
builds and the download it sends are its own code and get their own
assertions. The list reader and the link check are shared, and are
asserted in the sync file.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

import httpx
import pytest
import respx

from ringivo import (
    ApiError,
    AsyncRingivo,
    Voicemail,
    VoicemailTranscript,
    __version__,
    is_retryable,
)

BASE_URL = "https://api.yourprovider.example"
TOKEN_URL = f"{BASE_URL}/oauth/token"
SUBSCRIBER_ID = "6f98cc5d-5248-5100-9967-8606e2993077"
KEY = "vm-20261209153012004211-6cc082866aafdc5dee7a480c2d339c76"
VOICEMAILS_URL = f"{BASE_URL}/v1/pbx/subscribers/{SUBSCRIBER_ID}/voicemails"
VOICEMAIL_URL = f"{VOICEMAILS_URL}/{KEY}"
CONTENT_URL = (
    f"{VOICEMAIL_URL}/content?domain=acme.example&expires=1796942339&user=101&signature=c2lnbmVk"
)
TENANT = "0198c4a1-3d4e-7f50-a1b2-c3d4e5f6a7b8"
SCOPES = ["pbx-voicemails:read"]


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
        base_url=BASE_URL, client_id="cid", client_secret="csecret", tenant=TENANT, scopes=SCOPES
    )


def _resource(**attributes: object) -> dict[str, Any]:
    """One voicemail as the `getVoicemail` example has it."""
    return {
        "type": "voicemails",
        "id": f"{SUBSCRIBER_ID}:{KEY}",
        "attributes": {
            "state": "saved",
            "mailbox": "101",
            "domain": "acme.example",
            "fromNumber": "+15125550100",
            "fromName": "Ada Lovelace",
            "recordedAt": "2026-12-09T15:30:12Z",
            "durationSeconds": 44,
            "forwardedFrom": None,
            "key": KEY,
            "transcriptStatus": "none",
            **attributes,
        },
        "relationships": {"subscriber": {"data": {"type": "subscribers", "id": SUBSCRIBER_ID}}},
    }


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("state", "sent"),
    [(None, None), ("new", "new"), (["new", "saved"], "new,saved")],
)
async def test_list_sends_the_state_filter_and_reads_the_mailbox(
    client: AsyncRingivo,
    respx_mock: respx.MockRouter,
    state: str | list[str] | None,
    sent: str | None,
) -> None:
    route = respx_mock.get(VOICEMAILS_URL).mock(
        return_value=httpx.Response(200, json={"data": [_resource()], "meta": {"truncated": True}})
    )

    async with client:
        mailbox = await client.pbx.voicemails.list(SUBSCRIBER_ID, state=state)

    request = route.calls.last.request
    assert request.url.params.get("filter[state]") == sent
    assert request.headers["authorization"] == "Bearer tok"
    assert [voicemail.key for voicemail in mailbox] == [KEY]
    assert mailbox[0].state == "saved"
    assert mailbox.truncated is True


@pytest.mark.anyio
async def test_get_reads_one_voicemail_with_its_link(
    client: AsyncRingivo, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get(VOICEMAIL_URL).mock(
        return_value=httpx.Response(
            200,
            json={"data": _resource(contentType="audio/wav", contentUrl=CONTENT_URL)},
        )
    )

    async with client:
        voicemail = await client.pbx.voicemails.get(SUBSCRIBER_ID, KEY)

    assert voicemail.subscriber_id == SUBSCRIBER_ID
    assert voicemail.content_type == "audio/wav"
    assert voicemail.content_url == CONTENT_URL


@pytest.mark.anyio
async def test_transcript_reads_the_plain_text_of_its_own_sub_resource(
    client: AsyncRingivo, respx_mock: respx.MockRouter
) -> None:
    route = respx_mock.get(f"{VOICEMAIL_URL}/transcript").mock(
        return_value=httpx.Response(
            200,
            json={
                "data": {
                    "type": "voicemail-transcripts",
                    "id": f"{SUBSCRIBER_ID}:{KEY}",
                    "attributes": {
                        "text": "Please call me back.",
                        "language": "en-US",
                        "createdAt": "2026-12-09T15:31:02Z",
                    },
                    "relationships": {
                        "voicemail": {
                            "data": {"type": "voicemails", "id": f"{SUBSCRIBER_ID}:{KEY}"}
                        }
                    },
                }
            },
        )
    )

    async with client:
        transcript = await client.pbx.voicemails.transcript(SUBSCRIBER_ID, KEY)

    assert isinstance(transcript, VoicemailTranscript)
    assert route.calls.last.request.headers["authorization"] == "Bearer tok"
    assert transcript.text == "Please call me back."
    assert transcript.language == "en-US"
    assert transcript.voicemail_id == f"{SUBSCRIBER_ID}:{KEY}"


@pytest.mark.anyio
async def test_a_voicemail_we_did_not_transcribe_is_a_404_voicemail_transcript_not_found(
    client: AsyncRingivo, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get(f"{VOICEMAIL_URL}/transcript").respond(
        404, json={"errors": [{"status": "404", "code": "voicemail_transcript_not_found"}]}
    )

    async with client:
        with pytest.raises(ApiError) as caught:
            await client.pbx.voicemails.transcript(SUBSCRIBER_ID, KEY)

    assert caught.value.code == "voicemail_transcript_not_found"


@pytest.mark.anyio
@pytest.mark.parametrize("key", ["", ".", ".."])
async def test_get_refuses_a_key_that_is_not_one_segment_before_any_request(
    client: AsyncRingivo, respx_mock: respx.MockRouter, key: str
) -> None:
    route = respx_mock.route(host="api.yourprovider.example", method="GET")

    async with client:
        with pytest.raises(ValueError, match="voicemail id"):
            await client.pbx.voicemails.get(SUBSCRIBER_ID, key)

    assert not route.called


@pytest.mark.anyio
async def test_the_phone_system_not_answering_is_a_retryable_503(
    client: AsyncRingivo, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get(VOICEMAIL_URL).respond(
        503,
        json={"errors": [{"status": "503", "code": "voicemail_source_unavailable"}]},
        headers={"Retry-After": "7"},
    )

    async with client:
        with pytest.raises(ApiError) as caught:
            await client.pbx.voicemails.get(SUBSCRIBER_ID, KEY)

    assert caught.value.code == "voicemail_source_unavailable"
    assert caught.value.retry_after == 7
    assert is_retryable(caught.value) is True


@pytest.mark.anyio
async def test_download_follows_the_link_without_the_bearer(
    client: AsyncRingivo, respx_mock: respx.MockRouter
) -> None:
    audio = respx_mock.get(CONTENT_URL).mock(
        return_value=httpx.Response(200, content=b"RIFF\x24\x00\x00\x00WAVE")
    )
    voicemail = Voicemail._from_resource(_resource(contentUrl=CONTENT_URL))

    async with client:
        content = await client.pbx.voicemails.download(voicemail)

    assert content == b"RIFF\x24\x00\x00\x00WAVE"
    sent = audio.calls.last.request
    assert "authorization" not in sent.headers
    assert sent.headers["user-agent"] == f"Ringivo/Python {__version__}"
    assert str(sent.url) == CONTENT_URL


@pytest.mark.anyio
async def test_download_refuses_a_listed_voicemail_before_any_request(
    client: AsyncRingivo, respx_mock: respx.MockRouter
) -> None:
    route = respx_mock.route(host="api.yourprovider.example", method="GET")
    listed = Voicemail._from_resource(_resource())

    async with client:
        with pytest.raises(ValueError, match="no download link"):
            await client.pbx.voicemails.download(listed)

    assert not route.called


@pytest.mark.anyio
async def test_an_expired_link_is_a_403(client: AsyncRingivo, respx_mock: respx.MockRouter) -> None:
    respx_mock.get(CONTENT_URL).respond(
        403, json={"errors": [{"status": "403", "title": "Invalid signature."}]}
    )
    voicemail = Voicemail._from_resource(_resource(contentUrl=CONTENT_URL))

    async with client:
        with pytest.raises(ApiError) as caught:
            await client.pbx.voicemails.download(voicemail)

    assert caught.value.status_code == 403
    assert is_retryable(caught.value) is False


@pytest.mark.anyio
async def test_save_posts_no_body_and_reads_the_saved_voicemail(
    client: AsyncRingivo, respx_mock: respx.MockRouter
) -> None:
    route = respx_mock.post(f"{VOICEMAIL_URL}/save").mock(
        return_value=httpx.Response(200, json={"data": _resource(state="saved")})
    )

    async with client:
        voicemail = await client.pbx.voicemails.save(SUBSCRIBER_ID, KEY)

    assert route.calls.last.request.content == b""
    assert voicemail.state == "saved"
    assert voicemail.content_url is None


@pytest.mark.anyio
async def test_delete_sends_a_delete_and_answers_none_on_204(
    client: AsyncRingivo, respx_mock: respx.MockRouter
) -> None:
    route = respx_mock.delete(VOICEMAIL_URL).mock(return_value=httpx.Response(204))

    async with client:
        answer = await client.pbx.voicemails.delete(SUBSCRIBER_ID, KEY)

    assert answer is None
    assert route.call_count == 1


@pytest.mark.anyio
async def test_a_move_the_mailbox_did_not_show_is_a_retryable_503_sent_once(
    client: AsyncRingivo, respx_mock: respx.MockRouter
) -> None:
    route = respx_mock.delete(VOICEMAIL_URL).respond(
        503,
        json={"errors": [{"status": "503", "code": "voicemail_source_unavailable"}]},
        headers={"Retry-After": "5"},
    )

    async with client:
        with pytest.raises(ApiError) as caught:
            await client.pbx.voicemails.delete(SUBSCRIBER_ID, KEY)

    assert caught.value.code == "voicemail_source_unavailable"
    assert caught.value.retry_after == 5
    assert is_retryable(caught.value) is True
    assert route.call_count == 1


_NAMED_CALLS: dict[str, Callable[..., Awaitable[object]]] = {
    "get": lambda client, **options: client.pbx.voicemails.get(SUBSCRIBER_ID, KEY, **options),
    "transcript": lambda client, **options: client.pbx.voicemails.transcript(
        SUBSCRIBER_ID, KEY, **options
    ),
    "save": lambda client, **options: client.pbx.voicemails.save(SUBSCRIBER_ID, KEY, **options),
    "delete": lambda client, **options: client.pbx.voicemails.delete(SUBSCRIBER_ID, KEY, **options),
}
_NAMED_URLS = {
    "get": ("GET", VOICEMAIL_URL),
    "transcript": ("GET", f"{VOICEMAIL_URL}/transcript"),
    "save": ("POST", f"{VOICEMAIL_URL}/save"),
    "delete": ("DELETE", VOICEMAIL_URL),
}


@pytest.mark.anyio
@pytest.mark.parametrize("call", sorted(_NAMED_CALLS))
@pytest.mark.parametrize(
    ("options", "query"),
    [
        ({"pbx_host": "core1-west.pbx.example"}, "?pbxHost=core1-west.pbx.example"),
        ({"pbx_host": None}, ""),
        ({}, ""),
    ],
)
async def test_pbx_host_is_one_query_parameter_and_none_sends_no_parameter(
    client: AsyncRingivo,
    respx_mock: respx.MockRouter,
    call: str,
    options: dict[str, Any],
    query: str,
) -> None:
    method, url = _NAMED_URLS[call]
    route = respx_mock.route(host="api.yourprovider.example", path__startswith="/v1/").respond(
        200, json={"data": _resource()}
    )

    async with client:
        await _NAMED_CALLS[call](client, **options)

    request = route.calls.last.request
    assert request.method == method
    assert str(request.url) == f"{url}{query}"
