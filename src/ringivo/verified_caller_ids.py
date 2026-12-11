"""Verified caller IDs: add a number, send it a code, enter the code.

A verified caller ID is a number that one of your customers does not hold
here, but may show as its caller on outbound calls, because a code sent to
that number proved it. Calls TO the number do not come here: they stay with
the carrier that has the number.

    caller_id = client.verified_caller_ids.create(
        customer=customer.id, e164="+15105550119", right_to_use_confirmed=True
    )
    client.verified_caller_ids.send_code(caller_id.id, code_method="call")
    # the person at the number hears the 6-digit code
    verified = client.verified_caller_ids.verify(caller_id.id, code="407193")

-- THREE STEPS: ADD, SEND A CODE, ENTER IT -------------------------------------
`create()` adds the number `unverified` and sends nothing. `send_code()`
sends a 6-digit code by an automated call (`call`) or a text (`text`).
`verify()` takes the code; a correct one makes the number `verified`, which
has no expiry. A wrong code is an `ApiError` 422 with `code`
`verification_code_wrong`, and `errors[0].meta["attemptsLeft"]` says how
many tries are left. No open code is a 409 `verification_code_closed`: send
a new code.

-- WHAT IS SAFE TO SEND AGAIN ---------------------------------------------------
The client never retries by itself (apart from one resend with a fresh
token after a 401). `is_retryable()` says whether to send a call again; this
is what a resend does on each call.

`create()` takes no `Idempotency-Key`. A second create for the same customer
and number is a 409 `caller_id_exists`, whose
`errors[0].meta["verifiedCallerId"]` is the id of the first: read that one
with `get()`.

`send_code()` costs money, so the API REQUIRES an `Idempotency-Key`. This
client makes one per call when you pass none, so ONE call is safe; a second
`send_code()` with no key is a second code. To resend a call whose answer
you never saw (no answer, a 502, a 409 `idempotency_key_in_use`), pass your
own `idempotency_key` and send it again with the same key: the API answers
the first request again and sends no second code.
`VerifiedCallerId.idempotent_replay` is True on that replay.

`verify()` takes no key, and the API asks for the same request again after
a 502 (no try was used) and after a 503 (the number IS verified, and a
repeat asks the phone system again); a repeat on a `verified` caller ID
answers 200 again. THE COST: a resend after no answer can use a second try
of a code that was wrong.

`update()`, `delete()` and the reads can be sent again unchanged. A
`delete()` answered 500 DID remove the caller ID (support repairs the phone
system), so its resend answers 404: read that 404 as "already removed".

Needs `caller-ids:read` to read and `caller-ids:write` to change. Every path
answers 404 while verified caller IDs are not turned on for your account.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import replace
from typing import TYPE_CHECKING, Any, Literal

import httpx

from .fax_accounts import _JSONAPI
from .faxes import _data_object, _next_cursor, _next_link, _path_segment
from .models import (
    CallerIdSubscriber,
    CallerIdSubscriberPage,
    VerifiedCallerId,
    VerifiedCallerIdPage,
)
from .pbx import _resources

if TYPE_CHECKING:  # pragma: no cover - import cycle broken for the type only
    from .client import Ringivo

__all__ = ["VerifiedCallerIds"]

#: The `type` member every verified-caller-ID document carries.
_TYPE = "verified-caller-ids"

#: The collection path; each caller ID is one segment under it.
_PATH = "/v1/verified-caller-ids"

#: What `_path_segment` calls this resource in its refusal.
_NOUN = "verified caller ID"


class VerifiedCallerIds:
    """The `client.verified_caller_ids` namespace."""

    def __init__(self, client: Ringivo) -> None:
        self._client = client

    def list(
        self,
        *,
        customer: str | None = None,
        e164: str | None = None,
        state: str | None = None,
        after: str | None = None,
        before: str | None = None,
        page_size: int | None = None,
    ) -> VerifiedCallerIdPage:
        """One page of caller IDs, newest first.

        Args:
            customer: Only this customer's caller IDs (its `id`).
            e164: Only the caller IDs for this number, in E.164 with its
                `+`.
            state: `unverified` or `verified`.
            after: Walk forward: the previous page's `next_cursor`. Passing
                both this and `before` is refused with a 400.
            before: Walk backward from a cursor.
            page_size: Rows per page. The default is 25 and the ceiling is
                100.

        A credential issued for one customer lists that customer's only.
        Needs `caller-ids:read`.
        """
        params: dict[str, Any] = {
            "page[after]": after,
            "page[before]": before,
            "page[size]": page_size,
            "filter[customer]": customer,
            "filter[e164]": e164,
            "filter[state]": state,
        }
        return _page(self._client.request("GET", _PATH, params=params).json())

    def get(self, verified_caller_id: str) -> VerifiedCallerId:
        """Read one caller ID, to see its `state`.

        One of another customer or account answers 404, the same answer an
        id that names nothing gives. Needs `caller-ids:read`.
        """
        response = self._client.request("GET", _one(verified_caller_id))
        return _caller_id(response.json())

    def create(
        self,
        *,
        customer: str,
        e164: str,
        right_to_use_confirmed: Literal[True],
        label: str | None = None,
    ) -> VerifiedCallerId:
        """Add a number for one customer (step 1).

        It answers the caller ID `unverified`, and nothing is sent to the
        number: send a code with `send_code()`. Sent once, with no
        `Idempotency-Key` (see the module docstring).

        Args:
            customer: The customer that will show the number (its `id`).
            e164: A North American number, `+1` and 10 digits. A common
                written form (`(510) 555-0119`) is accepted and stored as
                E.164.
            right_to_use_confirmed: Must be True: you confirm the customer
                has the right to use the number as its caller ID. The API
                keeps who sent it and when.
            label: Your own name for the number, up to 80 characters. Left
                off the request when None.

        Refused with an `ApiError` 422 whose `code` says why: not `+1` and
        10 digits, or a `+1 900` number (`validation_failed`); one of the
        customer's own numbers (`number_already_yours`); a number held for
        another account (`number_not_available`); a customer at its limit
        of caller IDs (`caller_id_limit_reached`). The same number twice for
        one customer is a 409 `caller_id_exists`. A customer that is not
        yours answers 404.

        Needs `caller-ids:write`.
        """
        attributes: dict[str, Any] = {"e164": e164, "rightToUseConfirmed": right_to_use_confirmed}
        if label is not None:
            attributes["label"] = label
        document = {
            "data": {
                "type": _TYPE,
                "attributes": attributes,
                "relationships": {"customer": {"data": {"type": "customers", "id": customer}}},
            }
        }
        response = self._client.request(
            "POST", _PATH, accept=_JSONAPI, headers={"Content-Type": _JSONAPI}, json=document
        )
        return _caller_id(response.json())

    def update(self, verified_caller_id: str, *, label: str | None) -> VerifiedCallerId:
        """Change the label, or remove it with None.

        Nothing else can change: to show another number, add it as a new
        caller ID. Needs `caller-ids:write`.
        """
        path = _one(verified_caller_id)
        document = {
            "data": {"type": _TYPE, "id": verified_caller_id, "attributes": {"label": label}}
        }
        response = self._client.request(
            "PATCH", path, accept=_JSONAPI, headers={"Content-Type": _JSONAPI}, json=document
        )
        return _caller_id(response.json())

    def delete(self, verified_caller_id: str) -> None:
        """Remove a caller ID.

        The customer's SIP trunks stop showing it in less than 2 minutes, and
        it leaves the caller ID list of the phone system.

        A caller ID that phone-system users still show is not removed: a 409
        `caller_id_in_use`, whose `errors[0].meta["subscriberCount"]` says
        how many. `subscribers()` lists them; change their caller ID in the
        phone system first. A 503 says the users could not be read and
        nothing was removed. A 500 says the caller ID WAS removed and the
        phone system was not told (support repairs it); a resend then
        answers 404.

        Needs `caller-ids:write`.
        """
        self._client.request("DELETE", _one(verified_caller_id))

    def subscribers(
        self,
        verified_caller_id: str,
        *,
        after: str | None = None,
        before: str | None = None,
        page_size: int | None = None,
    ) -> CallerIdSubscriberPage:
        """The phone-system users that show this number, extension first.

        An empty page means no user shows it, and `delete()` can remove it.
        A 503 means the users could not be read, never an empty page.
        Needs `caller-ids:read`.
        """
        params: dict[str, Any] = {
            "page[after]": after,
            "page[before]": before,
            "page[size]": page_size,
        }
        document = self._client.request(
            "GET", f"{_one(verified_caller_id)}/subscribers", params=params
        ).json()
        return _subscriber_page(document)

    def send_code(
        self,
        verified_caller_id: str,
        *,
        code_method: Literal["call", "text"],
        extension: str | None = None,
        idempotency_key: str | None = None,
    ) -> VerifiedCallerId:
        """Send a 6-digit code to the number (step 2).

        Answers the caller ID, still `unverified`, with `code_expires_at`; a
        code sent before stops. You may change `code_method` each time.

        Args:
            code_method: `call`: an automated call says the code (a
                landline, a mobile, or a number behind a menu). `text`: a
                text message, for a number that can get one.
            extension: For `call` only: keys to press after the call is
                answered, for a number a menu answers. Digits, `A` to `D`,
                `*` and `#` are pressed; `w` waits half a second and `W` one
                second (`ww2`). At most 20 characters. Left off the request
                when None.
            idempotency_key: Your key for this request, sent as the
                `Idempotency-Key` header: 1 to 255 printable ASCII
                characters. **A fresh UUID is made when you pass none.** To
                resend a request whose answer you never saw, pass your own
                and send the same request with it again: the API answers the
                first request again (`idempotent_replay` True) and sends no
                second code. The same key with another body is a 422
                `idempotency_key_reused`; the same key while the first
                request still runs is a 409 `idempotency_key_in_use`
                (`is_retryable()` is True: resend after `retry_after` with
                the same key).

        Refused: a `verified` caller ID (409 `caller_id_already_verified`);
        a number the code cannot reach this way (422 `code_not_deliverable`:
        use the other method); a code limit (429 `rate_limited`,
        `errors[0].meta["limit"]` names it, `retry_after` says when). A 502
        says the service that sends the code did not answer: resend with the
        same key.

        Needs `caller-ids:write`.
        """
        response = self._client.request(
            "POST",
            f"{_one(verified_caller_id)}/send-code",
            headers=_send_code_headers(idempotency_key),
            json=_send_code_body(code_method=code_method, extension=extension),
        )
        return _sent_code(response)

    def verify(self, verified_caller_id: str, *, code: str) -> VerifiedCallerId:
        """Enter the code (step 3).

        A correct code answers the caller ID `verified`, and the customer's
        SIP trunks can send the number in less than 2 minutes. The phone
        system's caller ID list (`phone_system_list_state`) is a step the
        API says is not live yet: until it is, that state is None.

        Args:
            code: The 6-digit code the call or the text gave, as a string so
                a leading zero is kept.

        A wrong code is a 422 `verification_code_wrong`
        (`errors[0].meta["attemptsLeft"]`; after 5 the code is closed). No
        open code is a 409 `verification_code_closed`: send a new code. A
        502 (no try was used) and a 503 (the number IS verified, the phone
        system was not told) ask for the same request again, and a repeat on
        a `verified` caller ID answers 200 again. A resend after no answer
        can use a second try of a code that was wrong.

        Needs `caller-ids:write`.
        """
        response = self._client.request(
            "POST", f"{_one(verified_caller_id)}/verify", json={"code": code}
        )
        return _caller_id(response.json())


def _one(verified_caller_id: str) -> str:
    """The path of one caller ID, its id escaped into one segment."""
    return f"{_PATH}/{_path_segment(verified_caller_id, noun=_NOUN)}"


def _send_code_body(*, code_method: str, extension: str | None) -> dict[str, str]:
    """The FLAT JSON body of `send_code()`, not a JSON:API document.
    `extension` is left off when it is None."""
    body = {"codeMethod": code_method}
    if extension is not None:
        body["extension"] = extension
    return body


def _send_code_headers(idempotency_key: str | None) -> dict[str, str]:
    """The `Idempotency-Key` header of `send_code()`.

    MADE HERE, ONCE PER CALL, before the request exists, as in
    `pbx.subscribers.call()`: the one resend this client makes by itself
    (after a 401) carries the same key, so the API reads it as a retry and
    sends no second code. Only None gets a fresh key: an empty string is
    the caller's key, sent as given, and the API refuses it with a 400.
    """
    key = idempotency_key if idempotency_key is not None else str(uuid.uuid4())
    return {"Idempotency-Key": key}


def _caller_id(payload: Any) -> VerifiedCallerId:
    """One `VerifiedCallerIdDocumentResponse`, as the object this package hands back."""
    return VerifiedCallerId._from_resource(_data_object(payload))


def _sent_code(response: httpx.Response) -> VerifiedCallerId:
    """The answer of `send_code()`, marked True when the API replayed it.

    `Idempotent-Replay: true` is the only thing that tells a replay from a
    fresh answer: the body is the first request's either way.
    """
    replayed = response.headers.get("Idempotent-Replay") == "true"
    return replace(_caller_id(response.json()), idempotent_replay=replayed)


def _page(document: Any) -> VerifiedCallerIdPage:
    """One `GET /v1/verified-caller-ids` body, as the page this package hands back."""
    if not isinstance(document, Mapping):
        document = {}

    return VerifiedCallerIdPage(
        verified_caller_ids=tuple(
            VerifiedCallerId._from_resource(item) for item in _resources(document)
        ),
        next_url=_next_link(document),
        next_cursor=_next_cursor(document),
        raw=document,
    )


def _subscriber_page(document: Any) -> CallerIdSubscriberPage:
    """One `GET /v1/verified-caller-ids/{id}/subscribers` body, as a page."""
    if not isinstance(document, Mapping):
        document = {}

    return CallerIdSubscriberPage(
        subscribers=tuple(CallerIdSubscriber._from_resource(item) for item in _resources(document)),
        next_url=_next_link(document),
        next_cursor=_next_cursor(document),
        raw=document,
    )
