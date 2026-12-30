"""Your numbers: the name that people see when one of them calls.

    client.phone_numbers.set_outbound_caller_name(number_id, name="Harbor Dental")
    client.phone_numbers.remove_outbound_caller_name(number_id)

-- ONLY THE OUTBOUND CALLER NAME IS HERE ----------------------------------------
This namespace does not list, read, assign or route a number. For those, use
`client.request()`. To see the name as we saved it, read the number and take
`outboundCallerName` from its attributes:

    number = client.request("GET", f"/v1/phone-numbers/{number_id}").json()["data"]
    number["attributes"]["outboundCallerName"]["name"]  # "HARBOR DENTAL", or None

-- A SCOPE OF ITS OWN ----------------------------------------------------------
Both calls need `numbers:update`. It sets and removes the outbound caller name
of a number, and nothing else: it does not move a number between customers and
it does not write notes. A credential issued for one customer cannot set or
remove the name (403).

-- BOTH ARE SAFE TO SEND AGAIN -------------------------------------------------
The name that the number has is not an error and changes nothing, and a remove
answers the same when the number had no name.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .faxes import _path_segment

if TYPE_CHECKING:  # pragma: no cover - import cycle broken for the type only
    from .client import Ringivo

__all__ = ["PhoneNumbers"]

#: What `_path_segment` calls this resource in its refusal.
_NOUN = "phone number"


class PhoneNumbers:
    """The `client.phone_numbers` namespace."""

    def __init__(self, client: Ringivo) -> None:
        self._client = client

    def set_outbound_caller_name(self, phone_number_id: str, *, name: str) -> None:
        """Set the outbound caller name of a number.

        This is the name that people see when this number calls them (CNAM).
        Sending the name that the number has is not an error and changes
        nothing, so the call is safe to send again. The name stays on the
        number when you take the number back from its customer or assign it
        to another customer.

        Args:
            phone_number_id: The number's id, not its digits.
            name: 1 to 15 characters: letters, digits, spaces and the marks
                `. , & - '`, with at least one letter. Spaces at either end
                are removed, and two or more spaces together become one. A
                curly apostrophe becomes a straight one. We save capital
                letters, because phones show capital letters:
                `Harbor Dental` is saved as `HARBOR DENTAL`.

        Raises:
            ApiError: 422 for another name (`source["pointer"]` is `/name`);
                409 `outbound_caller_name_not_available` for a number on your
                own carrier or a number that has text messaging only (a
                toll-free number can have a name); 403 for a credential
                issued for one customer; 404 for a number that is not yours.

        Needs `numbers:update`.
        """
        self._client.request(
            "POST",
            f"/v1/phone-numbers/{_path_segment(phone_number_id, noun=_NOUN)}/outbound-caller-name",
            json={"name": name},
        )

    def remove_outbound_caller_name(self, phone_number_id: str) -> None:
        """Remove the outbound caller name of a number.

        Returns None also when the number had no name. It is never refused
        with a 409, so a name that was saved before the number moved to your
        own carrier can still be removed.

        Raises:
            ApiError: 403 for a credential issued for one customer; 404 for a
                number that is not yours.

        Needs `numbers:update`.
        """
        self._client.request(
            "DELETE",
            f"/v1/phone-numbers/{_path_segment(phone_number_id, noun=_NOUN)}/outbound-caller-name",
        )
