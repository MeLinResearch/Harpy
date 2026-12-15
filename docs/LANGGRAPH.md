# Local LangGraph demo

From the repository root, choose a new output directory and run

```sh
uv run --locked --extra langgraph python examples/langgraph_demo.py --out langgraph-demo
uv run --locked harpy verify --manifest langgraph-demo/manifest.json
```

Three deterministic Python nodes explicitly record typed claims and their parents.
Harpy audits the relay claim with its mechanical detector. The clean case has no
attribution. In the second case the transform changes the price to 12000 and the
relay copies it. The attribution walk follows one unchanged hop to transform/c002.

The corpus keeps labels separate from observations. Inspect replay/predictions.jsonl
and attribution.json under the output directory. These two synthetic development
cases demonstrate explicit instrumentation on a linear path. They do not measure
production accuracy or savings. Execution after installation is local with tracing
disabled and requires no credentials.
