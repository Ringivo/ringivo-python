"""What this client hands back: frozen, snake_cased, and ours.

Nothing generated ever crosses the public boundary. The `TypedDict`s in
`ringivo._generated_types` are rewritten wholesale from the spec, so a
caller who held one would be holding a shape whose fields, names and
nullability can change with a tool upgrade or a spec sync they never asked
for. These dataclasses change only when this package decides they do — and
they read the wire defensively rather than trusting those shapes, which is
why the readers below check every value's type instead of assuming it.

They are FROZEN because a fax is a record of something that already
happened. Assigning to one would look like it changed the fax and would
change nothing at all.

Every model keeps the JSON object it was built from in `raw`. A field the
API adds after this release still reaches the caller through it, so a new
server field never has to wait for a new SDK.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, TypeAlias

from typing_extensions import deprecated

__all__ = [
    "AppPage",
    "AppPageValue",
    "CallRecord",
    "CallRecordPage",
    "Customer",
    "CustomerPage",
    "FailureCause",
    "Fax",
    "FaxAccount",
    "FaxAccountNumber",
    "FaxAccountPage",
    "FaxAccountUser",
    "FaxAccountUserPage",
    "FaxDocument",
    "FaxPage",
    "InboundMessage",
    "InboundMessageMediaItem",
    "InboundMessageMediaWithLink",
    "InboundMessagePage",
    "MediaLink",
    "MessageDeliveredEvent",
    "MessageEvent",
    "MessageFailedEvent",
    "MessageFailedEventData",
    "MessageReceivedEvent",
    "MessageReceivedEventData",
    "MessageSender",
    "MessageSentEvent",
    "OutboundMessage",
    "OutboundMessageEventData",
    "OutboundMessageMediaItem",
    "PbxCall",
    "PbxContact",
    "PbxContactPage",
    "PbxDevice",
    "PbxDevicePage",
    "PbxSubscriber",
    "PbxSubscriberPage",
    "Recording",
    "Transcript",
    "TranscriptSegment",
    "UnknownMessageEvent",
    "Voicemail",
    "VoicemailList",
    "WebhookDelivery",
    "WebhookDeliveryPage",
    "WebhookEndpoint",
    "WebhookEndpointPage",
    "WebhookTestDelivery",
    "WebhookTestDeliveryPage",
]


def _parse_datetime(value: Any) -> datetime | None:
    """An ISO-8601 instant as the API writes it, or None.

    The API writes both `...T11:02:31.000000Z` and `...T11:02:31+00:00`.
    `datetime.fromisoformat` only learned to read the `Z` form in Python
    3.11, and this package supports 3.10, so the `Z` is translated here
    rather than left to the standard library. An unparseable value yields
    None instead of raising: a timestamp this client cannot read is not a
    reason to refuse the caller their fax, and the original string is still
    in `raw`.
    """
    if not isinstance(value, str) or not value:
        return None
    text = f"{value[:-1]}+00:00" if value.endswith("Z") else value
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _text(source: Mapping[str, Any], key: str) -> str | None:
    value = source.get(key)
    return value if isinstance(value, str) else None


def _integer(source: Mapping[str, Any], key: str) -> int | None:
    value = source.get(key)
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _number(source: Mapping[str, Any], key: str) -> float | None:
    """A JSON number as a float — an integral one included, since `5` and
    `5.0` are the same number on the wire — or None."""
    value = source.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _boolean(source: Mapping[str, Any], key: str) -> bool | None:
    value = source.get(key)
    return value if isinstance(value, bool) else None


def _mapping(source: Mapping[str, Any], key: str) -> Mapping[str, Any] | None:
    value = source.get(key)
    return value if isinstance(value, Mapping) else None


def _strings(source: Mapping[str, Any], key: str) -> tuple[str, ...] | None:
    """A list of names as a tuple, or None when the member is not a list.

    AN EMPTY TUPLE AND None ARE NOT THE SAME READING, which is why this does
    not flatten one into the other. On a webhook endpoint's `events`, a
    write must name at least one event type. `None` or `()` can still come
    back from a row the rule never reached, and the platform treats it as
    every event in scope. So `null`, a missing member and a value of the
    wrong type all read None here, while `[]` reads `()`.

    A non-string item is dropped rather than raising, for the reason every
    other reader in this module gives: the whole value is still in `raw`.
    """
    value = source.get(key)
    if not isinstance(value, list):
        return None
    return tuple(item for item in value if isinstance(item, str))


def _relationship_id(resource: Mapping[str, Any], name: str) -> str | None:
    """The id inside a to-one relationship's linkage, or None.

    THE LINKAGE IS OPTIONAL IN THE DOCUMENT, so None here does not mean the
    resource has no such relation. JSON:API lets a server answer a
    relationship with `links` alone and no `data` member at all, and this
    API's own schema marks the member `NotRequired`. So a None reads
    "the server did not send the linkage on this response", never "there is
    no customer" — and `raw` still carries whatever did arrive.
    """
    relationships = _mapping(resource, "relationships")
    relation = _mapping(relationships, name) if relationships else None
    data = _mapping(relation, "data") if relation else None
    return _text(data, "id") if data else None


def _relationship_ids(resource: Mapping[str, Any], name: str) -> tuple[str, ...] | None:
    """Every id inside a to-MANY relationship's linkage, or None.

    The to-many twin of `_relationship_id`, and it keeps the same
    distinction the singular one does: None means THE SERVER DID NOT SEND
    THE LINKAGE — a `links`-only relationship is legal JSON:API and this
    API's schema marks the member `NotRequired` — while `()` means it sent
    an empty list, which really is "none of them".

    Flattening the two would turn "we did not tell you" into "there are
    none", and on a user's `devices` those read very differently: one says
    nothing, the other says nobody has registered a phone.
    """
    relationships = _mapping(resource, "relationships")
    relation = _mapping(relationships, name) if relationships else None
    if relation is None:
        return None
    data = relation.get("data")
    if not isinstance(data, list):
        return None
    return tuple(
        identifier
        for item in data
        if isinstance(item, Mapping) and (identifier := _text(item, "id")) is not None
    )


@dataclass(frozen=True)
class FaxDocument:
    """One of a fax's documents, described but never reachable from here.

    No object key and no URL is published on a fax. The bytes are reached
    only through `client.faxes.media()`, which mints a short-lived link and
    records who asked.
    """

    kind: str | None = None
    ordinal: int | None = None
    content_type: str | None = None
    byte_size: int | None = None
    sha256: str | None = None
    pages: int | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def _from_json(cls, source: Mapping[str, Any]) -> FaxDocument:
        return cls(
            kind=_text(source, "kind"),
            ordinal=_integer(source, "ordinal"),
            content_type=_text(source, "contentType"),
            byte_size=_integer(source, "byteSize"),
            sha256=_text(source, "sha256"),
            pages=_integer(source, "pages"),
            raw=source,
        )


@dataclass(frozen=True)
class Fax:
    """One fax, inbound or outbound.

    `from_` carries the trailing underscore PEP 8 prescribes for a field
    whose name is a Python keyword; every other name is the API's own,
    snake_cased.

    A fax is complete however you got it: `faxes.get()`, `faxes.list()`,
    `faxes.send()` and `faxes.cancel()` all answer the full `faxes`
    resource. Only against an older server, which answers `send` and
    `cancel` with a flat acknowledgement, are the fields that answer does
    not carry None; `faxes.get()` is where the rest lives then.
    """

    id: str
    status: str | None = None
    direction: str | None = None
    from_: str | None = None
    to: str | None = None
    failure_code: str | None = None
    pages_total: int | None = None
    pages_transferred: int | None = None
    partial: bool | None = None
    attempt_count: int | None = None
    resolution: str | None = None
    client_reference: str | None = None
    cover_page: Mapping[str, Any] | None = None
    read: bool | None = None
    archived: bool | None = None
    tags: Mapping[str, Any] | None = None
    documents: tuple[FaxDocument, ...] = ()
    created_at: datetime | None = None
    completed_at: datetime | None = None
    idempotent_replay: bool | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def _from_resource(cls, resource: Mapping[str, Any]) -> Fax:
        """Build from a JSON:API resource object — `faxes.get()`/`list()`."""
        attributes = _mapping(resource, "attributes") or {}
        documents = attributes.get("documents")

        return cls(
            id=_text(resource, "id") or "",
            status=_text(attributes, "status"),
            direction=_text(attributes, "direction"),
            from_=_text(attributes, "from"),
            to=_text(attributes, "to"),
            failure_code=_text(attributes, "failureCode"),
            pages_total=_integer(attributes, "pagesTotal"),
            pages_transferred=_integer(attributes, "pagesTransferred"),
            partial=_boolean(attributes, "partial"),
            attempt_count=_integer(attributes, "attemptCount"),
            resolution=_text(attributes, "resolution"),
            client_reference=_text(attributes, "clientReference"),
            cover_page=_mapping(attributes, "coverPage"),
            read=_boolean(attributes, "read"),
            archived=_boolean(attributes, "archived"),
            tags=_mapping(attributes, "tags"),
            documents=tuple(
                FaxDocument._from_json(d)
                for d in (documents if isinstance(documents, list) else [])
                if isinstance(d, Mapping)
            ),
            created_at=_parse_datetime(attributes.get("createdAt")),
            completed_at=_parse_datetime(attributes.get("completedAt")),
            raw=resource,
        )

    @classmethod
    def _from_acknowledgement(
        cls,
        payload: Mapping[str, Any],
        *,
        idempotent_replay: bool | None = None,
    ) -> Fax:
        """Build from the flat `data` object `send` and `cancel` answer.

        Their bodies are plain JSON, not JSON:API documents — which is why
        this is a second constructor rather than a flag on the first one.
        The members are camelCase (`clientReference`, `createdAt`).
        """
        return cls(
            id=_text(payload, "id") or "",
            status=_text(payload, "status"),
            direction=_text(payload, "direction"),
            from_=_text(payload, "from"),
            to=_text(payload, "to"),
            client_reference=_text(payload, "clientReference"),
            created_at=_parse_datetime(payload.get("createdAt")),
            idempotent_replay=idempotent_replay,
            raw=payload,
        )


@dataclass(frozen=True)
class FaxPage:
    """One page of `faxes.list()`, newest first.

    `next_cursor` is the server's own cursor, read from
    `meta.page.nextCursor` — never one this client built. The cursor
    encodes the row AND the direction, and its meaning belongs to the
    server; pass it straight back as `after=` to read the following page.
    It is None on the last page.

    `next_url` mirrors `links.next` — present on every page but the last,
    where it is absent.
    """

    faxes: tuple[Fax, ...] = ()
    next_url: str | None = None
    next_cursor: str | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    def __iter__(self) -> Iterator[Fax]:
        return iter(self.faxes)

    def __len__(self) -> int:
        return len(self.faxes)

    def __getitem__(self, index: int) -> Fax:
        return self.faxes[index]


@dataclass(frozen=True)
class MediaLink:
    """A short-lived capability, plus the facts about what is behind it.

    Every call mints a fresh one and writes an audit entry naming who
    asked, so do not cache it past `expires_at` or pass it on: anyone
    holding this URL reads that document with no further authorization.
    """

    url: str
    expires_at: datetime | None = None
    byte_size: int | None = None
    sha256: str | None = None
    id: str | None = None
    kind: str | None = None
    content_type: str | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def _from_json(cls, payload: Mapping[str, Any]) -> MediaLink:
        """Build from the answer of a media or thumbnail link.

        Two shapes are read. The JSON:API document
        `{"data": {"type": "fax-documents", "id", "attributes": {...}}}`
        carries `id`, `kind` and `content_type` as well; its `contentUrl`
        is `url`. The older flat `{url, expiresAt, byteSize, sha256}` has
        none of those three, so they are None.
        """
        data = _mapping(payload, "data")
        if data is not None:
            attributes = _mapping(data, "attributes") or {}
            return cls(
                url=_text(attributes, "contentUrl") or "",
                expires_at=_parse_datetime(attributes.get("expiresAt")),
                byte_size=_integer(attributes, "byteSize"),
                sha256=_text(attributes, "sha256"),
                id=_text(data, "id"),
                kind=_text(attributes, "kind"),
                content_type=_text(attributes, "contentType"),
                raw=payload,
            )
        return cls(
            url=_text(payload, "url") or "",
            expires_at=_parse_datetime(payload.get("expiresAt")),
            byte_size=_integer(payload, "byteSize"),
            sha256=_text(payload, "sha256"),
            raw=payload,
        )


@dataclass(frozen=True)
class FaxAccount:
    """One fax account: a customer's container for numbers, faxes and settings.

    `retention_days` and `retention_pages` are the two prune rules, and
    **None means the rule is OFF** — pages are kept for ever, or without a
    count limit. The API writes `null` for that, so None is the honest
    reading of it; it is also what you get if a server stops sending the
    member at all, and `raw` is where the two can be told apart.

    `customer_id` is the customer this account belongs to, when the server
    sends the relationship linkage. It is None when the server answers the
    relationship with links alone, which is legal and says nothing about the
    account (see `_relationship_id`).

    An account is never moved between customers: every fax it holds carries
    the customer it was sent or received for, so `update()` cannot change it
    and naming a different one is refused.
    """

    id: str
    name: str | None = None
    header_text: str | None = None
    default_from_e164: str | None = None
    retention_days: int | None = None
    retention_pages: int | None = None
    status: str | None = None
    customer_id: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def _from_resource(cls, resource: Mapping[str, Any]) -> FaxAccount:
        """Build from a JSON:API resource object — every fax-account call."""
        attributes = _mapping(resource, "attributes") or {}

        return cls(
            id=_text(resource, "id") or "",
            name=_text(attributes, "name"),
            header_text=_text(attributes, "headerText"),
            default_from_e164=_text(attributes, "defaultFromE164"),
            retention_days=_integer(attributes, "retentionDays"),
            retention_pages=_integer(attributes, "retentionPages"),
            status=_text(attributes, "status"),
            customer_id=_relationship_id(resource, "customer"),
            created_at=_parse_datetime(attributes.get("createdAt")),
            updated_at=_parse_datetime(attributes.get("updatedAt")),
            raw=resource,
        )


@dataclass(frozen=True)
class FaxAccountPage:
    """One page of `fax_accounts.list()`, newest first.

    The same shape as `FaxPage`, and for the same reasons: `next_cursor` is
    the server's own cursor read out of `meta.page.nextCursor`, never one
    this client built, and it is None on the last page. `next_url` mirrors
    `links.next`, which is absent rather than null at the end.
    """

    accounts: tuple[FaxAccount, ...] = ()
    next_url: str | None = None
    next_cursor: str | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    def __iter__(self) -> Iterator[FaxAccount]:
        return iter(self.accounts)

    def __len__(self) -> int:
        return len(self.accounts)

    def __getitem__(self, index: int) -> FaxAccount:
        return self.accounts[index]


@dataclass(frozen=True)
class FaxAccountNumber:
    """One number routed to a fax account.

    It is a `phone-numbers` resource — the routing API's own object, read
    here through the account it points at. This model carries the members a
    fax integration needs and leaves the rest in `raw`, which is where a
    number's messaging and voice blocks stay.

    Attaching a number is NOT this SDK's act and not this account's: a number
    points at one destination, and that rule belongs to the number
    (`POST /v1/phone-numbers/{id}/routing`, reachable through
    `client.request()`).
    """

    id: str
    e164: str | None = None
    status: str | None = None
    country: str | None = None
    activated_at: datetime | None = None
    created_at: datetime | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def _from_resource(cls, resource: Mapping[str, Any]) -> FaxAccountNumber:
        attributes = _mapping(resource, "attributes") or {}

        return cls(
            id=_text(resource, "id") or "",
            e164=_text(attributes, "e164"),
            status=_text(attributes, "status"),
            country=_text(attributes, "country"),
            activated_at=_parse_datetime(attributes.get("activatedAt")),
            created_at=_parse_datetime(attributes.get("createdAt")),
            raw=resource,
        )


@dataclass(frozen=True)
class FaxAccountUser:
    """One grant: a person may read one fax account's content.

    A ROW HERE IS A PAIR AND A FACT, not a user and not an account. It says
    that this user may read this account's faxes and pages, and it exists or
    it does not — there is no route that changes one, so a grant is
    withdrawn by deleting it and re-made by creating another.

    It is the answer to "who can see this account's faxes?", which is why
    the API publishes `user_email` on the row: a page of ids answers nobody's
    question. The email is the grantee's at the time of the read, not a copy
    this grant owns.

    `fax_account_id` and `user_id` are the two halves of the pair, read out
    of the relationship linkages. Either is None when the server answered
    that relationship with links alone — legal in JSON:API, and a statement
    about the response rather than about the grant (see `_relationship_id`).
    `raw` still carries whatever did arrive.

    Reading a grant needs `fax:read`; making or withdrawing one needs
    `fax-accounts:write`. The split is the point: administering an account
    is permission-gated, while reading its content is grant-gated.
    """

    id: str
    fax_account_id: str | None = None
    user_id: str | None = None
    user_email: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def _from_resource(cls, resource: Mapping[str, Any]) -> FaxAccountUser:
        """Build from a JSON:API resource object — every grant call."""
        attributes = _mapping(resource, "attributes") or {}

        return cls(
            id=_text(resource, "id") or "",
            fax_account_id=_relationship_id(resource, "faxAccount"),
            user_id=_relationship_id(resource, "user"),
            user_email=_text(attributes, "userEmail"),
            created_at=_parse_datetime(attributes.get("createdAt")),
            updated_at=_parse_datetime(attributes.get("updatedAt")),
            raw=resource,
        )


@dataclass(frozen=True)
class FaxAccountUserPage:
    """One page of `fax_account_users.list()`, newest first.

    The same shape as `FaxAccountPage`, and for the same reasons:
    `next_cursor` is the server's own cursor read out of
    `meta.page.nextCursor`, never one this client built, and it is None on
    the last page. `next_url` mirrors `links.next`, which is absent rather
    than null at the end.

    The rows are called `grants` because that is what they are: one row per
    (user, fax account) pair. An empty page is a real answer — nobody has
    been granted this account, and that is not the same as an account that
    does not exist, which is a 404.
    """

    grants: tuple[FaxAccountUser, ...] = ()
    next_url: str | None = None
    next_cursor: str | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    def __iter__(self) -> Iterator[FaxAccountUser]:
        return iter(self.grants)

    def __len__(self) -> int:
        return len(self.grants)

    def __getitem__(self, index: int) -> FaxAccountUser:
        return self.grants[index]


@dataclass(frozen=True)
class WebhookEndpoint:
    """One registered endpoint: where the platform calls you, and about what.

    `scope_type` and `scope_id` say what this endpoint hears about — a
    tenant, a customer or one fax account — and they are fixed for its life.
    The three are matched as a containment order, so a reseller-wide
    endpoint and a per-account one both hear about the same fax.

    `events` is the list of event names asked for. **A write must name at
    least one** — `None` or an empty tuple can still come back here, from a
    row the rule never reached, and the platform treats either reading as
    "every event in scope". This client tells the two apart rather than
    flattening one into the other — None is the `null` the API sent, `()`
    is the `[]` — so `raw` still carries the exact shape a read returned.

    `secret` IS ONLY EVER FILLED IN ONCE PER SECRET. It carries a value on
    the object `create()` returns and on the one `rotate_secret()` returns,
    and it is None on every other read — the platform keeps no readable
    copy, so a None here is an honest statement and not a gap. Store it when
    you first see it.

    `secret_previous_expires_at` is the deadline the PREVIOUS secret stops
    signing at, and it is None outside a rotation's 24-hour grace window.
    During that window a delivery's signature header carries two `v1`
    values, newest first, and `webhooks.verify()` accepts either.
    """

    id: str
    scope_type: str | None = None
    scope_id: str | None = None
    url: str | None = None
    events: tuple[str, ...] | None = None
    active: bool | None = None
    secret: str | None = None
    secret_previous_expires_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def _from_resource(cls, resource: Mapping[str, Any]) -> WebhookEndpoint:
        """Build from a JSON:API resource object — every endpoint call."""
        attributes = _mapping(resource, "attributes") or {}

        return cls(
            id=_text(resource, "id") or "",
            scope_type=_text(attributes, "scopeType"),
            scope_id=_text(attributes, "scopeId"),
            url=_text(attributes, "url"),
            events=_strings(attributes, "events"),
            active=_boolean(attributes, "active"),
            secret=_text(attributes, "secret"),
            secret_previous_expires_at=_parse_datetime(attributes.get("secretPreviousExpiresAt")),
            created_at=_parse_datetime(attributes.get("createdAt")),
            updated_at=_parse_datetime(attributes.get("updatedAt")),
            raw=resource,
        )


@dataclass(frozen=True)
class WebhookEndpointPage:
    """One page of `webhook_endpoints.list()`, newest first.

    The same shape as `FaxAccountPage`, and for the same reasons:
    `next_cursor` is the server's own cursor read out of
    `meta.page.nextCursor`, never one this client built, and it is None on
    the last page. `next_url` mirrors `links.next`, which is absent rather
    than null at the end.

    No endpoint on this page carries a secret. Only the create and the
    rotate that minted one ever publish it.
    """

    endpoints: tuple[WebhookEndpoint, ...] = ()
    next_url: str | None = None
    next_cursor: str | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    def __iter__(self) -> Iterator[WebhookEndpoint]:
        return iter(self.endpoints)

    def __len__(self) -> int:
        return len(self.endpoints)

    def __getitem__(self, index: int) -> WebhookEndpoint:
        return self.endpoints[index]


@dataclass(frozen=True)
class WebhookDelivery:
    """One delivery the platform still owes you, or gave up on.

    THIS IS EVIDENCE OF A FAILURE, NOT A HISTORY. A delivery that reaches
    your endpoint leaves no row at all: a row appears when an attempt
    fails, moves along the retry ladder, and is removed the moment a later
    attempt succeeds. So `status` is `pending` — still on the ladder — or
    `dead`, which is what an outage cost you. There is no `delivered`.

    `endpoint_id` is the endpoint this was for, when the server sends the
    relationship linkage; it is None when the server answers that
    relationship with links alone, which is legal and says nothing about
    the delivery (see `_relationship_id`).

    `payload_sha256` is the digest of the exact bytes that were signed. The
    body itself is never published here, so an integrator who kept what
    they received can prove it is what was sent, and nobody who only reads
    this collection learns the contents of somebody's fax.

    `attempt_no` counts the POSTs made, not the ones that failed.
    `status_code` is what your server answered and is None when it was
    never reached — `error` is why, in that case.

    The API also publishes a `deliveredAt` member. It is not read into this
    model: it is always `null`, kept only so a client generated against an
    older spec still parses, and treating it as a status would be wrong in
    both directions. It is still in `raw`.
    """

    id: str
    endpoint_id: str | None = None
    event_id: str | None = None
    event_type: str | None = None
    payload_sha256: str | None = None
    status: str | None = None
    attempt_no: int | None = None
    status_code: int | None = None
    duration_ms: int | None = None
    error: str | None = None
    next_attempt_at: datetime | None = None
    dead_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def _from_resource(cls, resource: Mapping[str, Any]) -> WebhookDelivery:
        """Build from a JSON:API resource object — both delivery calls."""
        attributes = _mapping(resource, "attributes") or {}

        return cls(
            id=_text(resource, "id") or "",
            endpoint_id=_relationship_id(resource, "endpoint"),
            event_id=_text(attributes, "eventId"),
            event_type=_text(attributes, "eventType"),
            payload_sha256=_text(attributes, "payloadSha256"),
            status=_text(attributes, "status"),
            attempt_no=_integer(attributes, "attemptNo"),
            status_code=_integer(attributes, "statusCode"),
            duration_ms=_integer(attributes, "durationMs"),
            error=_text(attributes, "error"),
            next_attempt_at=_parse_datetime(attributes.get("nextAttemptAt")),
            dead_at=_parse_datetime(attributes.get("deadAt")),
            created_at=_parse_datetime(attributes.get("createdAt")),
            updated_at=_parse_datetime(attributes.get("updatedAt")),
            raw=resource,
        )


@dataclass(frozen=True)
class WebhookDeliveryPage:
    """One page of `webhook_deliveries.list()`, newest first.

    The same shape and the same cursor rules as `FaxAccountPage`. An empty
    page is the good news here: nothing is owed and nothing was given up
    on.
    """

    deliveries: tuple[WebhookDelivery, ...] = ()
    next_url: str | None = None
    next_cursor: str | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    def __iter__(self) -> Iterator[WebhookDelivery]:
        return iter(self.deliveries)

    def __len__(self) -> int:
        return len(self.deliveries)

    def __getitem__(self, index: int) -> WebhookDelivery:
        return self.deliveries[index]


@dataclass(frozen=True)
class WebhookTestDelivery:
    """The result of ONE test event, sent to one endpoint when you asked.

    `webhook_endpoints.send_test()` returns one of these with its 202, and
    `webhook_test_deliveries.get()` reads it again. `id` is also the
    `eventId` of the body that was sent, so a receiver that logs event ids
    can find this test in its own log.

    `endpoint_id` is the endpoint the test was sent to. The API always
    sends that linkage on this resource, on every read, so it is set; it is
    None only on a body that left it out (see `_relationship_id`).

    `status` is `pending` until the one attempt is made — normally within a
    few seconds — and then `delivered` (your server answered 2XX) or
    `failed` (any other answer, or none). A 202 can already read `failed`,
    with `error` saying why, when the platform could not queue the test.
    A test with no result after 2 minutes reads `failed`; a result that
    arrives later replaces it, so a later read can say `delivered`.
    `webhook_test_deliveries.wait()` re-reads until it is not `pending`.

    `status_code` is what your server answered and is None while pending or
    when it was never reached; `error` is why the test did not land, and
    None on a 2XX. `response_body` is the first 1 KiB of your server's
    answer, as text. `duration_ms` is how long the attempt took.

    Unlike a `WebhookDelivery`, this IS a history: a test that landed keeps
    its row, for 7 days.
    """

    id: str
    endpoint_id: str | None = None
    event_type: str | None = None
    status: str | None = None
    status_code: int | None = None
    duration_ms: int | None = None
    response_body: str | None = None
    error: str | None = None
    attempted_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def _from_resource(cls, resource: Mapping[str, Any]) -> WebhookTestDelivery:
        """Build from a JSON:API resource object — the send, the read and the list."""
        attributes = _mapping(resource, "attributes") or {}

        return cls(
            id=_text(resource, "id") or "",
            endpoint_id=_relationship_id(resource, "endpoint"),
            event_type=_text(attributes, "eventType"),
            status=_text(attributes, "status"),
            status_code=_integer(attributes, "statusCode"),
            duration_ms=_integer(attributes, "durationMs"),
            response_body=_text(attributes, "responseBody"),
            error=_text(attributes, "error"),
            attempted_at=_parse_datetime(attributes.get("attemptedAt")),
            created_at=_parse_datetime(attributes.get("createdAt")),
            updated_at=_parse_datetime(attributes.get("updatedAt")),
            raw=resource,
        )


@dataclass(frozen=True)
class WebhookTestDeliveryPage:
    """One page of `webhook_test_deliveries.list()`, newest first.

    The same shape and the same cursor rules as `WebhookDeliveryPage`.
    Results older than 7 days are removed, so they are not on any page.
    """

    deliveries: tuple[WebhookTestDelivery, ...] = ()
    next_url: str | None = None
    next_cursor: str | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    def __iter__(self) -> Iterator[WebhookTestDelivery]:
        return iter(self.deliveries)

    def __len__(self) -> int:
        return len(self.deliveries)

    def __getitem__(self, index: int) -> WebhookTestDelivery:
        return self.deliveries[index]


@dataclass(frozen=True)
class PbxSubscriber:
    """One subscriber on a customer's phone system — a person or a machine.

    `user` is the extension and `domain` is the phone system it lives on;
    together they are what `id` is computed from, which is why the id is
    the same one wherever this subscriber is read.

    -- `kind` SAYS WHAT THIS ROW IS ---------------------------------------
    A phone system holds people AND machines: auto attendants, call
    queues, AI agents, the domain's settings template. `kind` is the
    platform's word for which one this is — `user` for a person, then
    `auto_attendant`, `call_queue`, `ai_agent`, `conference`, `department`,
    `site`, `ring_group`, `trunk`, `time_of_day`, `domain` and `system`.
    `system` is any machine the platform has no word for yet; an unknown
    marker is never read as `user`. It is a `str`, not an enum, and WIDE ON
    PURPOSE: a word added to the API later parses as itself rather than
    failing, so treat a word you do not know as `system`.

    For a click-to-call picker, list with `kind="user"` and
    `has_devices=True`: a subscriber with no device cannot place a call.

    EVERY FIELD HERE IS READ-ONLY. This surface does not write the phone
    system, so there is no `update()` and no argument that would try.

    -- THE THREE TIMESTAMPS ARE TEXT, AND THAT IS DELIBERATE --------------
    `created_at` and `updated_at` are `str`, not `datetime`, unlike every
    other model in this module. The API serves them exactly as the phone
    system stores them and says why: the switch has never published what
    format it writes, so a parse here would be a guess, and a WRONG guess
    is silent — an instant that is off by a time zone looks like an
    instant. A string a caller can read, log and compare is the honest
    answer, and the day the format is published this can become a
    `datetime` without anybody having been misled first.

    `customer_id` and `device_ids` come off the relationship linkages, so
    each is None when the server answered that relationship with links
    alone (see `_relationship_id` and `_relationship_ids`) — a statement
    about the response, never about the subscriber.
    """

    id: str
    user: str | None = None
    domain: str | None = None
    display_name: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    email: str | None = None
    scope: str | None = None
    group: str | None = None
    site: str | None = None
    presence: str | None = None
    caller_id_number: str | None = None
    caller_id_name: str | None = None
    time_zone: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
    kind: str | None = None
    customer_id: str | None = None
    device_ids: tuple[str, ...] | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def _from_resource(cls, resource: Mapping[str, Any]) -> PbxSubscriber:
        """Build from a JSON:API resource object — both PBX-subscriber reads."""
        attributes = _mapping(resource, "attributes") or {}

        return cls(
            id=_text(resource, "id") or "",
            user=_text(attributes, "user"),
            domain=_text(attributes, "domain"),
            display_name=_text(attributes, "displayName"),
            first_name=_text(attributes, "firstName"),
            last_name=_text(attributes, "lastName"),
            email=_text(attributes, "email"),
            scope=_text(attributes, "scope"),
            group=_text(attributes, "group"),
            site=_text(attributes, "site"),
            presence=_text(attributes, "presence"),
            caller_id_number=_text(attributes, "callerIdNumber"),
            caller_id_name=_text(attributes, "callerIdName"),
            time_zone=_text(attributes, "timeZone"),
            created_at=_text(attributes, "createdAt"),
            updated_at=_text(attributes, "updatedAt"),
            kind=_text(attributes, "kind"),
            customer_id=_relationship_id(resource, "customer"),
            device_ids=_relationship_ids(resource, "devices"),
            raw=resource,
        )


@dataclass(frozen=True)
class PbxSubscriberPage:
    """One page of `pbx.subscribers.list()`, by extension unless you sorted it.

    The same shape and the same cursor rules as `FaxAccountPage`:
    `next_cursor` is the server's own cursor read out of
    `meta.page.nextCursor`, never one this client built, and it is None on
    the last page. `next_url` mirrors `links.next`, which is absent rather
    than null at the end.
    """

    subscribers: tuple[PbxSubscriber, ...] = ()
    next_url: str | None = None
    next_cursor: str | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    def __iter__(self) -> Iterator[PbxSubscriber]:
        return iter(self.subscribers)

    def __len__(self) -> int:
        return len(self.subscribers)

    def __getitem__(self, index: int) -> PbxSubscriber:
        return self.subscribers[index]


@dataclass(frozen=True)
class PbxContact:
    """One person or company on a customer's shared contact list.

    A number is E.164 with its `+`. A contact that somebody typed into the
    phone system by hand can hold text that is no phone number, and it
    arrives as it is. `updated_at` is when the contact was added or last
    changed; the phone system keeps more than one copy, so two reads of one
    contact can differ by a second.

    `id` is stable for the life of the contact. Treat it as opaque text.
    """

    id: str
    first_name: str | None = None
    last_name: str | None = None
    email: str | None = None
    work_number: str | None = None
    mobile_number: str | None = None
    home_number: str | None = None
    fax_number: str | None = None
    updated_at: datetime | None = None
    customer_id: str | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def _from_resource(cls, resource: Mapping[str, Any]) -> PbxContact:
        """Build from a JSON:API resource object — every shared-contact call."""
        attributes = _mapping(resource, "attributes") or {}

        return cls(
            id=_text(resource, "id") or "",
            first_name=_text(attributes, "firstName"),
            last_name=_text(attributes, "lastName"),
            email=_text(attributes, "email"),
            work_number=_text(attributes, "workNumber"),
            mobile_number=_text(attributes, "mobileNumber"),
            home_number=_text(attributes, "homeNumber"),
            fax_number=_text(attributes, "faxNumber"),
            updated_at=_parse_datetime(attributes.get("updatedAt")),
            customer_id=_relationship_id(resource, "customer"),
            raw=resource,
        )


@dataclass(frozen=True)
class PbxContactPage:
    """One page of `pbx.contacts.list()`, by last name.

    The same shape and the same cursor rules as `PbxSubscriberPage`.
    """

    contacts: tuple[PbxContact, ...] = ()
    next_url: str | None = None
    next_cursor: str | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    def __iter__(self) -> Iterator[PbxContact]:
        return iter(self.contacts)

    def __len__(self) -> int:
        return len(self.contacts)

    def __getitem__(self, index: int) -> PbxContact:
        return self.contacts[index]


@dataclass(frozen=True)
class PbxDevice:
    """One REGISTRATION, not one handset.

    The row exists because something sent a SIP REGISTER, and it
    disappears when nothing does. So a phone that is unplugged does not
    become `registered=False` — it stops being here at all, and the rows
    that are here with `registered=False` are registrations that ran out
    before anything renewed them.

    `registered` is DERIVED by the API from `registration_expires_at`, and
    it is the field to read: the two timestamps beside it are the phone
    system's own text (see `PbxSubscriber` for why this module does not parse
    them), so comparing them yourself would mean guessing the format the
    API refused to guess.

    `user` is the subscriber's extension — a string off the registration,
    not the `subscribers` resource. `subscriber_id` is that resource's id,
    read off the `subscriber` relationship linkage.
    """

    id: str
    aor: str | None = None
    user: str | None = None
    domain: str | None = None
    mode: str | None = None
    user_agent: str | None = None
    contact: str | None = None
    transport: str | None = None
    received_from: str | None = None
    registered_at: str | None = None
    registration_expires_at: str | None = None
    registered: bool | None = None
    auto_answer: bool | None = None
    created_at: str | None = None
    customer_id: str | None = None
    subscriber_id: str | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def _from_resource(cls, resource: Mapping[str, Any]) -> PbxDevice:
        """Build from a JSON:API resource object — both device calls."""
        attributes = _mapping(resource, "attributes") or {}

        return cls(
            id=_text(resource, "id") or "",
            aor=_text(attributes, "aor"),
            user=_text(attributes, "user"),
            domain=_text(attributes, "domain"),
            mode=_text(attributes, "mode"),
            user_agent=_text(attributes, "userAgent"),
            contact=_text(attributes, "contact"),
            transport=_text(attributes, "transport"),
            received_from=_text(attributes, "receivedFrom"),
            registered_at=_text(attributes, "registeredAt"),
            registration_expires_at=_text(attributes, "registrationExpiresAt"),
            registered=_boolean(attributes, "registered"),
            auto_answer=_boolean(attributes, "autoAnswer"),
            created_at=_text(attributes, "createdAt"),
            customer_id=_relationship_id(resource, "customer"),
            subscriber_id=_relationship_id(resource, "subscriber"),
            raw=resource,
        )


@dataclass(frozen=True)
class PbxDevicePage:
    """One page of `pbx.devices.list()`, by address of record.

    The same shape and the same cursor rules as `FaxAccountPage`.
    """

    devices: tuple[PbxDevice, ...] = ()
    next_url: str | None = None
    next_cursor: str | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    def __iter__(self) -> Iterator[PbxDevice]:
        return iter(self.devices)

    def __len__(self) -> int:
        return len(self.devices)

    def __getitem__(self, index: int) -> PbxDevice:
        return self.devices[index]


@dataclass(frozen=True)
class CallRecord:
    """One call, as the phone system recorded it.

    THIS SHAPE HAS NO BACKWARD COMPATIBILITY WITH `ringivo` BEFORE 0.10.0,
    `type` IS RENAMED `direction` IN 0.11.0, AND ITS VALUE `onNet` IS RENAMED
    `internal` IN 0.12.0 (a call that stayed inside one domain). The console rebuilt
    `GET /v1/pbx/call-records` as one clean camelCase surface — the owner's
    ruling was that a correct shape matters more than a migration path — and
    then renamed the member that says which way the call went, because
    JSON:API reserves `type` for the resource object itself and a resource
    may not carry an attribute of that name. `vendor_type` is gone with
    nothing standing in for it, and `from_user`/`from_uri`/`to_user`/
    `to_uri`/`dialed`/`by_user`/`term_user`/`tag` are gone. Reach for the
    extended tier (below) for the raw material those used to carry.

    -- TWO TIERS -----------------------------------------------------------
    Everything from `direction` through `hidden` is the STANDARD set and is on
    every response. `vendor_id` onward through `raw_request_user` is the
    EXTENDED tier — the phone system's own raw values — and each of those
    fields is None unless you named it in `fields=` on `list()`. A sparse
    fieldset NARROWS rather than adds, so asking for one extended field
    without also naming the standard ones you want leaves the rest of this
    object at their defaults too; see `PbxCallRecords.list`.

    -- THE THREE INSTANTS ARE REAL DATETIMES --------------------------------
    Unlike `PbxSubscriber` and `PbxDevice`, whose timestamps stay strings,
    `started_at`, `answered_at` and `released_at` are parsed: the switch
    stores them as Unix epochs and the API publishes them as RFC 3339 in
    UTC, which is the one timestamp shape that carries no zone ambiguity.
    `answered_at` is None when nobody answered.

    -- direction AND disposition ARE ONE INTEGER, SPLIT IN TWO --------------
    The phone system records a single number carrying both which way the
    call went and whether anybody picked it up. `direction` is `inbound`,
    `outbound` or `internal`; `disposition` is `answered` or `missed`, and
    `inbound` is the only `direction` that can be either. A number this API
    has no word for is published as ITS OWN DIGITS in `direction` rather
    than as null, so a vocabulary that grows at the switch's end never
    erases a call from your reading of it. Match on the values you know and let the
    rest fall through; do not assume the set is closed.

    -- A `*_number` FIELD IS E.164 OR NOTHING -------------------------------
    `from_number`, `to_number` and `dialed_number` carry `+14075550101` or
    None — never an extension, a dial code or a star code. An extension is
    in `from_extension`, `routed_by_extension` or `answering_extension`
    instead; the raw value the switch wrote is in the extended tier
    (`raw_from_user`, `raw_to_user`, `raw_request_user`). So you can group,
    join and de-duplicate on the three `*_number` fields without checking
    their shape first.

    `duration_seconds` is the call end to end and `talk_seconds` is how
    much of it anybody was talking.

    -- recording_status AND transcript_status SAY WHERE THE MEDIA STANDS --
    `recording_status` is `none`, `processing`, `available` or `failed`.
    `available` means a recording is HELD — it is not itself the audio:
    fetch the call's captures with `pbx.call_records.recordings(record.id)`,
    and each `Recording` carries its own short-lived `content_url`.
    `processing` means the phone system captured audio and it has not
    reached us yet (it lands about a minute after the call ends — ask
    again). `failed` means it had not arrived 15 minutes after the call
    ended; it can still become `available` later. `none` means nothing was
    recorded. When a call was captured more than once, the most useful
    answer wins.

    `transcript_status` is `none`, `requested`, `processing`, `available`
    or `failed`, and read the transcript itself with
    `pbx.call_records.transcripts(record.id)`. It is None unless your
    credential holds `pbx-transcripts:read`.

    Match on the values you know: a value this release has no word for
    still arrives as itself, never as None.

    `voicemail_key` is the `key` of the voicemail this call left: pass it to
    `pbx.voicemails.get(record.to_subscriber_id, record.voicemail_key)`. It is
    None unless the call ended at the voicemail recorder of a mailbox in this
    record's domain. It is a pointer, not a proof: a caller can hang up
    before the tone, and then the read raises a 404 `voicemail_not_found`.

    `has_recording` is DEPRECATED, and reading it raises a
    `DeprecationWarning`. It is True exactly when `recording_status` is
    `available`, so it cannot tell "on its way" from "never recorded" from
    "lost". The API still serves it until a later, announced release.

    `hidden` is the phone system's own flag, and it decides where a record
    can be found rather than whether it exists: hidden records are left out
    of `list()` unless you ask for them with `include_hidden=True`, and a
    direct `get()` serves one either way.

    `customer_id`, `from_subscriber_id` and `to_subscriber_id` come off the
    relationship linkages (`customer`, `fromSubscriber`, `toSubscriber`), so each
    is None when the server answered that relationship with links alone
    (see `_relationship_id`) — a statement about the response, never about
    the call. An outside caller has no subscriber to point at, so
    `from_subscriber_id` is None on every inbound call from off the phone
    system.
    """

    id: str
    direction: str | None = None
    disposition: str | None = None
    tenant_id: str | None = None
    domain: str | None = None
    territory: str | None = None
    from_number: str | None = None
    from_extension: str | None = None
    from_name: str | None = None
    to_number: str | None = None
    dialed_number: str | None = None
    routed_by_extension: str | None = None
    answering_extension: str | None = None
    started_at: datetime | None = None
    answered_at: datetime | None = None
    released_at: datetime | None = None
    duration_seconds: int | None = None
    talk_seconds: int | None = None
    release_code: str | None = None
    release_text: str | None = None
    recording_status: str | None = None
    transcript_status: str | None = None
    hidden: bool | None = None
    # -- EXTENDED: served only when named in fields= on list() ------------
    vendor_id: str | None = None
    orig_call_id: str | None = None
    term_call_id: str | None = None
    by_action: str | None = None
    terminated_to: str | None = None
    codec: str | None = None
    hostname: str | None = None
    raw_from_uri: str | None = None
    raw_from_user: str | None = None
    raw_to_user: str | None = None
    raw_request_user: str | None = None
    customer_id: str | None = None
    from_subscriber_id: str | None = None
    to_subscriber_id: str | None = None
    # The wire's deprecated `hasRecording`, behind the `has_recording`
    # property below so that reading it can warn.
    _has_recording: bool | None = field(default=None, repr=False)
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)
    # Added in 0.27.0 AFTER `raw`, so a positional construction written
    # against 0.26.0 still puts its mapping in `raw`.
    voicemail_key: str | None = None

    @property
    @deprecated(
        "CallRecord.has_recording is deprecated: read recording_status, which is "
        "'available' exactly when has_recording is True"
    )
    def has_recording(self) -> bool | None:
        """DEPRECATED — read `recording_status`. True exactly when
        `recording_status` is `available`."""
        return self._has_recording

    @classmethod
    def _from_resource(cls, resource: Mapping[str, Any]) -> CallRecord:
        """Build from a JSON:API resource object — both call-record calls."""
        attributes = _mapping(resource, "attributes") or {}

        return cls(
            id=_text(resource, "id") or "",
            direction=_text(attributes, "direction"),
            disposition=_text(attributes, "disposition"),
            tenant_id=_text(attributes, "tenantId"),
            domain=_text(attributes, "domain"),
            territory=_text(attributes, "territory"),
            from_number=_text(attributes, "fromNumber"),
            from_extension=_text(attributes, "fromExtension"),
            from_name=_text(attributes, "fromName"),
            to_number=_text(attributes, "toNumber"),
            dialed_number=_text(attributes, "dialedNumber"),
            routed_by_extension=_text(attributes, "routedByExtension"),
            answering_extension=_text(attributes, "answeringExtension"),
            started_at=_parse_datetime(attributes.get("startedAt")),
            answered_at=_parse_datetime(attributes.get("answeredAt")),
            released_at=_parse_datetime(attributes.get("releasedAt")),
            duration_seconds=_integer(attributes, "durationSeconds"),
            talk_seconds=_integer(attributes, "talkSeconds"),
            release_code=_text(attributes, "releaseCode"),
            release_text=_text(attributes, "releaseText"),
            voicemail_key=_text(attributes, "voicemailKey"),
            recording_status=_text(attributes, "recordingStatus"),
            transcript_status=_text(attributes, "transcriptStatus"),
            hidden=_boolean(attributes, "hidden"),
            vendor_id=_text(attributes, "vendorId"),
            orig_call_id=_text(attributes, "origCallId"),
            term_call_id=_text(attributes, "termCallId"),
            by_action=_text(attributes, "byAction"),
            terminated_to=_text(attributes, "terminatedTo"),
            codec=_text(attributes, "codec"),
            hostname=_text(attributes, "hostname"),
            raw_from_uri=_text(attributes, "rawFromUri"),
            raw_from_user=_text(attributes, "rawFromUser"),
            raw_to_user=_text(attributes, "rawToUser"),
            raw_request_user=_text(attributes, "rawRequestUser"),
            customer_id=_relationship_id(resource, "customer"),
            from_subscriber_id=_relationship_id(resource, "fromSubscriber"),
            to_subscriber_id=_relationship_id(resource, "toSubscriber"),
            _has_recording=_boolean(attributes, "hasRecording"),
            raw=resource,
        )


@dataclass(frozen=True)
class CallRecordPage:
    """One page of `pbx.call_records.list()`, newest first.

    The same shape and the same cursor rules as `FaxAccountPage`.

    NO RECORD ON THIS PAGE IS HIDDEN unless you asked for them: the list
    leaves hidden records out by default, the way the phone system's own
    call log does, and a direct `get()` serves one regardless.
    """

    call_records: tuple[CallRecord, ...] = ()
    next_url: str | None = None
    next_cursor: str | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    def __iter__(self) -> Iterator[CallRecord]:
        return iter(self.call_records)

    def __len__(self) -> int:
        return len(self.call_records)

    def __getitem__(self, index: int) -> CallRecord:
        return self.call_records[index]


@dataclass(frozen=True)
class Recording:
    """One capture of a call, from `pbx.call_records.recordings()`.

    THERE IS NO PAGE HERE, on purpose: `recordings()` answers every capture
    of ONE call — bounded by that call's own two legs, never a growing
    table — so this package returns a plain `tuple[Recording, ...]` rather
    than a `...Page` with a cursor. The console's own schema calls this out
    the same way: `RecordingCollectionDocument` carries no `links` or
    `meta.page` member to walk.

    `id` is derived from the phone system's own `(call id, capture id)`
    pair, so it is stable across regions and a supersede reuses it rather
    than minting a new one.

    `content_url` is a signed, time-limited link to the audio, freshly
    minted on every call to `recordings()` — do not cache it past
    `expires_at` or hand it to anyone else; whoever holds the URL can fetch
    the audio with no further authorization. `duration` is null when the
    phone system never reported one for this capture, which is not the
    same as a missing recording — `byte_size` still describes real bytes.

    `superseded` is False on a first capture and becomes True once a
    longer capture of the same call replaced the audio behind this same
    `id` — the id does not change, but `byte_size` and `sha256` do.

    `content_type` is the media type `content_url` serves: `audio/webm`
    (two-channel Opus — the first channel is the call's first leg, the
    second the other party) for new recordings, `audio/wav` for older ones.
    Pick a file extension from it, never from a guess.

    `recording_status` is always `available` here — an item of this list
    is a recording the API holds. It is the same member, with the same
    vocabulary, as `CallRecord.recording_status`.

    `call_record_id` is the ONE call record this capture belongs to — the
    leg the phone system recorded. It need not be the record you read this
    list through. None when that record is in a domain your credential
    cannot read, or the phone system has not written it yet.
    """

    id: str
    duration: int | None = None
    byte_size: int | None = None
    sha256: str | None = None
    superseded: bool | None = None
    content_url: str | None = None
    expires_at: datetime | None = None
    content_type: str | None = None
    recording_status: str | None = None
    call_record_id: str | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def _from_resource(cls, resource: Mapping[str, Any]) -> Recording:
        """Build from one `recordings` resource object.

        The attribute keys are camelCase (`byteSize`, `contentUrl`,
        `expiresAt`).
        """
        attributes = _mapping(resource, "attributes") or {}

        return cls(
            id=_text(resource, "id") or "",
            duration=_integer(attributes, "duration"),
            byte_size=_integer(attributes, "byteSize"),
            sha256=_text(attributes, "sha256"),
            superseded=_boolean(attributes, "superseded"),
            content_url=_text(attributes, "contentUrl"),
            expires_at=_parse_datetime(attributes.get("expiresAt")),
            content_type=_text(attributes, "contentType"),
            recording_status=_text(attributes, "recordingStatus"),
            call_record_id=_text(attributes, "callRecordId"),
            raw=resource,
        )


@dataclass(frozen=True)
class Transcript:
    """The transcript of one capture of a call.

    `pbx.call_records.transcripts()` answers one of these per RECORDING of
    the call, not one per transcript that exists: a capture with no words
    still appears, so a caller can tell "no transcript yet" from "no
    recording at all". `pbx.call_records.transcript()` answers one, with its
    `segments`, and `pbx.call_records.request_transcript()` answers the one
    it asked for.

    `transcript_status` is the member to branch on (see below). A
    transcription that permanently gave up is answered by `transcript()` as
    a 404 `ApiError` with `code == "transcript_failed"`.

    `status` is DEPRECATED, and reading it raises a `DeprecationWarning`:
    read `transcript_status` instead. It still works: `ready` means the
    words are held, `not_requested` means nobody has asked for this
    capture's transcript (ask with `request_transcript()`), `pending` means
    it was asked for and is on its way.

    NO PAGE HERE either, for the same reason `Recording` has none: this is
    the captures of one call, and the console's own
    `TranscriptCollectionDocument` carries no `links` or `meta.page` to
    walk.

    `id` is the RECORDING's id, not a separate transcript id — a
    transcript is keyed one-to-one by the capture it is of, so it is the
    same id `recordings()` published for the same capture.

    There is no `provider`, `model`, `ccc_id`, `byte_size`, `sha256`,
    `content_url` or `expires_at`: 0.19.0 removed them, with the API. The
    transcript download is gone; read the words from `segments`.

    `segments` is the turns of the conversation, and only `transcript()`
    serves them: it is None on every other answer, which means "not served
    here", while an empty tuple means nobody spoke.

    `channels` says who is on which audio channel, and only `transcript()`
    serves it: it is None on every other answer, which means "not served
    here", and an empty tuple means a one-channel (mono) recording. Each
    `TranscriptChannel` names its `party` (the extension or E.164 number)
    and, when known, its `role` (`caller` or `callee`). WHICH SIDE IS ON
    WHICH CHANNEL IS NOT FIXED: read `channels`, never assume channel 0 is
    the caller. `TranscriptSegment.channel` is the channel a turn was
    spoken on.

    `transcript_status` is the same vocabulary as
    `CallRecord.transcript_status`: `none`, `requested`, `processing`,
    `available` or `failed`. The deprecated `status` answers "may I ask for
    it?" and this answers "where is it?", so they differ in one case: after
    a request that ended without words, `status` is `not_requested` (you
    may ask again) and `transcript_status` is `failed`.

    `call_record_id` is the ONE call record the capture — and so this
    transcript — belongs to, with the same rule and the same None as
    `Recording.call_record_id`.
    """

    id: str
    # The wire's deprecated `status`, behind the `status` property below so
    # that reading it can warn.
    _status: str | None = field(default=None, repr=False)
    language: str | None = None
    duration: int | None = None
    segments: tuple[TranscriptSegment, ...] | None = None
    channels: tuple[TranscriptChannel, ...] | None = None
    transcript_status: str | None = None
    call_record_id: str | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    @property
    @deprecated("Transcript.status is deprecated: read transcript_status instead")
    def status(self) -> str | None:
        """DEPRECATED — read `transcript_status`."""
        return self._status

    @classmethod
    def _from_resource(cls, resource: Mapping[str, Any]) -> Transcript:
        """Build from one `transcripts` resource object.

        camelCase attribute keys, like `Recording._from_resource`.
        """
        attributes = _mapping(resource, "attributes") or {}

        return cls(
            id=_text(resource, "id") or "",
            _status=_text(attributes, "status"),
            language=_text(attributes, "language"),
            duration=_integer(attributes, "duration"),
            segments=_segments(attributes),
            channels=_channels(attributes),
            transcript_status=_text(attributes, "transcriptStatus"),
            call_record_id=_text(attributes, "callRecordId"),
            raw=resource,
        )


@dataclass(frozen=True)
class TranscriptSegment:
    """One turn of a conversation, from `pbx.call_records.transcript()`.

    `speaker` is a label, not an identity: `Speaker 1`, `Speaker 2`, and so
    on. It is stable within one transcript and means nothing across two.
    `start` and `end` are seconds from the start of the recording.
    `channel` is the audio channel the turn was spoken on, 0 or 1 (0 on a
    mono recording); `Transcript.channels` says who is on it.
    """

    speaker: str | None = None
    channel: int | None = None
    start: float | None = None
    end: float | None = None
    text: str | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def _from_json(cls, value: Mapping[str, Any]) -> TranscriptSegment:
        return cls(
            speaker=_text(value, "speaker"),
            channel=_integer(value, "channel"),
            start=_number(value, "start"),
            end=_number(value, "end"),
            text=_text(value, "text"),
            raw=value,
        )


@dataclass(frozen=True)
class TranscriptChannel:
    """One audio channel of a recording, from `Transcript.channels`.

    `party` is who is on the channel: an extension or an E.164 number.
    `role` is `caller` or `callee`, and None when the API does not know
    (the member is absent on the wire then).
    """

    channel: int | None = None
    party: str | None = None
    role: str | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def _from_json(cls, value: Mapping[str, Any]) -> TranscriptChannel:
        return cls(
            channel=_integer(value, "channel"),
            party=_text(value, "party"),
            role=_text(value, "role"),
            raw=value,
        )


def _channels(attributes: Mapping[str, Any]) -> tuple[TranscriptChannel, ...] | None:
    """The `channels` member as a tuple, or None when it was not served.

    An empty tuple is a real answer: a one-channel (mono) recording.
    """
    value = attributes.get("channels")
    if not isinstance(value, list):
        return None
    return tuple(TranscriptChannel._from_json(item) for item in value if isinstance(item, Mapping))


def _segments(attributes: Mapping[str, Any]) -> tuple[TranscriptSegment, ...] | None:
    """The `segments` member as a tuple, or None when it was not served.

    None and an empty tuple mean different things: the list endpoint does
    not serve turns at all, while an empty array is a real answer — nobody
    spoke.
    """
    value = attributes.get("segments")
    if not isinstance(value, list):
        return None
    return tuple(TranscriptSegment._from_json(item) for item in value if isinstance(item, Mapping))


@dataclass(frozen=True)
class Voicemail:
    """One voicemail in one subscriber's mailbox, from `pbx.voicemails`.

    `list()` answers these without a link: `content_type` and `content_url`
    are None there, which means "not served here". `get()` serves both.

    `key` is the voicemail's file name without `.wav` (`vm-<call id>`), and
    it is what `get(subscriber_id, key)` takes. It does not change when the
    message is saved or deleted. A copy that a forward put in a second
    mailbox has the same `key` there, so a voicemail is named by the
    subscriber AND the key, never by the key alone. `id` is
    `<subscriber id>:<key>`: treat it as opaque. `subscriber_id` is the
    mailbox's subscriber, read off the resource's relationship.

    `state` is `new`, `saved` or `deleted`. A `deleted` message waits in the
    trash for one or two nights, then the phone system removes it.

    `transcript_status` is `available` or `none`. `available` means we
    transcribed the message: read its words with
    `pbx.voicemails.transcript(subscriber_id, key)`. `none` means we did not
    (an older message, transcription off, or not transcribed yet); it can
    become `available` about a minute after the message was left. The words
    are never on the voicemail itself, and the phone system's own transcript
    is never served.

    `content_url` is a signed link to the audio, on your own API host, for
    five minutes. `pbx.voicemails.download()` follows it with no
    `Authorization` header. Every `get()` makes a new one: do not cache it,
    do not change it (the signature covers all of it), and do not hand it to
    anyone else. It is left out of `repr()`, so a logged voicemail does not
    carry a working link into your logs.

    `from_number` is E.164, and None when the caller was not a number (an
    extension of the same phone system, for example). `forwarded_from` is the
    mailbox a forwarded copy came from, and None on the message the call
    left.

    `call_record_id` is the id of the call record of the call that left the
    message (`pbx.call_records.get()`). On a forwarded copy it is the call
    that left the original. It is None when we hold no record of that call:
    a message older than our call records, or a call whose record has not
    arrived yet.
    """

    id: str
    key: str | None = None
    subscriber_id: str | None = None
    state: str | None = None
    mailbox: str | None = None
    domain: str | None = None
    from_number: str | None = None
    from_name: str | None = None
    recorded_at: datetime | None = None
    duration_seconds: int | None = None
    forwarded_from: str | None = None
    call_record_id: str | None = None
    transcript_status: str | None = None
    content_type: str | None = None
    content_url: str | None = field(default=None, repr=False)
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def _from_resource(cls, resource: Mapping[str, Any]) -> Voicemail:
        """Build from one `voicemails` resource object. camelCase keys."""
        attributes = _mapping(resource, "attributes") or {}

        return cls(
            id=_text(resource, "id") or "",
            key=_text(attributes, "key"),
            subscriber_id=_relationship_id(resource, "subscriber"),
            state=_text(attributes, "state"),
            mailbox=_text(attributes, "mailbox"),
            domain=_text(attributes, "domain"),
            from_number=_text(attributes, "fromNumber"),
            from_name=_text(attributes, "fromName"),
            recorded_at=_parse_datetime(attributes.get("recordedAt")),
            duration_seconds=_integer(attributes, "durationSeconds"),
            forwarded_from=_text(attributes, "forwardedFrom"),
            call_record_id=_text(attributes, "callRecordId"),
            transcript_status=_text(attributes, "transcriptStatus"),
            content_type=_text(attributes, "contentType"),
            content_url=_text(attributes, "contentUrl"),
            raw=resource,
        )


@dataclass(frozen=True)
class VoicemailTranscript:
    """Our transcript of one voicemail, from `pbx.voicemails.transcript()`.

    `text` is the words of the message as plain text, with no speaker
    labels: a voicemail is one speaker. It is an empty string when nobody
    spoke in the message. `language` is the language it was transcribed in,
    as a BCP 47 tag (`en-US`). `created_at` is when we made it, in UTC.

    `id` is the voicemail's own id, `<subscriber id>:<key>` (a voicemail
    has at most one transcript): treat it as opaque. `voicemail_id` is the
    same id, read off the resource's relationship.

    It is never the phone system's own transcript.
    """

    id: str
    voicemail_id: str | None = None
    text: str | None = None
    language: str | None = None
    created_at: datetime | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def _from_resource(cls, resource: Mapping[str, Any]) -> VoicemailTranscript:
        """Build from one `voicemail-transcripts` resource object. camelCase keys."""
        attributes = _mapping(resource, "attributes") or {}

        return cls(
            id=_text(resource, "id") or "",
            voicemail_id=_relationship_id(resource, "voicemail"),
            text=_text(attributes, "text"),
            language=_text(attributes, "language"),
            created_at=_parse_datetime(attributes.get("createdAt")),
            raw=resource,
        )


@dataclass(frozen=True)
class VoicemailList:
    """One subscriber's mailbox, from `pbx.voicemails.list()`.

    NOT A PAGE: the API reads a mailbox whole and has no cursor, so there is
    no `next_cursor` here. The voicemails are newest first by `recorded_at`.
    An empty list is a normal answer: the mailbox holds no message in the
    states you asked for.

    `truncated` is True when one state held more messages than one read
    returns (200 in each state), so the oldest may be missing.
    """

    voicemails: tuple[Voicemail, ...] = ()
    truncated: bool = False
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    def __iter__(self) -> Iterator[Voicemail]:
        return iter(self.voicemails)

    def __len__(self) -> int:
        return len(self.voicemails)

    def __getitem__(self, index: int) -> Voicemail:
        return self.voicemails[index]


@dataclass(frozen=True)
class PbxCall:
    """A call the platform was ASKED to place, answered before it rings.

    `pbx.subscribers.call()` returns one of these with a 202, which is the whole
    shape of the promise: the request was accepted and handed to the phone
    system, and `status` is `requested` — the only value this endpoint ever
    publishes. Nothing here says a phone rang, a person answered, or a call
    connected.

    `id` IS NOT A CALL-RECORD ID, BUT IT FINDS THE CALL'S RECORDS. The
    platform mints it before the call exists and hands it to the phone
    system as the SIP Call-ID the call is placed under, so it names the call
    ON THE PHONE SYSTEM. A call record's own id comes from the switch's CDR
    row, so the two ids differ: do not pass this one to
    `pbx.call_records.get()`. Pass it to
    `pbx.call_records.list(call_id=call.id)` instead. The call record
    appears there once the call has ended. One call writes two records —
    the leg that rang the subscriber and the leg that dialled out — and by
    default the list returns the visible dial-out record; the hidden ring
    leg comes back only with `include_hidden=True`.

    THE LIST'S DATE RANGE STILL APPLIES. The call id is matched only inside
    the months your range covers, and with no `started_after` or
    `started_before` that is the current and the previous month. To find an
    older call, pass a range that covers when it was placed. So an empty
    page means the call has not ended yet, it was placed outside the range,
    or the id names no call. It is never an error.

    THE ATTRIBUTES ARE WHAT WAS SENT TO THE SWITCH, not what you typed, and
    `caller_id` is where the two differ: this platform stores every caller
    id as E.164 **without** the plus, so a request for `+14074366118` comes
    back as `14074366118`. It is None when the request named none and the
    subscriber's own was used.

    `device` is the `devices` id the call originates from, and None when
    none was named. It is an attribute the answer echoes rather than a
    relationship, which is why it is spelled `device` and not `device_id`.

    There is no relationships block on this resource at all: a call request
    is answered before the call exists, so there is nothing yet to point
    at.

    `idempotent_replay` is True when the API said this 202 replays an
    earlier call sent with the same `Idempotency-Key` — nothing was dialled
    this time — and False for a call it accepted now. It is the only thing
    that tells the two apart, because a replay carries the first call's
    body, with the same `id` and `requested_at`.
    """

    id: str
    destination: str | None = None
    caller_id: str | None = None
    auto_answer: bool | None = None
    device: str | None = None
    status: str | None = None
    requested_at: datetime | None = None
    idempotent_replay: bool | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def _from_resource(cls, resource: Mapping[str, Any]) -> PbxCall:
        """Build from the JSON:API resource object the 202 carries.

        `requested_at` is a real instant, and the spec now says so rather
        than this package inferring it: `PbxCallAttributes.requestedAt` is
        `{type: string, format: date-time}`. It is the platform's own
        timestamp, minted here — which is why it is parsed while a user's
        and a device's are not (see `PbxSubscriber`).
        """
        attributes = _mapping(resource, "attributes") or {}

        return cls(
            id=_text(resource, "id") or "",
            destination=_text(attributes, "destination"),
            caller_id=_text(attributes, "callerId"),
            auto_answer=_boolean(attributes, "autoAnswer"),
            device=_text(attributes, "device"),
            status=_text(attributes, "status"),
            requested_at=_parse_datetime(attributes.get("requestedAt")),
            raw=resource,
        )


@dataclass(frozen=True)
class AppPageValue:
    """One app page as the phone apps show it: an address, a label, an icon.

    `url` is the address the apps load, exactly as it was set. The apps add
    nothing about the user to it. `label` is the text of the menu entry.
    `icon` is a Material icon name; the API answers `open_in_new` when the
    set named none.
    """

    url: str | None = None
    label: str | None = None
    icon: str | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def _from_json(cls, source: Mapping[str, Any] | None) -> AppPageValue | None:
        """Build from one `page` or `effective` member, or None for `null`."""
        if source is None:
            return None
        return cls(
            url=_text(source, "url"),
            label=_text(source, "label"),
            icon=_text(source, "icon"),
            raw=source,
        )


@dataclass(frozen=True)
class AppPage:
    """The app page of one customer or one subscriber.

    `customers.get_app_page()` and `pbx.subscribers.get_app_page()` return
    one, and so do the two `set_app_page()` calls. `id` is the id of that
    customer or subscriber.

    -- page AND effective ARE NOT THE SAME THING -----------------------------
    `page` is the page set for THIS customer or subscriber itself, and None
    when it has none of its own. `effective` is the page the apps show: to
    this subscriber, or, on a customer, to a subscriber with no page of its
    own. It is None when the menu has no entry. `source` says where
    `effective` comes from: `subscriber`, `role` (the page of the
    subscriber's phone-system role), `customer` or `default` (a page the
    provider set for many customers), and None when there is none. It is
    passed through as text, so match the values you know.

    -- roles IS ON A CUSTOMER'S READ ONLY --------------------------------------
    `roles` is set only by `customers.get_app_page()`: the phone-system roles
    of the customer that have a page of their own, sorted, as
    `pbx.subscribers.list()` shows a role in `scope` (`Office Manager`). It is
    None on every other answer, a set's echo included, because the API does
    not send the member there; `()` means no role has a page.

    -- complete IS NOT PROOF THAT A SET FINISHED -----------------------------
    `complete` is True when the iOS app, the Android app and the web phone
    hold the same page (or none). It is False for a few seconds after a
    change, or after a set or clear that failed part way. True does not prove
    a set finished: after a 502, send the set again, or compare `page` with
    what you sent.
    """

    id: str
    page: AppPageValue | None = None
    complete: bool | None = None
    effective: AppPageValue | None = None
    source: str | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)
    # Added in 0.27.0 AFTER `raw`, so a positional construction written
    # against 0.26.0 still puts its mapping in `raw`.
    roles: tuple[str, ...] | None = None

    @classmethod
    def _from_resource(cls, resource: Mapping[str, Any]) -> AppPage:
        """Build from the `app-pages` resource object a read or a set answers."""
        attributes = _mapping(resource, "attributes") or {}

        return cls(
            id=_text(resource, "id") or "",
            page=AppPageValue._from_json(_mapping(attributes, "page")),
            complete=_boolean(attributes, "complete"),
            effective=AppPageValue._from_json(_mapping(attributes, "effective")),
            source=_text(attributes, "source"),
            roles=_strings(attributes, "roles"),
            raw=resource,
        )


@dataclass(frozen=True)
class Customer:
    """One of your customers: a business you sell to.

    `id` is what the rest of this API asks for when it asks for a customer —
    `customer=` on `pbx.subscribers.list()`, `pbx.devices.list()` and
    `pbx.call_records.list()`, and on the fax-account calls.

    -- THE ADDRESS IS THE SERVICE ADDRESS ------------------------------------
    `address_lines`, `city`, `region`, `postal_code` and `country` are the
    service address as it was validated. `region` is the state or province,
    and `country` is ISO 3166-1 alpha-2. `address_lines` keeps the reading
    `_strings` gives every list in this module: `()` means the server sent
    an empty list, and None means it sent no list at all.

    -- WHERE THE DATA IS KEPT, AND WHICH REGION SERVES IT --------------------
    `data_residency_country` is the country this customer's data is kept in.
    It is set when the customer is created and never changes.
    `region_preference` is `partner_default`, `use1`, `usw1`, `cae1` or
    `cae2` (the last two only with `data_residency_country` `CA`), and
    `effective_region` is what that preference resolves to now. For
    `partner_default` that is your account's current default region, so it
    moves when your default moves.

    -- WITHOUT A PHONE SYSTEM, FIVE FIELDS ARE None --------------------------
    `pbx` says whether this customer has a phone system. When it is False,
    `residential`, `call_limit`, `call_limit_external`, `transports` and
    `provisioning_state` are None. `transports` keeps the server's order,
    because the order is data: it is the order the SIP transports are
    offered in DNS, first preferred.

    `region_preference`, `transports` and `provisioning_state` are passed
    through as text rather than checked against a copy of the vocabulary
    that would go stale here. Match on the values you know and let the rest
    fall through.

    `created_at` and `updated_at` are real datetimes: the platform writes
    them itself, in RFC 3339.

    There is no relationships block to read: the resource carries none.
    """

    id: str
    name: str | None = None
    code: str | None = None
    country: str | None = None
    address_lines: tuple[str, ...] | None = None
    city: str | None = None
    region: str | None = None
    postal_code: str | None = None
    time_zone: str | None = None
    data_residency_country: str | None = None
    region_preference: str | None = None
    effective_region: str | None = None
    pbx: bool | None = None
    residential: bool | None = None
    call_limit: int | None = None
    call_limit_external: int | None = None
    transports: tuple[str, ...] | None = None
    provisioning_state: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def _from_resource(cls, resource: Mapping[str, Any]) -> Customer:
        """Build from a JSON:API resource object — both customer calls."""
        attributes = _mapping(resource, "attributes") or {}

        return cls(
            id=_text(resource, "id") or "",
            name=_text(attributes, "name"),
            code=_text(attributes, "code"),
            country=_text(attributes, "country"),
            address_lines=_strings(attributes, "addressLines"),
            city=_text(attributes, "city"),
            region=_text(attributes, "region"),
            postal_code=_text(attributes, "postalCode"),
            time_zone=_text(attributes, "timeZone"),
            data_residency_country=_text(attributes, "dataResidencyCountry"),
            region_preference=_text(attributes, "regionPreference"),
            effective_region=_text(attributes, "effectiveRegion"),
            pbx=_boolean(attributes, "pbx"),
            residential=_boolean(attributes, "residential"),
            call_limit=_integer(attributes, "callLimit"),
            call_limit_external=_integer(attributes, "callLimitExternal"),
            transports=_strings(attributes, "transports"),
            provisioning_state=_text(attributes, "provisioningState"),
            created_at=_parse_datetime(attributes.get("createdAt")),
            updated_at=_parse_datetime(attributes.get("updatedAt")),
            raw=resource,
        )


@dataclass(frozen=True)
class CustomerPage:
    """One page of `customers.list()`, newest first.

    The same shape and the same cursor rules as `FaxAccountPage`.

    This collection also carries an exact count of every matching customer
    in `meta.page.total`. This page does not publish it as a field, as no
    other page in this package does; read it from
    `page.raw["meta"]["page"]["total"]`.
    """

    customers: tuple[Customer, ...] = ()
    next_url: str | None = None
    next_cursor: str | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    def __iter__(self) -> Iterator[Customer]:
        return iter(self.customers)

    def __len__(self) -> int:
        return len(self.customers)

    def __getitem__(self, index: int) -> Customer:
        return self.customers[index]


@dataclass(frozen=True)
class OutboundMessageMediaItem:
    """One media item of an MMS sent from your number, DESCRIBED: there are
    no bytes and no URL.

    A media item is any type — an image, a contact card, audio, a PDF.
    `size` is its size in bytes. It has no `filename`: the platform does not
    keep one for a message sent from your number.
    """

    content_type: str | None = None
    size: int | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def _from_json(cls, source: Mapping[str, Any]) -> OutboundMessageMediaItem:
        return cls(
            content_type=_text(source, "contentType"),
            size=_integer(source, "size"),
            raw=source,
        )


@dataclass(frozen=True)
class InboundMessageMediaItem:
    """One media item of an MMS sent to your number, as a `message.received`
    webhook carries it: DESCRIBED, with no bytes and no URL.

    `size` is its size in bytes. `filename` is the name the sender's carrier
    gave the item, and None when it gave none.

    The webhook item never has a link, because a webhook body can reach your
    logs and a retry can arrive hours later. To download the file, read the
    message with `client.inbound_messages.get(event.message.id)`: its media
    items are `InboundMessageMediaWithLink`, this class plus a link.
    """

    content_type: str | None = None
    filename: str | None = None
    size: int | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def _from_json(cls, source: Mapping[str, Any]) -> InboundMessageMediaItem:
        return cls(
            content_type=_text(source, "contentType"),
            filename=_text(source, "filename"),
            size=_integer(source, "size"),
            raw=source,
        )


@dataclass(frozen=True)
class InboundMessageMediaWithLink(InboundMessageMediaItem):
    """One media item of an MMS sent to your number, as
    `client.inbound_messages` reads it: the description, plus a download
    link when the platform holds the file.

    A subclass of `InboundMessageMediaItem`, so code that names that class
    for an item of `InboundMessage.media` still works.

    `content_url` downloads the file with NO `Authorization` header, until
    `expires_at` (five minutes after the read). Every read makes new links:
    read the message again for a fresh one, and do not cache the URL past
    `expires_at` or hand it to anyone else. Do not change the URL; the
    signature covers all of it. `client.inbound_messages.download_media()`
    follows it for you, without your token.

    Both are None when the platform does not hold the file: the number is
    not connected to your phone system, the item is the message's text, or
    the file was not kept (for example, it is larger than 10 MB). Your
    messaging provider has those files. For a customer-scoped credential
    they are None too when the file was kept for another customer or for
    your pool.

    `content_url` is left out of `repr()`, so logging an item or its
    `InboundMessage` does not write a working link into your logs. Read the
    attribute when you need it.

    `filename` is sender input: clean it before you use it as a file path.
    """

    content_url: str | None = field(default=None, repr=False)
    expires_at: datetime | None = None

    @classmethod
    def _from_json(cls, source: Mapping[str, Any]) -> InboundMessageMediaWithLink:
        return cls(
            content_type=_text(source, "contentType"),
            filename=_text(source, "filename"),
            size=_integer(source, "size"),
            content_url=_text(source, "contentUrl"),
            expires_at=_parse_datetime(source.get("expiresAt")),
            raw=source,
        )


def _media_items(source: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = source.get("media")
    return [
        item for item in (value if isinstance(value, list) else []) if isinstance(item, Mapping)
    ]


def _outbound_media(source: Mapping[str, Any]) -> tuple[OutboundMessageMediaItem, ...]:
    return tuple(OutboundMessageMediaItem._from_json(item) for item in _media_items(source))


def _inbound_media(source: Mapping[str, Any]) -> tuple[InboundMessageMediaItem, ...]:
    """A `message.received` webhook's media items: described, never linked."""
    return tuple(InboundMessageMediaItem._from_json(item) for item in _media_items(source))


def _inbound_media_with_links(
    source: Mapping[str, Any],
) -> tuple[InboundMessageMediaWithLink, ...]:
    """`GET /v1/inbound-messages` media items: described, and linked when held."""
    return tuple(InboundMessageMediaWithLink._from_json(item) for item in _media_items(source))


@dataclass(frozen=True)
class OutboundMessage:
    """A text you recorded with `client.messages.record()`.

    `replayed` is True when the answer was 200: a repeat of an earlier
    record with the same provider message id and the same content, so the
    first record came back unchanged. A first record answers 201 and reads
    False. The body is the same resource either way; the status code is
    the only thing that tells the two apart.
    """

    id: str
    source: str | None = None
    kind: str | None = None
    status: str | None = None
    from_: str | None = None
    to: str | None = None
    body: str | None = None
    media: tuple[OutboundMessageMediaItem, ...] = ()
    sender_label: str | None = None
    mark_conversation_read: bool | None = None
    sent_at: datetime | None = None
    provider_message_id: str | None = None
    provider_part_ids: tuple[str, ...] | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    replayed: bool | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def _from_resource(cls, resource: Mapping[str, Any]) -> OutboundMessage:
        """Build from an `outbound-messages` JSON:API resource object."""
        attributes = _mapping(resource, "attributes") or {}

        return cls(
            id=_text(resource, "id") or "",
            source=_text(attributes, "source"),
            kind=_text(attributes, "kind"),
            status=_text(attributes, "status"),
            from_=_text(attributes, "from"),
            to=_text(attributes, "to"),
            body=_text(attributes, "body"),
            media=_outbound_media(attributes),
            sender_label=_text(attributes, "senderLabel"),
            mark_conversation_read=_boolean(attributes, "markConversationRead"),
            sent_at=_parse_datetime(attributes.get("sentAt")),
            provider_message_id=_text(attributes, "providerMessageId"),
            provider_part_ids=_strings(attributes, "providerPartIds"),
            created_at=_parse_datetime(attributes.get("createdAt")),
            updated_at=_parse_datetime(attributes.get("updatedAt")),
            raw=resource,
        )


@dataclass(frozen=True)
class InboundMessage:
    """A text message (SMS or MMS) somebody sent to one of your numbers.

    `from_` is the sender and `to` is your number. `kind` is `sms` or
    `mms`, and is not derivable from `media`: an MMS with only a caption
    and an SMS both arrive with a body and no media item. `body` is None
    for an MMS with no caption.

    `media` describes each media item — content type, filename and size —
    and, when the platform holds the file, carries a short-lived download
    link (`InboundMessageMediaWithLink.content_url`). Fetch it with
    `client.inbound_messages.download_media(item)`. An item with no link is
    one the platform does not hold: ask your messaging provider for the file.

    `received_at` is when the message was SENT, and is what the date
    filters match; `created_at` is when the platform stored it. They differ
    by however long a redelivery took.
    """

    id: str
    kind: str | None = None
    from_: str | None = None
    to: str | None = None
    body: str | None = None
    media: tuple[InboundMessageMediaWithLink, ...] = ()
    received_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def _from_resource(cls, resource: Mapping[str, Any]) -> InboundMessage:
        """Build from an `inbound-messages` JSON:API resource object."""
        attributes = _mapping(resource, "attributes") or {}

        return cls(
            id=_text(resource, "id") or "",
            kind=_text(attributes, "kind"),
            from_=_text(attributes, "from"),
            to=_text(attributes, "to"),
            body=_text(attributes, "body"),
            media=_inbound_media_with_links(attributes),
            received_at=_parse_datetime(attributes.get("receivedAt")),
            created_at=_parse_datetime(attributes.get("createdAt")),
            updated_at=_parse_datetime(attributes.get("updatedAt")),
            raw=resource,
        )


@dataclass(frozen=True)
class InboundMessagePage:
    """One page of `inbound_messages.list()`, newest first.

    The same shape and the same cursor rules as `FaxPage`: iterate it, and
    pass `next_cursor` back as `after=` for the next page. None means this
    was the last one.
    """

    messages: tuple[InboundMessage, ...] = ()
    next_url: str | None = None
    next_cursor: str | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    def __iter__(self) -> Iterator[InboundMessage]:
        return iter(self.messages)

    def __len__(self) -> int:
        return len(self.messages)

    def __getitem__(self, index: int) -> InboundMessage:
        return self.messages[index]


@dataclass(frozen=True)
class MessageSender:
    """Who typed a staff reply: a kind and a display name, nothing more.

    `name` is None when the platform does not have the person's name yet.
    No user id is ever sent.
    """

    kind: str | None = None
    name: str | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def _from_json(cls, source: Mapping[str, Any]) -> MessageSender:
        return cls(kind=_text(source, "kind"), name=_text(source, "name"), raw=source)


#: Why a sent message did not reach its recipient: the `failure.cause` of a
#: `message.failed` event. These are the causes the API documents today
#: (its `OutboundMessageFailureCause` enum). More can be added, so
#: `MessageFailedEventData.failure_cause` is typed `FailureCause | str`: a
#: cause this release does not know still arrives, as a plain string. Treat
#: a cause you do not know as a failure.
#:
#: `send_interrupted` means the send was interrupted before the carrier
#: confirmed it. Treat the text as not sent; rarely, it may still arrive.
#: The platform never sends it again.
FailureCause = Literal[
    "provider_refused",
    "provider_unreachable",
    "send_interrupted",
    "opted_out",
    "no_send_key",
    "media_unavailable",
    "undelivered",
]


@dataclass(frozen=True)
class MessageReceivedEventData:
    """The message a `message.received` event carries: one somebody sent TO
    one of your numbers.

    `from_` is the sender and `to` is your number. `id` is the message's id
    in `client.inbound_messages`, and `received_at` is when it was sent.
    `customer_id` is None while the number is unassigned in your own pool.

    It has no members that only a sent message has (`source`, `status`,
    `sent_by`, `sent_at`, the provider ids, `failure_cause`). Code that
    reads one of them here fails in the type checker before it runs.
    """

    id: str | None = None
    tenant_id: str | None = None
    customer_id: str | None = None
    kind: str | None = None
    from_: str | None = None
    to: str | None = None
    body: str | None = None
    media: tuple[InboundMessageMediaItem, ...] = ()
    received_at: datetime | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def _from_json(cls, source: Mapping[str, Any]) -> MessageReceivedEventData:
        return cls(
            id=_text(source, "id"),
            tenant_id=_text(source, "tenantId"),
            customer_id=_text(source, "customerId"),
            kind=_text(source, "kind"),
            from_=_text(source, "from"),
            to=_text(source, "to"),
            body=_text(source, "body"),
            media=_inbound_media(source),
            received_at=_parse_datetime(source.get("receivedAt")),
            raw=source,
        )


def _outbound_message_members(source: Mapping[str, Any]) -> dict[str, Any]:
    """The members every outbound message event carries, read once for
    `OutboundMessageEventData` and `MessageFailedEventData`."""
    sent_by = _mapping(source, "sentBy")

    return {
        "id": _text(source, "id"),
        "tenant_id": _text(source, "tenantId"),
        "customer_id": _text(source, "customerId"),
        "source": _text(source, "source"),
        "kind": _text(source, "kind"),
        "from_": _text(source, "from"),
        "to": _text(source, "to"),
        "body": _text(source, "body"),
        "media": _outbound_media(source),
        "status": _text(source, "status"),
        "sent_by": MessageSender._from_json(sent_by) if sent_by is not None else None,
        "sent_at": _parse_datetime(source.get("sentAt")),
        "provider_message_id": _text(source, "providerMessageId"),
        "provider_part_ids": _strings(source, "providerPartIds"),
        "raw": source,
    }


@dataclass(frozen=True)
class OutboundMessageEventData:
    """The message `message.sent`, `message.delivered` and `message.failed`
    carry: one SENT from one of your numbers, with the same members on all
    three. `message.failed` carries a `MessageFailedEventData`, which is
    this plus `failure_cause`.

    `source` is a plain string, not an enum: the contract says more values
    can be added, and a value this release does not know must still reach
    you.

    `sent_at`, `provider_message_id` and `provider_part_ids` are None for a
    message the provider never accepted. Both provider members are None for
    a message on a provider account that is not yours. `provider_part_ids`
    is None exactly when `provider_message_id` is None, and never `()`.
    `sent_by` is None unless `source` is `phone_system`.

    It has no `received_at`: that is a member of a received message only.
    """

    id: str | None = None
    tenant_id: str | None = None
    customer_id: str | None = None
    source: str | None = None
    kind: str | None = None
    from_: str | None = None
    to: str | None = None
    body: str | None = None
    media: tuple[OutboundMessageMediaItem, ...] = ()
    status: str | None = None
    sent_by: MessageSender | None = None
    sent_at: datetime | None = None
    provider_message_id: str | None = None
    provider_part_ids: tuple[str, ...] | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def _from_json(cls, source: Mapping[str, Any]) -> OutboundMessageEventData:
        return cls(**_outbound_message_members(source))


@dataclass(frozen=True)
class MessageFailedEventData(OutboundMessageEventData):
    """The message `message.failed` carries: the sent message's members,
    plus why it did not reach its recipient.

    `failure_cause` is read from `failure.cause`. It is one of
    `FAILURE_CAUSES`, or a string this release does not know yet: more
    causes can be added, so treat a cause you do not know as a failure.
    """

    failure_cause: FailureCause | str | None = None

    @classmethod
    def _from_json(cls, source: Mapping[str, Any]) -> MessageFailedEventData:
        failure = _mapping(source, "failure") or {}
        return cls(**_outbound_message_members(source), failure_cause=_text(failure, "cause"))


@dataclass(frozen=True)
class MessageReceivedEvent:
    """A `message.received` delivery: a text message (SMS or MMS) somebody
    sent to one of your numbers.

    `event_id` is the delivery's own id; dedupe on it, because delivery is
    at least once. `raw` is the whole decoded body, as it was handed to the
    parser.

    `test` is True on a test event (`webhook_endpoints.send_test()`): its
    `message` is a published sample, so answer 2XX and do no work.
    """

    type: Literal["message.received"] = "message.received"
    event_id: str | None = None
    occurred_at: datetime | None = None
    message: MessageReceivedEventData = field(default_factory=MessageReceivedEventData)
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)
    test: bool = False


@dataclass(frozen=True)
class MessageSentEvent:
    """A `message.sent` delivery: the messaging provider accepted a message
    sent from one of your numbers.

    `event_id` is the delivery's own id; dedupe on it, because delivery is
    at least once. `raw` is the whole decoded body, as it was handed to the
    parser.

    `test` is True on a test event (`webhook_endpoints.send_test()`): its
    `message` is a published sample, so answer 2XX and do no work.
    """

    type: Literal["message.sent"] = "message.sent"
    event_id: str | None = None
    occurred_at: datetime | None = None
    message: OutboundMessageEventData = field(default_factory=OutboundMessageEventData)
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)
    test: bool = False


@dataclass(frozen=True)
class MessageDeliveredEvent:
    """A `message.delivered` delivery: the recipient's carrier took a
    message sent from one of your numbers.

    `event_id` is the delivery's own id; dedupe on it, because delivery is
    at least once. `raw` is the whole decoded body, as it was handed to the
    parser.

    `test` is True on a test event (`webhook_endpoints.send_test()`): its
    `message` is a published sample, so answer 2XX and do no work.
    """

    type: Literal["message.delivered"] = "message.delivered"
    event_id: str | None = None
    occurred_at: datetime | None = None
    message: OutboundMessageEventData = field(default_factory=OutboundMessageEventData)
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)
    test: bool = False


@dataclass(frozen=True)
class MessageFailedEvent:
    """A `message.failed` delivery: a message sent from one of your numbers
    did not reach its recipient. `message.failure_cause` says why.

    `event_id` is the delivery's own id; dedupe on it, because delivery is
    at least once. `raw` is the whole decoded body, as it was handed to the
    parser.

    `test` is True on a test event (`webhook_endpoints.send_test()`): its
    `message` is a published sample, so answer 2XX and do no work.
    """

    type: Literal["message.failed"] = "message.failed"
    event_id: str | None = None
    occurred_at: datetime | None = None
    message: MessageFailedEventData = field(default_factory=MessageFailedEventData)
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)
    test: bool = False


@dataclass(frozen=True)
class UnknownMessageEvent:
    """A body that is not one of the four message events: another event
    type, a type this release does not know yet, or no JSON object at all.

    `type` is None, so a check on `event.type` narrows the known variants
    cleanly. The type that arrived, if any, is `raw.get("type")`. `raw` is
    the body when it was a JSON object, or `{}` when it was not. It carries
    no `message`, because this release does not know what such a body
    holds. Accept the delivery and ignore it.

    `test` is True on a test event — the `webhook.test` ping parses as one of
    these, with its endpoint's id at `raw["data"]["endpointId"]`.
    """

    type: None = None
    event_id: str | None = None
    occurred_at: datetime | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)
    test: bool = False


#: What `webhooks.parse_message_event()` returns: one variant per message
#: event type, and `UnknownMessageEvent` for anything else. Told apart by
#: `type`, `isinstance()` or `match`.
#:
#: Before 0.23.0 this name was a single class that covered all four event
#: types. It is now this union.
MessageEvent: TypeAlias = (
    MessageReceivedEvent
    | MessageSentEvent
    | MessageDeliveredEvent
    | MessageFailedEvent
    | UnknownMessageEvent
)


def _message_event_from_json(payload: Any) -> MessageEvent:
    """Read a decoded `message.*` webhook body as its own variant. See
    `webhooks.parse_message_event()`, which is the public door.

    NEVER RAISES. A body that is not a mapping, or whose `type` is not one
    of the four, is an `UnknownMessageEvent`. A member that is missing or of
    the wrong type reads None, and the whole body stays on `raw` (or `{}`
    when the body is not a mapping).
    """
    source: Mapping[str, Any] = payload if isinstance(payload, Mapping) else {}
    event_id = _text(source, "eventId")
    occurred_at = _parse_datetime(source.get("occurredAt"))
    event_type = _text(source, "type")
    data = _mapping(source, "data") or {}
    # Only the JSON `true` marks a test event. `is True`, not `== True`:
    # `1 == True` in Python, and a number is not the member the spec defines.
    test = source.get("test") is True

    if event_type == "message.received":
        return MessageReceivedEvent(
            event_id=event_id,
            occurred_at=occurred_at,
            message=MessageReceivedEventData._from_json(data),
            raw=source,
            test=test,
        )

    if event_type == "message.sent":
        return MessageSentEvent(
            event_id=event_id,
            occurred_at=occurred_at,
            message=OutboundMessageEventData._from_json(data),
            raw=source,
            test=test,
        )

    if event_type == "message.delivered":
        return MessageDeliveredEvent(
            event_id=event_id,
            occurred_at=occurred_at,
            message=OutboundMessageEventData._from_json(data),
            raw=source,
            test=test,
        )

    if event_type == "message.failed":
        return MessageFailedEvent(
            event_id=event_id,
            occurred_at=occurred_at,
            message=MessageFailedEventData._from_json(data),
            raw=source,
            test=test,
        )

    return UnknownMessageEvent(event_id=event_id, occurred_at=occurred_at, raw=source, test=test)
