"""A customer's shared contacts: the names its users' phone apps show for a
number.

    contact = client.pbx.contacts.create(
        customer=customer.id,
        first_name="Ada",
        last_name="Lovelace",
        work_number="+15105550119",
    )
    client.pbx.contacts.update(contact.id, mobile_number="+15105550142")

A contact that one user keeps for itself is not on this list.

-- A WRITE ANSWERS WITH WHAT THE PHONE SYSTEM HOLDS ----------------------------
`create()` and `update()` return the contact as the phone system has it after
the change, so there is nothing to wait for and no need to read it again.
`list()` and `get()` follow the phone system a few seconds behind: right after
a `create()`, `get()` can answer 404. `update()` and `delete()` read the
contact from the phone system first, so they work at once.

-- SENDING ONE AGAIN -----------------------------------------------------------
This client never retries by itself. A 503 `phone_system_unavailable` changed
nothing. After no answer, or a 504 `destination_not_confirmed`, nobody knows yet
whether the change was applied. In each case call the same method again:

- `create()` with the same `idempotency_key` returns the contact that the first
  one added, and adds no second one. So pass your own key when you may have to
  repeat a create, and keep it with the job: a second call with no key has a
  new key, and can add the contact a second time.
- `update()` sets the same values again.
- `delete()` then answers 404 if the first one did delete the contact.

A 500 `internal_error` is not one of these: the phone system refuses the same
call until the API is repaired.

-- ONE SCOPE TO READ, ONE TO CHANGE --------------------------------------------
`pbx-contacts:read` reads and `pbx-contacts:write` changes. A credential for
one customer can hold either.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from .fax_accounts import _JSONAPI, NOT_GIVEN, NotGiven, _given
from .faxes import _data_object, _next_cursor, _next_link, _path_segment
from .models import PbxContact, PbxContactPage

if TYPE_CHECKING:  # pragma: no cover - import cycle broken for the type only
    from .client import Ringivo

__all__ = ["PbxContacts"]

#: What `_path_segment` calls this resource in its refusal.
_NOUN = "contact"

_TYPE = "contacts"

_PATH = "/v1/pbx/contacts"


class PbxContacts:
    """The `client.pbx.contacts` namespace."""

    def __init__(self, client: Ringivo) -> None:
        self._client = client

    def list(
        self,
        *,
        customer: str | None = None,
        search: str | None = None,
        number: str | None = None,
        after: str | None = None,
        before: str | None = None,
        page_size: int | None = None,
    ) -> PbxContactPage:
        """One page of shared contacts, by last name and then first name.

        Like every other list in this package, it takes no sort argument.

        Args:
            customer: Only the contacts of this customer.
            search: A part of the name or of the email address, in any case.
                The first and the last name are matched as one text with a
                blank between them, so `ada love` finds Ada Lovelace.
            number: The contacts with this number as their work,
                mobile, home or fax number, in E.164. The whole number is
                matched. A value with fewer than 7 or more than 15 digits is
                refused with a 400.
            after: Walk forward: the previous page's
                `PbxContactPage.next_cursor`. Mutually exclusive with
                `before`.
            before: Walk backward from a cursor.
            page_size: Rows per page. The default is 25 and the ceiling is
                100.

        The list follows the phone system a few seconds behind, so a contact
        that was added a moment ago can be missing.

        Needs `pbx-contacts:read`. A credential that reaches no customer with
        a phone system is refused with a 400, not given an empty page.
        """
        params = _list_params(customer, search, number, after, before, page_size)
        return _contact_page(self._client.request("GET", _PATH, params=params).json())

    def get(self, contact_id: str) -> PbxContact:
        """Read one shared contact.

        It follows the phone system a few seconds behind, as the list does. A
        contact of another customer or account answers 404, not 403.

        Needs `pbx-contacts:read`.
        """
        response = self._client.request("GET", _contact_path(contact_id))
        return PbxContact._from_resource(_data_object(response.json()))

    def create(
        self,
        *,
        customer: str,
        first_name: str | None = None,
        last_name: str | None = None,
        email: str | None = None,
        work_number: str | None = None,
        mobile_number: str | None = None,
        home_number: str | None = None,
        fax_number: str | None = None,
        idempotency_key: str | None = None,
    ) -> PbxContact:
        """Add a contact to one customer's list.

        Returns when the phone system has the contact, so it can be changed
        or deleted at once.

        Args:
            customer: The customer whose list gets the contact.
            first_name: Up to 64 characters, one line, with no `<`, `>`, `"`,
                `=` or backslash and no HTML character reference such as
                `&quot;`. `O'Brien` and `Smith & Sons` are fine. A contact has
                a first name or a last name.
            last_name: Like `first_name`.
            email: An email address in ASCII, up to 128 characters, with no
                `<`, `>`, `"`, `=`, backtick or `{` and no HTML character
                reference.
            work_number: E.164 with its `+`, like the three numbers below.
            mobile_number: E.164.
            home_number: E.164.
            fax_number: E.164.
            idempotency_key: Your key for this create, sent as the
                `Idempotency-Key` header: 1 to 255 printable ASCII characters,
                such as the contact's id in your own system. **A fresh UUID is
                made when you do not pass one.** The same key and values return
                the contact that was added first. The same key with other
                values is refused with a 422 `idempotency_key_reused`, and so
                is a key whose contact was changed since; while the first
                request still runs it is a 409 `idempotency_key_in_use`. An
                empty key is sent as given and refused with a 400.

        Raises:
            ApiError: 409 `contact_exists` when the customer already has a
                contact with the same names, numbers and email address; 409
                `customer_has_no_phone_system`; 404 for a customer that is not
                yours; 422 for a value the API does not take; 503
                `phone_system_unavailable` when nothing was added; 504
                `destination_not_confirmed` when that is not known. After the
                last two, call it again with the same key.

        Needs `pbx-contacts:write`.
        """
        document = _create_document(
            customer,
            first_name,
            last_name,
            email,
            work_number,
            mobile_number,
            home_number,
            fax_number,
        )
        response = self._client.request(
            "POST",
            _PATH,
            accept=_JSONAPI,
            headers=_create_headers(idempotency_key),
            json=document,
        )
        return PbxContact._from_resource(_data_object(response.json()))

    def update(
        self,
        contact_id: str,
        *,
        first_name: str | None | NotGiven = NOT_GIVEN,
        last_name: str | None | NotGiven = NOT_GIVEN,
        email: str | None | NotGiven = NOT_GIVEN,
        work_number: str | None | NotGiven = NOT_GIVEN,
        mobile_number: str | None | NotGiven = NOT_GIVEN,
        home_number: str | None | NotGiven = NOT_GIVEN,
        fax_number: str | None | NotGiven = NOT_GIVEN,
    ) -> PbxContact:
        """Change a contact, and return it as the phone system holds it after.

        A SPARSE PATCH: only the arguments you pass are sent, and `None`
        clears a field. A contact keeps a first name or a last name. The
        customer cannot change, and there is no argument here that would try.

        Raises:
            ValueError: No field was named.
            ApiError: 404 for a contact that was deleted or is not yours; 422
                for a value the API does not take; 503
                `phone_system_unavailable` when nothing changed; 504
                `destination_not_confirmed` when that is not known. After the
                last two, call it again.

        Needs `pbx-contacts:write`.
        """
        path = _contact_path(contact_id)
        document = _update_document(
            contact_id,
            first_name,
            last_name,
            email,
            work_number,
            mobile_number,
            home_number,
            fax_number,
        )
        response = self._client.request(
            "PATCH",
            path,
            accept=_JSONAPI,
            headers={"Content-Type": _JSONAPI},
            json=document,
        )
        return PbxContact._from_resource(_data_object(response.json()))

    def delete(self, contact_id: str) -> None:
        """Delete a contact. Returns when the phone system no longer has it.

        It cannot be undone, and a second delete answers 404.

        Raises:
            ApiError: 404 for a contact that was deleted or is not yours; 503
                `phone_system_unavailable` when nothing was deleted; 504
                `destination_not_confirmed` when that is not known. After the
                last two, call it again, and read a 404 as "deleted".

        Needs `pbx-contacts:write`.
        """
        self._client.request("DELETE", _contact_path(contact_id))


def _contact_path(contact_id: str) -> str:
    return f"{_PATH}/{_path_segment(contact_id, noun=_NOUN)}"


def _list_params(
    customer: str | None,
    search: str | None,
    number: str | None,
    after: str | None,
    before: str | None,
    page_size: int | None,
) -> dict[str, Any]:
    return {
        "page[after]": after,
        "page[before]": before,
        "page[size]": page_size,
        "filter[customer]": customer,
        "filter[search]": search,
        "filter[number]": number,
    }


def _create_headers(idempotency_key: str | None) -> dict[str, str]:
    """The headers of `create()` besides `Accept`.

    The key is made once per call, before the request exists, so the one
    request that this client repeats by itself (after a 401) carries the same
    key. Only `None` gets a fresh one: an empty string is the caller's key,
    and the API refuses it, as in `subscribers.call()`.
    """
    key = idempotency_key if idempotency_key is not None else str(uuid.uuid4())
    return {"Content-Type": _JSONAPI, "Idempotency-Key": key}


def _create_document(
    customer: str,
    first_name: str | None,
    last_name: str | None,
    email: str | None,
    work_number: str | None,
    mobile_number: str | None,
    home_number: str | None,
    fax_number: str | None,
) -> dict[str, Any]:
    """The create request. On a create, None and a field left off are one thing: not set."""
    attributes = {
        "firstName": first_name,
        "lastName": last_name,
        "email": email,
        "workNumber": work_number,
        "mobileNumber": mobile_number,
        "homeNumber": home_number,
        "faxNumber": fax_number,
    }
    return {
        "data": {
            "type": _TYPE,
            "attributes": {name: value for name, value in attributes.items() if value is not None},
            "relationships": {"customer": {"data": {"type": "customers", "id": customer}}},
        }
    }


def _update_document(
    contact_id: str,
    first_name: str | None | NotGiven,
    last_name: str | None | NotGiven,
    email: str | None | NotGiven,
    work_number: str | None | NotGiven,
    mobile_number: str | None | NotGiven,
    home_number: str | None | NotGiven,
    fax_number: str | None | NotGiven,
) -> dict[str, Any]:
    """The update request: the fields the caller named, a None among them kept as null."""
    attributes = _given(
        {
            "firstName": first_name,
            "lastName": last_name,
            "email": email,
            "workNumber": work_number,
            "mobileNumber": mobile_number,
            "homeNumber": home_number,
            "faxNumber": fax_number,
        }
    )
    if not attributes:
        raise ValueError(
            "update() needs at least one field to change: first_name=, last_name=, email=, "
            "work_number=, mobile_number=, home_number= or fax_number=. Pass None to clear a "
            "field — that counts as a change."
        )
    return {"data": {"type": _TYPE, "id": contact_id, "attributes": attributes}}


def _contact_page(document: Any) -> PbxContactPage:
    """One `GET /v1/pbx/contacts` body, as the page this package hands back."""
    if not isinstance(document, Mapping):
        document = {}
    data = document.get("data")
    resources = data if isinstance(data, list) else []

    return PbxContactPage(
        contacts=tuple(
            PbxContact._from_resource(item) for item in resources if isinstance(item, Mapping)
        ),
        next_url=_next_link(document),
        next_cursor=_next_cursor(document),
        raw=document,
    )
