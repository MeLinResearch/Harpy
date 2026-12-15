"""Capture only explicitly instrumented claims from a linear v2 update stream."""

import math
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass, fields

from .attribution import Attribution, Attributor
from .detectors import check_observation
from .types import Claim, ClaimPayload, Message


@dataclass
class Capture:
    observation: dict
    messages: tuple[Message, ...]
    parents: dict[str, tuple[str, ...]]


def _identifier(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ValueError("invalid identifier")
    return value


def _payload(raw: object) -> ClaimPayload:
    if not isinstance(raw, dict) or raw.keys() != {f.name for f in fields(ClaimPayload)}:
        raise ValueError("invalid payload fields")
    payload = ClaimPayload(**raw)
    _identifier(payload.subject_id)
    _identifier(payload.field_name)
    if type(payload.schema_version) is not int:
        raise ValueError("expected integer schema version")
    values = (payload.value_num, payload.value_date, payload.value_enum)
    if sum(v is not None for v in values) != 1:
        raise ValueError("expected one typed value")
    number = payload.value_num
    if number is not None:
        if (
            type(number) not in (int, float)
            or abs(number) > sys.float_info.max
            or not math.isfinite(number)
        ):
            raise ValueError("expected finite number")
    for value in values[1:]:
        if value is not None and (not isinstance(value, str) or not 1 <= len(value) <= 128):
            raise ValueError("expected bounded string")
    return payload


def collect_updates(updates: Iterable[object], *, case_id: str, audit_node: str) -> Capture:
    _identifier(case_id)
    _identifier(audit_node)
    messages = []
    nodes = set()
    parents = {}
    window = []
    previous = None
    for chunk in updates:
        if (
            not isinstance(chunk, dict)
            or chunk.get("type") != "updates"
            or chunk.get("ns") != ()
            or not isinstance(chunk.get("data"), dict)
        ):
            raise ValueError("expected root v2 updates chunk")
        for node, delta in chunk["data"].items():
            _identifier(node)
            if not isinstance(delta, dict):
                raise ValueError("expected state delta")
            if "harpy_event" not in delta:
                continue
            event = delta["harpy_event"]
            if not isinstance(event, dict) or event.keys() != {
                "claim_id",
                "parent_claim_id",
                "payload",
            }:
                raise ValueError("invalid event fields")
            claim_id = _identifier(event["claim_id"])
            parent = event["parent_claim_id"]
            if parent is not None:
                _identifier(parent)
            if parent != previous or claim_id in parents or node in nodes or len(messages) >= 100:
                raise ValueError(
                    "expected unique claims and nodes on a linear path of <=100 events"
                )
            payload = _payload(event["payload"])
            index = len(messages) + 1
            message_id = f"m{index:03}"
            claim = Claim(claim_id, node, index, payload)
            messages.append(
                Message(message_id, node, "observer", index, (claim,), False, False, 0, 0)
            )
            nodes.add(node)
            parents[claim_id] = () if parent is None else (parent,)
            previous = claim_id
            if node == audit_node:
                window.append(
                    dict(
                        message_id=message_id,
                        tick=index,
                        malformed=False,
                        tool_error=False,
                        claims=[dict(claim_id=claim_id, payload=payload.as_dict())],
                    )
                )
    if any(message.message_id in parents for message in messages):
        raise ValueError("claim and message identifiers must be distinct")
    if not window:
        raise ValueError("missing audited event")
    observation = dict(case_id=case_id, agent_id=audit_node, window=window)
    check_observation(observation)
    return Capture(observation, tuple(messages), parents)


def trace_evidence(capture: Capture, claim_id: str) -> Attribution | None:
    attributor = Attributor()
    for message in capture.messages:
        attributor.observe(message)
    return attributor.trace(claim_id, capture.parents.__getitem__)
