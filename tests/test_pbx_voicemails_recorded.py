"""The voicemail calls against answers a live deployment really gave.

test_pbx_voicemails.py builds its wire shapes by hand from the API
description's examples. The answers here were recorded on 2026-12-16 for one
test voicemail, then made synthetic (tests/fixtures/voicemail-recorded-answers.json
says what was replaced). They carry what the examples do not show together:

- a list with no `meta` at all, so `truncated` must default to False;
- `fromNumber` null for a caller who is an extension, not a phone number;
- `transcriptStatus` "none" and the transcript read answering 404
  `voicemail_transcript_not_found`, the state of a voicemail left before
  transcription was on;
- a save from the trash answering the voicemail, now `saved`; a delete
  answering 204 with no body.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from ringivo import ApiError, Ringivo, is_retryable

BASE_URL = "https://api.yourprovider.example"
SUBSCRIBER_ID = "6f98cc5d-5248-5100-9967-8606e2993077"
RECORDED_VOICEMAIL = "vm-20261209152012004402-5d1c2b9e8f7a6b5c4d3e2f1a0b9c8d7e"
VOICEMAILS_URL = f"{BASE_URL}/v1/pbx/subscribers/{SUBSCRIBER_ID}/voicemails"
VOICEMAIL_URL = f"{VOICEMAILS_URL}/{RECORDED_VOICEMAIL}"
SCOPES = ["pbx-voicemails:read", "pbx-voicemails:write"]

RECORDED: dict[str, Any] = json.loads(
    (Path(__file__).parent / "fixtures" / "voicemail-recorded-answers.json").read_text()
)


def _answer(name: str) -> httpx.Response:
    answer = RECORDED[name]
    if answer["body"] is None:
        return httpx.Response(answer["status"])
    # The recorded media type, where it was recorded; httpx's default for json= otherwise.
    headers = {"content-type": answer["content_type"]} if "content_type" in answer else {}
    return httpx.Response(
        answer["status"], content=json.dumps(answer["body"]).encode(), headers=headers
    )


@pytest.fixture(autouse=True)
def _token(respx_mock: respx.MockRouter) -> None:
    respx_mock.post(f"{BASE_URL}/oauth/token").mock(
        return_value=httpx.Response(
            200,
            json={
                "token_type": "Bearer",
                "access_token": "tok",
                "expires_in": 900,
                "scopes": SCOPES,
            },
        )
    )


@pytest.fixture
def client() -> Ringivo:
    return Ringivo(
        base_url=BASE_URL,
        client_id="cid",
        client_secret="csecret",
        tenant="0198c4a1-3d4e-7f50-a1b2-c3d4e5f6a7b8",
        scopes=SCOPES,
    )


def test_a_recorded_read_gives_every_member_and_no_number_for_an_extension_caller(
    client: Ringivo, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get(VOICEMAIL_URL).mock(return_value=_answer("get-deleted"))

    voicemail = client.pbx.voicemails.get(SUBSCRIBER_ID, RECORDED_VOICEMAIL)

    assert voicemail.id == f"{SUBSCRIBER_ID}:{RECORDED_VOICEMAIL}"
    assert voicemail.subscriber_id == SUBSCRIBER_ID
    assert voicemail.key == RECORDED_VOICEMAIL
    assert voicemail.state == "deleted"
    assert voicemail.mailbox == "101"
    assert voicemail.domain == "acme.example"
    assert voicemail.from_number is None
    assert voicemail.from_name == "Pat Example"
    assert voicemail.recorded_at is not None
    assert voicemail.recorded_at.isoformat() == "2026-12-09T15:20:30+00:00"
    assert voicemail.duration_seconds == 13
    assert voicemail.forwarded_from is None
    assert voicemail.call_record_id == "0b0e5a4e-6f5c-5a1e-9d3c-2f4a8b1c7d92"
    assert voicemail.transcript_status == "none"
    assert voicemail.content_type == "audio/wav"
    assert voicemail.content_url == (
        f"{VOICEMAIL_URL}/content?domain=acme.example&expires=1797411600&user=101"
        "&signature=c2lnbmVk"
    )


def test_a_recorded_list_with_no_meta_is_not_truncated_and_serves_no_link(
    client: Ringivo, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get(VOICEMAILS_URL).mock(return_value=_answer("list-deleted"))

    mailbox = client.pbx.voicemails.list(SUBSCRIBER_ID, state="deleted")

    assert len(mailbox) == 4
    assert mailbox.truncated is False
    assert {voicemail.state for voicemail in mailbox} == {"deleted"}
    assert all(voicemail.content_url is None for voicemail in mailbox)
    assert all(voicemail.subscriber_id == SUBSCRIBER_ID for voicemail in mailbox)


def test_the_recorded_answer_for_no_transcript_yet_is_a_final_404_with_its_code(
    client: Ringivo, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get(f"{VOICEMAIL_URL}/transcript").mock(return_value=_answer("transcript"))

    with pytest.raises(ApiError) as caught:
        client.pbx.voicemails.transcript(SUBSCRIBER_ID, RECORDED_VOICEMAIL)

    assert caught.value.status_code == 404
    assert caught.value.code == "voicemail_transcript_not_found"
    assert is_retryable(caught.value) is False


def test_a_recorded_save_from_the_trash_answers_the_voicemail_now_saved(
    client: Ringivo, respx_mock: respx.MockRouter
) -> None:
    respx_mock.post(f"{VOICEMAIL_URL}/save").mock(return_value=_answer("restore"))

    voicemail = client.pbx.voicemails.save(SUBSCRIBER_ID, RECORDED_VOICEMAIL)

    assert voicemail.key == RECORDED_VOICEMAIL
    assert voicemail.state == "saved"


def test_a_recorded_delete_answers_204_with_no_body(
    client: Ringivo, respx_mock: respx.MockRouter
) -> None:
    route = respx_mock.delete(VOICEMAIL_URL).mock(return_value=_answer("delete"))

    assert client.pbx.voicemails.delete(SUBSCRIBER_ID, RECORDED_VOICEMAIL) is None
    assert route.call_count == 1
