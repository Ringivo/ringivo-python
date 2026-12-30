"""A subscriber's voicemail, asserted on the WIRE.

Four calls, and what is worth asserting differs between them:

- `list()` builds one query, `filter[state]`, from a word, a comma list or a
  list of words, and leaves it off for "all three". That is not observable
  from the return value. It also reads `meta.truncated`, the one sign that
  the mailbox held more than one read returns.
- `get()` reads the two members the list never carries: `content_type` and
  `content_url`. The link must stay out of `repr()`.
- `transcript()` reads our transcript of one voicemail from its own
  sub-resource, `.../voicemails/{key}/transcript`: plain text, no turns.
- `get()`, `transcript()`, `save()` and `delete()` take `pbx_host`, the
  server a voicemail webhook named. It is one query parameter, and a webhook
  with no host must send none.
- `download()` follows the link WITHOUT the bearer token. The link is on the
  same API host the token goes to, which is why that is asserted, and not
  assumed.

THE WIRE SHAPES ARE HAND COPIES of the examples in the API description of
the voicemail routes (`listVoicemails`, `getVoicemail`, `downloadVoicemail`,
`getVoicemailTranscript`).
They were written before the vendored `spec/openapi.yaml` carried these
routes. Three tests below read the description's own examples through the
`openapi_spec` fixture, so a sync that changes an example fails here; the
generated-types drift lock checks every member `Voicemail` and
`VoicemailTranscript` read.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest
import respx

from ringivo import (
    ApiError,
    Ringivo,
    Voicemail,
    VoicemailList,
    VoicemailTranscript,
    __version__,
    is_retryable,
    webhooks,
)
from ringivo._generated_types import VoicemailEvent, VoicemailTranscriptCreatedEvent

BASE_URL = "https://api.yourprovider.example"
TOKEN_URL = f"{BASE_URL}/oauth/token"
SUBSCRIBER_ID = "6f98cc5d-5248-5100-9967-8606e2993077"
KEY = "vm-20261209153012004211-6cc082866aafdc5dee7a480c2d339c76"
VOICEMAILS_URL = f"{BASE_URL}/v1/pbx/subscribers/{SUBSCRIBER_ID}/voicemails"
VOICEMAIL_URL = f"{VOICEMAILS_URL}/{KEY}"
TRANSCRIPT_URL = f"{VOICEMAIL_URL}/transcript"
CONTENT_URL = (
    f"{VOICEMAIL_URL}/content?domain=acme.example&expires=1796942339&user=101&signature=c2lnbmVk"
)
CALL_RECORD_ID = "0b0e5a4e-6f5c-5a1e-9d3c-2f4a8b1c7d90"
PBX_HOST = "core1-west.pbx.example"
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
def client() -> Ringivo:
    return Ringivo(
        base_url=BASE_URL, client_id="cid", client_secret="csecret", tenant=TENANT, scopes=SCOPES
    )


def _list_item(**attributes: object) -> dict[str, Any]:
    """One item of the list, as the `listVoicemails` example has it."""
    return {
        "type": "voicemails",
        "id": f"{SUBSCRIBER_ID}:{KEY}",
        "attributes": {
            "state": "new",
            "mailbox": "101",
            "domain": "acme.example",
            "fromNumber": "+15125550100",
            "fromName": "Ada Lovelace",
            "recordedAt": "2026-12-09T15:30:12Z",
            "durationSeconds": 44,
            "forwardedFrom": None,
            "key": KEY,
            "callRecordId": CALL_RECORD_ID,
            "transcriptStatus": "available",
            **attributes,
        },
        "relationships": {"subscriber": {"data": {"type": "subscribers", "id": SUBSCRIBER_ID}}},
        "links": {"self": VOICEMAIL_URL},
    }


def _read(**attributes: object) -> dict[str, Any]:
    """One voicemail as `getVoicemail` answers it: the list item plus its
    link and its media type."""
    read: dict[str, object] = {"contentType": "audio/wav", "contentUrl": CONTENT_URL}
    return {"data": _list_item(**{**read, **attributes})}


def _transcript(**attributes: object) -> dict[str, Any]:
    """One transcript as `getVoicemailTranscript` answers it."""
    return {
        "data": {
            "type": "voicemail-transcripts",
            "id": f"{SUBSCRIBER_ID}:{KEY}",
            "attributes": {
                "text": "Hi, it is Ada. Please call me back about the appointment.",
                "language": "en-US",
                "createdAt": "2026-12-09T15:31:02Z",
                **attributes,
            },
            "relationships": {
                "voicemail": {"data": {"type": "voicemails", "id": f"{SUBSCRIBER_ID}:{KEY}"}}
            },
            "links": {"self": TRANSCRIPT_URL},
        }
    }


def _spec_example(spec: dict[str, Any], path: str) -> dict[str, Any]:
    """The 200 example of one voicemail read, as the API description has it."""
    answer = spec["paths"][path]["get"]["responses"]["200"]["content"]["application/vnd.api+json"]
    example = answer["example"]
    assert isinstance(example, dict)
    return example


def _error(status: int, code: str | None) -> dict[str, Any]:
    error: dict[str, Any] = {"status": str(status), "title": "Refused"}
    if code is not None:
        error["code"] = code
    return {"errors": [error]}


# -- list -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("state", "sent"),
    [
        (None, None),
        ("new", "new"),
        ("new,saved", "new,saved"),
        (["saved", "deleted"], "saved,deleted"),
        ([], None),
    ],
)
def test_list_sends_the_state_filter_as_one_comma_list_or_leaves_it_off(
    client: Ringivo,
    respx_mock: respx.MockRouter,
    state: str | list[str] | None,
    sent: str | None,
) -> None:
    route = respx_mock.get(VOICEMAILS_URL).mock(return_value=httpx.Response(200, json={"data": []}))

    client.pbx.voicemails.list(SUBSCRIBER_ID, state=state)

    request = route.calls.last.request
    assert request.url.params.get("filter[state]") == sent
    assert request.headers["authorization"] == "Bearer tok"


def test_list_reads_every_item_newest_first_with_no_link(
    client: Ringivo, respx_mock: respx.MockRouter
) -> None:
    older = _list_item(
        key="vm-older", state="saved", recordedAt="2026-12-01T09:00:00Z", transcriptStatus="none"
    )
    respx_mock.get(VOICEMAILS_URL).mock(
        return_value=httpx.Response(200, json={"data": [_list_item(), older]})
    )

    mailbox = client.pbx.voicemails.list(SUBSCRIBER_ID)

    assert isinstance(mailbox, VoicemailList)
    assert [voicemail.key for voicemail in mailbox] == [KEY, "vm-older"]
    assert len(mailbox) == 2
    assert mailbox.truncated is False
    first = mailbox[0]
    assert first.id == f"{SUBSCRIBER_ID}:{KEY}"
    assert first.subscriber_id == SUBSCRIBER_ID
    assert first.state == "new"
    assert first.mailbox == "101"
    assert first.domain == "acme.example"
    assert first.from_number == "+15125550100"
    assert first.from_name == "Ada Lovelace"
    assert first.recorded_at is not None
    assert first.recorded_at.isoformat() == "2026-12-09T15:30:12+00:00"
    assert first.duration_seconds == 44
    assert first.forwarded_from is None
    assert first.call_record_id == CALL_RECORD_ID
    assert first.transcript_status == "available"
    # The list serves neither: None means "not served here".
    assert first.content_type is None
    assert first.content_url is None
    assert mailbox[1].state == "saved"


def test_the_descriptions_list_example_reads_into_voicemails(
    client: Ringivo, respx_mock: respx.MockRouter, openapi_spec: dict[str, Any]
) -> None:
    example = _spec_example(openapi_spec, "/v1/pbx/subscribers/{subscriber}/voicemails")
    respx_mock.get(VOICEMAILS_URL).mock(return_value=httpx.Response(200, json=example))

    mailbox = client.pbx.voicemails.list(SUBSCRIBER_ID)

    assert len(mailbox) == len(example["data"])
    first, wire = mailbox[0], example["data"][0]["attributes"]
    assert first.key == wire["key"]
    assert first.state == wire["state"]
    assert first.from_number == wire["fromNumber"]
    assert first.call_record_id == wire["callRecordId"]
    assert first.transcript_status == wire["transcriptStatus"]
    assert first.subscriber_id == example["data"][0]["relationships"]["subscriber"]["data"]["id"]


def test_list_reads_truncated_from_meta(client: Ringivo, respx_mock: respx.MockRouter) -> None:
    respx_mock.get(VOICEMAILS_URL).mock(
        return_value=httpx.Response(200, json={"data": [_list_item()], "meta": {"truncated": True}})
    )

    assert client.pbx.voicemails.list(SUBSCRIBER_ID).truncated is True


def test_an_empty_mailbox_is_an_empty_list_not_an_error(
    client: Ringivo, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get(VOICEMAILS_URL).mock(return_value=httpx.Response(200, json={"data": []}))

    mailbox = client.pbx.voicemails.list(SUBSCRIBER_ID, state="deleted")

    assert mailbox.voicemails == ()
    assert len(mailbox) == 0
    assert mailbox.truncated is False


# -- get --------------------------------------------------------------------------


def test_get_reads_the_link_and_the_media_type(
    client: Ringivo, respx_mock: respx.MockRouter
) -> None:
    route = respx_mock.get(VOICEMAIL_URL).mock(return_value=httpx.Response(200, json=_read()))

    voicemail = client.pbx.voicemails.get(SUBSCRIBER_ID, KEY)

    assert isinstance(voicemail, Voicemail)
    assert route.calls.last.request.headers["authorization"] == "Bearer tok"
    assert voicemail.key == KEY
    assert voicemail.subscriber_id == SUBSCRIBER_ID
    assert voicemail.content_type == "audio/wav"
    assert voicemail.content_url == CONTENT_URL


def test_the_descriptions_read_example_reads_into_a_voicemail(
    client: Ringivo, respx_mock: respx.MockRouter, openapi_spec: dict[str, Any]
) -> None:
    example = _spec_example(openapi_spec, "/v1/pbx/subscribers/{subscriber}/voicemails/{key}")
    respx_mock.get(VOICEMAIL_URL).mock(return_value=httpx.Response(200, json=example))

    voicemail = client.pbx.voicemails.get(SUBSCRIBER_ID, KEY)

    wire = example["data"]["attributes"]
    assert voicemail.key == wire["key"]
    assert voicemail.content_type == wire["contentType"]
    assert voicemail.content_url == wire["contentUrl"]
    assert voicemail.call_record_id == wire["callRecordId"]
    assert voicemail.duration_seconds == wire["durationSeconds"]
    assert voicemail.transcript_status == wire["transcriptStatus"]


# -- transcript -------------------------------------------------------------------


def test_transcript_reads_the_plain_text_of_its_own_sub_resource(
    client: Ringivo, respx_mock: respx.MockRouter
) -> None:
    route = respx_mock.get(TRANSCRIPT_URL).mock(
        return_value=httpx.Response(200, json=_transcript())
    )

    transcript = client.pbx.voicemails.transcript(SUBSCRIBER_ID, KEY)

    assert isinstance(transcript, VoicemailTranscript)
    assert route.calls.last.request.headers["authorization"] == "Bearer tok"
    assert transcript.id == f"{SUBSCRIBER_ID}:{KEY}"
    assert transcript.voicemail_id == f"{SUBSCRIBER_ID}:{KEY}"
    assert transcript.text == "Hi, it is Ada. Please call me back about the appointment."
    assert transcript.language == "en-US"
    assert transcript.created_at is not None
    assert transcript.created_at.isoformat() == "2026-12-09T15:31:02+00:00"


def test_the_descriptions_transcript_example_reads_into_a_transcript(
    client: Ringivo, respx_mock: respx.MockRouter, openapi_spec: dict[str, Any]
) -> None:
    example = _spec_example(
        openapi_spec, "/v1/pbx/subscribers/{subscriber}/voicemails/{key}/transcript"
    )
    respx_mock.get(TRANSCRIPT_URL).mock(return_value=httpx.Response(200, json=example))

    transcript = client.pbx.voicemails.transcript(SUBSCRIBER_ID, KEY)

    wire = example["data"]
    assert transcript.id == wire["id"]
    assert transcript.text == wire["attributes"]["text"]
    assert transcript.language == wire["attributes"]["language"]
    assert transcript.voicemail_id == wire["relationships"]["voicemail"]["data"]["id"]


def test_a_message_with_no_speech_has_an_empty_text_not_none(
    client: Ringivo, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get(TRANSCRIPT_URL).mock(return_value=httpx.Response(200, json=_transcript(text="")))

    assert client.pbx.voicemails.transcript(SUBSCRIBER_ID, KEY).text == ""


def test_a_voicemail_we_did_not_transcribe_is_a_404_voicemail_transcript_not_found(
    client: Ringivo, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get(TRANSCRIPT_URL).respond(404, json=_error(404, "voicemail_transcript_not_found"))

    with pytest.raises(ApiError) as caught:
        client.pbx.voicemails.transcript(SUBSCRIBER_ID, KEY)

    assert caught.value.status_code == 404
    assert caught.value.code == "voicemail_transcript_not_found"
    assert is_retryable(caught.value) is False


def test_transcript_keeps_the_key_inside_its_own_path_segment(
    client: Ringivo, respx_mock: respx.MockRouter
) -> None:
    route = respx_mock.route(host="api.yourprovider.example", method="GET").respond(
        404, json=_error(404, "voicemail_not_found")
    )

    with pytest.raises(ApiError):
        client.pbx.voicemails.transcript(SUBSCRIBER_ID, "../../devices")

    assert route.calls.last.request.url.raw_path == (
        f"/v1/pbx/subscribers/{SUBSCRIBER_ID}/voicemails/..%2F..%2Fdevices/transcript".encode()
    )


def test_a_forwarded_copy_names_the_mailbox_it_came_from_and_a_non_number_caller_is_none(
    client: Ringivo, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get(VOICEMAIL_URL).mock(
        return_value=httpx.Response(200, json=_read(forwardedFrom="102", fromNumber=None))
    )

    voicemail = client.pbx.voicemails.get(SUBSCRIBER_ID, KEY)

    assert voicemail.forwarded_from == "102"
    assert voicemail.from_number is None


def test_a_voicemail_whose_call_we_hold_no_record_of_has_no_call_record_id(
    client: Ringivo, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get(VOICEMAIL_URL).mock(
        return_value=httpx.Response(200, json=_read(callRecordId=None))
    )

    voicemail = client.pbx.voicemails.get(SUBSCRIBER_ID, KEY)

    assert voicemail.call_record_id is None
    assert voicemail.key == KEY


def test_the_signed_link_stays_out_of_repr(client: Ringivo, respx_mock: respx.MockRouter) -> None:
    # A logged voicemail must not carry a working five-minute link into the
    # logs. The link is still on the attribute and on `raw`.
    respx_mock.get(VOICEMAIL_URL).mock(return_value=httpx.Response(200, json=_read()))

    voicemail = client.pbx.voicemails.get(SUBSCRIBER_ID, KEY)

    assert "signature=" not in repr(voicemail)
    assert "content_url" not in repr(voicemail)
    assert f"key={KEY!r}" in repr(voicemail)


@pytest.mark.parametrize("key", ["", ".", ".."])
def test_get_refuses_a_key_that_is_not_one_segment_before_any_request(
    client: Ringivo, respx_mock: respx.MockRouter, key: str
) -> None:
    route = respx_mock.route(host="api.yourprovider.example", method="GET")

    with pytest.raises(ValueError, match="voicemail id"):
        client.pbx.voicemails.get(SUBSCRIBER_ID, key)

    assert not route.called


def test_a_key_stays_inside_its_own_path_segment(
    client: Ringivo, respx_mock: respx.MockRouter
) -> None:
    route = respx_mock.route(host="api.yourprovider.example", method="GET").respond(
        404, json=_error(404, "voicemail_not_found")
    )

    with pytest.raises(ApiError):
        client.pbx.voicemails.get(SUBSCRIBER_ID, "../../devices")

    assert route.calls.last.request.url.raw_path == (
        f"/v1/pbx/subscribers/{SUBSCRIBER_ID}/voicemails/..%2F..%2Fdevices".encode()
    )


# -- refusals of list(), get() and transcript() --------------------------------------


_CALLS: dict[str, Callable[[Ringivo], object]] = {
    "list": lambda client: client.pbx.voicemails.list(SUBSCRIBER_ID),
    "get": lambda client: client.pbx.voicemails.get(SUBSCRIBER_ID, KEY),
    "transcript": lambda client: client.pbx.voicemails.transcript(SUBSCRIBER_ID, KEY),
}


@pytest.mark.parametrize("method", sorted(_CALLS))
@pytest.mark.parametrize(
    ("status", "code", "headers", "retry_after", "retryable"),
    [
        # No subscriber of yours with that id (another account's answers the same).
        (404, "not_found", {}, None, False),
        # The credential does not hold pbx-voicemails:read.
        (403, "forbidden", {}, None, False),
        # The phone system did not answer; send it again after Retry-After.
        (503, "voicemail_source_unavailable", {"Retry-After": "7"}, 7, True),
    ],
)
def test_a_refusal_is_a_typed_api_error(
    client: Ringivo,
    respx_mock: respx.MockRouter,
    method: str,
    status: int,
    code: str,
    headers: dict[str, str],
    retry_after: int | None,
    retryable: bool,
) -> None:
    respx_mock.route(host="api.yourprovider.example", method="GET").respond(
        status, json=_error(status, code), headers=headers
    )

    with pytest.raises(ApiError) as caught:
        _CALLS[method](client)

    assert caught.value.status_code == status
    assert caught.value.code == code
    assert caught.value.retry_after == retry_after
    assert is_retryable(caught.value) is retryable


def test_a_voicemail_that_left_the_mailbox_is_a_404_voicemail_not_found(
    client: Ringivo, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get(VOICEMAIL_URL).respond(404, json=_error(404, "voicemail_not_found"))

    with pytest.raises(ApiError) as caught:
        client.pbx.voicemails.get(SUBSCRIBER_ID, KEY)

    assert caught.value.code == "voicemail_not_found"
    assert is_retryable(caught.value) is False


def test_no_answer_is_the_transport_error_and_it_is_retryable(
    client: Ringivo, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get(VOICEMAILS_URL).mock(side_effect=httpx.ReadTimeout("no answer"))

    with pytest.raises(httpx.ReadTimeout) as caught:
        client.pbx.voicemails.list(SUBSCRIBER_ID)

    assert is_retryable(caught.value) is True


# -- download ---------------------------------------------------------------------


def test_download_follows_the_link_without_the_bearer(
    client: Ringivo, respx_mock: respx.MockRouter
) -> None:
    # The link is on the tenant's OWN API host, the same host the bearer
    # token goes to. The link reads one message for five minutes; the token
    # reads every mailbox this client can reach, and must never travel with
    # the link.
    api = respx_mock.get(VOICEMAIL_URL).mock(return_value=httpx.Response(200, json=_read()))
    audio = respx_mock.get(CONTENT_URL).mock(
        return_value=httpx.Response(
            200, content=b"RIFF\x24\x00\x00\x00WAVE", headers={"Content-Type": "audio/wav"}
        )
    )

    with client:
        content = client.pbx.voicemails.download(client.pbx.voicemails.get(SUBSCRIBER_ID, KEY))

    assert content == b"RIFF\x24\x00\x00\x00WAVE"
    assert api.calls.last.request.headers["authorization"] == "Bearer tok"
    sent = audio.calls.last.request
    assert "authorization" not in sent.headers
    assert "range" not in sent.headers
    assert sent.headers["user-agent"] == f"Ringivo/Python {__version__}"
    # The link is followed exactly as minted: the signature covers all of it.
    assert str(sent.url) == CONTENT_URL


@pytest.mark.parametrize("content_url", [None, ""])
def test_download_refuses_a_voicemail_with_no_link_before_any_request(
    client: Ringivo, respx_mock: respx.MockRouter, content_url: str | None
) -> None:
    route = respx_mock.route(host="api.yourprovider.example", method="GET")
    listed = Voicemail(id=f"{SUBSCRIBER_ID}:{KEY}", key=KEY, content_url=content_url)

    with pytest.raises(ValueError, match=r"pbx\.voicemails\.get\(\)"):
        client.pbx.voicemails.download(listed)

    assert not route.called


@pytest.mark.parametrize(
    ("status", "code", "headers", "retry_after"),
    [
        # The signature did not verify, or the link expired. Read it again.
        (403, None, {}, None),
        # The message left the mailbox after the link was minted.
        (404, "not_found", {}, None),
        # The phone system did not answer the read of the audio.
        (503, "voicemail_source_unavailable", {"Retry-After": "5"}, 5),
    ],
)
def test_a_refused_download_is_an_api_error(
    client: Ringivo,
    respx_mock: respx.MockRouter,
    status: int,
    code: str | None,
    headers: dict[str, str],
    retry_after: int | None,
) -> None:
    respx_mock.get(CONTENT_URL).respond(status, json=_error(status, code), headers=headers)
    voicemail = Voicemail._from_resource(_read()["data"])

    with client, pytest.raises(ApiError) as caught:
        client.pbx.voicemails.download(voicemail)

    assert caught.value.status_code == status
    assert caught.value.code == code
    assert caught.value.retry_after == retry_after


# -- save and delete --------------------------------------------------------------


def test_save_posts_no_body_and_reads_the_saved_voicemail(
    client: Ringivo, respx_mock: respx.MockRouter
) -> None:
    # The `saveVoicemail` example: a list item, saved, with no link.
    route = respx_mock.post(f"{VOICEMAIL_URL}/save").mock(
        return_value=httpx.Response(200, json={"data": _list_item(state="saved")})
    )

    voicemail = client.pbx.voicemails.save(SUBSCRIBER_ID, KEY)

    request = route.calls.last.request
    assert request.content == b""
    assert request.headers["authorization"] == "Bearer tok"
    assert voicemail.key == KEY
    assert voicemail.state == "saved"
    assert voicemail.subscriber_id == SUBSCRIBER_ID
    assert voicemail.content_url is None


def test_delete_sends_a_delete_and_answers_none_on_204(
    client: Ringivo, respx_mock: respx.MockRouter
) -> None:
    route = respx_mock.delete(VOICEMAIL_URL).mock(return_value=httpx.Response(204))

    answer = client.pbx.voicemails.delete(SUBSCRIBER_ID, KEY)

    assert answer is None
    assert route.call_count == 1
    assert route.calls.last.request.headers["authorization"] == "Bearer tok"


_MOVES: dict[str, Callable[[Ringivo, str], object]] = {
    "save": lambda client, key: client.pbx.voicemails.save(SUBSCRIBER_ID, key),
    "delete": lambda client, key: client.pbx.voicemails.delete(SUBSCRIBER_ID, key),
}


@pytest.mark.parametrize("move", sorted(_MOVES))
@pytest.mark.parametrize("key", ["", ".", ".."])
def test_a_move_refuses_a_key_that_is_not_one_segment_before_any_request(
    client: Ringivo, respx_mock: respx.MockRouter, move: str, key: str
) -> None:
    route = respx_mock.route(host="api.yourprovider.example")

    with pytest.raises(ValueError, match="voicemail id"):
        _MOVES[move](client, key)

    assert not route.called


@pytest.mark.parametrize("move", sorted(_MOVES))
@pytest.mark.parametrize(
    ("status", "code", "headers", "retry_after", "retryable"),
    [
        # The message left the mailbox (the nightly pass already removed it).
        (404, "voicemail_not_found", {}, None, False),
        # No subscriber of yours with that id.
        (404, "not_found", {}, None, False),
        # The credential holds pbx-voicemails:read only.
        (403, "forbidden", {}, None, False),
        # The phone system did not answer, or the mailbox still shows the
        # message where it was: send it again after Retry-After.
        (503, "voicemail_source_unavailable", {"Retry-After": "5"}, 5, True),
    ],
)
def test_a_refused_move_is_a_typed_api_error_and_is_sent_once(
    client: Ringivo,
    respx_mock: respx.MockRouter,
    move: str,
    status: int,
    code: str,
    headers: dict[str, str],
    retry_after: int | None,
    retryable: bool,
) -> None:
    route = respx_mock.route(host="api.yourprovider.example", path__startswith="/v1/").respond(
        status, json=_error(status, code), headers=headers
    )

    with pytest.raises(ApiError) as caught:
        _MOVES[move](client, KEY)

    assert caught.value.status_code == status
    assert caught.value.code == code
    assert caught.value.retry_after == retry_after
    assert is_retryable(caught.value) is retryable
    # The client never retries by itself: the retry belongs to the caller.
    assert route.call_count == 1


# -- pbx_host: the server a voicemail webhook named ----------------------------------


_NAMED_CALLS: dict[str, Callable[..., object]] = {
    "get": lambda client, **options: client.pbx.voicemails.get(SUBSCRIBER_ID, KEY, **options),
    "transcript": lambda client, **options: client.pbx.voicemails.transcript(
        SUBSCRIBER_ID, KEY, **options
    ),
    "save": lambda client, **options: client.pbx.voicemails.save(SUBSCRIBER_ID, KEY, **options),
    "delete": lambda client, **options: client.pbx.voicemails.delete(SUBSCRIBER_ID, KEY, **options),
}
_NAMED_URLS = {
    "get": ("GET", VOICEMAIL_URL),
    "transcript": ("GET", TRANSCRIPT_URL),
    "save": ("POST", f"{VOICEMAIL_URL}/save"),
    "delete": ("DELETE", VOICEMAIL_URL),
}


@pytest.mark.parametrize("call", sorted(_NAMED_CALLS))
@pytest.mark.parametrize(
    ("options", "query"),
    [
        ({"pbx_host": PBX_HOST}, f"?pbxHost={PBX_HOST}"),
        # The value of a webhook that names no server.
        ({"pbx_host": None}, ""),
        # A call written before the argument existed.
        ({}, ""),
    ],
)
def test_pbx_host_is_one_query_parameter_and_none_sends_no_parameter(
    client: Ringivo,
    respx_mock: respx.MockRouter,
    call: str,
    options: dict[str, Any],
    query: str,
) -> None:
    method, url = _NAMED_URLS[call]
    route = respx_mock.route(host="api.yourprovider.example", path__startswith="/v1/").respond(
        200, json=_read()
    )

    _NAMED_CALLS[call](client, **options)

    request = route.calls.last.request
    assert request.method == method
    assert str(request.url) == f"{url}{query}"


# THE THREE BODIES A RECEIVER CAN GET, typed against the generated shapes:
# pyright runs over this file, so a sync that makes `pbxHost` required, or no
# longer nullable, fails here. The last one is a body made before the API sent
# the member (a delivery that is sent again keeps the body it was made with).
_NAMES_A_SERVER: VoicemailEvent = {
    "eventId": "9c3e2a71-4b5d-5e6f-8a9b-0c1d2e3f4a5b",
    "type": "pbx.voicemail.created",
    "occurredAt": "2026-12-11T15:30:12+00:00",
    "data": {"subscriberId": SUBSCRIBER_ID, "key": KEY, "pbxHost": PBX_HOST},
}
_NAMES_NONE: VoicemailTranscriptCreatedEvent = {
    "eventId": "6f1c2b8e-0a4d-5e7f-9b3a-1c2d3e4f5a6b",
    "type": "pbx.voicemail_transcript.created",
    "occurredAt": "2026-12-11T15:30:41+00:00",
    "data": {"subscriberId": SUBSCRIBER_ID, "key": KEY, "pbxHost": None},
}
_MADE_BEFORE_THE_MEMBER: VoicemailEvent = {
    "eventId": "1a2b3c4d-5e6f-5a7b-8c9d-0e1f2a3b4c5d",
    "type": "pbx.voicemail.saved",
    "occurredAt": "2026-12-11T16:02:47+00:00",
    "data": {"subscriberId": SUBSCRIBER_ID, "key": KEY},
}


@pytest.mark.parametrize(
    ("body", "query"),
    [
        (_NAMES_A_SERVER, f"?pbxHost={PBX_HOST}"),
        (_NAMES_NONE, ""),
        (_MADE_BEFORE_THE_MEMBER, ""),
    ],
    ids=["a host", "null", "no member"],
)
def test_the_server_a_webhook_names_goes_back_on_the_read(
    client: Ringivo,
    respx_mock: respx.MockRouter,
    body: VoicemailEvent | VoicemailTranscriptCreatedEvent,
    query: str,
) -> None:
    route = respx_mock.route(host="api.yourprovider.example", path__startswith="/v1/").respond(
        200, json=_read()
    )

    # A voicemail event is no message event: the parser hands its body back whole.
    event = webhooks.parse_message_event(json.loads(json.dumps(body)))
    data = event.raw["data"]
    client.pbx.voicemails.get(data["subscriberId"], data["key"], pbx_host=data.get("pbxHost"))

    assert event.type is None
    assert event.raw == body
    assert str(route.calls.last.request.url) == f"{VOICEMAIL_URL}{query}"


@pytest.mark.parametrize(
    "event_type",
    [
        "pbx.voicemail.created",
        "pbx.voicemail.saved",
        "pbx.voicemail.deleted",
        "pbx.voicemail.purged",
        "pbx.voicemail_transcript.created",
    ],
)
def test_every_voicemail_webhook_of_the_description_names_the_server(
    openapi_spec: dict[str, Any], event_type: str
) -> None:
    content = openapi_spec["webhooks"][event_type]["post"]["requestBody"]["content"]
    example = content["application/json"]["example"]

    event = webhooks.parse_message_event(example)

    assert event.raw["type"] == event_type
    assert isinstance(event.raw["data"]["pbxHost"], str)
