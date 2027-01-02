"""Your customers' phone systems: who is on them, what is registered, what
was called — and two writes: one asks a phone to ring, and one asks for a
call's transcript.

-- WHY ONE NAMESPACE WITH MANY COLLECTIONS INSIDE IT ---------------------------
`client.pbx.subscribers`, `client.pbx.devices` and `client.pbx.call_records` are
three resources of ONE subject, and the subject is the thing that makes
them legible: a subscriber, the registrations that subscriber's phones have
made, and the calls that came and went. Hanging them flat off the client
would put `client.devices` next to `client.faxes` and leave a reader
guessing which product's devices those are.

-- EVERY READ IS SCOPED, AND THERE IS NO UNSCOPED FORM -------------------------
The platform narrows every `/v1/pbx/` read to the phone-system domains of
the customers your credential may reach. A credential that reaches no such
customer is REFUSED WITH A 400 rather than handed an empty page, so
"nobody has a phone system yet" can never read as "nobody has any
subscribers".
That refusal arrives as an `ApiError`, like any other.

-- THIS SURFACE WRITES ONE SETTING OF THE PHONE SYSTEM -------------------------
Every attribute on `subscribers` and `devices` is read-only, which is why
neither has a `create()`, an `update()` or a `delete()`. Two writes in this
module do not write the phone system. `subscribers.call()` asks the switch
to place a call, and `call_records.request_transcript()` asks it to
transcribe one capture of a call. Each gets an acknowledgement back. The
one setting written is a subscriber's app page:
`subscribers.set_app_page()` and `clear_app_page()`, which app_pages.py
describes. It needs its own scope, `pbx-app-pages:write`.

-- THE TWO SCOPES ARE NOT THE THREE COLLECTIONS --------------------------------
`pbx-users:read` reaches BOTH `subscribers` and `devices` — a registration is
read as part of the subscriber it belongs to, not as a resource of its own.
`pbx-call-records:read` is separate, because a call log is a different
sensitivity from a directory: who called whom, and for how long, is the
half a reseller most often wants to withhold. `subscribers.call()` needs
`pbx-calls:write`, which is a third scope again, for the obvious reason
that it makes somebody's phone ring. The words of a call are separate
again: reading a transcript needs `pbx-transcripts:read` beside
`pbx-call-records:read`, and asking for one needs `pbx-transcripts:write`.

-- TIMESTAMPS: TEXT ON TWO OF THEM, INSTANTS ON THE THIRD ----------------------
A subscriber's and a device's timestamps are served as the phone system stores
them — TEXT, in a format the switch has never published — so this client
publishes them as `str` rather than guessing (models.py says why at
length). A call record's three instants are real `datetime`s: the switch
stores those as Unix epochs, and the API publishes them as RFC 3339 in UTC.

-- THE DATE RANGE ON call_records IS NOT AN ORDINARY FILTER --------------------
The phone system keeps one table per month, so `started_after` and
`started_before` decide which tables are opened at all. With no range you
get the current and previous month — not everything. A range wider than 13
months is refused with a 400 carrying `meta: {"filter": {"maxMonths": 13}}`.

-- VOICEMAIL IS READ FROM THE PHONE SYSTEM, ONE MAILBOX AT A TIME --------------
`client.pbx.voicemails` is a collection too. A voicemail lives under its
subscriber, so each call names the subscriber, and the API keeps no copy:
every read asks the phone system, which can answer 503
`voicemail_source_unavailable`. It needs its own scopes,
`pbx-voicemails:read`, and `pbx-voicemails:write` for its two moves:
`save()` (or restore from the trash) and `delete()` (to the trash). The audio
is a signed link, followed without the bearer token, as for a fax's
document.

-- SHARED CONTACTS ARE READ AND WRITTEN ----------------------------------------
`client.pbx.contacts` is the shared contact list of a customer
(pbx_contacts.py), with its own scopes, `pbx-contacts:read` and
`pbx-contacts:write`.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from .app_pages import _app_page, _app_page_body
from .fax_accounts import _JSONAPI
from .faxes import _data_object, _next_cursor, _next_link, _path_segment
from .models import (
    AppPage,
    CallRecord,
    CallRecordPage,
    PbxCall,
    PbxDevice,
    PbxDevicePage,
    PbxSubscriber,
    PbxSubscriberPage,
    Recording,
    Transcript,
    Voicemail,
    VoicemailList,
    VoicemailTranscript,
)
from .pbx_contacts import PbxContacts

if TYPE_CHECKING:  # pragma: no cover - import cycle broken for the type only
    import httpx

    from .client import Ringivo

__all__ = ["Pbx", "PbxCallRecords", "PbxDevices", "PbxSubscribers", "PbxVoicemails"]

#: What `_path_segment` calls each resource in its refusal.
_SUBSCRIBER_NOUN = "PBX subscriber"
_DEVICE_NOUN = "PBX device"
_CALL_RECORD_NOUN = "call record"
_RECORDING_NOUN = "recording"
_VOICEMAIL_NOUN = "voicemail"

#: The `type` member the click-to-dial request and its answer both carry.
#: A call REQUEST is its own resource — it is not a `subscribers` write and not a
#: call record, which does not exist until the call has happened.
_CALLS_TYPE = "calls"

#: The refusal one bare string of field names earns, in the shape
#: customers.py refuses `ids="<an id>"` with.
_BARE_STRING_FIELDS = (
    "fields must be a list of field names, not one string: a str is read one "
    'character at a time, so fields="direction" would ask for the '
    'one-character field names it is spelled with. Pass fields=["direction"].'
)


class Pbx:
    """The `client.pbx` namespace: five collections and two actions."""

    def __init__(self, client: Ringivo) -> None:
        self.subscribers = PbxSubscribers(client)
        self.devices = PbxDevices(client)
        self.call_records = PbxCallRecords(client)
        self.voicemails = PbxVoicemails(client)
        self.contacts = PbxContacts(client)


class PbxSubscribers:
    """The `client.pbx.subscribers` namespace."""

    def __init__(self, client: Ringivo) -> None:
        self._client = client

    def list(
        self,
        *,
        customer: str | None = None,
        user: str | None = None,
        search: str | None = None,
        kind: str | Sequence[str] | None = None,
        has_devices: bool | None = None,
        after: str | None = None,
        before: str | None = None,
        page_size: int | None = None,
    ) -> PbxSubscriberPage:
        """One page of subscribers — people and machines — extension first.

        For a click-to-call picker, pass `kind="user", has_devices=True`:
        the people who have a phone.

        Args:
            customer: Only the subscribers of this customer's phone system.
            user: EXACT match on the extension — `101` does not match
                `1010`. This is the extension, not a `subscribers` id.
            search: Case-insensitive substring match on the display name,
                first name, last name or extension. The one argument behind
                a directory search box.
            kind: Only these kinds — one word (`"user"`), a comma list
                (`"call_queue,auto_attendant"`) or a list of words. See
                `PbxSubscriber.kind` for the words. A word the API does not
                know is refused with a 400 that names the accepted words,
                never answered with an empty page.
            has_devices: `True` for subscribers with at least one device
                registration, `False` for those with none. Leave it off for
                both.
            after: Walk forward: the previous page's
                `PbxSubscriberPage.next_cursor`. Mutually exclusive with
                `before` — passing both is refused with a 400.
            before: Walk backward from a cursor.
            page_size: Rows per page. The default is 25 and the ceiling is
                100.

        Needs `pbx-users:read`. A credential that reaches no customer with
        a phone system is refused with a 400, not given an empty page.
        """
        params: dict[str, Any] = {
            "page[after]": after,
            "page[before]": before,
            "page[size]": page_size,
            "filter[customer]": customer,
            "filter[user]": user,
            "filter[search]": search,
            "filter[kind]": _kind_param(kind),
            "filter[hasDevices]": has_devices,
        }
        document = self._client.request("GET", "/v1/pbx/subscribers", params=params).json()
        return _subscriber_page(document)

    def get(self, subscriber_id: str) -> PbxSubscriber:
        """Read one subscriber.

        A subscriber outside your customers' domains answers 404, not 403 —
        the same answer an id that names nothing anywhere gives, because
        telling the two apart would tell you the other one exists.

        Needs `pbx-users:read`.
        """
        response = self._client.request(
            "GET",
            f"/v1/pbx/subscribers/{_path_segment(subscriber_id, noun=_SUBSCRIBER_NOUN)}",
        )
        return PbxSubscriber._from_resource(_data_object(response.json()))

    def call(
        self,
        subscriber_id: str,
        *,
        destination: str,
        caller_id: str | None = None,
        auto_answer: bool = False,
        device: str | None = None,
        idempotency_key: str | None = None,
    ) -> PbxCall:
        """Ask this subscriber's phone to call somebody: click-to-dial.

        The phone system rings THIS SUBSCRIBER's phone and connects it to
        `destination`, so the call goes out as them rather than as the
        credential that asked for it.

        The subscriber needs a registered device: one with none, and the
        domain template (`kind == "domain"`), is refused with a 422 titled
        `Not Callable`, and nothing is dialled.

        Returns as soon as the request is ACCEPTED (202), which is the
        whole of what a `PbxCall` says: it was handed to the phone system
        and `status` is `requested`, the only value this endpoint ever
        publishes. Nothing came back to say a phone rang or a person
        answered.

        AND THE ID IT HANDS BACK IS NOT A CALL-RECORD ID. It names the call
        on the PHONE SYSTEM — it is the SIP Call-ID the call is placed
        under — while a call record's id comes from the switch's CDR row.
        To find the records this call wrote, pass it to
        `call_records.list(call_id=...)` once the call has ended. See
        `PbxCall`.

        A RETRY IS SAFE ONLY WITH THE SAME KEY. A call is undoable by
        nothing — a real phone rings and a person picks it up — so every
        request carries an `Idempotency-Key`, which the API requires here
        (a request without one is refused with a 400
        `idempotency_key_required`). This method makes a fresh key for each
        call when you pass none, and sends the same key again on the one
        retry it makes by itself (after a 401). That makes ONE call safe,
        but a second `call()` is a second phone call. To retry a call
        whose answer you never saw — a timeout, a dropped connection — pass
        your own `idempotency_key` and send the same request with it again:
        the API returns the first call's 202, with the same id, and nothing
        is dialled. A REFUSAL OF A RETRY DOES NOT PROVE NOTHING RANG: the
        API checks the subscriber (404), your scope (403) and that the phone
        can be called (422 `Not Callable`) BEFORE it looks at the key, so a
        retry after the phone went offline gets that 422 even when the first
        request placed the call. A 502 says so by itself: the phone system refused the
        request or could not be reached, NOTHING WAS DIALLED, and the
        status it answered with is in `errors[0].meta["vendor_status"]` —
        so a refusal and an outage can be told apart before you try again.
        Only a 202 is kept against a key, so after a refusal the same key
        may be sent again.

        Args:
            subscriber_id: The subscriber whose phone places the call. A
                subscriber your credential cannot reach answers 404, not
                403.
            destination: What to dial — an E.164 number with its `+`, or an
                extension of 2 to 7 digits on that subscriber's own domain,
                which the phone system completes itself.
            caller_id: The number the called party sees. E.164, with or
                without the `+`, and a ten-digit North American number is
                accepted too and answered with its country code. A value
                that is not a telephone number is refused rather than
                ignored. Left off the request when you do not pass one, and
                the subscriber's own is used.
            device: Which of that subscriber's registered devices to call
                from, as a `devices` id. It MUST belong to this subscriber:
                one that does not is refused with a 422 pointing at
                `/data/attributes/device`, whether it is somebody else's or
                does not exist — the two are not told apart, and nothing is
                dialled. Left off the request when you do not pass one, and
                the phone system rings that subscriber's devices as it
                normally would.
            auto_answer: Ask the subscriber's own phone to go off-hook by
                itself instead of ringing. Sent on every request, because it
                is a fact about the call rather than a setting to leave
                alone.
            idempotency_key: Your key for this call, sent as the
                `Idempotency-Key` header: 1 to 255 printable ASCII
                characters, such as a UUID or your own reference
                (`crm-task-8812-dial`). **A fresh UUID is generated when you
                do not pass one.** The key belongs to this endpoint and to
                the customer or tenant your credential acts for. The same
                key with the same request replays the first call; the same
                key with a different request (another destination, another
                subscriber) is refused with a 422 `idempotency_key_reused`;
                the same key while the first request is still running is
                refused with a 409 `idempotency_key_in_use`, whose
                `retry_after` says when to send it again, with the same key
                (`is_retryable()` is True for it). The API trims spaces
                around the key. A key that is blank after that, `""`
                included, is refused with a 400 `idempotency_key_required`:
                an empty key is sent as given, never replaced. A key with a
                character that is not printable ASCII is refused with a 400
                `idempotency_key_invalid`, and so is one longer than 255
                characters; a non-ASCII character never leaves this client,
                because httpx raises `UnicodeEncodeError` before it sends.
                Nothing is dialled on any of these refusals. The API keeps a
                key for at least 24 hours.

        The answer echoes what was actually SENT to the phone system, which
        is not always what you typed: `caller_id` comes back as E.164
        WITHOUT the plus. `idempotent_replay` is True when the API said
        this answer replays an earlier call with the same key — the only
        thing that tells the two apart, because the body is the first
        call's either way.

        Needs `pbx-calls:write`.
        """
        response = self._client.request(
            "POST",
            f"/v1/pbx/subscribers/{_path_segment(subscriber_id, noun=_SUBSCRIBER_NOUN)}/calls",
            accept=_JSONAPI,
            headers=_call_headers(idempotency_key),
            json=_call_document(
                destination=destination,
                caller_id=caller_id,
                auto_answer=auto_answer,
                device=device,
            ),
        )
        return _placed_call(response)

    def set_app_page(
        self,
        subscriber_id: str,
        *,
        url: str,
        label: str,
        icon: str | None = None,
    ) -> AppPage:
        """Set or replace the app page of one subscriber.

        It outranks the customer's page for this subscriber, which makes it
        the way to show a page to one user first (a pilot). The same page
        goes to the iOS app, the Android app and the web phone. The apps
        load `url` as you set it and add nothing about the user, so your
        page signs its users in itself. Never put a secret in `url`: anyone
        can read it.

        Safe to send again: a set the phone system already holds changes
        nothing. Send the same call again after a 502 (the phone system
        failed part way) or a 409 titled `Change in progress` (`is_retryable()`
        is False for that 409; the README's "Retrying from a queue" says how
        to match it).

        Args:
            subscriber_id: The subscriber, as `subscribers.list()` returns
                it — a `subscribers` id, not an extension.
            url: The page's address: `https://` and a host name, at most
                2,000 characters. No IP address as the host, no user name
                or password, and no `[` or `]` (also not percent-encoded):
                each is a 422 on `/url`, and its `detail` says why.
            label: The text of the menu entry, 1 to 64 characters.
            icon: A Material icon name (lower-case letters, digits and
                `_`). Left off the request when None, and the API then
                uses `open_in_new`.

        Returns the `AppPage` as written. It is an echo of the set, not a
        read: `complete` is always True there, and `effective` is the page
        you sent. A page your provider set for many customers (`source`
        `default`) outranks it, and only `get_app_page()` shows that. To see
        the change applied, read the page a few seconds later and compare
        `page` with what you sent.

        Raises:
            ApiError: 422 for a refused member (its `source["pointer"]` names
                it; nothing is written), 409 for a change in progress, 502
                and 503 as above. A subscriber you cannot reach is a 404.

        Needs `pbx-app-pages:write`, on a credential for your whole account.
        """
        response = self._client.request(
            "POST",
            f"/v1/pbx/subscribers/{_path_segment(subscriber_id, noun=_SUBSCRIBER_NOUN)}/app-page",
            json=_app_page_body(url=url, label=label, icon=icon),
        )
        return _app_page(response.json())

    def get_app_page(self, subscriber_id: str) -> AppPage:
        """Read the app page of one subscriber.

        `page` is the subscriber's own page, or None when it has none.
        `effective` is what its apps show, and `source` says where that
        comes from: `subscriber`, `role`, `customer` or `default`. A read shows a
        change a few seconds after a set or clear.

        Needs `pbx-app-pages:read`.
        """
        response = self._client.request(
            "GET",
            f"/v1/pbx/subscribers/{_path_segment(subscriber_id, noun=_SUBSCRIBER_NOUN)}/app-page",
        )
        return _app_page(response.json())

    def clear_app_page(self, subscriber_id: str) -> None:
        """Remove the app page of one subscriber.

        The subscriber then gets the customer's page. The API answers 204
        also when there was no page, so this is safe to send again; send it
        again after a 502.

        Needs `pbx-app-pages:write`.
        """
        self._client.request(
            "DELETE",
            f"/v1/pbx/subscribers/{_path_segment(subscriber_id, noun=_SUBSCRIBER_NOUN)}/app-page",
        )


class PbxDevices:
    """The `client.pbx.devices` namespace."""

    def __init__(self, client: Ringivo) -> None:
        self._client = client

    def list(
        self,
        *,
        customer: str | None = None,
        subscriber: str | None = None,
        registered: bool | None = None,
        after: str | None = None,
        before: str | None = None,
        page_size: int | None = None,
    ) -> PbxDevicePage:
        """One page of registrations, by address of record.

        Args:
            customer: Only the registrations on this customer's phone
                system.
            subscriber: Only this subscriber's registrations, BY
                `subscribers` ID — not by extension, which is what `user=` on
                `subscribers.list()` takes. An id you cannot reach answers an
                empty page rather than a refusal.
            registered: `True` for registrations that have not expired,
                `False` for the rest. Leave it off for both.
            after: Walk forward: the previous page's
                `PbxDevicePage.next_cursor`. Mutually exclusive with
                `before`.
            before: Walk backward from a cursor.
            page_size: Rows per page. The default is 25 and the ceiling is
                100.

        Needs `pbx-users:read` — the SAME scope as `subscribers`, not one of its
        own: a registration is read as part of the subscriber it belongs
        to.
        """
        params: dict[str, Any] = {
            "page[after]": after,
            "page[before]": before,
            "page[size]": page_size,
            "filter[customer]": customer,
            "filter[subscriber]": subscriber,
            "filter[registered]": registered,
        }
        document = self._client.request("GET", "/v1/pbx/devices", params=params).json()
        return _device_page(document)

    def get(self, pbx_device_id: str) -> PbxDevice:
        """Read one registration.

        A registration outside your customers' domains answers 404, not
        403. So does one that has expired and been swept: the row exists
        because something registered, and it stops existing when nothing
        does.

        Needs `pbx-users:read`.
        """
        response = self._client.request(
            "GET",
            f"/v1/pbx/devices/{_path_segment(pbx_device_id, noun=_DEVICE_NOUN)}",
        )
        return PbxDevice._from_resource(_data_object(response.json()))


class PbxCallRecords:
    """The `client.pbx.call_records` namespace."""

    def __init__(self, client: Ringivo) -> None:
        self._client = client

    def list(
        self,
        *,
        customer: str | None = None,
        started_after: str | None = None,
        started_before: str | None = None,
        direction: str | None = None,
        fields: Sequence[str] | None = None,
        subscriber: str | None = None,
        call_id: str | None = None,
        include_hidden: bool | None = None,
        after: str | None = None,
        before: str | None = None,
        page_size: int | None = None,
    ) -> CallRecordPage:
        """One page of calls, newest first.

        THE DATE RANGE DECIDES WHICH MONTHS ARE READ, and that is not an
        ordinary filter: the phone system keeps one table per month, so
        `started_after` and `started_before` decide which tables are opened
        at all. Pass neither and you get the current and previous month —
        not everything there is. A range wider than 13 months is refused
        with a 400 carrying `meta: {"filter": {"maxMonths": 13}}`, so
        backfilling a longer history means walking it a window at a time.

        Args:
            customer: Only the calls on this customer's phone system.
            started_after: Calls that started at or after this moment, RFC
                3339 — `"2026-09-01T00:00:00Z"`.
            started_before: Calls that started at or before this moment,
                RFC 3339.
            direction: `inbound`, `outbound` or `internal`. `inbound` selects
                both answered and missed inbound calls. A word outside that
                list is refused with a 400 rather than answered with an empty
                page, which is why this client passes the value through
                instead of keeping a copy of the vocabulary that would go
                stale here. There is no filter on disposition: each
                `CallRecord` still carries `disposition`, and the list
                takes no argument for it.
            fields: Ask for the EXTENDED tier on this page — the phone
                system's own raw values, off by default. This is a JSON:API
                sparse fieldset, so it NARROWS rather than adds: naming any
                field here means every other field on the response is
                exactly what you named, standard ones included. Pass a
                list, e.g. `["direction", "startedAt", "origCallId",
                "terminatedTo"]`, in the API's own camelCase spelling — not
                this client's snake_case attribute names. Leave it off for
                the standard tier. Naming a field the API does not publish
                is a 400.
            subscriber: Calls with this subscriber on EITHER leg — placed
                by them or taken by them — by `subscribers` id, not by
                extension.
            call_id: The records that carry ONE call id: the `id` that
                `subscribers.call()` returned, a leg's SIP Call-ID
                (`orig_call_id` or `term_call_id` on a record), or the `callId`
                of a `pbx.recording.created` or `pbx.transcript.created`
                webhook. A click-to-dial call's record appears once the call
                has ended, and that call writes two records: by default
                the list returns the visible dial-out record, and the hidden
                leg that rang the subscriber comes back only with
                `include_hidden=True`. THE DATE RANGE STILL APPLIES: the
                call id is matched only inside the months your range
                covers, and with no `started_after` or `started_before`
                that is the current and the previous month. To find an
                older call, pass a range that covers when it was placed. So
                an empty page means the call has not ended yet, it was
                placed outside the range, or the id names no call. It is
                never an error.
            include_hidden: `True` also returns the records the phone
                system marks hidden. They are left out by default, which is
                what the phone system's own call log does; a direct `get()`
                serves one either way.
            after: Walk forward: the previous page's
                `CallRecordPage.next_cursor`. Mutually exclusive with
                `before`.
            before: Walk backward from a cursor.
            page_size: Rows per page. The default is 25 and the ceiling is
                100.

        Needs `pbx-call-records:read`, which is a separate scope from
        `pbx-users:read`: a call log is a different sensitivity from a
        directory.
        """
        params: dict[str, Any] = {
            "page[after]": after,
            "page[before]": before,
            "page[size]": page_size,
            "filter[customer]": customer,
            "filter[startedAfter]": started_after,
            "filter[startedBefore]": started_before,
            "filter[direction]": direction,
            "fields[call-records]": _fields_param(fields),
            "filter[subscriber]": subscriber,
            "filter[callId]": call_id,
            "filter[includeHidden]": include_hidden,
        }
        document = self._client.request("GET", "/v1/pbx/call-records", params=params).json()
        return _call_record_page(document)

    def get(self, call_record_id: str) -> CallRecord:
        """Read one call.

        A HIDDEN RECORD IS SERVED HERE. The list leaves it out and a direct
        read does not — the same asymmetry the phone system's own portal
        has, and the reason `hidden` is a fact about where a record can be
        found rather than about whether it exists.

        A call on a domain your credential cannot reach answers 404, not
        403.

        Needs `pbx-call-records:read`.
        """
        response = self._client.request(
            "GET",
            f"/v1/pbx/call-records/{_path_segment(call_record_id, noun=_CALL_RECORD_NOUN)}",
        )
        return CallRecord._from_resource(_data_object(response.json()))

    def recordings(self, call_record_id: str) -> tuple[Recording, ...]:
        """Every capture of one call, each with a freshly minted content link.

        NOT PAGINATED, and deliberately so: this is the captures of ONE
        call — bounded by its two legs, not a walk over a growing table —
        so there is no `after`/`before` cursor to pass and nothing beyond
        this tuple to walk. The console's own schema agrees:
        `RecordingCollectionDocument` carries no `links.next` or
        `meta.page` at all.

        Each `Recording.content_url` is short-lived. Call this again for a
        fresh one rather than caching a URL past its `expires_at`.

        A call outside your customers' domains answers 404, not 403 — the
        same posture `get()` has, so a stranger's call cannot be told apart
        from one that does not exist anywhere.

        Needs `pbx-call-records:read` — the same scope `get()` and `list()`
        need. Recording media is not a second resource to be granted: it is
        the audio of a call log entry you can already read.
        """
        response = self._client.request(
            "GET",
            f"/v1/pbx/call-records/{_path_segment(call_record_id, noun=_CALL_RECORD_NOUN)}/recordings",
        )
        return _recordings(response.json())

    def transcripts(self, call_record_id: str) -> tuple[Transcript, ...]:
        """One item per capture of the call, with the state of its transcript.

        ONE ITEM PER RECORDING, not one per transcript that exists: a
        capture with no words yet still appears, as a `Transcript` with
        `transcript_status` of `none` or `requested` and no turns,
        so you can tell "no transcript yet" from "no recording at all". NOT
        PAGINATED, for the same reason `recordings()` is not: the console's
        own `TranscriptCollectionDocument` carries no `links.next` or
        `meta.page`.

        This is the collection read only: it carries no speaker turns and
        no `channels`. `transcript()` reads one capture with its turns and
        channels, and says when a transcription
        permanently gave up. `request_transcript()` asks for one.

        A call outside your customers' domains answers 404, not 403 — the
        same posture `get()` and `recordings()` have.

        Needs BOTH `pbx-call-records:read` AND `pbx-transcripts:read`,
        asked in that order: the first decides whether you may see the
        call at all, and the second — a separate grant, because the words
        of a call are searchable and cheap to mine at scale in a way the
        call log itself is not — decides whether you may see that anyone
        spoke. A caller without it learns nothing about which captures
        have words.
        """
        response = self._client.request(
            "GET",
            f"/v1/pbx/call-records/{_path_segment(call_record_id, noun=_CALL_RECORD_NOUN)}/transcripts",
        )
        return _transcripts(response.json())

    def transcript(self, call_record_id: str, recording_id: str) -> Transcript:
        """Read one capture's transcript, with its speaker turns.

        `recording_id` is the `id` of an item from `transcripts()` or
        `recordings()` — the same id on both. The answer carries `segments`,
        the turns of the conversation in the order they were spoken.

        A 404 is not always "no such thing", and `ApiError.code` says which:
        `transcript_not_requested` (nobody asked — call
        `request_transcript()`), `transcript_pending` (asked for, not written
        yet — ask again in a few minutes), `transcript_failed`
        (transcription gave up; there is nothing to wait for) or `not_found`
        (no such call of yours, or no such capture of it).

        Needs BOTH `pbx-call-records:read` AND `pbx-transcripts:read`.
        """
        response = self._client.request("GET", _transcript_path(call_record_id, recording_id))
        return Transcript._from_resource(_data_object(response.json()))

    def request_transcript(self, call_record_id: str, recording_id: str) -> Transcript:
        """Ask for one capture's transcript. The work is asynchronous.

        Returns at once. A 202 answers a `Transcript` with
        `status == "pending"`: poll `transcript()` or `transcripts()` until
        it is `ready`, or subscribe to the `pbx.transcript.created`
        webhook. A capture that is already transcribed answers 200 with the
        `ready` transcript, and starts nothing new.

        IT IS SAFE TO REPEAT. A capture already asked for answers 202 again
        and starts no second transcription.

        Raises:
            RecordingAudioMissingError: 409 — there is no audio for this
                capture, so it cannot be transcribed.
            TranscriptionCappedError: 429 — the daily transcription budget
                is spent. `retry_after` is the seconds until it resets at
                00:00 UTC.
            TranscriptRequestLimitedError: 429 — this call was asked about
                the maximum number of times in the window (3 a day by
                default, counted across all of the call's captures).
                `retry_after` is the seconds until one more ask is accepted.
            ApiError: 404 with `code == "transcript_failed"` when this
                capture's transcription already gave up, or `not_found`;
                503 `transcription_unavailable` when transcription on demand
                is not available.

        Needs `pbx-call-records:read` AND `pbx-transcripts:write`.
        """
        response = self._client.request("POST", _transcript_path(call_record_id, recording_id))
        return Transcript._from_resource(_data_object(response.json()))


class PbxVoicemails:
    """The `client.pbx.voicemails` namespace: one subscriber's mailbox.

    A voicemail lives under its subscriber, so every call names the
    subscriber first: `list(subscriber_id)`, `get(subscriber_id, key)`,
    `transcript(subscriber_id, key)`. The subscriber's id is from
    `client.pbx.subscribers`.

    WE KEEP NO COPY of a message. Every read asks the phone system, so a list
    is what the mailbox holds now (a transcript is our own stored text). When the phone system does not answer, the API
    answers 503 with `code == "voicemail_source_unavailable"` and
    `retry_after`; `is_retryable()` is True for it. Send the same call again
    after `retry_after` seconds. The client does not retry by itself.

    Needs `pbx-voicemails:read` to read (`transcript()` included), and
    `pbx-voicemails:write` (which includes the read) for `save()` and
    `delete()`. A credential for one
    customer can hold either. The download itself needs no scope: the link
    is the authorization.

    `pbx_host` ON THE CALLS THAT NAME ONE VOICEMAIL is the phone system
    server to ask first. When you act on a voicemail webhook, send back the
    `pbxHost` of its `data`, as it is: that server has the change first. You
    never need it. With None, or an empty one, the API asks the customer's
    primary server. It chooses which server is asked first, and never what
    the answer is, and a host name that is no server now is ignored, so an
    old webhook never makes a call fail. `list()` does not take it: the list
    always reads the customer's primary server, so for a moment after a
    `save()` or a `delete()` with `pbx_host`, the list can still show the
    message where it was. `download()` needs none: it follows the link.
    """

    def __init__(self, client: Ringivo) -> None:
        self._client = client

    def list(
        self,
        subscriber_id: str,
        *,
        state: str | Sequence[str] | None = None,
    ) -> VoicemailList:
        """The voicemails in one subscriber's mailbox, newest first.

        NOT PAGED: the API reads a mailbox whole, up to 200 messages in each
        state. `VoicemailList.truncated` is True when a state held more.
        The items carry no audio link; read one with `get()` for it. An empty list is a normal answer.

        Args:
            subscriber_id: The mailbox's subscriber, a `subscribers` id.
            state: Only these states: one word (`"new"`), a comma list
                (`"new,saved"`) or a list of words. The words are `new`,
                `saved` and `deleted`. A word outside them is refused with a
                400 that names the accepted words. None, or an empty list,
                is all three.

        Raises:
            ApiError: 404 `not_found` when no subscriber of yours has that
                id (one of another account answers the same way); 503
                `voicemail_source_unavailable`, with `retry_after`.

        Needs `pbx-voicemails:read`.
        """
        response = self._client.request(
            "GET",
            _voicemails_path(subscriber_id),
            params={"filter[state]": _kind_param(state)},
        )
        return _voicemail_list(response.json())

    def get(self, subscriber_id: str, key: str, *, pbx_host: str | None = None) -> Voicemail:
        """Read one voicemail, with its audio link.

        `key` is the `key` of a `list()` item: the file name without
        `.wav`. The answer carries `content_url` (a new five-minute link on
        every read; `download()` follows it). The words are not on it: when
        `transcript_status` is `available`, read them with `transcript()`.
        Every read writes an audit entry that names your credential.

        Args:
            subscriber_id: The mailbox's subscriber, a `subscribers` id.
            key: The voicemail's `key`.
            pbx_host: The phone system server to ask first: send back the
                `pbxHost` of a voicemail webhook's `data`, as it is. One host
                name: letters, digits, `.` and `-`, at most 253 characters.
                None sends no parameter.

        Raises:
            ApiError: 404 with `code == "voicemail_not_found"` when the
                mailbox holds no voicemail with that key now (a deleted one
                stays one or two nights), or `not_found` when no subscriber
                of yours has that id; 503 `voicemail_source_unavailable`,
                with `retry_after`; 400 when `pbx_host` is not one host
                name.

        Needs `pbx-voicemails:read`.
        """
        response = self._client.request(
            "GET", _voicemail_path(subscriber_id, key), params={"pbxHost": pbx_host}
        )
        return Voicemail._from_resource(_data_object(response.json()))

    def transcript(
        self, subscriber_id: str, key: str, *, pbx_host: str | None = None
    ) -> VoicemailTranscript:
        """Read our transcript of one voicemail, as plain text.

        `text` is the words of the message, with no speaker labels, and an
        empty string when nobody spoke. It is never the phone system's own
        transcript. A read that returns words writes an audit entry that
        names your credential.

        THERE IS ONE ONLY WHEN `transcript_status` IS `available`. For a
        message we did not transcribe (`none`) the API answers 404
        `voicemail_transcript_not_found`. A new message can be transcribed
        about a minute after it was left; the
        `pbx.voicemail_transcript.created` webhook says when.

        Args:
            subscriber_id: The mailbox's subscriber, a `subscribers` id.
            key: The voicemail's `key`.
            pbx_host: The phone system server to ask first: send back the
                `pbxHost` of a voicemail webhook's `data`, as it is. One host
                name: letters, digits, `.` and `-`, at most 253 characters.
                None sends no parameter.

        Raises:
            ApiError: 404 with `code == "voicemail_transcript_not_found"`
                when we did not transcribe this voicemail,
                `voicemail_not_found` when the mailbox holds no voicemail
                with that key now (the transcript goes with the message), or
                `not_found` when no subscriber of yours has that id or the
                transcript cannot be read now (ask again later); 503
                `voicemail_source_unavailable`, with `retry_after`; 400 when
                `pbx_host` is not one host name.

        Needs `pbx-voicemails:read`.
        """
        response = self._client.request(
            "GET",
            f"{_voicemail_path(subscriber_id, key)}/transcript",
            params={"pbxHost": pbx_host},
        )
        return VoicemailTranscript._from_resource(_data_object(response.json()))

    def save(self, subscriber_id: str, key: str, *, pbx_host: str | None = None) -> Voicemail:
        """Save one voicemail, or restore a deleted one.

        Moves the message to the saved folder, as the phone's own save
        does: a `new` message becomes `saved`, and a `deleted` one (in the
        trash) is restored and becomes `saved`. No body is sent.

        THE ANSWER IS WHAT THE MAILBOX SHOWS AFTER THE CHANGE. The API moves
        the message, reads the mailbox again, and answers the voicemail in
        the shape of a `list()` item: `content_url` is None (read it with
        `get()` for a link). SAFE TO SEND AGAIN: a message that
        is already saved answers at once and changes nothing.

        Args:
            subscriber_id: The mailbox's subscriber, a `subscribers` id.
            key: The voicemail's `key`.
            pbx_host: The phone system server to ask first: send back the
                `pbxHost` of a voicemail webhook's `data`, as it is. One host
                name: letters, digits, `.` and `-`, at most 253 characters.
                None sends no parameter.

        Raises:
            ApiError: 404 with `code == "voicemail_not_found"` when the
                mailbox holds no voicemail with that key now (a message the
                phone system already removed from the trash cannot be
                restored), or `not_found` when no subscriber of yours has
                that id; 503 `voicemail_source_unavailable`, with
                `retry_after`, when the phone system did not answer or the
                mailbox still shows the message where it was. Send the same
                call again after `retry_after` seconds. The client does not
                retry by itself. 400 when `pbx_host` is not one host name.

        Needs `pbx-voicemails:write`.
        """
        response = self._client.request(
            "POST",
            f"{_voicemail_path(subscriber_id, key)}/save",
            params={"pbxHost": pbx_host},
        )
        return Voicemail._from_resource(_data_object(response.json()))

    def delete(self, subscriber_id: str, key: str, *, pbx_host: str | None = None) -> None:
        """Delete one voicemail: move it to the trash.

        As the phone's own delete does: its `state` becomes `deleted`, and
        `list(state="deleted")` shows it. The phone system removes it one or
        two nights later; until then, `save()` restores it. This never
        removes a message at once.

        Returns None once the mailbox shows the message deleted: the API
        moves it, reads the mailbox again, and answers 204. SAFE TO SEND
        AGAIN: a message that is already deleted answers 204 at once.

        Args:
            subscriber_id: The mailbox's subscriber, a `subscribers` id.
            key: The voicemail's `key`.
            pbx_host: The phone system server to ask first: send back the
                `pbxHost` of a voicemail webhook's `data`, as it is. One host
                name: letters, digits, `.` and `-`, at most 253 characters.
                None sends no parameter.

        Raises:
            ApiError: 404 `voicemail_not_found` when the mailbox holds no
                voicemail with that key now (the phone system already
                removed it from the trash), or `not_found` when no
                subscriber of yours has that id; 503
                `voicemail_source_unavailable`, with `retry_after`, when the
                phone system did not answer or the mailbox still shows the
                message where it was. Send the same call again after
                `retry_after` seconds. 400 when `pbx_host` is not one host
                name.

        Needs `pbx-voicemails:write`.
        """
        self._client.request(
            "DELETE", _voicemail_path(subscriber_id, key), params={"pbxHost": pbx_host}
        )

    def download(self, voicemail: Voicemail) -> bytes:
        """The voicemail's audio, `audio/wav`: follow its `content_url`.

        The download goes out with NO `Authorization` header, through the
        same unauthenticated connection as `faxes.media()`. The link is
        followed exactly as the API minted it; the signature covers all of
        it. Save the bytes with `.wav`, as `content_type` says.

        Args:
            voicemail: A voicemail read with `get()`. A `list()` item has no
                link.

        Raises:
            ValueError: The voicemail has no link (`content_url` is None or
                empty). No request is sent.
            ApiError: 403 when the link expired (five minutes after the
                read) or was changed: call `get()` again for a fresh link;
                404 `not_found` when the message left the mailbox after the
                read; 503 `voicemail_source_unavailable`, with
                `retry_after`.

        No scope is needed for the download itself.
        """
        return self._client._download(_voicemail_content_url(voicemail))


def _voicemails_path(subscriber_id: str) -> str:
    """`/v1/pbx/subscribers/{subscriber}/voicemails`, the id escaped inside
    its own segment and an empty one refused by its name."""
    return f"/v1/pbx/subscribers/{_path_segment(subscriber_id, noun=_SUBSCRIBER_NOUN)}/voicemails"


def _voicemail_path(subscriber_id: str, key: str) -> str:
    """`/v1/pbx/subscribers/{subscriber}/voicemails/{key}`, each part escaped
    inside its own segment and an empty one refused by its name."""
    return f"{_voicemails_path(subscriber_id)}/{_path_segment(key, noun=_VOICEMAIL_NOUN)}"


def _voicemail_list(document: Any) -> VoicemailList:
    """One `GET .../voicemails` body, as the list handed back.

    `meta.truncated` is present and True only when a state held more than
    one read returns; anything else reads as False.
    """
    if not isinstance(document, Mapping):
        document = {}
    meta = document.get("meta")
    return VoicemailList(
        voicemails=tuple(Voicemail._from_resource(item) for item in _resources(document)),
        truncated=isinstance(meta, Mapping) and meta.get("truncated") is True,
        raw=document,
    )


def _voicemail_content_url(voicemail: Voicemail) -> str:
    """The link `download()` follows, or a refusal before any request.

    A `list()` item has no link by design, and `""` is never sent (the spec
    says `format: uri`); either one is refused here rather than followed
    into an `httpx.UnsupportedProtocol`.
    """
    if not voicemail.content_url:
        raise ValueError(
            "this voicemail has no download link: a list() item carries none. "
            "Read it with pbx.voicemails.get() for a fresh link."
        )
    return voicemail.content_url


def _transcript_path(call_record_id: str, recording_id: str) -> str:
    """`/v1/pbx/call-records/{callRecord}/transcripts/{recording}`, each id
    escaped inside its own segment and an empty one refused by its name."""
    call = _path_segment(call_record_id, noun=_CALL_RECORD_NOUN)
    recording = _path_segment(recording_id, noun=_RECORDING_NOUN)
    return f"/v1/pbx/call-records/{call}/transcripts/{recording}"


def _call_document(
    *,
    destination: str,
    caller_id: str | None,
    auto_answer: bool,
    device: str | None,
) -> dict[str, Any]:
    """The JSON:API document `subscribers.call()` posts.

    `callerId` and `device` are LEFT OUT when they were not passed, rather
    than sent as null. They are optional members of a create, and on a
    create there is nothing to clear: an absent `callerId` means "use the
    subscriber's own", which is not the same request as one naming no
    caller id at all. That is why neither takes the `NOT_GIVEN` sentinel
    the sparse PATCHes in fax_accounts.py need — two states are enough
    here, so `None` can be the spelling of "I said nothing".

    `autoAnswer` is different and is always sent: it is a fact about this
    call, it has a default the caller can see in the signature, and `False`
    is a real value rather than a silence.
    """
    attributes: dict[str, Any] = {"destination": destination, "autoAnswer": auto_answer}
    if caller_id is not None:
        attributes["callerId"] = caller_id
    if device is not None:
        attributes["device"] = device

    return {"data": {"type": _CALLS_TYPE, "attributes": attributes}}


def _call_headers(idempotency_key: str | None) -> dict[str, str]:
    """The headers `subscribers.call()` sends besides `Accept`.

    THE KEY IS MADE HERE, ONCE PER `call()`, before the request exists. So
    the one request this client repeats by itself — the 401 retry in
    auth.py (and async_auth.py for `AsyncRingivo`), which resends the same
    request — carries the same key, and the API reads it as a retry of this
    call rather than a second call. A key made per attempt would be the
    double dial the key exists to prevent.

    ONLY `None` GETS A FRESH KEY. An empty string is the caller's key and
    is sent as given, as in `faxes.send()`: the API refuses a blank key with
    a 400 `idempotency_key_required` and never reads it as "no key". A
    retry key that came out blank (a column that defaults to `""`) must fail
    loudly, not turn into a new key that dials again.
    """
    key = idempotency_key if idempotency_key is not None else str(uuid.uuid4())
    return {"Content-Type": _JSONAPI, "Idempotency-Key": key}


def _placed_call(response: httpx.Response) -> PbxCall:
    """The `PbxCall` a click-to-dial 202 carries, marked when it is a replay.

    `Idempotent-Replay: true` is the ONLY thing that tells a replay from a
    fresh accept: the body is the first call's 202 either way, with the same
    id and the same `requestedAt`.
    """
    replayed = response.headers.get("Idempotent-Replay") == "true"
    return replace(
        PbxCall._from_resource(_data_object(response.json())), idempotent_replay=replayed
    )


def _subscriber_page(document: Any) -> PbxSubscriberPage:
    """One `GET /v1/pbx/subscribers` body, as the page this package hands back."""
    if not isinstance(document, Mapping):
        document = {}

    return PbxSubscriberPage(
        subscribers=tuple(PbxSubscriber._from_resource(item) for item in _resources(document)),
        next_url=_next_link(document),
        next_cursor=_next_cursor(document),
        raw=document,
    )


def _device_page(document: Any) -> PbxDevicePage:
    """One `GET /v1/pbx/devices` body, as the page this package hands back."""
    if not isinstance(document, Mapping):
        document = {}

    return PbxDevicePage(
        devices=tuple(PbxDevice._from_resource(item) for item in _resources(document)),
        next_url=_next_link(document),
        next_cursor=_next_cursor(document),
        raw=document,
    )


def _call_record_page(document: Any) -> CallRecordPage:
    """One `GET /v1/pbx/call-records` body, as the page handed back."""
    if not isinstance(document, Mapping):
        document = {}

    return CallRecordPage(
        call_records=tuple(CallRecord._from_resource(item) for item in _resources(document)),
        next_url=_next_link(document),
        next_cursor=_next_cursor(document),
        raw=document,
    )


def _recordings(document: Any) -> tuple[Recording, ...]:
    """One `GET .../recordings` body, as the tuple this package hands back.

    A plain tuple, not a page: see `Recording`'s own docstring for why —
    this is the captures of one call, and the wire shape carries nothing
    to page through.
    """
    if not isinstance(document, Mapping):
        document = {}
    return tuple(Recording._from_resource(item) for item in _resources(document))


def _transcripts(document: Any) -> tuple[Transcript, ...]:
    """One `GET .../transcripts` body, as the tuple this package hands back.

    Same NOT-PAGED shape as `_recordings`, for the same reason.
    """
    if not isinstance(document, Mapping):
        document = {}
    return tuple(Transcript._from_resource(item) for item in _resources(document))


def _fields_param(fields: Sequence[str] | None) -> str | None:
    """The `fields[call-records]` value: one comma-joined string, or the
    parameter left off entirely.

    ONE BARE STRING IS REFUSED, for the reason `customers.list(ids=...)`
    refuses one: a `str` IS a `Sequence[str]`, so `fields="direction"`
    type-checks and would be read one character at a time — four
    one-character field names nothing on the API matches. Pass a list even
    for a single field: `fields=["direction"]`.

    `None` and an empty sequence both leave the parameter off, which is the
    same "send nothing" the API's own sparse-fieldset syntax reads as the
    standard tier — there is no separate spelling for "every field".
    """
    if isinstance(fields, str):
        raise ValueError(_BARE_STRING_FIELDS)
    if fields is None:
        return None
    names = tuple(fields)
    return ",".join(names) if names else None


def _kind_param(kind: str | Sequence[str] | None) -> str | None:
    """The `filter[kind]` value: one comma-joined string, or the parameter
    left off entirely.

    A `str` is sent as it is, so `"user"` and `"call_queue,auto_attendant"`
    both work — unlike `fields`, a bare string here is the common case, not
    a mistake. Any other sequence is joined with commas. `None` and an
    empty sequence leave the parameter off: every kind.
    """
    if kind is None or isinstance(kind, str):
        return kind or None
    words = tuple(kind)
    return ",".join(words) if words else None


def _resources(document: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """The `data` member's resource objects, and nothing that is not one.

    The three page readers above differ only in which model they build, so
    the defensive read they share lives here rather than three times: a
    `data` that is missing or is not a list reads as no rows, and an item
    that is not an object is dropped rather than raising.
    """
    data = document.get("data")
    return [item for item in (data if isinstance(data, list) else []) if isinstance(item, Mapping)]
