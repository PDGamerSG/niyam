# Documentation

Every doc in this folder, with one line on what it covers. Start with [ARCHITECTURE.md](ARCHITECTURE.md) for how the parts fit, and [RESULTS.md](RESULTS.md) for the numbers.

## Using and running Niyam

- [User guide](user-guide.md): each page of the web app and what it does.
- [Capabilities](CAPABILITIES.md): every capability, the route or command behind it, and the HydraDB or SelfGraph feature it uses.
- [Configuration](CONFIGURATION.md): every environment variable, its default and what reads it.
- [Troubleshooting](TROUBLESHOOTING.md): setup, run, build and deploy problems and their fixes.
- [Deploy](DEPLOY.md): the Render blueprint, its steps and the vector index on a small server.
- [HTTP API](API.md): every route with requests, responses and errors.

## How it works

- [Architecture](ARCHITECTURE.md): the parts, the outside services, the `/ask` request, the data model and the deployment.
- [Regulation graph](GRAPH.md): how passages, citations and defined terms are written into HydraDB, and how references are resolved.
- [HydraDB reads](HYDRADB.md): the queries behind each answer, their timings, and the limits hit.
- [Adaptive walk](ADAPTIVE.md): how the walk decides which cited rules earn a place, and its results.
- [Keystone and bridge rules](CENTRALITY.md): PageRank and betweenness over the citation graph.
- [Trust features](TRUST.md): citation evidence, reviews, answer checks, obligations, dated answers and MCP access.
- [Answering and judging](ANSWERING.md): the answer prompt, the judge, the model backends and cost accounting.
- [Indian languages](MULTILINGUAL.md): questions through Sarvam, how they were measured, and the limits.
- [Contracts between modules](CONTRACTS.md): the shared types and which package owns what.

## Results

- [Benchmark results](RESULTS.md): the headline tables for retrieval, the adaptive walk and answer accuracy, cost and latency.
- [ObliQA-XRef report](BENCHMARK.md): per-question results, matched controls, method and how to reproduce.
- [General question sets](BENCHMARK-GENERAL.md): retrieval on ObliQA-XRef, ObliQA and ObliQA-MP.

## Product

- [Plan](PLAN.md): the hackathon, the idea, who needs it and the evaluation protocol.
- [Market](MARKET.md): market size, buyers, competitors and buying hurdles, with sources.
- [Roadmap](ROADMAP.md): what is solid, what is not, and the next six months.

Screenshots for the README are in [images/](images/), taken from the live site at 1440 × 900.
