"""The generated-types drift lock: every field a model reads off the wire
must still exist in `ringivo._generated_types`.

`_generated_types.py` is rewritten wholesale by `scripts/generate.sh`
whenever `spec/openapi.yaml` changes (see its own module docstring). Nothing
in this package CONSTRUCTS one of those `TypedDict`s, so pyright checking
them proves only that the file is internally consistent — a key a
`_from_*` classmethod in models.py reads could vanish from the regenerated
module, or get renamed, and every existing test would stay green: the
dataclasses in models.py read the wire defensively (`.get(key)`, never
`dict[key]`), so a missing key just becomes `None` on the object, silently.

This test makes the generated types LOAD-BEARING instead of merely
type-checked: it reads, off each classmethod in models.py that builds an
object from JSON, exactly which key it reads for each field, and asserts
that key is still a member of the matching generated `TypedDict`.

Two things keep this honest, in the same spirit as
test_grey_label.py::test_no_packaged_file_names_a_platform_brand_or_a_provider_host:

- The read table below is compared, per model, against the dataclass's OWN
  fields (`dataclasses.fields()`) — introspected, not retyped. A field
  added to a model without being added HERE (mapped to a generated key, or
  explicitly excluded with a reason) fails loudly, so nobody can add a
  field this test does not know about.
- Every failure is collected and reported together, naming the model, the
  field, and the generated `TypedDict` it went missing from — not just the
  first one found.
"""

from __future__ import annotations

import dataclasses

import pytest
import typing_extensions

from ringivo import _generated_types as generated
from ringivo import models
from ringivo.models import (
    MediaLink as MediaLinkModel,
)  # named apart from the generated module's TypedDicts


@dataclasses.dataclass(frozen=True)
class _Read:
    """One field a `_from_*` classmethod reads, and where it reads it from."""

    model: type
    field: str
    typed_dict: type
    key: str
    source: str  # which classmethod this read came from — for the failure message


def _phone_number_attributes() -> type:
    """The generated TypedDict for a phone-number's attributes block.

    FOUND BY ITS CONTENTS, NOT BY ITS NAME. The block is inline in the
    OpenAPI document, so datamodel-code-generator names it positionally —
    `Attributes1` at the time of writing — and that number moves whenever an
    inline schema is added ahead of it in the document. Naming it here would
    make this test fail on a renumbering that changed nothing, or worse,
    silently read a DIFFERENT block that had taken the name.

    The search reports its own denominator: zero matches and two matches are
    both broken, and neither may look like a pass.
    """
    wanted = {"e164", "status", "country", "activatedAt", "createdAt"}
    found = [
        value
        for value in vars(generated).values()
        if isinstance(value, type) and wanted <= set(getattr(value, "__annotations__", {}))
    ]
    assert len(found) == 1, (
        f"{len(found)} generated types carry {sorted(wanted)} "
        f"({[t.__name__ for t in found]}) — the lookup is broken, not the spec"
    )
    return found[0]


PhoneNumberAttributes = _phone_number_attributes()


def _webhook_delivery_relationships() -> type:
    """The generated TypedDict for a webhook delivery's relationships block.

    REACHED THROUGH THE RESOURCE THAT DECLARES IT, for the reason
    `_fax_account_user_relationships` gives. It used to be found by its
    contents, `{endpoint}`, but a test result's relationships block carries
    exactly that member too, so a contents search now matches two types
    (`Relationships5` and `Relationships6` at the time of writing).
    """
    hints = typing_extensions.get_type_hints(generated.WebhookDeliveryResource)
    block = hints.get("relationships")
    assert isinstance(block, type), (
        f"WebhookDeliveryResource declares no resolvable `relationships` member "
        f"(got {block!r}) — the lookup is broken, not the spec"
    )
    return block


WebhookDeliveryRelationships = _webhook_delivery_relationships()


def _webhook_test_delivery_relationships() -> type:
    """The generated TypedDict for a test result's relationships block.

    REACHED THROUGH THE RESOURCE THAT DECLARES IT, for the reason
    `_fax_account_user_relationships` gives. A contents search cannot be
    trusted here: the block is `{endpoint}` exactly like a delivery's.
    """
    hints = typing_extensions.get_type_hints(generated.WebhookTestDeliveryResource)
    block = hints.get("relationships")
    assert isinstance(block, type), (
        f"WebhookTestDeliveryResource declares no resolvable `relationships` member "
        f"(got {block!r}) — the lookup is broken, not the spec"
    )
    return block


WebhookTestDeliveryRelationships = _webhook_test_delivery_relationships()


def _fax_account_user_relationships() -> type:
    """The generated TypedDict for a grant's relationships block.

    REACHED THROUGH THE RESOURCE THAT DECLARES IT, not by a contents search
    like the two helpers above — because a contents search cannot tell this
    block apart from the one in the CREATE REQUEST. Both carry exactly
    `{faxAccount, user}` and nothing else, so `wanted <= annotations` matches
    two types and the denominator assertion those helpers rely on would fail
    on a spec that is perfectly healthy. Their optional-ness does not
    separate them either: the generated module is written with
    `from __future__ import annotations`, so every `NotRequired[...]` is an
    unresolved string and `__required_keys__` reports both blocks as fully
    required at runtime.

    `get_type_hints` resolves the `NotRequired[Relationships1]` forward
    reference to the class itself, which makes this exact rather than
    heuristic: it is the block THIS resource declares, whatever the
    generator numbered it.

    It is `typing_extensions.get_type_hints`, not `typing`'s: the generated
    module imports `NotRequired` from typing_extensions, and on Python 3.10
    `typing.get_type_hints` does not know that wrapper and hands it back
    unstripped. The typing_extensions one strips it on every supported
    interpreter (measured on 3.10: `typing`'s returned
    `NotRequired[Relationships2]`, not the class).
    """
    hints = typing_extensions.get_type_hints(generated.FaxAccountUserResource)
    block = hints.get("relationships")
    assert isinstance(block, type), (
        f"FaxAccountUserResource declares no resolvable `relationships` member "
        f"(got {block!r}) — the lookup is broken, not the spec"
    )
    return block


FaxAccountUserRelationships = _fax_account_user_relationships()


def _fax_media_document_attributes() -> type:
    """The generated TypedDict for a fax media document's attributes block.

    REACHED THROUGH THE RESOURCE THAT DECLARES IT, for the reason
    `_fax_account_user_relationships` gives: the block is inline in the
    spec, so the generator numbered it (`Attributes1` at the time of
    writing), and that number moves.
    """
    block = typing_extensions.get_type_hints(generated.FaxMediaDocumentResource).get("attributes")
    assert isinstance(block, type), (
        f"FaxMediaDocumentResource declares no resolvable `attributes` member "
        f"(got {block!r}) — the lookup is broken, not the spec"
    )
    return block


FaxMediaDocumentAttributes = _fax_media_document_attributes()


# Every field a `_from_*` classmethod in models.py reads off a JSON shape,
# paired with the exact generated TypedDict and key that shape names it —
# read straight off the classmethod bodies, not guessed from the dataclass
# field name (which is why `from_` maps to the JSON key `"from"`, and why
# `client_reference` maps to `"clientReference"` from one classmethod and to
# `"client_reference"` from another — two different wire shapes, both real).
_READS: tuple[_Read, ...] = (
    # -- FaxDocument._from_json reads a FaxDocumentMetadata -----------------
    _Read(
        models.FaxDocument, "kind", generated.FaxDocumentMetadata, "kind", "FaxDocument._from_json"
    ),
    _Read(
        models.FaxDocument,
        "ordinal",
        generated.FaxDocumentMetadata,
        "ordinal",
        "FaxDocument._from_json",
    ),
    _Read(
        models.FaxDocument,
        "content_type",
        generated.FaxDocumentMetadata,
        "contentType",
        "FaxDocument._from_json",
    ),
    _Read(
        models.FaxDocument,
        "byte_size",
        generated.FaxDocumentMetadata,
        "byteSize",
        "FaxDocument._from_json",
    ),
    _Read(
        models.FaxDocument,
        "sha256",
        generated.FaxDocumentMetadata,
        "sha256",
        "FaxDocument._from_json",
    ),
    _Read(
        models.FaxDocument,
        "pages",
        generated.FaxDocumentMetadata,
        "pages",
        "FaxDocument._from_json",
    ),
    # -- Fax._from_resource reads a FaxResource (id) + its FaxAttributes ----
    _Read(models.Fax, "id", generated.FaxResource, "id", "Fax._from_resource"),
    _Read(models.Fax, "status", generated.FaxAttributes, "status", "Fax._from_resource"),
    _Read(models.Fax, "direction", generated.FaxAttributes, "direction", "Fax._from_resource"),
    _Read(models.Fax, "from_", generated.FaxAttributes, "from", "Fax._from_resource"),
    _Read(models.Fax, "to", generated.FaxAttributes, "to", "Fax._from_resource"),
    _Read(models.Fax, "failure_code", generated.FaxAttributes, "failureCode", "Fax._from_resource"),
    _Read(models.Fax, "pages_total", generated.FaxAttributes, "pagesTotal", "Fax._from_resource"),
    _Read(
        models.Fax,
        "pages_transferred",
        generated.FaxAttributes,
        "pagesTransferred",
        "Fax._from_resource",
    ),
    _Read(models.Fax, "partial", generated.FaxAttributes, "partial", "Fax._from_resource"),
    _Read(
        models.Fax, "attempt_count", generated.FaxAttributes, "attemptCount", "Fax._from_resource"
    ),
    _Read(models.Fax, "resolution", generated.FaxAttributes, "resolution", "Fax._from_resource"),
    _Read(
        models.Fax,
        "client_reference",
        generated.FaxAttributes,
        "clientReference",
        "Fax._from_resource",
    ),
    _Read(models.Fax, "cover_page", generated.FaxAttributes, "coverPage", "Fax._from_resource"),
    _Read(models.Fax, "read", generated.FaxAttributes, "read", "Fax._from_resource"),
    _Read(models.Fax, "archived", generated.FaxAttributes, "archived", "Fax._from_resource"),
    _Read(models.Fax, "tags", generated.FaxAttributes, "tags", "Fax._from_resource"),
    _Read(models.Fax, "documents", generated.FaxAttributes, "documents", "Fax._from_resource"),
    _Read(models.Fax, "created_at", generated.FaxAttributes, "createdAt", "Fax._from_resource"),
    _Read(models.Fax, "completed_at", generated.FaxAttributes, "completedAt", "Fax._from_resource"),
    # -- The flat plain-JSON answers are not in this table ------------------
    # `Fax._from_acknowledgement` (the flat `data` object `send()` and
    # `cancel()` answered) and the flat branch of `MediaLink._from_json`
    # (`{url, expiresAt, byteSize, sha256}`) are kept for now, but the API
    # stopped sending those shapes on 2026-10-27 (it answers JSON:API only)
    # and the spec no longer describes them: there is no generated TypedDict
    # left to hold their keys against, so nothing here guards them. They are
    # dead code until a release removes them; test_faxes.py and
    # test_async_faxes.py still pin how they read.
    # -- MediaLink._from_json reads the JSON:API document --------------------
    # The endpoints answer a FaxMediaDocumentResource (id) + its attributes block.
    _Read(MediaLinkModel, "id", generated.FaxMediaDocumentResource, "id", "MediaLink._from_json"),
    _Read(MediaLinkModel, "url", FaxMediaDocumentAttributes, "contentUrl", "MediaLink._from_json"),
    _Read(
        MediaLinkModel,
        "expires_at",
        FaxMediaDocumentAttributes,
        "expiresAt",
        "MediaLink._from_json",
    ),
    _Read(
        MediaLinkModel, "byte_size", FaxMediaDocumentAttributes, "byteSize", "MediaLink._from_json"
    ),
    _Read(MediaLinkModel, "sha256", FaxMediaDocumentAttributes, "sha256", "MediaLink._from_json"),
    _Read(MediaLinkModel, "kind", FaxMediaDocumentAttributes, "kind", "MediaLink._from_json"),
    _Read(
        MediaLinkModel,
        "content_type",
        FaxMediaDocumentAttributes,
        "contentType",
        "MediaLink._from_json",
    ),
    # -- FaxAccount._from_resource reads a FaxAccountResource (id) + its ----
    # FaxAccountAttributes, plus the customer LINKAGE off its relationships.
    _Read(models.FaxAccount, "id", generated.FaxAccountResource, "id", "FaxAccount._from_resource"),
    _Read(
        models.FaxAccount,
        "name",
        generated.FaxAccountAttributes,
        "name",
        "FaxAccount._from_resource",
    ),
    _Read(
        models.FaxAccount,
        "header_text",
        generated.FaxAccountAttributes,
        "headerText",
        "FaxAccount._from_resource",
    ),
    _Read(
        models.FaxAccount,
        "default_from_e164",
        generated.FaxAccountAttributes,
        "defaultFromE164",
        "FaxAccount._from_resource",
    ),
    _Read(
        models.FaxAccount,
        "retention_days",
        generated.FaxAccountAttributes,
        "retentionDays",
        "FaxAccount._from_resource",
    ),
    _Read(
        models.FaxAccount,
        "retention_pages",
        generated.FaxAccountAttributes,
        "retentionPages",
        "FaxAccount._from_resource",
    ),
    _Read(
        models.FaxAccount,
        "status",
        generated.FaxAccountAttributes,
        "status",
        "FaxAccount._from_resource",
    ),
    # The one read that starts on the RELATIONSHIPS block rather than the
    # attributes: `customer_id` walks customer -> data -> id, and the member
    # it reads off a shape the generator names is `customer`.
    _Read(
        models.FaxAccount,
        "customer_id",
        generated.FaxAccountRelationships,
        "customer",
        "FaxAccount._from_resource",
    ),
    _Read(
        models.FaxAccount,
        "created_at",
        generated.FaxAccountAttributes,
        "createdAt",
        "FaxAccount._from_resource",
    ),
    _Read(
        models.FaxAccount,
        "updated_at",
        generated.FaxAccountAttributes,
        "updatedAt",
        "FaxAccount._from_resource",
    ),
    # -- FaxAccountNumber._from_resource reads a PhoneNumberResource -------
    _Read(
        models.FaxAccountNumber,
        "id",
        generated.PhoneNumberResource,
        "id",
        "FaxAccountNumber._from_resource",
    ),
    _Read(
        models.FaxAccountNumber,
        "e164",
        PhoneNumberAttributes,
        "e164",
        "FaxAccountNumber._from_resource",
    ),
    _Read(
        models.FaxAccountNumber,
        "status",
        PhoneNumberAttributes,
        "status",
        "FaxAccountNumber._from_resource",
    ),
    _Read(
        models.FaxAccountNumber,
        "country",
        PhoneNumberAttributes,
        "country",
        "FaxAccountNumber._from_resource",
    ),
    _Read(
        models.FaxAccountNumber,
        "activated_at",
        PhoneNumberAttributes,
        "activatedAt",
        "FaxAccountNumber._from_resource",
    ),
    _Read(
        models.FaxAccountNumber,
        "created_at",
        PhoneNumberAttributes,
        "createdAt",
        "FaxAccountNumber._from_resource",
    ),
    # -- FaxAccountUser._from_resource reads a FaxAccountUserResource (id) -
    # + its FaxAccountUserAttributes, plus BOTH halves of the pair off the
    # relationships block. A grant is a pair and a fact, so the two linkage
    # reads are the substance of it rather than a decoration on it.
    _Read(
        models.FaxAccountUser,
        "id",
        generated.FaxAccountUserResource,
        "id",
        "FaxAccountUser._from_resource",
    ),
    _Read(
        models.FaxAccountUser,
        "fax_account_id",
        FaxAccountUserRelationships,
        "faxAccount",
        "FaxAccountUser._from_resource",
    ),
    _Read(
        models.FaxAccountUser,
        "user_id",
        FaxAccountUserRelationships,
        "user",
        "FaxAccountUser._from_resource",
    ),
    _Read(
        models.FaxAccountUser,
        "user_email",
        generated.FaxAccountUserAttributes,
        "userEmail",
        "FaxAccountUser._from_resource",
    ),
    _Read(
        models.FaxAccountUser,
        "created_at",
        generated.FaxAccountUserAttributes,
        "createdAt",
        "FaxAccountUser._from_resource",
    ),
    _Read(
        models.FaxAccountUser,
        "updated_at",
        generated.FaxAccountUserAttributes,
        "updatedAt",
        "FaxAccountUser._from_resource",
    ),
    # -- WebhookEndpoint._from_resource reads a WebhookEndpointResource ----
    # (id) + its WebhookEndpointAttributes. `secret` is read like any other
    # attribute: the platform sends it exactly once per secret, and the read
    # is the same one either way.
    _Read(
        models.WebhookEndpoint,
        "id",
        generated.WebhookEndpointResource,
        "id",
        "WebhookEndpoint._from_resource",
    ),
    _Read(
        models.WebhookEndpoint,
        "scope_type",
        generated.WebhookEndpointAttributes,
        "scopeType",
        "WebhookEndpoint._from_resource",
    ),
    _Read(
        models.WebhookEndpoint,
        "scope_id",
        generated.WebhookEndpointAttributes,
        "scopeId",
        "WebhookEndpoint._from_resource",
    ),
    _Read(
        models.WebhookEndpoint,
        "url",
        generated.WebhookEndpointAttributes,
        "url",
        "WebhookEndpoint._from_resource",
    ),
    _Read(
        models.WebhookEndpoint,
        "events",
        generated.WebhookEndpointAttributes,
        "events",
        "WebhookEndpoint._from_resource",
    ),
    _Read(
        models.WebhookEndpoint,
        "active",
        generated.WebhookEndpointAttributes,
        "active",
        "WebhookEndpoint._from_resource",
    ),
    _Read(
        models.WebhookEndpoint,
        "secret",
        generated.WebhookEndpointAttributes,
        "secret",
        "WebhookEndpoint._from_resource",
    ),
    _Read(
        models.WebhookEndpoint,
        "secret_previous_expires_at",
        generated.WebhookEndpointAttributes,
        "secretPreviousExpiresAt",
        "WebhookEndpoint._from_resource",
    ),
    _Read(
        models.WebhookEndpoint,
        "created_at",
        generated.WebhookEndpointAttributes,
        "createdAt",
        "WebhookEndpoint._from_resource",
    ),
    _Read(
        models.WebhookEndpoint,
        "updated_at",
        generated.WebhookEndpointAttributes,
        "updatedAt",
        "WebhookEndpoint._from_resource",
    ),
    # -- WebhookDelivery._from_resource reads a WebhookDeliveryResource ----
    # (id) + its WebhookDeliveryAttributes, plus the endpoint LINKAGE off
    # its relationships.
    _Read(
        models.WebhookDelivery,
        "id",
        generated.WebhookDeliveryResource,
        "id",
        "WebhookDelivery._from_resource",
    ),
    # The read that starts on the RELATIONSHIPS block rather than the
    # attributes, the way FaxAccount.customer_id does: `endpoint_id` walks
    # endpoint -> data -> id, and the member it reads is `endpoint`.
    _Read(
        models.WebhookDelivery,
        "endpoint_id",
        WebhookDeliveryRelationships,
        "endpoint",
        "WebhookDelivery._from_resource",
    ),
    _Read(
        models.WebhookDelivery,
        "event_id",
        generated.WebhookDeliveryAttributes,
        "eventId",
        "WebhookDelivery._from_resource",
    ),
    _Read(
        models.WebhookDelivery,
        "event_type",
        generated.WebhookDeliveryAttributes,
        "eventType",
        "WebhookDelivery._from_resource",
    ),
    _Read(
        models.WebhookDelivery,
        "payload_sha256",
        generated.WebhookDeliveryAttributes,
        "payloadSha256",
        "WebhookDelivery._from_resource",
    ),
    _Read(
        models.WebhookDelivery,
        "status",
        generated.WebhookDeliveryAttributes,
        "status",
        "WebhookDelivery._from_resource",
    ),
    _Read(
        models.WebhookDelivery,
        "attempt_no",
        generated.WebhookDeliveryAttributes,
        "attemptNo",
        "WebhookDelivery._from_resource",
    ),
    _Read(
        models.WebhookDelivery,
        "status_code",
        generated.WebhookDeliveryAttributes,
        "statusCode",
        "WebhookDelivery._from_resource",
    ),
    _Read(
        models.WebhookDelivery,
        "duration_ms",
        generated.WebhookDeliveryAttributes,
        "durationMs",
        "WebhookDelivery._from_resource",
    ),
    _Read(
        models.WebhookDelivery,
        "error",
        generated.WebhookDeliveryAttributes,
        "error",
        "WebhookDelivery._from_resource",
    ),
    _Read(
        models.WebhookDelivery,
        "next_attempt_at",
        generated.WebhookDeliveryAttributes,
        "nextAttemptAt",
        "WebhookDelivery._from_resource",
    ),
    _Read(
        models.WebhookDelivery,
        "dead_at",
        generated.WebhookDeliveryAttributes,
        "deadAt",
        "WebhookDelivery._from_resource",
    ),
    _Read(
        models.WebhookDelivery,
        "created_at",
        generated.WebhookDeliveryAttributes,
        "createdAt",
        "WebhookDelivery._from_resource",
    ),
    _Read(
        models.WebhookDelivery,
        "updated_at",
        generated.WebhookDeliveryAttributes,
        "updatedAt",
        "WebhookDelivery._from_resource",
    ),
    # -- WebhookTestDelivery._from_resource reads a WebhookTestDeliveryResource
    # (id) + its WebhookTestDeliveryAttributes, plus the endpoint LINKAGE off
    # its relationships, as WebhookDelivery does.
    _Read(
        models.WebhookTestDelivery,
        "id",
        generated.WebhookTestDeliveryResource,
        "id",
        "WebhookTestDelivery._from_resource",
    ),
    _Read(
        models.WebhookTestDelivery,
        "endpoint_id",
        WebhookTestDeliveryRelationships,
        "endpoint",
        "WebhookTestDelivery._from_resource",
    ),
    *(
        _Read(
            models.WebhookTestDelivery,
            field,
            generated.WebhookTestDeliveryAttributes,
            key,
            "WebhookTestDelivery._from_resource",
        )
        for field, key in (
            ("event_type", "eventType"),
            ("status", "status"),
            ("status_code", "statusCode"),
            ("duration_ms", "durationMs"),
            ("response_body", "responseBody"),
            ("error", "error"),
            ("attempted_at", "attemptedAt"),
            ("created_at", "createdAt"),
            ("updated_at", "updatedAt"),
        )
    ),
    # -- PbxSubscriber._from_resource reads a PbxSubscriberResource (id) + its
    # PbxSubscriberAttributes, plus BOTH relationship linkages.
    _Read(
        models.PbxSubscriber,
        "id",
        generated.PbxSubscriberResource,
        "id",
        "PbxSubscriber._from_resource",
    ),
    _Read(
        models.PbxSubscriber,
        "user",
        generated.PbxSubscriberAttributes,
        "user",
        "PbxSubscriber._from_resource",
    ),
    _Read(
        models.PbxSubscriber,
        "domain",
        generated.PbxSubscriberAttributes,
        "domain",
        "PbxSubscriber._from_resource",
    ),
    _Read(
        models.PbxSubscriber,
        "display_name",
        generated.PbxSubscriberAttributes,
        "displayName",
        "PbxSubscriber._from_resource",
    ),
    _Read(
        models.PbxSubscriber,
        "first_name",
        generated.PbxSubscriberAttributes,
        "firstName",
        "PbxSubscriber._from_resource",
    ),
    _Read(
        models.PbxSubscriber,
        "last_name",
        generated.PbxSubscriberAttributes,
        "lastName",
        "PbxSubscriber._from_resource",
    ),
    _Read(
        models.PbxSubscriber,
        "email",
        generated.PbxSubscriberAttributes,
        "email",
        "PbxSubscriber._from_resource",
    ),
    _Read(
        models.PbxSubscriber,
        "scope",
        generated.PbxSubscriberAttributes,
        "scope",
        "PbxSubscriber._from_resource",
    ),
    _Read(
        models.PbxSubscriber,
        "group",
        generated.PbxSubscriberAttributes,
        "group",
        "PbxSubscriber._from_resource",
    ),
    _Read(
        models.PbxSubscriber,
        "site",
        generated.PbxSubscriberAttributes,
        "site",
        "PbxSubscriber._from_resource",
    ),
    _Read(
        models.PbxSubscriber,
        "presence",
        generated.PbxSubscriberAttributes,
        "presence",
        "PbxSubscriber._from_resource",
    ),
    _Read(
        models.PbxSubscriber,
        "caller_id_number",
        generated.PbxSubscriberAttributes,
        "callerIdNumber",
        "PbxSubscriber._from_resource",
    ),
    _Read(
        models.PbxSubscriber,
        "caller_id_name",
        generated.PbxSubscriberAttributes,
        "callerIdName",
        "PbxSubscriber._from_resource",
    ),
    _Read(
        models.PbxSubscriber,
        "time_zone",
        generated.PbxSubscriberAttributes,
        "timeZone",
        "PbxSubscriber._from_resource",
    ),
    _Read(
        models.PbxSubscriber,
        "created_at",
        generated.PbxSubscriberAttributes,
        "createdAt",
        "PbxSubscriber._from_resource",
    ),
    _Read(
        models.PbxSubscriber,
        "updated_at",
        generated.PbxSubscriberAttributes,
        "updatedAt",
        "PbxSubscriber._from_resource",
    ),
    _Read(
        models.PbxSubscriber,
        "kind",
        generated.PbxSubscriberAttributes,
        "kind",
        "PbxSubscriber._from_resource",
    ),
    _Read(
        models.PbxSubscriber,
        "customer_id",
        generated.PbxSubscriberRelationships,
        "customer",
        "PbxSubscriber._from_resource",
    ),
    # The to-MANY linkage read, and the only one in this table: `device_ids`
    # walks devices -> data -> [id], so the member it reads is `devices`.
    _Read(
        models.PbxSubscriber,
        "device_ids",
        generated.PbxSubscriberRelationships,
        "devices",
        "PbxSubscriber._from_resource",
    ),
    # -- PbxDevice._from_resource reads a PbxDeviceResource (id) + its ------
    # PbxDeviceAttributes, plus both relationship linkages.
    _Read(models.PbxDevice, "id", generated.PbxDeviceResource, "id", "PbxDevice._from_resource"),
    _Read(
        models.PbxContact,
        "id",
        generated.PbxContactResource,
        "id",
        "PbxContact._from_resource",
    ),
    _Read(
        models.PbxContact,
        "first_name",
        generated.PbxContactAttributes,
        "firstName",
        "PbxContact._from_resource",
    ),
    _Read(
        models.PbxContact,
        "last_name",
        generated.PbxContactAttributes,
        "lastName",
        "PbxContact._from_resource",
    ),
    _Read(
        models.PbxContact,
        "email",
        generated.PbxContactAttributes,
        "email",
        "PbxContact._from_resource",
    ),
    _Read(
        models.PbxContact,
        "work_number",
        generated.PbxContactAttributes,
        "workNumber",
        "PbxContact._from_resource",
    ),
    _Read(
        models.PbxContact,
        "mobile_number",
        generated.PbxContactAttributes,
        "mobileNumber",
        "PbxContact._from_resource",
    ),
    _Read(
        models.PbxContact,
        "home_number",
        generated.PbxContactAttributes,
        "homeNumber",
        "PbxContact._from_resource",
    ),
    _Read(
        models.PbxContact,
        "fax_number",
        generated.PbxContactAttributes,
        "faxNumber",
        "PbxContact._from_resource",
    ),
    _Read(
        models.PbxContact,
        "updated_at",
        generated.PbxContactAttributes,
        "updatedAt",
        "PbxContact._from_resource",
    ),
    _Read(
        models.PbxContact,
        "customer_id",
        generated.PbxContactRelationships,
        "customer",
        "PbxContact._from_resource",
    ),
    _Read(
        models.PbxDevice, "aor", generated.PbxDeviceAttributes, "aor", "PbxDevice._from_resource"
    ),
    _Read(
        models.PbxDevice, "user", generated.PbxDeviceAttributes, "user", "PbxDevice._from_resource"
    ),
    _Read(
        models.PbxDevice,
        "domain",
        generated.PbxDeviceAttributes,
        "domain",
        "PbxDevice._from_resource",
    ),
    _Read(
        models.PbxDevice, "mode", generated.PbxDeviceAttributes, "mode", "PbxDevice._from_resource"
    ),
    _Read(
        models.PbxDevice,
        "user_agent",
        generated.PbxDeviceAttributes,
        "userAgent",
        "PbxDevice._from_resource",
    ),
    _Read(
        models.PbxDevice,
        "contact",
        generated.PbxDeviceAttributes,
        "contact",
        "PbxDevice._from_resource",
    ),
    _Read(
        models.PbxDevice,
        "transport",
        generated.PbxDeviceAttributes,
        "transport",
        "PbxDevice._from_resource",
    ),
    _Read(
        models.PbxDevice,
        "received_from",
        generated.PbxDeviceAttributes,
        "receivedFrom",
        "PbxDevice._from_resource",
    ),
    _Read(
        models.PbxDevice,
        "registered_at",
        generated.PbxDeviceAttributes,
        "registeredAt",
        "PbxDevice._from_resource",
    ),
    _Read(
        models.PbxDevice,
        "registration_expires_at",
        generated.PbxDeviceAttributes,
        "registrationExpiresAt",
        "PbxDevice._from_resource",
    ),
    _Read(
        models.PbxDevice,
        "registered",
        generated.PbxDeviceAttributes,
        "registered",
        "PbxDevice._from_resource",
    ),
    _Read(
        models.PbxDevice,
        "auto_answer",
        generated.PbxDeviceAttributes,
        "autoAnswer",
        "PbxDevice._from_resource",
    ),
    _Read(
        models.PbxDevice,
        "created_at",
        generated.PbxDeviceAttributes,
        "createdAt",
        "PbxDevice._from_resource",
    ),
    _Read(
        models.PbxDevice,
        "customer_id",
        generated.PbxDeviceRelationships,
        "customer",
        "PbxDevice._from_resource",
    ),
    # `subscriber`, not `user`: JSON:API forbids a relationship sharing the
    # name of an attribute, and `user` is already one on this resource.
    _Read(
        models.PbxDevice,
        "subscriber_id",
        generated.PbxDeviceRelationships,
        "subscriber",
        "PbxDevice._from_resource",
    ),
    # -- CallRecord._from_resource reads a CallRecordResource (id) + its ----
    # CallRecordAttributes, plus all three relationship linkages. The whole
    # resource was rebuilt with no backward compatibility (0.10.0): every
    # attribute key is camelCase now, and the relationship names moved with
    # it. 0.14.0 renamed the two legs again, to `fromSubscriber` and
    # `toSubscriber`.
    _Read(models.CallRecord, "id", generated.CallRecordResource, "id", "CallRecord._from_resource"),
    _Read(
        models.CallRecord,
        "direction",
        generated.CallRecordAttributes,
        "direction",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "disposition",
        generated.CallRecordAttributes,
        "disposition",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "tenant_id",
        generated.CallRecordAttributes,
        "tenantId",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "domain",
        generated.CallRecordAttributes,
        "domain",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "territory",
        generated.CallRecordAttributes,
        "territory",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "from_number",
        generated.CallRecordAttributes,
        "fromNumber",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "from_extension",
        generated.CallRecordAttributes,
        "fromExtension",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "from_name",
        generated.CallRecordAttributes,
        "fromName",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "to_number",
        generated.CallRecordAttributes,
        "toNumber",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "dialed_number",
        generated.CallRecordAttributes,
        "dialedNumber",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "routed_by_extension",
        generated.CallRecordAttributes,
        "routedByExtension",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "answering_extension",
        generated.CallRecordAttributes,
        "answeringExtension",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "started_at",
        generated.CallRecordAttributes,
        "startedAt",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "answered_at",
        generated.CallRecordAttributes,
        "answeredAt",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "released_at",
        generated.CallRecordAttributes,
        "releasedAt",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "duration_seconds",
        generated.CallRecordAttributes,
        "durationSeconds",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "talk_seconds",
        generated.CallRecordAttributes,
        "talkSeconds",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "release_code",
        generated.CallRecordAttributes,
        "releaseCode",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "release_text",
        generated.CallRecordAttributes,
        "releaseText",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "voicemail_key",
        generated.CallRecordAttributes,
        "voicemailKey",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "recording_status",
        generated.CallRecordAttributes,
        "recordingStatus",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "transcript_status",
        generated.CallRecordAttributes,
        "transcriptStatus",
        "CallRecord._from_resource",
    ),
    # The deprecated `hasRecording`, stored privately behind the warning
    # `has_recording` property.
    _Read(
        models.CallRecord,
        "_has_recording",
        generated.CallRecordAttributes,
        "hasRecording",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "hidden",
        generated.CallRecordAttributes,
        "hidden",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "vendor_id",
        generated.CallRecordAttributes,
        "vendorId",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "orig_call_id",
        generated.CallRecordAttributes,
        "origCallId",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "term_call_id",
        generated.CallRecordAttributes,
        "termCallId",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "by_action",
        generated.CallRecordAttributes,
        "byAction",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "terminated_to",
        generated.CallRecordAttributes,
        "terminatedTo",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "codec",
        generated.CallRecordAttributes,
        "codec",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "hostname",
        generated.CallRecordAttributes,
        "hostname",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "raw_from_uri",
        generated.CallRecordAttributes,
        "rawFromUri",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "raw_from_user",
        generated.CallRecordAttributes,
        "rawFromUser",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "raw_to_user",
        generated.CallRecordAttributes,
        "rawToUser",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "raw_request_user",
        generated.CallRecordAttributes,
        "rawRequestUser",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "customer_id",
        generated.CallRecordRelationships,
        "customer",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "from_subscriber_id",
        generated.CallRecordRelationships,
        "fromSubscriber",
        "CallRecord._from_resource",
    ),
    _Read(
        models.CallRecord,
        "to_subscriber_id",
        generated.CallRecordRelationships,
        "toSubscriber",
        "CallRecord._from_resource",
    ),
    # -- Voicemail._from_resource reads a VoicemailResource (id) + its -------
    # VoicemailAttributes, plus the subscriber linkage.
    _Read(models.Voicemail, "id", generated.VoicemailResource, "id", "Voicemail._from_resource"),
    _Read(
        models.Voicemail,
        "key",
        generated.VoicemailAttributes,
        "key",
        "Voicemail._from_resource",
    ),
    _Read(
        models.Voicemail,
        "state",
        generated.VoicemailAttributes,
        "state",
        "Voicemail._from_resource",
    ),
    _Read(
        models.Voicemail,
        "mailbox",
        generated.VoicemailAttributes,
        "mailbox",
        "Voicemail._from_resource",
    ),
    _Read(
        models.Voicemail,
        "domain",
        generated.VoicemailAttributes,
        "domain",
        "Voicemail._from_resource",
    ),
    _Read(
        models.Voicemail,
        "from_number",
        generated.VoicemailAttributes,
        "fromNumber",
        "Voicemail._from_resource",
    ),
    _Read(
        models.Voicemail,
        "from_name",
        generated.VoicemailAttributes,
        "fromName",
        "Voicemail._from_resource",
    ),
    _Read(
        models.Voicemail,
        "recorded_at",
        generated.VoicemailAttributes,
        "recordedAt",
        "Voicemail._from_resource",
    ),
    _Read(
        models.Voicemail,
        "duration_seconds",
        generated.VoicemailAttributes,
        "durationSeconds",
        "Voicemail._from_resource",
    ),
    _Read(
        models.Voicemail,
        "forwarded_from",
        generated.VoicemailAttributes,
        "forwardedFrom",
        "Voicemail._from_resource",
    ),
    _Read(
        models.Voicemail,
        "call_record_id",
        generated.VoicemailAttributes,
        "callRecordId",
        "Voicemail._from_resource",
    ),
    _Read(
        models.Voicemail,
        "transcript_status",
        generated.VoicemailAttributes,
        "transcriptStatus",
        "Voicemail._from_resource",
    ),
    _Read(
        models.Voicemail,
        "content_type",
        generated.VoicemailAttributes,
        "contentType",
        "Voicemail._from_resource",
    ),
    _Read(
        models.Voicemail,
        "content_url",
        generated.VoicemailAttributes,
        "contentUrl",
        "Voicemail._from_resource",
    ),
    _Read(
        models.Voicemail,
        "subscriber_id",
        generated.VoicemailRelationships,
        "subscriber",
        "Voicemail._from_resource",
    ),
    # -- VoicemailTranscript._from_resource reads a VoicemailTranscriptResource
    # (id) + its VoicemailTranscriptAttributes, plus the voicemail linkage.
    _Read(
        models.VoicemailTranscript,
        "id",
        generated.VoicemailTranscriptResource,
        "id",
        "VoicemailTranscript._from_resource",
    ),
    _Read(
        models.VoicemailTranscript,
        "text",
        generated.VoicemailTranscriptAttributes,
        "text",
        "VoicemailTranscript._from_resource",
    ),
    _Read(
        models.VoicemailTranscript,
        "language",
        generated.VoicemailTranscriptAttributes,
        "language",
        "VoicemailTranscript._from_resource",
    ),
    _Read(
        models.VoicemailTranscript,
        "created_at",
        generated.VoicemailTranscriptAttributes,
        "createdAt",
        "VoicemailTranscript._from_resource",
    ),
    _Read(
        models.VoicemailTranscript,
        "voicemail_id",
        generated.VoicemailTranscriptRelationships,
        "voicemail",
        "VoicemailTranscript._from_resource",
    ),
    # -- Recording._from_resource reads a RecordingResource (id) + its ------
    # RecordingAttributes. The keys are camelCase (`byteSize`, `contentUrl`,
    # `expiresAt`), like the call-records block.
    _Read(models.Recording, "id", generated.RecordingResource, "id", "Recording._from_resource"),
    _Read(
        models.Recording,
        "duration",
        generated.RecordingAttributes,
        "duration",
        "Recording._from_resource",
    ),
    _Read(
        models.Recording,
        "byte_size",
        generated.RecordingAttributes,
        "byteSize",
        "Recording._from_resource",
    ),
    _Read(
        models.Recording,
        "sha256",
        generated.RecordingAttributes,
        "sha256",
        "Recording._from_resource",
    ),
    _Read(
        models.Recording,
        "superseded",
        generated.RecordingAttributes,
        "superseded",
        "Recording._from_resource",
    ),
    _Read(
        models.Recording,
        "content_url",
        generated.RecordingAttributes,
        "contentUrl",
        "Recording._from_resource",
    ),
    _Read(
        models.Recording,
        "expires_at",
        generated.RecordingAttributes,
        "expiresAt",
        "Recording._from_resource",
    ),
    _Read(
        models.Recording,
        "content_type",
        generated.RecordingAttributes,
        "contentType",
        "Recording._from_resource",
    ),
    _Read(
        models.Recording,
        "recording_status",
        generated.RecordingAttributes,
        "recordingStatus",
        "Recording._from_resource",
    ),
    _Read(
        models.Recording,
        "call_record_id",
        generated.RecordingAttributes,
        "callRecordId",
        "Recording._from_resource",
    ),
    # -- Transcript._from_resource reads a TranscriptResource (id) + its ----
    # TranscriptAttributes. `id` is the RECORDING's id (one to one), and the
    # attribute keys are camelCase, the same spelling `Recording` reads.
    _Read(models.Transcript, "id", generated.TranscriptResource, "id", "Transcript._from_resource"),
    # The deprecated `status`, stored privately behind the warning `status`
    # property.
    _Read(
        models.Transcript,
        "_status",
        generated.TranscriptAttributes,
        "status",
        "Transcript._from_resource",
    ),
    _Read(
        models.Transcript,
        "language",
        generated.TranscriptAttributes,
        "language",
        "Transcript._from_resource",
    ),
    _Read(
        models.Transcript,
        "duration",
        generated.TranscriptAttributes,
        "duration",
        "Transcript._from_resource",
    ),
    _Read(
        models.Transcript,
        "transcript_status",
        generated.TranscriptAttributes,
        "transcriptStatus",
        "Transcript._from_resource",
    ),
    _Read(
        models.Transcript,
        "call_record_id",
        generated.TranscriptAttributes,
        "callRecordId",
        "Transcript._from_resource",
    ),
    # Only the single-transcript endpoint serves `segments`, so it is read off
    # the attributes that endpoint's schema composes, not the list's.
    _Read(
        models.Transcript,
        "segments",
        generated.TranscriptWithSegmentsAttributes,
        "segments",
        "Transcript._from_resource",
    ),
    # Likewise `channels`: only the single-transcript endpoint serves it.
    _Read(
        models.Transcript,
        "channels",
        generated.TranscriptWithSegmentsAttributes,
        "channels",
        "Transcript._from_resource",
    ),
    # -- TranscriptChannel._from_json reads one TranscriptChannel ----------
    _Read(
        models.TranscriptChannel,
        "channel",
        generated.TranscriptChannel,
        "channel",
        "TranscriptChannel._from_json",
    ),
    _Read(
        models.TranscriptChannel,
        "party",
        generated.TranscriptChannel,
        "party",
        "TranscriptChannel._from_json",
    ),
    _Read(
        models.TranscriptChannel,
        "role",
        generated.TranscriptChannel,
        "role",
        "TranscriptChannel._from_json",
    ),
    # -- TranscriptSegment._from_json reads one TranscriptSegment ----------
    _Read(
        models.TranscriptSegment,
        "speaker",
        generated.TranscriptSegment,
        "speaker",
        "TranscriptSegment._from_json",
    ),
    _Read(
        models.TranscriptSegment,
        "channel",
        generated.TranscriptSegment,
        "channel",
        "TranscriptSegment._from_json",
    ),
    _Read(
        models.TranscriptSegment,
        "start",
        generated.TranscriptSegment,
        "start",
        "TranscriptSegment._from_json",
    ),
    _Read(
        models.TranscriptSegment,
        "end",
        generated.TranscriptSegment,
        "end",
        "TranscriptSegment._from_json",
    ),
    _Read(
        models.TranscriptSegment,
        "text",
        generated.TranscriptSegment,
        "text",
        "TranscriptSegment._from_json",
    ),
    # -- PbxCall._from_resource reads a PbxCallResource (id) + its ----------
    # PbxCallAttributes. This resource has NO relationships block at all:
    # a call request is answered before the call exists, so there is nothing
    # yet to point at.
    #
    # These seven were excluded from this table until the click-to-dial
    # action reached the spec, and a tripwire test held the exclusion honest.
    # The action landed in rev 6882916 and the tripwire fired, which is what
    # it was for; both it and the exclusions are gone.
    _Read(models.PbxCall, "id", generated.PbxCallResource, "id", "PbxCall._from_resource"),
    _Read(
        models.PbxCall,
        "destination",
        generated.PbxCallAttributes,
        "destination",
        "PbxCall._from_resource",
    ),
    _Read(
        models.PbxCall,
        "caller_id",
        generated.PbxCallAttributes,
        "callerId",
        "PbxCall._from_resource",
    ),
    _Read(
        models.PbxCall,
        "auto_answer",
        generated.PbxCallAttributes,
        "autoAnswer",
        "PbxCall._from_resource",
    ),
    _Read(
        models.PbxCall, "device", generated.PbxCallAttributes, "device", "PbxCall._from_resource"
    ),
    _Read(
        models.PbxCall, "status", generated.PbxCallAttributes, "status", "PbxCall._from_resource"
    ),
    _Read(
        models.PbxCall,
        "requested_at",
        generated.PbxCallAttributes,
        "requestedAt",
        "PbxCall._from_resource",
    ),
    # -- AppPage._from_resource reads an AppPage resource (id) + its ---------
    # AppPageAttributes; AppPageValue._from_json reads `page` and `effective`.
    _Read(models.AppPage, "id", generated.AppPage, "id", "AppPage._from_resource"),
    _Read(models.AppPage, "page", generated.AppPageAttributes, "page", "AppPage._from_resource"),
    _Read(
        models.AppPage,
        "complete",
        generated.AppPageAttributes,
        "complete",
        "AppPage._from_resource",
    ),
    _Read(
        models.AppPage,
        "effective",
        generated.AppPageAttributes,
        "effective",
        "AppPage._from_resource",
    ),
    _Read(
        models.AppPage,
        "source",
        generated.AppPageAttributes,
        "source",
        "AppPage._from_resource",
    ),
    _Read(
        models.AppPage,
        "roles",
        generated.AppPageAttributes,
        "roles",
        "AppPage._from_resource",
    ),
    _Read(models.AppPageValue, "url", generated.AppPageValue, "url", "AppPageValue._from_json"),
    _Read(models.AppPageValue, "label", generated.AppPageValue, "label", "AppPageValue._from_json"),
    _Read(models.AppPageValue, "icon", generated.AppPageValue, "icon", "AppPageValue._from_json"),
    # -- Customer._from_resource reads a CustomerResource (id) + its --------
    # CustomerAttributes. The resource carries no relationships block.
    _Read(models.Customer, "id", generated.CustomerResource, "id", "Customer._from_resource"),
    _Read(
        models.Customer,
        "name",
        generated.CustomerAttributes,
        "name",
        "Customer._from_resource",
    ),
    _Read(
        models.Customer,
        "code",
        generated.CustomerAttributes,
        "code",
        "Customer._from_resource",
    ),
    _Read(
        models.Customer,
        "country",
        generated.CustomerAttributes,
        "country",
        "Customer._from_resource",
    ),
    _Read(
        models.Customer,
        "address_lines",
        generated.CustomerAttributes,
        "addressLines",
        "Customer._from_resource",
    ),
    _Read(
        models.Customer,
        "city",
        generated.CustomerAttributes,
        "city",
        "Customer._from_resource",
    ),
    _Read(
        models.Customer,
        "region",
        generated.CustomerAttributes,
        "region",
        "Customer._from_resource",
    ),
    _Read(
        models.Customer,
        "postal_code",
        generated.CustomerAttributes,
        "postalCode",
        "Customer._from_resource",
    ),
    _Read(
        models.Customer,
        "time_zone",
        generated.CustomerAttributes,
        "timeZone",
        "Customer._from_resource",
    ),
    _Read(
        models.Customer,
        "data_residency_country",
        generated.CustomerAttributes,
        "dataResidencyCountry",
        "Customer._from_resource",
    ),
    _Read(
        models.Customer,
        "region_preference",
        generated.CustomerAttributes,
        "regionPreference",
        "Customer._from_resource",
    ),
    _Read(
        models.Customer,
        "effective_region",
        generated.CustomerAttributes,
        "effectiveRegion",
        "Customer._from_resource",
    ),
    _Read(
        models.Customer,
        "pbx",
        generated.CustomerAttributes,
        "pbx",
        "Customer._from_resource",
    ),
    _Read(
        models.Customer,
        "residential",
        generated.CustomerAttributes,
        "residential",
        "Customer._from_resource",
    ),
    _Read(
        models.Customer,
        "call_limit",
        generated.CustomerAttributes,
        "callLimit",
        "Customer._from_resource",
    ),
    _Read(
        models.Customer,
        "call_limit_external",
        generated.CustomerAttributes,
        "callLimitExternal",
        "Customer._from_resource",
    ),
    _Read(
        models.Customer,
        "transports",
        generated.CustomerAttributes,
        "transports",
        "Customer._from_resource",
    ),
    _Read(
        models.Customer,
        "provisioning_state",
        generated.CustomerAttributes,
        "provisioningState",
        "Customer._from_resource",
    ),
    _Read(
        models.Customer,
        "created_at",
        generated.CustomerAttributes,
        "createdAt",
        "Customer._from_resource",
    ),
    _Read(
        models.Customer,
        "updated_at",
        generated.CustomerAttributes,
        "updatedAt",
        "Customer._from_resource",
    ),
    # -- The message models: the record answer and the message.* events ------
    _Read(
        models.OutboundMessageMediaItem,
        "content_type",
        generated.OutboundMessageMediaItem,
        "contentType",
        "OutboundMessageMediaItem._from_json",
    ),
    _Read(
        models.OutboundMessageMediaItem,
        "size",
        generated.OutboundMessageMediaItem,
        "size",
        "OutboundMessageMediaItem._from_json",
    ),
    _Read(
        models.OutboundMessage,
        "id",
        generated.OutboundMessageResource,
        "id",
        "OutboundMessage._from_resource",
    ),
    _Read(
        models.OutboundMessage,
        "source",
        generated.OutboundMessageAttributes,
        "source",
        "OutboundMessage._from_resource",
    ),
    _Read(
        models.OutboundMessage,
        "kind",
        generated.OutboundMessageAttributes,
        "kind",
        "OutboundMessage._from_resource",
    ),
    _Read(
        models.OutboundMessage,
        "status",
        generated.OutboundMessageAttributes,
        "status",
        "OutboundMessage._from_resource",
    ),
    _Read(
        models.OutboundMessage,
        "from_",
        generated.OutboundMessageAttributes,
        "from",
        "OutboundMessage._from_resource",
    ),
    _Read(
        models.OutboundMessage,
        "to",
        generated.OutboundMessageAttributes,
        "to",
        "OutboundMessage._from_resource",
    ),
    _Read(
        models.OutboundMessage,
        "body",
        generated.OutboundMessageAttributes,
        "body",
        "OutboundMessage._from_resource",
    ),
    _Read(
        models.OutboundMessage,
        "media",
        generated.OutboundMessageAttributes,
        "media",
        "OutboundMessage._from_resource",
    ),
    _Read(
        models.OutboundMessage,
        "sender_label",
        generated.OutboundMessageAttributes,
        "senderLabel",
        "OutboundMessage._from_resource",
    ),
    _Read(
        models.OutboundMessage,
        "mark_conversation_read",
        generated.OutboundMessageAttributes,
        "markConversationRead",
        "OutboundMessage._from_resource",
    ),
    _Read(
        models.OutboundMessage,
        "sent_at",
        generated.OutboundMessageAttributes,
        "sentAt",
        "OutboundMessage._from_resource",
    ),
    _Read(
        models.OutboundMessage,
        "provider_message_id",
        generated.OutboundMessageAttributes,
        "providerMessageId",
        "OutboundMessage._from_resource",
    ),
    _Read(
        models.OutboundMessage,
        "provider_part_ids",
        generated.OutboundMessageAttributes,
        "providerPartIds",
        "OutboundMessage._from_resource",
    ),
    _Read(
        models.OutboundMessage,
        "created_at",
        generated.OutboundMessageAttributes,
        "createdAt",
        "OutboundMessage._from_resource",
    ),
    _Read(
        models.OutboundMessage,
        "updated_at",
        generated.OutboundMessageAttributes,
        "updatedAt",
        "OutboundMessage._from_resource",
    ),
    _Read(
        models.MessageSender,
        "kind",
        generated.OutboundMessageSender,
        "kind",
        "MessageSender._from_json",
    ),
    _Read(
        models.MessageSender,
        "name",
        generated.OutboundMessageSender,
        "name",
        "MessageSender._from_json",
    ),
    _Read(
        models.OutboundMessageEventData,
        "id",
        generated.OutboundMessageEventData,
        "id",
        "OutboundMessageEventData._from_json",
    ),
    _Read(
        models.OutboundMessageEventData,
        "tenant_id",
        generated.OutboundMessageEventData,
        "tenantId",
        "OutboundMessageEventData._from_json",
    ),
    _Read(
        models.OutboundMessageEventData,
        "customer_id",
        generated.OutboundMessageEventData,
        "customerId",
        "OutboundMessageEventData._from_json",
    ),
    _Read(
        models.OutboundMessageEventData,
        "source",
        generated.OutboundMessageEventData,
        "source",
        "OutboundMessageEventData._from_json",
    ),
    _Read(
        models.OutboundMessageEventData,
        "kind",
        generated.OutboundMessageEventData,
        "kind",
        "OutboundMessageEventData._from_json",
    ),
    _Read(
        models.OutboundMessageEventData,
        "from_",
        generated.OutboundMessageEventData,
        "from",
        "OutboundMessageEventData._from_json",
    ),
    _Read(
        models.OutboundMessageEventData,
        "to",
        generated.OutboundMessageEventData,
        "to",
        "OutboundMessageEventData._from_json",
    ),
    _Read(
        models.OutboundMessageEventData,
        "body",
        generated.OutboundMessageEventData,
        "body",
        "OutboundMessageEventData._from_json",
    ),
    _Read(
        models.OutboundMessageEventData,
        "media",
        generated.OutboundMessageEventData,
        "media",
        "OutboundMessageEventData._from_json",
    ),
    _Read(
        models.OutboundMessageEventData,
        "status",
        generated.OutboundMessageEventData,
        "status",
        "OutboundMessageEventData._from_json",
    ),
    _Read(
        models.OutboundMessageEventData,
        "sent_by",
        generated.OutboundMessageEventData,
        "sentBy",
        "OutboundMessageEventData._from_json",
    ),
    _Read(
        models.OutboundMessageEventData,
        "sent_at",
        generated.OutboundMessageEventData,
        "sentAt",
        "OutboundMessageEventData._from_json",
    ),
    _Read(
        models.OutboundMessageEventData,
        "provider_message_id",
        generated.OutboundMessageEventData,
        "providerMessageId",
        "OutboundMessageEventData._from_json",
    ),
    _Read(
        models.OutboundMessageEventData,
        "provider_part_ids",
        generated.OutboundMessageEventData,
        "providerPartIds",
        "OutboundMessageEventData._from_json",
    ),
    # `failure_cause` walks failure -> cause; the member read off the event data is `failure`.
    _Read(
        models.MessageFailedEventData,
        "id",
        generated.MessageFailedEventData,
        "id",
        "MessageFailedEventData._from_json",
    ),
    _Read(
        models.MessageFailedEventData,
        "tenant_id",
        generated.MessageFailedEventData,
        "tenantId",
        "MessageFailedEventData._from_json",
    ),
    _Read(
        models.MessageFailedEventData,
        "customer_id",
        generated.MessageFailedEventData,
        "customerId",
        "MessageFailedEventData._from_json",
    ),
    _Read(
        models.MessageFailedEventData,
        "source",
        generated.MessageFailedEventData,
        "source",
        "MessageFailedEventData._from_json",
    ),
    _Read(
        models.MessageFailedEventData,
        "kind",
        generated.MessageFailedEventData,
        "kind",
        "MessageFailedEventData._from_json",
    ),
    _Read(
        models.MessageFailedEventData,
        "from_",
        generated.MessageFailedEventData,
        "from",
        "MessageFailedEventData._from_json",
    ),
    _Read(
        models.MessageFailedEventData,
        "to",
        generated.MessageFailedEventData,
        "to",
        "MessageFailedEventData._from_json",
    ),
    _Read(
        models.MessageFailedEventData,
        "body",
        generated.MessageFailedEventData,
        "body",
        "MessageFailedEventData._from_json",
    ),
    _Read(
        models.MessageFailedEventData,
        "media",
        generated.MessageFailedEventData,
        "media",
        "MessageFailedEventData._from_json",
    ),
    _Read(
        models.MessageFailedEventData,
        "status",
        generated.MessageFailedEventData,
        "status",
        "MessageFailedEventData._from_json",
    ),
    _Read(
        models.MessageFailedEventData,
        "sent_by",
        generated.MessageFailedEventData,
        "sentBy",
        "MessageFailedEventData._from_json",
    ),
    _Read(
        models.MessageFailedEventData,
        "sent_at",
        generated.MessageFailedEventData,
        "sentAt",
        "MessageFailedEventData._from_json",
    ),
    _Read(
        models.MessageFailedEventData,
        "provider_message_id",
        generated.MessageFailedEventData,
        "providerMessageId",
        "MessageFailedEventData._from_json",
    ),
    _Read(
        models.MessageFailedEventData,
        "provider_part_ids",
        generated.MessageFailedEventData,
        "providerPartIds",
        "MessageFailedEventData._from_json",
    ),
    _Read(
        models.MessageFailedEventData,
        "failure_cause",
        generated.MessageFailedEventData,
        "failure",
        "MessageFailedEventData._from_json",
    ),
    _Read(
        models.MessageFailedEventData,
        "failure_cause",
        generated.Failure,
        "cause",
        "MessageFailedEventData._from_json",
    ),
    _Read(
        models.MessageSentEvent,
        "event_id",
        generated.WebhookEventEnvelope,
        "eventId",
        "_message_event_from_json",
    ),
    _Read(
        models.MessageDeliveredEvent,
        "event_id",
        generated.WebhookEventEnvelope,
        "eventId",
        "_message_event_from_json",
    ),
    _Read(
        models.MessageSentEvent,
        "type",
        generated.WebhookEventEnvelope,
        "type",
        "_message_event_from_json",
    ),
    _Read(
        models.MessageDeliveredEvent,
        "type",
        generated.WebhookEventEnvelope,
        "type",
        "_message_event_from_json",
    ),
    _Read(
        models.MessageSentEvent,
        "occurred_at",
        generated.WebhookEventEnvelope,
        "occurredAt",
        "_message_event_from_json",
    ),
    _Read(
        models.MessageDeliveredEvent,
        "occurred_at",
        generated.WebhookEventEnvelope,
        "occurredAt",
        "_message_event_from_json",
    ),
    _Read(
        models.MessageSentEvent,
        "message",
        generated.MessageSentEvent,
        "data",
        "_message_event_from_json",
    ),
    _Read(
        models.MessageDeliveredEvent,
        "message",
        generated.MessageDeliveredEvent,
        "data",
        "_message_event_from_json",
    ),
    _Read(
        models.MessageFailedEvent,
        "event_id",
        generated.WebhookEventEnvelope,
        "eventId",
        "_message_event_from_json",
    ),
    _Read(
        models.MessageFailedEvent,
        "type",
        generated.WebhookEventEnvelope,
        "type",
        "_message_event_from_json",
    ),
    _Read(
        models.MessageFailedEvent,
        "occurred_at",
        generated.WebhookEventEnvelope,
        "occurredAt",
        "_message_event_from_json",
    ),
    _Read(
        models.MessageFailedEvent,
        "message",
        generated.MessageFailedEvent,
        "data",
        "_message_event_from_json",
    ),
    _Read(
        models.InboundMessageMediaItem,
        "content_type",
        generated.InboundMessageMediaItem,
        "contentType",
        "InboundMessageMediaItem._from_json",
    ),
    _Read(
        models.InboundMessageMediaItem,
        "filename",
        generated.InboundMessageMediaItem,
        "filename",
        "InboundMessageMediaItem._from_json",
    ),
    _Read(
        models.InboundMessageMediaItem,
        "size",
        generated.InboundMessageMediaItem,
        "size",
        "InboundMessageMediaItem._from_json",
    ),
    _Read(
        models.InboundMessageMediaWithLink,
        "content_type",
        generated.InboundMessageMediaWithLink,
        "contentType",
        "InboundMessageMediaWithLink._from_json",
    ),
    _Read(
        models.InboundMessageMediaWithLink,
        "filename",
        generated.InboundMessageMediaWithLink,
        "filename",
        "InboundMessageMediaWithLink._from_json",
    ),
    _Read(
        models.InboundMessageMediaWithLink,
        "size",
        generated.InboundMessageMediaWithLink,
        "size",
        "InboundMessageMediaWithLink._from_json",
    ),
    _Read(
        models.InboundMessageMediaWithLink,
        "content_url",
        generated.InboundMessageMediaWithLink,
        "contentUrl",
        "InboundMessageMediaWithLink._from_json",
    ),
    _Read(
        models.InboundMessageMediaWithLink,
        "expires_at",
        generated.InboundMessageMediaWithLink,
        "expiresAt",
        "InboundMessageMediaWithLink._from_json",
    ),
    _Read(
        models.InboundMessage,
        "id",
        generated.InboundMessageResource,
        "id",
        "InboundMessage._from_resource",
    ),
    _Read(
        models.InboundMessage,
        "kind",
        generated.InboundMessageAttributes,
        "kind",
        "InboundMessage._from_resource",
    ),
    _Read(
        models.InboundMessage,
        "from_",
        generated.InboundMessageAttributes,
        "from",
        "InboundMessage._from_resource",
    ),
    _Read(
        models.InboundMessage,
        "to",
        generated.InboundMessageAttributes,
        "to",
        "InboundMessage._from_resource",
    ),
    _Read(
        models.InboundMessage,
        "body",
        generated.InboundMessageAttributes,
        "body",
        "InboundMessage._from_resource",
    ),
    _Read(
        models.InboundMessage,
        "media",
        generated.InboundMessageAttributes,
        "media",
        "InboundMessage._from_resource",
    ),
    _Read(
        models.InboundMessage,
        "received_at",
        generated.InboundMessageAttributes,
        "receivedAt",
        "InboundMessage._from_resource",
    ),
    _Read(
        models.InboundMessage,
        "created_at",
        generated.InboundMessageAttributes,
        "createdAt",
        "InboundMessage._from_resource",
    ),
    _Read(
        models.InboundMessage,
        "updated_at",
        generated.InboundMessageAttributes,
        "updatedAt",
        "InboundMessage._from_resource",
    ),
    _Read(
        models.MessageReceivedEventData,
        "id",
        generated.MessageReceivedEventData,
        "id",
        "MessageReceivedEventData._from_json",
    ),
    _Read(
        models.MessageReceivedEventData,
        "tenant_id",
        generated.MessageReceivedEventData,
        "tenantId",
        "MessageReceivedEventData._from_json",
    ),
    _Read(
        models.MessageReceivedEventData,
        "customer_id",
        generated.MessageReceivedEventData,
        "customerId",
        "MessageReceivedEventData._from_json",
    ),
    _Read(
        models.MessageReceivedEventData,
        "kind",
        generated.MessageReceivedEventData,
        "kind",
        "MessageReceivedEventData._from_json",
    ),
    _Read(
        models.MessageReceivedEventData,
        "from_",
        generated.MessageReceivedEventData,
        "from",
        "MessageReceivedEventData._from_json",
    ),
    _Read(
        models.MessageReceivedEventData,
        "to",
        generated.MessageReceivedEventData,
        "to",
        "MessageReceivedEventData._from_json",
    ),
    _Read(
        models.MessageReceivedEventData,
        "body",
        generated.MessageReceivedEventData,
        "body",
        "MessageReceivedEventData._from_json",
    ),
    _Read(
        models.MessageReceivedEventData,
        "media",
        generated.MessageReceivedEventData,
        "media",
        "MessageReceivedEventData._from_json",
    ),
    _Read(
        models.MessageReceivedEventData,
        "received_at",
        generated.MessageReceivedEventData,
        "receivedAt",
        "MessageReceivedEventData._from_json",
    ),
    _Read(
        models.MessageReceivedEvent,
        "occurred_at",
        generated.WebhookEventEnvelope,
        "occurredAt",
        "_message_event_from_json",
    ),
    _Read(
        models.MessageReceivedEvent,
        "type",
        generated.WebhookEventEnvelope,
        "type",
        "_message_event_from_json",
    ),
    _Read(
        models.MessageReceivedEvent,
        "event_id",
        generated.WebhookEventEnvelope,
        "eventId",
        "_message_event_from_json",
    ),
    _Read(
        models.MessageReceivedEvent,
        "message",
        generated.MessageReceivedEvent,
        "data",
        "_message_event_from_json",
    ),
    _Read(
        models.UnknownMessageEvent,
        "event_id",
        generated.WebhookEventEnvelope,
        "eventId",
        "_message_event_from_json",
    ),
    _Read(
        models.UnknownMessageEvent,
        "occurred_at",
        generated.WebhookEventEnvelope,
        "occurredAt",
        "_message_event_from_json",
    ),
    # `test` is the envelope's, so every variant reads it from there — the
    # unknown one too, because the `webhook.test` ping parses as unknown.
    *(
        _Read(model, "test", generated.WebhookEventEnvelope, "test", "_message_event_from_json")
        for model in (
            models.MessageReceivedEvent,
            models.MessageSentEvent,
            models.MessageDeliveredEvent,
            models.MessageFailedEvent,
            models.UnknownMessageEvent,
        )
    ),
)

# Fields a model carries that no `_from_*` classmethod reads off a generated
# shape — named individually, with why, so a field landing here by mistake
# (rather than by a deliberate choice) is a one-line diff to catch in
# review.
_EXCLUDED: dict[tuple[type, str], str] = {
    (models.FaxDocument, "raw"): "holds the whole source mapping this object was built from",
    (models.Fax, "raw"): "holds the whole source mapping this object was built from",
    (models.Fax, "idempotent_replay"): (
        "read off the Idempotent-Replay response HEADER in faxes.py, never off the JSON body"
    ),
    (MediaLinkModel, "raw"): "holds the whole source mapping this object was built from",
    (models.FaxAccount, "raw"): "holds the whole source mapping this object was built from",
    (models.FaxAccountNumber, "raw"): "holds the whole source mapping this object was built from",
    (models.FaxAccountUser, "raw"): "holds the whole source mapping this object was built from",
    (models.WebhookEndpoint, "raw"): "holds the whole source mapping this object was built from",
    (models.WebhookDelivery, "raw"): "holds the whole source mapping this object was built from",
    (models.WebhookTestDelivery, "raw"): (
        "holds the whole source mapping this object was built from"
    ),
    (models.PbxSubscriber, "raw"): "holds the whole source mapping this object was built from",
    (models.AppPage, "raw"): "holds the whole source mapping this object was built from",
    (models.AppPageValue, "raw"): "holds the whole source mapping this object was built from",
    (models.PbxContact, "raw"): "holds the whole source mapping this object was built from",
    (models.PbxDevice, "raw"): "holds the whole source mapping this object was built from",
    (models.CallRecord, "raw"): "holds the whole source mapping this object was built from",
    (models.Recording, "raw"): "holds the whole source mapping this object was built from",
    (models.Voicemail, "raw"): "holds the whole source mapping this object was built from",
    (models.VoicemailTranscript, "raw"): (
        "holds the whole source mapping this object was built from"
    ),
    (models.Transcript, "raw"): "holds the whole source mapping this object was built from",
    (models.TranscriptSegment, "raw"): "holds the whole source mapping this object was built from",
    (models.TranscriptChannel, "raw"): "holds the whole source mapping this object was built from",
    (models.PbxCall, "raw"): "holds the whole source mapping this object was built from",
    (models.PbxCall, "idempotent_replay"): (
        "read off the Idempotent-Replay response HEADER in pbx.py, never off the JSON body"
    ),
    (models.Customer, "raw"): "holds the whole source mapping this object was built from",
    (
        models.OutboundMessageMediaItem,
        "raw",
    ): "holds the whole source mapping this object was built from",
    (
        models.InboundMessageMediaItem,
        "raw",
    ): "holds the whole source mapping this object was built from",
    (
        models.InboundMessageMediaWithLink,
        "raw",
    ): "holds the whole source mapping this object was built from",
    (models.OutboundMessage, "raw"): "holds the whole source mapping this object was built from",
    (models.MessageSender, "raw"): "holds the whole source mapping this object was built from",
    (
        models.MessageReceivedEventData,
        "raw",
    ): "holds the whole source mapping this object was built from",
    (
        models.OutboundMessageEventData,
        "raw",
    ): "holds the whole source mapping this object was built from",
    (
        models.MessageReceivedEvent,
        "raw",
    ): "holds the whole source mapping this object was built from",
    (
        models.MessageSentEvent,
        "raw",
    ): "holds the whole source mapping this object was built from",
    (
        models.MessageDeliveredEvent,
        "raw",
    ): "holds the whole source mapping this object was built from",
    (
        models.UnknownMessageEvent,
        "raw",
    ): "holds the whole source mapping this object was built from",
    (
        models.MessageFailedEventData,
        "raw",
    ): "holds the whole source mapping this object was built from",
    (
        models.MessageFailedEvent,
        "raw",
    ): "holds the whole source mapping this object was built from",
    (models.UnknownMessageEvent, "type"): (
        "always None, so a check on `type` narrows the known variants; the type that arrived "
        "stays on `raw`"
    ),
    (models.InboundMessage, "raw"): "holds the whole source mapping this object was built from",
    (models.OutboundMessage, "replayed"): (
        "read off the response STATUS in messages.py (200 is a replay, 201 is not), never off the body"
    ),
}

# The other direction, and the only entry that needs it: a key the generated
# types DO carry which no model reads ON PURPOSE. `_EXCLUDED` above cannot
# say this — it is keyed by a dataclass field, and the point here is that
# there is no field.
#
# Recorded rather than merely omitted, because a silent omission and an
# oversight look identical in a diff, and this one is a decision: the spec
# documents `deliveredAt` as ALWAYS null, kept only so a client generated
# against an older spec still parses, and warns against reading it as a
# status. Reading it into `WebhookDelivery` would invite exactly that.
#
# The assertion below is that the key still EXISTS. That is what keeps this
# note honest: the day the API drops the member, this fails and the right fix
# is to delete these lines, not to add a field.
_NOT_READ: dict[tuple[type, str], str] = {
    (generated.WebhookDeliveryAttributes, "deliveredAt"): (
        "always null and kept only for clients generated against an older spec; a delivery "
        "that lands leaves no row at all, and `status` is pending or dead and nothing else"
    ),
}

# The page models are deliberately not covered: unlike the models above, none
# has a `_from_*` classmethod of its own. Each namespace module builds its
# page directly, reading `meta.page.nextCursor` and `links.next` with its own
# module-level helpers, not a method models.py owns. This test's scope is
# "what models.py reads"; a drift lock for those modules' own reads would be a
# second test.
# `VoicemailList` is left out by the same rule: pbx.py builds it, reading
# `meta.truncated` itself, as the namespace modules build their pages.
_MODELS: tuple[type, ...] = (
    models.FaxDocument,
    models.Fax,
    MediaLinkModel,
    models.FaxAccount,
    models.FaxAccountNumber,
    models.FaxAccountUser,
    models.WebhookEndpoint,
    models.WebhookDelivery,
    models.WebhookTestDelivery,
    models.PbxSubscriber,
    models.PbxContact,
    models.PbxDevice,
    models.CallRecord,
    models.Recording,
    models.Voicemail,
    models.VoicemailTranscript,
    models.Transcript,
    models.TranscriptSegment,
    models.TranscriptChannel,
    models.PbxCall,
    models.Customer,
    models.AppPage,
    models.AppPageValue,
    models.OutboundMessageMediaItem,
    models.InboundMessageMediaItem,
    models.InboundMessageMediaWithLink,
    models.OutboundMessage,
    models.MessageSender,
    models.MessageReceivedEventData,
    models.OutboundMessageEventData,
    models.MessageReceivedEvent,
    models.MessageSentEvent,
    models.MessageDeliveredEvent,
    models.MessageFailedEventData,
    models.MessageFailedEvent,
    models.UnknownMessageEvent,
    models.InboundMessage,
)


def _generated_keys(typed_dict: type) -> set[str]:
    """Every key `typed_dict` declares, inheritance included.

    Unlike an ordinary class, a `TypedDict`'s metaclass merges an
    inheriting class's own fields with every base's AT CLASS-CREATION TIME
    and stores the merged result directly on the subclass — so
    `typed_dict.__annotations__` already carries inherited keys, with no
    MRO walk needed. Confirmed against `FaxReceivedEventData(FaxEventData)`:
    its own `__annotations__` holds all 19 keys (`FaxEventData`'s 18 plus
    its own `render_failed`), not 1.
    """
    return set(typed_dict.__annotations__)


def test_every_field_a_model_reads_is_covered_by_the_read_table() -> None:
    """The DENOMINATOR check: a model this test forgot about is not a model
    with nothing wrong — it is a model never examined. `dataclasses.fields()`
    is the independent source of truth for what each dataclass actually
    carries; `_READS` and `_EXCLUDED` above must account for every one of
    them, in both directions, or this whole test proves nothing about that
    model.
    """
    assert len(_MODELS) == 37, (
        f"only {[m.__name__ for m in _MODELS]} was searched — the sweep is broken"
    )

    mismatches: dict[str, str] = {}
    for model in _MODELS:
        actual = {f.name for f in dataclasses.fields(model)}
        covered = {r.field for r in _READS if r.model is model}
        excluded = {field for (m, field) in _EXCLUDED if m is model}
        accounted = covered | excluded
        if accounted != actual:
            missing = actual - accounted
            extra = accounted - actual
            mismatches[model.__name__] = (
                f"missing from the read table or exclusion list: {sorted(missing)}; "
                f"listed but not an actual field any more: {sorted(extra)}"
            )

    assert mismatches == {}, mismatches


def test_every_field_a_model_reads_exists_in_the_generated_types() -> None:
    assert len(_READS) == 353, f"{len(_READS)} reads were checked, not 353 — the sweep is broken"

    failures: list[str] = []
    for read in _READS:
        if read.key not in _generated_keys(read.typed_dict):
            failures.append(
                f"{read.model.__name__}.{read.field} ({read.source}) reads "
                f"{read.typed_dict.__name__}[{read.key!r}], which no longer exists"
            )

    assert failures == [], "\n".join(failures)


def test_every_deliberately_unread_key_still_exists_to_be_unread() -> None:
    """The `_NOT_READ` table above says "the API sends this and we ignore it,
    for this reason". That is a claim about the generated types as much as
    about the models, so it is checked: a key that has since been removed
    makes the note a statement about a shape nobody sends any more, and the
    fix is to delete the note rather than to leave a reader believing a field
    was skipped on purpose when it no longer arrives at all.
    """
    assert _NOT_READ, "the not-read table is empty — either say so or delete this test"

    stale = [
        f"{typed_dict.__name__}[{key!r}] is recorded as deliberately unread "
        f"({reason}), but it is not a member any more"
        for (typed_dict, key), reason in _NOT_READ.items()
        if key not in _generated_keys(typed_dict)
    ]

    assert stale == [], "\n".join(stale)


@pytest.mark.parametrize(
    ("model", "typed_dicts", "declared_by", "size"),
    [
        (
            models.MessageReceivedEventData,
            (generated.MessageReceivedEventData,),
            generated.MessageReceivedEventData,
            9,
        ),
        (
            models.OutboundMessageEventData,
            (generated.OutboundMessageEventData,),
            generated.OutboundMessageEventData,
            14,
        ),
        (
            models.MessageFailedEventData,
            (generated.MessageFailedEventData,),
            generated.MessageFailedEventData,
            15,
        ),
    ],
)
def test_every_member_of_a_message_event_is_read(
    model: type, typed_dicts: tuple[type, ...], declared_by: type, size: int
) -> None:
    """The other direction, for the three message event shapes: every member
    the spec gives the event is in the read table, and the table reads no
    member the spec does not give it. The field check above goes from the
    model to the spec; without this, a member the spec added would never
    be read, and nothing would fail. `message.failed` is the outbound shape
    plus `failure`, and its model is checked against that whole shape.
    """
    declared = _generated_keys(declared_by)
    read = {r.key for r in _READS if r.model is model and r.typed_dict in typed_dicts}

    assert len(declared) == size, f"{sorted(declared)} — the event's shape changed"
    assert read == declared, (
        f"declared but not read: {sorted(declared - read)}; read but not declared: {sorted(read - declared)}"
    )


@pytest.mark.parametrize(
    ("model", "typed_dict", "declared"),
    [
        (
            models.OutboundMessageMediaItem,
            generated.OutboundMessageMediaItem,
            {"contentType", "size"},
        ),
        (
            models.InboundMessageMediaItem,
            generated.InboundMessageMediaItem,
            {"contentType", "filename", "size"},
        ),
        (
            models.InboundMessageMediaWithLink,
            generated.InboundMessageMediaWithLink,
            {"contentType", "filename", "size", "contentUrl", "expiresAt"},
        ),
    ],
)
def test_every_member_of_a_media_item_is_read(
    model: type, typed_dict: type, declared: set[str]
) -> None:
    """Both directions for the three media item shapes, as for the events
    above: the spec gives an outbound item `contentType` and `size`, a
    webhook's inbound item `filename` too, and the API's inbound item
    `contentUrl` and `expiresAt` on top — every one is read, and nothing else
    is.
    Against a spec from before 0.23.0 (`bytes`, `encoding`, and one
    `...MediaPart` schema per surface) this fails on the names alone.
    """
    read = {r.key for r in _READS if r.model is model and r.typed_dict is typed_dict}

    assert _generated_keys(typed_dict) == declared, "the media item's shape changed"
    assert read == declared


def test_every_member_of_a_webhook_test_result_is_read() -> None:
    """Both directions for a test result's attributes, as for the media
    items above: every member the spec gives `WebhookTestDeliveryAttributes`
    is read into `WebhookTestDelivery`, and nothing else is. Without this, a
    member the spec added later would never reach a field, and nothing would
    fail.
    """
    typed_dict = generated.WebhookTestDeliveryAttributes
    read = {
        r.key
        for r in _READS
        if r.model is models.WebhookTestDelivery and r.typed_dict is typed_dict
    }

    assert len(_generated_keys(typed_dict)) == 9, "the test result's shape changed"
    assert read == _generated_keys(typed_dict)


@pytest.mark.parametrize(
    ("model", "typed_dict", "size"),
    [
        (models.AppPage, generated.AppPageAttributes, 5),
        (models.AppPageValue, generated.AppPageValue, 3),
        (models.Voicemail, generated.VoicemailAttributes, 13),
        (models.VoicemailTranscript, generated.VoicemailTranscriptAttributes, 3),
    ],
)
def test_every_member_of_an_app_page_is_read(model: type, typed_dict: type, size: int) -> None:
    """Both directions for an app page, as for a test result above: every
    member the spec gives the page's attributes and its page value is read
    into a field, and nothing else is. The voicemail and its transcript are
    held the same way, so a member the spec adds to either fails here.
    """
    read = {r.key for r in _READS if r.model is model and r.typed_dict is typed_dict}

    assert len(_generated_keys(typed_dict)) == size, f"the shape of {typed_dict.__name__} changed"
    assert read == _generated_keys(typed_dict)


def test_a_test_results_endpoint_relationship_is_data_and_nothing_else() -> None:
    """The spec gives a test result's `endpoint` its own shape: `data`,
    REQUIRED, a non-null identifier, and no `links` — not the shared
    `RelationshipToOne`, whose `data` may be null. `endpoint_id` relies on
    `data` being there, and the fixtures send exactly this shape.

    Required-ness is not checked here: the generated module defers its
    annotations, so `__required_keys__` reports every key as required (see
    `_fax_account_user_relationships`). The non-null `data` is checked.
    """
    endpoint = typing_extensions.get_type_hints(WebhookTestDeliveryRelationships)["endpoint"]
    assert isinstance(endpoint, type)
    assert _generated_keys(endpoint) == {"data"}
    assert typing_extensions.get_type_hints(endpoint)["data"] is generated.ResourceIdentifier
