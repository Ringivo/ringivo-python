"""A released dataclass keeps its positional order: a new field goes after `raw`.

The models are frozen dataclasses without `kw_only`, so a caller may build
one by position (a test fake, a cache). A field put in the middle moves
every later argument by one, and nothing raises: the mapping meant for
`raw` lands in the new field instead. The rule (0.25.0's CHANGELOG): a new
field is added after `raw`.

EACH ORDER BELOW IS COPIED FROM THE RELEASED VERSION NAMED BESIDE IT
(`git show v0.26.0:src/ringivo/models.py`), not from today's code, so it is
an independent oracle. A model gains a row here when a release adds a field
to it.
"""

from __future__ import annotations

import dataclasses

import pytest

from ringivo import AppPage, CallRecord

RELEASED_ORDER: dict[type, tuple[str, list[str]]] = {
    AppPage: ("0.26.0", ["id", "page", "complete", "effective", "source", "raw"]),
    CallRecord: (
        "0.26.0",
        [
            "id",
            "direction",
            "disposition",
            "tenant_id",
            "domain",
            "territory",
            "from_number",
            "from_extension",
            "from_name",
            "to_number",
            "dialed_number",
            "routed_by_extension",
            "answering_extension",
            "started_at",
            "answered_at",
            "released_at",
            "duration_seconds",
            "talk_seconds",
            "release_code",
            "release_text",
            "recording_status",
            "transcript_status",
            "hidden",
            "vendor_id",
            "orig_call_id",
            "term_call_id",
            "by_action",
            "terminated_to",
            "codec",
            "hostname",
            "raw_from_uri",
            "raw_from_user",
            "raw_to_user",
            "raw_request_user",
            "customer_id",
            "from_subscriber_id",
            "to_subscriber_id",
            "_has_recording",
            "raw",
        ],
    ),
}


@pytest.mark.parametrize("model", list(RELEASED_ORDER), ids=lambda model: model.__name__)
def test_a_released_model_keeps_its_positional_order(model: type) -> None:
    version, released = RELEASED_ORDER[model]
    current = [field.name for field in dataclasses.fields(model)]

    assert current[: len(released)] == released, (
        f"{model.__name__} moved a field it had in {version}: add new fields after `raw`"
    )


def test_an_app_page_built_by_position_keeps_its_mapping_in_raw() -> None:
    source = {"type": "app-pages", "id": "c-1"}

    page = AppPage("c-1", None, True, None, "default", source)

    assert page.raw == source
    assert page.roles is None
