"""The verified caller ID calls, asserted on the WIRE and against the spec.

Eight calls on one namespace. What is worth asserting is what the return
value cannot show: the path and method, the query a list builds, the
JSON:API document a create and an update send, the FLAT JSON body of
`send_code()` and `verify()`, and which of them carries an
`Idempotency-Key`. Then the reading of the answer, against the spec's own
examples, and each documented refusal as an `ApiError` whose `code`, `meta`
and `is_retryable()` say what to do next.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

import httpx
import pytest
import respx

from ringivo import (
    ApiError,
    CallerIdSubscriber,
    Ringivo,
    VerifiedCallerId,
    is_retryable,
)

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
ONE = "/v1/verified-caller-ids/{verifiedCallerId}"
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
def client() -> Ringivo:
    return Ringivo(
        base_url=BASE_URL,
        client_id="cid",
        client_secret="csecret",
        tenant=TENANT,
        scopes=SCOPES,
    )


def _operation(spec: dict[str, Any], path: str, method: str) -> dict[str, Any]:
    return spec["paths"][path][method]


def _answer(spec: dict[str, Any], path: str, method: str, status: str) -> dict[str, Any]:
    """One response example of the vendored spec, as the server would send it."""
    return _operation(spec, path, method)["responses"][status]["content"][JSONAPI]["example"]


def _request_example(spec: dict[str, Any], path: str, method: str, media: str) -> Any:
    return _operation(spec, path, method)["requestBody"]["content"][media]["example"]


def _send_code_example(spec: dict[str, Any], name: str) -> dict[str, Any]:
    body = _operation(spec, SEND_CODE, "post")["requestBody"]["content"]["application/json"]
    return body["examples"][name]["value"]


def _refusal(status: int, code: str | None) -> httpx.Response:
    """A refusal with the `code` the spec documents for it (some have none)."""
    error: dict[str, Any] = {"status": str(status), "title": "Refused"}
    if code is not None:
        error["code"] = code
    return httpx.Response(status, json={"errors": [error]})


# -- list, get ---------------------------------------------------------------


def test_list_sends_its_filters_and_reads_each_caller_id(
    respx_mock: respx.MockRouter, client: Ringivo, openapi_spec: dict[str, Any]
) -> None:
    answer = _answer(openapi_spec, COLLECTION, "get", "200")
    route = respx_mock.get(COLLECTION_URL).mock(return_value=httpx.Response(200, json=answer))

    with client:
        page = client.verified_caller_ids.list(
            customer=CUSTOMER_ID, e164="+14155550142", state="verified", page_size=10
        )

    params = route.calls.last.request.url.params
    assert params["filter[customer]"] == CUSTOMER_ID
    assert params["filter[e164]"] == "+14155550142"
    assert params["filter[state]"] == "verified"
    assert params["page[size]"] == "10"
    assert "page[after]" not in params

    resource = answer["data"][0]
    assert len(page) == 1
    assert page.next_cursor is None
    caller_id = page[0]
    assert isinstance(caller_id, VerifiedCallerId)
    assert caller_id.id == resource["id"]
    assert caller_id.e164 == "+14155550142"
    assert caller_id.label == "Main line. Port date is March 3."
    assert caller_id.state == "verified"
    assert caller_id.code_method is None
    assert caller_id.verified_at == datetime(2026, 11, 12, 17, 3, 40, tzinfo=timezone.utc)
    assert caller_id.verified_method == "call"
    assert caller_id.phone_system_list_state == "active"
    assert caller_id.in_use is True
    assert caller_id.subscriber_count == 4
    assert caller_id.customer_id == CUSTOMER_ID
    assert caller_id.created_at == datetime(2026, 11, 12, 17, 2, 10, tzinfo=timezone.utc)
    # Not a `send_code()` answer, so not a replay and not a fresh one either.
    assert caller_id.idempotent_replay is None
    assert caller_id.raw == resource


def test_get_reads_one_caller_id(
    respx_mock: respx.MockRouter, client: Ringivo, openapi_spec: dict[str, Any]
) -> None:
    answer = _answer(openapi_spec, COLLECTION, "post", "201")
    route = respx_mock.get(ONE_URL).mock(return_value=httpx.Response(200, json=answer))

    with client:
        caller_id = client.verified_caller_ids.get(CALLER_ID)

    assert route.called
    assert caller_id.id == CALLER_ID
    assert caller_id.state == "unverified"
    assert caller_id.attempts_left is None
    assert caller_id.verified_at is None


# -- create, update, delete --------------------------------------------------


def test_create_sends_a_jsonapi_document_with_the_customer_and_no_key(
    respx_mock: respx.MockRouter, client: Ringivo, openapi_spec: dict[str, Any]
) -> None:
    sent = _request_example(openapi_spec, COLLECTION, "post", JSONAPI)
    answer = _answer(openapi_spec, COLLECTION, "post", "201")
    route = respx_mock.post(COLLECTION_URL).mock(return_value=httpx.Response(201, json=answer))
    attributes = sent["data"]["attributes"]

    with client:
        caller_id = client.verified_caller_ids.create(
            customer=sent["data"]["relationships"]["customer"]["data"]["id"],
            e164=attributes["e164"],
            label=attributes["label"],
            right_to_use_confirmed=True,
        )

    request = route.calls.last.request
    assert json.loads(request.content) == sent
    assert request.headers["content-type"] == JSONAPI
    # The API takes no key on a create: a second create answers 409
    # `caller_id_exists` instead.
    assert "idempotency-key" not in request.headers
    assert caller_id.id == CALLER_ID
    assert caller_id.state == "unverified"
    assert caller_id.e164 == "+15105550119"


def test_create_with_no_label_leaves_label_off_the_document(
    respx_mock: respx.MockRouter, client: Ringivo, openapi_spec: dict[str, Any]
) -> None:
    answer = _answer(openapi_spec, COLLECTION, "post", "201")
    route = respx_mock.post(COLLECTION_URL).mock(return_value=httpx.Response(201, json=answer))

    with client:
        client.verified_caller_ids.create(
            customer=CUSTOMER_ID, e164="+15105550119", right_to_use_confirmed=True
        )

    attributes = json.loads(route.calls.last.request.content)["data"]["attributes"]
    assert attributes == {"e164": "+15105550119", "rightToUseConfirmed": True}


def test_a_second_create_is_a_409_that_names_the_first(
    respx_mock: respx.MockRouter, client: Ringivo, openapi_spec: dict[str, Any]
) -> None:
    refusal = _answer(openapi_spec, COLLECTION, "post", "409")
    respx_mock.post(COLLECTION_URL).mock(return_value=httpx.Response(409, json=refusal))

    with client, pytest.raises(ApiError) as caught:
        client.verified_caller_ids.create(
            customer=CUSTOMER_ID, e164="+15105550119", right_to_use_confirmed=True
        )

    assert caught.value.code == "caller_id_exists"
    assert caught.value.errors[0].meta == {"verifiedCallerId": CALLER_ID}
    assert is_retryable(caught.value) is False


def test_update_sends_the_label_alone(
    respx_mock: respx.MockRouter, client: Ringivo, openapi_spec: dict[str, Any]
) -> None:
    sent = _request_example(openapi_spec, ONE, "patch", JSONAPI)
    answer = _answer(openapi_spec, COLLECTION, "post", "201")
    route = respx_mock.patch(ONE_URL).mock(return_value=httpx.Response(200, json=answer))

    with client:
        caller_id = client.verified_caller_ids.update(
            CALLER_ID, label=sent["data"]["attributes"]["label"]
        )

    request = route.calls.last.request
    assert json.loads(request.content) == sent
    assert request.headers["content-type"] == JSONAPI
    assert caller_id.id == CALLER_ID


def test_update_with_label_none_sends_null(respx_mock: respx.MockRouter, client: Ringivo) -> None:
    route = respx_mock.patch(ONE_URL).mock(
        return_value=httpx.Response(
            200, json={"data": {"type": "verified-caller-ids", "id": CALLER_ID}}
        )
    )

    with client:
        client.verified_caller_ids.update(CALLER_ID, label=None)

    assert json.loads(route.calls.last.request.content)["data"]["attributes"] == {"label": None}


def test_delete_removes_the_caller_id(respx_mock: respx.MockRouter, client: Ringivo) -> None:
    route = respx_mock.delete(ONE_URL).mock(return_value=httpx.Response(204))

    with client:
        assert client.verified_caller_ids.delete(CALLER_ID) is None

    assert route.called


def test_a_caller_id_in_use_is_a_409_that_counts_the_users(
    respx_mock: respx.MockRouter, client: Ringivo, openapi_spec: dict[str, Any]
) -> None:
    refusal = _answer(openapi_spec, ONE, "delete", "409")
    respx_mock.delete(ONE_URL).mock(return_value=httpx.Response(409, json=refusal))

    with client, pytest.raises(ApiError) as caught:
        client.verified_caller_ids.delete(CALLER_ID)

    assert caught.value.code == "caller_id_in_use"
    assert caught.value.errors[0].meta == {"subscriberCount": 4}
    assert is_retryable(caught.value) is False


# -- subscribers -------------------------------------------------------------


def test_subscribers_lists_the_users_that_show_the_number(
    respx_mock: respx.MockRouter, client: Ringivo, openapi_spec: dict[str, Any]
) -> None:
    answer = _answer(openapi_spec, SUBSCRIBERS, "get", "200")
    route = respx_mock.get(f"{ONE_URL}/subscribers").mock(
        return_value=httpx.Response(200, json=answer)
    )

    with client:
        page = client.verified_caller_ids.subscribers(CALLER_ID, after="c1", page_size=50)

    params = route.calls.last.request.url.params
    assert params["page[after]"] == "c1"
    assert params["page[size]"] == "50"
    assert "page[before]" not in params

    resource = answer["data"][0]
    assert len(page) == 1
    subscriber = page[0]
    assert isinstance(subscriber, CallerIdSubscriber)
    assert subscriber.id == resource["id"]
    assert subscriber.user == "101"
    assert subscriber.domain == "harbor-dental.example"
    assert subscriber.display_name == "Front desk"
    assert subscriber.caller_id_number == "+14155550142"
    assert subscriber.kind == "user"
    assert subscriber.raw == resource


# -- send_code ---------------------------------------------------------------


def test_send_code_sends_flat_json_with_a_fresh_key_per_call(
    respx_mock: respx.MockRouter, client: Ringivo, openapi_spec: dict[str, Any]
) -> None:
    answer = _answer(openapi_spec, SEND_CODE, "post", "200")
    route = respx_mock.post(f"{ONE_URL}/send-code").mock(
        return_value=httpx.Response(200, json=answer)
    )

    with client:
        sent = client.verified_caller_ids.send_code(CALLER_ID, code_method="call")
        client.verified_caller_ids.send_code(CALLER_ID, code_method="call")

    first, second = (call.request for call in route.calls)
    # FLAT JSON, and `extension` left off when it is not named.
    assert json.loads(first.content) == _send_code_example(openapi_spec, "call")
    assert first.headers["content-type"] == "application/json"
    assert first.headers["Idempotency-Key"]
    assert first.headers["Idempotency-Key"] != second.headers["Idempotency-Key"]
    assert sent.state == "unverified"
    assert sent.code_expires_at is not None
    assert sent.idempotent_replay is False


def test_send_code_sends_your_key_and_the_extension(
    respx_mock: respx.MockRouter, client: Ringivo, openapi_spec: dict[str, Any]
) -> None:
    answer = _answer(openapi_spec, SEND_CODE, "post", "200")
    route = respx_mock.post(f"{ONE_URL}/send-code").mock(
        return_value=httpx.Response(200, json=answer)
    )

    with client:
        client.verified_caller_ids.send_code(
            CALLER_ID, code_method="call", extension="ww2", idempotency_key="job-77-code-1"
        )

    request = route.calls.last.request
    assert json.loads(request.content) == _send_code_example(openapi_spec, "callWithMenu")
    assert request.headers["Idempotency-Key"] == "job-77-code-1"


def test_send_code_sends_an_empty_key_as_given(
    respx_mock: respx.MockRouter, client: Ringivo
) -> None:
    # A blank key is the caller's, and the API refuses it: it must not turn
    # into a fresh key that sends a second code.
    route = respx_mock.post(f"{ONE_URL}/send-code").mock(
        return_value=_refusal(400, "idempotency_key_required")
    )

    with client, pytest.raises(ApiError) as caught:
        client.verified_caller_ids.send_code(CALLER_ID, code_method="text", idempotency_key="")

    assert route.calls.last.request.headers["Idempotency-Key"] == ""
    assert caught.value.code == "idempotency_key_required"


def test_send_code_sends_the_same_key_again_on_the_401_retry(
    respx_mock: respx.MockRouter, client: Ringivo, openapi_spec: dict[str, Any]
) -> None:
    # The 401 retry is the one request this client repeats by itself; a new
    # key there would send a second code.
    answer = _answer(openapi_spec, SEND_CODE, "post", "200")
    route = respx_mock.post(f"{ONE_URL}/send-code").mock(
        side_effect=[
            httpx.Response(401, json={"errors": [{"status": "401", "title": "Unauthorized"}]}),
            httpx.Response(200, json=answer),
        ]
    )

    with client:
        client.verified_caller_ids.send_code(CALLER_ID, code_method="call")

    keys = [call.request.headers["Idempotency-Key"] for call in route.calls]
    assert route.call_count == 2
    assert keys[0] == keys[1]


def test_send_code_reads_a_replay(
    respx_mock: respx.MockRouter, client: Ringivo, openapi_spec: dict[str, Any]
) -> None:
    answer = _answer(openapi_spec, SEND_CODE, "post", "200")
    respx_mock.post(f"{ONE_URL}/send-code").mock(
        return_value=httpx.Response(200, json=answer, headers={"Idempotent-Replay": "true"})
    )

    with client:
        replayed = client.verified_caller_ids.send_code(
            CALLER_ID, code_method="call", idempotency_key="job-77-code-1"
        )

    assert replayed.idempotent_replay is True
    assert replayed.id == CALLER_ID


def test_a_code_limit_is_a_429_that_names_the_limit(
    respx_mock: respx.MockRouter, client: Ringivo, openapi_spec: dict[str, Any]
) -> None:
    refusal = openapi_spec["components"]["responses"]["CodeLimitReached"]["content"][JSONAPI][
        "example"
    ]
    respx_mock.post(f"{ONE_URL}/send-code").mock(
        return_value=httpx.Response(429, json=refusal, headers={"Retry-After": "48"})
    )

    with client, pytest.raises(ApiError) as caught:
        client.verified_caller_ids.send_code(CALLER_ID, code_method="call")

    assert caught.value.code == "rate_limited"
    assert caught.value.errors[0].meta == {"limit": "resend_wait", "retryAfterSeconds": 48}
    assert caught.value.retry_after == 48
    assert is_retryable(caught.value) is True


# -- verify ------------------------------------------------------------------


def test_verify_sends_the_code_as_flat_json_with_no_key(
    respx_mock: respx.MockRouter, client: Ringivo, openapi_spec: dict[str, Any]
) -> None:
    sent = _request_example(openapi_spec, VERIFY, "post", "application/json")
    answer = _answer(openapi_spec, VERIFY, "post", "200")
    route = respx_mock.post(f"{ONE_URL}/verify").mock(return_value=httpx.Response(200, json=answer))

    with client:
        verified = client.verified_caller_ids.verify(CALLER_ID, code=sent["code"])

    request = route.calls.last.request
    assert json.loads(request.content) == {"code": "407193"}
    assert request.headers["content-type"] == "application/json"
    assert "idempotency-key" not in request.headers
    assert verified.state == "verified"
    assert verified.verified_at is not None


def test_a_wrong_code_is_a_422_with_the_tries_left(
    respx_mock: respx.MockRouter, client: Ringivo, openapi_spec: dict[str, Any]
) -> None:
    refusal = _answer(openapi_spec, VERIFY, "post", "422")
    respx_mock.post(f"{ONE_URL}/verify").mock(return_value=httpx.Response(422, json=refusal))

    with client, pytest.raises(ApiError) as caught:
        client.verified_caller_ids.verify(CALLER_ID, code="000000")

    assert caught.value.code == "verification_code_wrong"
    assert caught.value.errors[0].meta == {"attemptsLeft": 3}
    assert is_retryable(caught.value) is False


# -- the documented refusals, and whether to send the call again -----------------


_SEND = {"code_method": "call"}
_VERIFY = {"code": "407193"}


@pytest.mark.parametrize(
    ("method", "arguments", "path", "status", "code", "retryable"),
    [
        # Fix the request first: the same request gets the same answer.
        ("send_code", _SEND, "/send-code", 409, "caller_id_already_verified", False),
        ("send_code", _SEND, "/send-code", 422, "code_not_deliverable", False),
        ("send_code", _SEND, "/send-code", 422, "idempotency_key_reused", False),
        ("verify", _VERIFY, "/verify", 409, "verification_code_closed", False),
        # The API asks for the same request again.
        ("send_code", _SEND, "/send-code", 409, "idempotency_key_in_use", True),
        ("send_code", _SEND, "/send-code", 502, "verification_unavailable", True),
        ("verify", _VERIFY, "/verify", 502, "verification_unavailable", True),
        # The number IS verified and the phone system was not told: no code.
        ("verify", _VERIFY, "/verify", 503, None, True),
    ],
)
def test_each_documented_refusal_says_whether_to_send_it_again(
    respx_mock: respx.MockRouter,
    client: Ringivo,
    method: str,
    arguments: dict[str, str],
    path: str,
    status: int,
    code: str | None,
    retryable: bool,
) -> None:
    respx_mock.post(f"{ONE_URL}{path}").mock(return_value=_refusal(status, code))

    with client, pytest.raises(ApiError) as caught:
        getattr(client.verified_caller_ids, method)(CALLER_ID, **arguments)

    assert caught.value.status_code == status
    assert caught.value.code == code
    assert is_retryable(caught.value) is retryable


def test_the_id_is_escaped_into_the_path(respx_mock: respx.MockRouter, client: Ringivo) -> None:
    route = respx_mock.get(f"{COLLECTION_URL}/a%2Fb").mock(
        return_value=httpx.Response(
            200, json={"data": {"type": "verified-caller-ids", "id": "a/b"}}
        )
    )

    with client:
        client.verified_caller_ids.get("a/b")

    assert route.calls.last.request.url.raw_path == b"/v1/verified-caller-ids/a%2Fb"
