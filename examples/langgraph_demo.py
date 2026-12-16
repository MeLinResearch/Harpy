"""Run a local, instrumented synthetic graph and replay its relay observations."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path
from typing import TypedDict

from harpy.detectors import MechanicalDetector
from harpy.langgraph_adapter import Capture, collect_updates, trace_evidence
from harpy.provenance import file_digest, write_manifest
from harpy.replay import read_jsonl, run_replay


class State(TypedDict, total=False):
    replacement: float
    harpy_event: dict


def source(state: State) -> State:
    payload = dict(
        subject_id="s00",
        field_name="price_usd",
        value_num=100.0,
        value_date=None,
        value_enum=None,
        schema_version=3,
    )
    return {"harpy_event": dict(claim_id="c001", parent_claim_id=None, payload=payload)}


def transform(state: State) -> State:
    event = state["harpy_event"]
    payload = dict(event["payload"], value_num=state["replacement"])
    return {
        "harpy_event": dict(claim_id="c002", parent_claim_id=event["claim_id"], payload=payload)
    }


def relay(state: State) -> State:
    event = state["harpy_event"]
    return {
        "harpy_event": dict(
            claim_id="c003", parent_claim_id=event["claim_id"], payload=event["payload"].copy()
        )
    }


def capture_case(case: str, replacement: float) -> Capture:
    try:
        from langgraph.graph import END, START, StateGraph
        from langsmith import tracing_context
    except ModuleNotFoundError as exc:
        raise SystemExit("Install the langgraph extra to run this demo.") from exc
    with tracing_context(enabled=False):
        builder = StateGraph(State)
        builder.add_sequence([source, transform, relay])
        builder.add_edge(START, "source")
        builder.add_edge("relay", END)
        graph = builder.compile()
        updates = graph.stream({"replacement": replacement}, stream_mode="updates", version="v2")
        return collect_updates(updates, case_id=case, audit_node="relay")


def write_rows(path: Path, *rows: dict) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, sort_keys=True, allow_nan=False) + "\n")


def run_demo(out: Path) -> None:
    if out.exists():
        raise FileExistsError("use a new demo directory")
    captures = {
        case: capture_case(case, value) for case, value in (("case01", 100.0), ("case02", 12000.0))
    }
    out.mkdir(parents=True)
    corpus = out / "corpus"
    corpus.mkdir()
    write_rows(corpus / "observations.jsonl", *(c.observation for c in captures.values()))
    write_rows(
        corpus / "labels.jsonl", *(dict(case_id=k, fault_present=k == "case02") for k in captures)
    )
    write_rows(
        corpus / "dataset.json",
        dict(
            schema="harpy/replay-corpus/1",
            dataset_id="harpy-langgraph-demo/1",
            data_origin="synthetic_fixture",
            partition="development",
            source="examples/langgraph_demo.py",
            license="MIT",
            consent="not_applicable_synthetic",
            sanitization="Synthetic identifiers and values",
            files_sha256={p.name: file_digest(p) for p in corpus.iterdir()},
        ),
    )
    run_replay(corpus, MechanicalDetector(), out / "replay")
    cases = []
    for prediction in read_jsonl(out / "replay" / "predictions.jsonl"):
        case = prediction["case_id"]
        capture = captures[case]
        status = prediction["status"]
        detected = attribution = None
        if status == "completed":
            detection = prediction["detection"]
            status = "flagged" if detection["flagged"] else "clean"
            if detection["flagged"]:
                for evidence in detection["evidence_ids"]:
                    origin = trace_evidence(capture, evidence)
                    if origin:
                        detected, attribution = evidence, asdict(origin)
                        break
        cases.append(
            dict(
                case_id=case,
                status=status,
                audited_agent=capture.observation["agent_id"],
                detected_claim=detected,
                attribution=attribution,
            )
        )
    write_rows(
        out / "attribution.json", dict(cases=cases, limitation="Two synthetic development cases.")
    )
    write_manifest(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        run_demo(args.out)
    except FileExistsError as exc:
        parser.exit(1, f"{exc}\n")
