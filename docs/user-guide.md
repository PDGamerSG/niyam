# User guide

Each page of the Niyam web app and what it does. The live app is at [niyam.pallabdas.me](https://niyam.pallabdas.me/); locally, `make web` and `make api` serve it at http://localhost:8080.

The web app asks questions and shows the answer beside the rules it cites, with the citation that joins them. Each answer shows the HydraDB reads behind it, the walk's decisions, the answer check and an audit memo export; each rule page offers a change impact report. The Insight page ranks keystone and bridge rules. The app also opens any rule with what it cites and what cites it, lists amendments, and shows the benchmark. The home page draws the whole corpus: 13,015 passages and 14,134 citations. The app calls the API under `/api`. With the API stopped, the recorded test-set answers still open. `make web-data` rebuilds its data files (graph, benchmark, examples) from `data/` and `results/`.

## Pages

| Page | Path | What it shows |
| --- | --- | --- |
| Home | `/` | The corpus as a graph, a question box with sample questions, a worked test question, retrieval results and how it works |
| Overview | `/dashboard` | The compliance overview: rules everything else leans on, links waiting for review, recent questions, the applicability register and recent rule changes |
| Ask | `/q` | Pick a retriever, ask a question, and read the answer beside the rules it cites, the citations between them, the walk's decisions and the check of every sentence and figure. Live answers also show each rule's parent section and term definitions, and a conditions checklist; an opt-in exception check adds one rule that limits the top results. "Export audit memo" downloads the answer with each citation's review status |
| Rule | `/rule/:pid` | A rule's text, what it cites, what depends on it up to three hops, its obligations, its versions, its text as of a date or as known on a date, whether it applies to the firm, and the change impact report |
| Insight | `/insight` | Keystone rules (PageRank), bridge rules (betweenness) and the most-cited rules, marked in the graph |
| Review | `/review` | Uncertain citation links to approve or reject, and the obligations register |
| Register | `/register` | The applicability register: which rules apply to the firm, who decided and why, flagged when the rule changed after the decision |
| Rule changes | `/history` | Amendments by date, and a form to record one |
| Benchmark | `/benchmark` | Every retrieval metric on the official test split, with 95% intervals |

Press Cmd+K (Ctrl+K on Windows and Linux) on any page to find a rule by its number or text.

## Recorded answers

The sample questions on the home page and in the Ask page open answers recorded in the benchmark run. They need no model call and open even when the API is stopped. "Ask it live" sends the same question to the API.

## Changes need the API key

Recording an amendment, reviewing a link, extracting obligations and recording an applicability decision change stored data. When the API sets `NIYAM_API_KEY`, add the key with the key button in the header. It stays in this browser and is sent as `X-API-Key` with changes only. A 401 response opens that dialog; a 429 response says to wait, because `/ask` is rate limited.

## Questions in Indian languages

Write the question in Hindi, Tamil, Bengali or another supported language. The API translates it to English through Sarvam, answers, and translates the answer back. The service needs `SARVAM_API_KEY` for this; `/health` says whether it is set. Results and limits are in [MULTILINGUAL.md](MULTILINGUAL.md).
