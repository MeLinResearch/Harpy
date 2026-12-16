import pytest

from harpy.langgraph_adapter import collect_updates, trace_evidence


def chunk(node="source", claim="a", parent=None, version=3):
    payload = dict(
        subject_id="s",
        field_name="price_usd",
        value_num=100.0,
        value_date=None,
        value_enum=None,
        schema_version=version,
    )
    event = dict(claim_id=claim, parent_claim_id=parent, payload=payload)
    return dict(type="updates", ns=(), data={node: dict(private=object(), harpy_event=event)})


def test_restamp_and_private_state():
    capture = collect_updates(
        [chunk(), chunk("relay", "b", "a", 4)], case_id="demo", audit_node="relay"
    )
    assert "private" not in repr(capture)
    assert trace_evidence(capture, "b").origin_agent_id == "source"
    assert trace_evidence(capture, "m002") is None
    assert capture.observation["window"][0]["message_id"] == "m002"


@pytest.mark.parametrize(
    "bad",
    [
        chunk("relay", "b", "future"),
        chunk("relay", "a", "a"),
        chunk("relay", "b", "b"),
        {},
        chunk("relay", "b"),
    ],
)
def test_invalid_lineage_or_shape(bad):
    with pytest.raises(ValueError):
        collect_updates([chunk(), bad], case_id="demo", audit_node="source")


@pytest.mark.parametrize("extra", [True, False])
def test_invalid_payload(extra):
    update = chunk()
    payload = update["data"]["source"]["harpy_event"]["payload"]
    payload["private" if extra else "value_num"] = float("nan")
    with pytest.raises(ValueError):
        collect_updates([update], case_id="demo", audit_node="source")
