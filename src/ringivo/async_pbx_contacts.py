"""A customer's shared contacts — awaited.

The SIBLING of pbx_contacts.py, method for method: each body here is its
twin's body with an `await` on the line that goes to the network. The request
builders, the page reader and the path are imported rather than copied, for
the reason async_fax_accounts.py gives about its own imports.

Read pbx_contacts.py for the whys: what a write answers with, why the reads
are a few seconds behind, and how to send a call again.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .fax_accounts import _JSONAPI, NOT_GIVEN, NotGiven
from .faxes import _data_object
from .models import PbxContact, PbxContactPage
from .pbx_contacts import (
    _PATH,
    _contact_page,
    _contact_path,
    _create_document,
    _create_headers,
    _list_params,
    _update_document,
)

if TYPE_CHECKING:  # pragma: no cover - import cycle broken for the type only
    from .async_client import AsyncRingivo

__all__ = ["AsyncPbxContacts"]


class AsyncPbxContacts:
    """The `client.pbx.contacts` namespace on `AsyncRingivo`."""

    def __init__(self, client: AsyncRingivo) -> None:
        self._client = client

    async def list(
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

        The awaited twin of `PbxContacts.list`, and the same arguments mean
        the same things. Needs `pbx-contacts:read`.
        """
        params = _list_params(customer, search, number, after, before, page_size)
        response = await self._client.request("GET", _PATH, params=params)
        return _contact_page(response.json())

    async def get(self, contact_id: str) -> PbxContact:
        """Read one shared contact.

        The awaited twin of `PbxContacts.get`. A contact of another customer
        or account answers 404, not 403. Needs `pbx-contacts:read`.
        """
        response = await self._client.request("GET", _contact_path(contact_id))
        return PbxContact._from_resource(_data_object(response.json()))

    async def create(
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

        The awaited twin of `PbxContacts.create`: the same rules for the
        fields, and the same refusals. Needs `pbx-contacts:write`.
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
        response = await self._client.request(
            "POST",
            _PATH,
            accept=_JSONAPI,
            headers=_create_headers(idempotency_key),
            json=document,
        )
        return PbxContact._from_resource(_data_object(response.json()))

    async def update(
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

        The awaited twin of `PbxContacts.update`: a sparse PATCH, where
        `None` clears a field and a call that names no field raises
        `ValueError`. Needs `pbx-contacts:write`.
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
        response = await self._client.request(
            "PATCH",
            path,
            accept=_JSONAPI,
            headers={"Content-Type": _JSONAPI},
            json=document,
        )
        return PbxContact._from_resource(_data_object(response.json()))

    async def delete(self, contact_id: str) -> None:
        """Delete a contact. Returns when the phone system no longer has it.

        The awaited twin of `PbxContacts.delete`. Needs `pbx-contacts:write`.
        """
        await self._client.request("DELETE", _contact_path(contact_id))
