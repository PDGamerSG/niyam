"""Trust features on the regulation graph, built on SelfGraph.

- `readiness`: the build quality report (SelfGraph's readiness lint).
- `review`: human review of citation edges, with certification and decision records.
- `citation_check`: checks an answer's [P1] citations against the passages it cites.
- `obligations`: an obligation register extracted from passages on demand.
- `service`: the lazily opened graph and LLM client the API and CLI share.
"""
