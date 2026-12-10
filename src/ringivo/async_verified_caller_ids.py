"""Verified caller IDs: add a number, send it a code, enter the code — awaited.

The SIBLING of verified_caller_ids.py, method for method. Each body here is
its twin's body with an `await` on the line that goes to the network. The
module-private helpers verified_caller_ids.py owns — the paths, the bodies,
the `Idempotency-Key` header and the readers of an answer — are pure
functions of their arguments, so they are imported, not duplicated.

Read verified_caller_ids.py for the whys: the three steps, and what is safe
to send again on each call.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal

from .fax_accounts import _JSONAPI
from .models import CallerIdSubscriberPage, VerifiedCallerId, VerifiedCallerIdPage
from .verified_caller_ids import (
    _PATH,
    _TYPE,
    _caller_id,
    _one,
    _page,
    _send_code_body,
    _send_code_headers,
    _sent_code,
    _subscriber_page,
)

if TYPE_CHECKING:  # pragma: no cover - import cycle broken for the type only
    from .async_client import AsyncRingivo

__all__ = ["AsyncVerifiedCallerIds"]


class AsyncVerifiedCallerIds:
    """The `client.verified_caller_ids` namespace on `AsyncRingivo`."""

    def __init__(self, client: AsyncRingivo) -> None:
        self._client = client

    async def list(
        self,
        *,
        customer: str | None = None,
        e164: str | None = None,
        state: str | None = None,
        after: str | None = None,
        before: str | None = None,
        page_size: int | None = None,
    ) -> VerifiedCallerIdPage:
        """The awaited twin of `VerifiedCallerIds.list`. Needs `caller-ids:read`."""
        params: dict[str, Any] = {
            "page[after]": after,
            "page[before]": before,
            "page[size]": page_size,
            "filter[customer]": customer,
            "filter[e164]": e164,
            "filter[state]": state,
        }
        response = await self._client.request("GET", _PATH, params=params)
        return _page(response.json())

    async def get(self, verified_caller_id: str) -> VerifiedCallerId:
        """The awaited twin of `VerifiedCallerIds.get`. Needs `caller-ids:read`."""
        response = await self._client.request("GET", _one(verified_caller_id))
        return _caller_id(response.json())

    async def create(
        self,
        *,
        customer: str,
        e164: str,
        right_to_use_confirmed: Literal[True],
        label: str | None = None,
    ) -> VerifiedCallerId:
        """The awaited twin of `VerifiedCallerIds.create`: sent once, with no
        `Idempotency-Key`. Needs `caller-ids:write`."""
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
        response = await self._client.request(
            "POST", _PATH, accept=_JSONAPI, headers={"Content-Type": _JSONAPI}, json=document
        )
        return _caller_id(response.json())

    async def update(self, verified_caller_id: str, *, label: str | None) -> VerifiedCallerId:
        """The awaited twin of `VerifiedCallerIds.update`. Needs `caller-ids:write`."""
        path = _one(verified_caller_id)
        document = {
            "data": {"type": _TYPE, "id": verified_caller_id, "attributes": {"label": label}}
        }
        response = await self._client.request(
            "PATCH", path, accept=_JSONAPI, headers={"Content-Type": _JSONAPI}, json=document
        )
        return _caller_id(response.json())

    async def delete(self, verified_caller_id: str) -> None:
        """The awaited twin of `VerifiedCallerIds.delete`: a 409
        `caller_id_in_use` while users show the number, and a resend after a
        500 answers 404. Needs `caller-ids:write`."""
        await self._client.request("DELETE", _one(verified_caller_id))

    async def subscribers(
        self,
        verified_caller_id: str,
        *,
        after: str | None = None,
        before: str | None = None,
        page_size: int | None = None,
    ) -> CallerIdSubscriberPage:
        """The awaited twin of `VerifiedCallerIds.subscribers`. Needs `caller-ids:read`."""
        params: dict[str, Any] = {
            "page[after]": after,
            "page[before]": before,
            "page[size]": page_size,
        }
        response = await self._client.request(
            "GET", f"{_one(verified_caller_id)}/subscribers", params=params
        )
        return _subscriber_page(response.json())

    async def send_code(
        self,
        verified_caller_id: str,
        *,
        code_method: Literal["call", "text"],
        extension: str | None = None,
        idempotency_key: str | None = None,
    ) -> VerifiedCallerId:
        """The awaited twin of `VerifiedCallerIds.send_code`: an
        `Idempotency-Key` on every request (yours, or a fresh UUID made once
        per call), and `idempotent_replay` read off the answer. To resend,
        pass your own key and send it again. Needs `caller-ids:write`."""
        response = await self._client.request(
            "POST",
            f"{_one(verified_caller_id)}/send-code",
            headers=_send_code_headers(idempotency_key),
            json=_send_code_body(code_method=code_method, extension=extension),
        )
        return _sent_code(response)

    async def verify(self, verified_caller_id: str, *, code: str) -> VerifiedCallerId:
        """The awaited twin of `VerifiedCallerIds.verify`: no key, and the API
        asks for the same request again after a 502 or a 503. A resend after
        no answer can use a second try of a wrong code. Needs
        `caller-ids:write`."""
        response = await self._client.request(
            "POST", f"{_one(verified_caller_id)}/verify", json={"code": code}
        )
        return _caller_id(response.json())
