"""Your numbers: the name that people see when one of them calls — awaited.

The SIBLING of phone_numbers.py, method for method: each body here is its
twin's body with an `await` on the line that goes to the network. The noun and
faxes.py's path escaper are imported rather than copied, for the reason
async_fax_accounts.py gives about its own imports.

Read phone_numbers.py for the whys: what this namespace leaves to
`client.request()`, the scope, and why both calls are safe to send again.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .faxes import _path_segment
from .phone_numbers import _NOUN

if TYPE_CHECKING:  # pragma: no cover - import cycle broken for the type only
    from .async_client import AsyncRingivo

__all__ = ["AsyncPhoneNumbers"]


class AsyncPhoneNumbers:
    """The `client.phone_numbers` namespace on `AsyncRingivo`."""

    def __init__(self, client: AsyncRingivo) -> None:
        self._client = client

    async def set_outbound_caller_name(self, phone_number_id: str, *, name: str) -> None:
        """Set the outbound caller name of a number.

        The awaited twin of `PhoneNumbers.set_outbound_caller_name`: the same
        rules for `name`, and the same refusals. Needs `numbers:update`.
        """
        await self._client.request(
            "POST",
            f"/v1/phone-numbers/{_path_segment(phone_number_id, noun=_NOUN)}/outbound-caller-name",
            json={"name": name},
        )

    async def remove_outbound_caller_name(self, phone_number_id: str) -> None:
        """Remove the outbound caller name of a number.

        The awaited twin of `PhoneNumbers.remove_outbound_caller_name`: it
        returns None also when the number had no name. Needs
        `numbers:update`.
        """
        await self._client.request(
            "DELETE",
            f"/v1/phone-numbers/{_path_segment(phone_number_id, noun=_NOUN)}/outbound-caller-name",
        )
