# Market

Research as of 15 December 2026. Every figure has its source and a confidence label:

- **H**: primary source (a regulator, a filing, or the company's own page).
- **M**: a named analyst report or reputable press.
- **L**: a blog, an aggregator, or an inference.

Where no reliable source was found, the row says so. Section 8 lists claims that could not be verified, so nobody repeats them as fact.

## 1. The short version

- India already has funded competitors that cite their sources (OnFinance AI, Reql). A cited compliance copilot is not new.
- A knowledge graph over the ADGM rulebooks is not new either: Clausematch published one in 2023.
- What no vendor page we opened claims: the citation path from one rule to another, what a rule said on a given date, and the list of rules that depend on a changed rule. Those three are what Niyam does.
- The best first buyer is the middle-layer NBFC in India. An RBI circular already asks those firms for workflow-based compliance tools, and each must have a Chief Compliance Officer.
- The benchmark result is on ADGM text only. It has not been shown on RBI or SEBI text.

## 2. Market size and the cost of compliance

| Claim | Value | Source | Date | Conf. |
|---|---|---|---|---|
| RegTech market, Grand View Research | $24.3B in 2025, 21.1% CAGR 2026 to 2033 | grandviewresearch.com/industry-analysis/regulatory-technology-market | Jun 2026 | M |
| RegTech market, Mordor Intelligence | $20.67B in 2025, $44.11B by 2030 | mordorintelligence.com/industry-reports/global-regtech-industry | Jun 2025 | M |
| RegTech market, Fortune Business Insights | $19.06B in 2025, 20% CAGR | fortunebusinessinsights.com/regulatory-technology-regtech-market-108305 | Nov 2026 | M to L |
| Regulatory intelligence as a share of RegTech | 16.17% in 2025 | grandviewresearch.com/press-release/global-regulatory-technology-market | Mar 2026 | M |
| Financial crime compliance cost, global (LexisNexis and Forrester) | $206.1B | aap.com.au/aapreleases/cision20230926ae19305/ | Sep 2023 | H |
| Second-line compliance cost as a share of bank cost (BCG) | 1.1 to 1.7% | bcg.com/publications/2025/risky-times-call-for-innovation-in-bank-compliance | Jun 2025 | M |

The three market reports define the market differently (each includes identity, fraud and reporting tools), so the honest statement is a range: $19 to 24 billion in 2025, growing 16 to 21% a year. No reliable size was found for regulatory change management on its own, or for India.

The LexisNexis figure covers financial crime compliance only, not all compliance.

## 3. How many firms could buy

From regulators' own publications unless marked.

| Entity type | Count | Source | Date | Conf. |
|---|---|---|---|---|
| India: scheduled commercial banks | 135 | rbi.org.in/Scripts/PublicationsView.aspx?id=23639 | Mar 2025 | H |
| India: insured urban co-operative banks | 1,457 | same | Mar 2025 | H |
| India: NBFC upper layer | 19 | rbi.org.in/scripts/BS_PressReleaseDisplay.aspx?prid=63301 | Aug 2026 | H |
| India: NBFC middle layer | 421 | rbi.org.in/scripts/PublicationsView.aspx?id=23641 | Mar 2025 | H |
| India: housing finance companies | 91 | same | Mar 2025 | H |
| India: RBI payment authorisations (71 payment aggregators, 52 PPI issuers) | 164 | rbi.org.in/Scripts/PublicationsView.aspx?id=12043 | Dec 2026 | M |
| India: SEBI brokers / research analysts / AIFs / investment advisers | 5,023 / 2,483 / 2,088 / 1,112 | sebi.gov.in/sebiweb/other/OtherAction.do?doRecognisedFpi=yes&intmId=N | Dec 2026 | H |
| India: IRDAI insurers | 63 | policyholder.gov.in | Dec 2026 | M |
| India: IFSCA registrations (GIFT City) | 1,350 | ifsca.gov.in/Home | Sep 2026 | H |
| UAE: ADGM financial services entities | 417 | mediaoffice.abudhabi | Dec 2026 | M |
| UAE: DIFC regulated firms | 1,134 | mediaoffice.ae | Jul 2026 | M |
| UK: FCA solo-regulated firms | about 35,500 | fca.org.uk/about/what-we-do/the-fca | Dec 2026 | H |
| UK: PRA-regulated firms | 1,254 | bankofengland.co.uk, PRA business plan 2026-27 | Jan 2026 | H |

The total number of NBFCs was not found as a published count.

## 4. How much regulation changes

| Claim | Value | Source | Date | Conf. |
|---|---|---|---|---|
| RBI numbered circulars, FY2024-25 | about 135, inferred from the last circular number | rbi.org.in/Scripts/NotificationUser.aspx?Id=12804 | Mar 2025 | M |
| SEBI circulars, 2024 | about 185, inferred from the last circular number | sebi.gov.in | Dec 2024 | M |
| Global regulatory alerts (Thomson Reuters) | 220 a day | ctmfile.com | 2019 | M, old |

## 5. What regulators ask of compliance teams, and of AI

| Statement | Source | Date | Conf. |
|---|---|---|---|
| In banks, the compliance function must "apprise the Board and senior management on regulations, rules and standards and any further developments". | rbi.org.in/scripts/NotificationUser.aspx?Id=11962 | Sep 2020 | H |
| RBI/2023-24/117: RBI found compliance practice "ranging from use of macro-enabled spreadsheets to workflow-based software solutions" and asks for "comprehensive, integrated, enterprise-wide and workflow-based solutions/ tools". Addressed to commercial banks, small finance banks, payments banks, larger urban co-operative banks, and upper- and middle-layer NBFCs. | rbi.org.in/Scripts/NotificationUser.aspx?Id=12603 | Jan 2024 | H |
| RBI guidance on AI: "Transparency, explainability and traceability should be considered as integral features of AI systems." "Entities remain responsible for services provided using Generative AI." | rbi.org.in/Scripts/NotificationUser.aspx?Id=13782 | Dec 2026 | H |
| FCA: "We do not plan to introduce extra regulations for AI." | fca.org.uk/firms/innovation/ai-approach | Dec 2026 | H |
| Bank of England and FCA survey: 46% of firms reported only a "partial understanding" of the AI they use. | bankofengland.co.uk, AI in UK financial services 2024 | Nov 2024 | H |
| EU AI Act, Annex III: credit scoring and insurance pricing are high-risk. Compliance and legal-research tools are not listed. | ai-act-service-desk.ec.europa.eu/en/ai-act/annex-3 | | H |

The RBI statements are the strongest support for this product's design: an answer that can be traced, and a record of which version of a rule produced it.

## 6. Competitors

| Company | What it does | Stage | Price | Citations or graph | Where Niyam differs |
|---|---|---|---|---|---|
| **OnFinance AI** (Bengaluru) | Compliance platform covering RBI, SEBI, IRDAI, IFSCA, MAS and Gulf regulators; names large Indian banks as customers; on-premises option | $4.2M pre-Series A (Sep 2025) | Quote only | Clause-level citations; no path claimed | Closest rival. Multi-hop retrieval, rule history and impact analysis must be the difference |
| **Reql** (India) | Regulatory research and obligation mapping across RBI, SEBI, IRDAI, IFSCA | Majority owned by CredAble (Nov 2026) | Quote only | Not found | Direct rival with a distribution channel |
| Zango (UK and India) | Horizon scanning and controls | $4.8M seed | $70k to 180k a year | Traceability to source | No Indian clients as of Jul 2025 |
| TeamLease RegTech | Compliance checklists and workflow | Subsidiary of TeamLease | INR tiers from about 1,000 a month | No citations | Not a question-answering tool |
| Lexplosion Komrisk | Compliance repository with an assistant | Not found | Quote only | Not claimed | Same |
| CUBE (UK) | Regulatory intelligence and change management; acquired Thomson Reuters Regulatory Intelligence | Private-equity backed | Quote only | Not claimed | India depth not stated |
| Regology (US) | Change management and research with citable answers | Acquired by Bloomberg Industry Group (Jun 2026, seen in a search result only) | $1,700 per user per month, three-year contract | Citations; no graph | US-centred |
| Corlytics with Clausematch | Regulatory intelligence and policy mapping for global banks | Acquired Clausematch Jul 2023 | Quote only | Taxonomy. Clausematch open-sourced an ADGM rulebook knowledge graph in 2023 | Its published description has no rule-to-rule citation edges and no multi-hop answers |
| Ascent (US) | Obligation register and horizon scanning | $19.3M Series B (2019) | Quote only | Register | No India coverage |
| Compliance.ai, now Archer | Maps rule changes to controls | Acquired Feb 2024 | Quote only | Not claimed | US banking |
| Norm Ai (US) | Compliance agents plus a law firm | $120M Series C (Jul 2026) | By outcome | Not claimed | Large US asset managers |
| Harvey | Legal and compliance agents | $550M round (Sep 2026) | Not public | Cites sources | Top-tier banks and law firms |
| MetricStream | Governance and risk suite that resells regulatory content | | Quote only | Citations | Possible channel partner, not only a rival |

Sources for the rows: each company's own site and pricing page where it has one (regology.com/pricing, onfinance.ai, zango.ai, cube.global, harvey.ai, metricstream.com), and press coverage for funding and acquisitions (inc42.com, entrepreneur.com, irishtimes.com, prnewswire.com, techcrunch.com). The Clausematch graph is described in arXiv 2302.01842.

Prices for CUBE, Thomson Reuters, Wolters Kluwer, Corlytics, FinregE and Norm Ai are not public.

## 7. Buying hurdles in India, and legal points

| Point | Fact | Source | Conf. |
|---|---|---|---|
| RBI IT Outsourcing Master Direction | Applies to banks, larger urban co-operative banks and upper- and middle-layer NBFCs for material IT outsourcing. Requires due diligence and audit rights for the firm and for RBI. Data stored "only in India as per extant regulatory requirements". Off-the-shelf licences with little customisation are excluded; cloud services are included. | rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=12486 (Apr 2023) | H |
| Responsibility for AI output | Regulated entities "remain responsible" for services that use generative AI, so buyers will pass that responsibility to vendors by contract. | RBI Id=13782 (Dec 2026) | H |
| RBI content | "may be reproduced accurately and without modification, subject to appropriate acknowledgement" | rbi.org.in/Scripts/Disclaimer.aspx | H |
| SEBI content | Reproduction needs permission by email first | sebi.gov.in/website-policy.html | H |
| FCA Handbook | Open Government Licence v3.0 | fca.org.uk/legal | H |
| PRA Rulebook | Commercial reuse needs a request to the Bank of England | bankofengland.co.uk/legal | H |
| ADGM | Website terms are reported to require written permission for copying into retrieval systems. The page could not be opened, so this is from search excerpts. | adgm.com/terms-and-conditions | L |
| Practice of law in India | The Supreme Court held that the practice of law "includes litigation as well as non litigation" (Bar Council of India v A.K. Balaji, 2018). No case was found on whether a tool sold to compliance teams falls under it. | | M |

Two consequences for this project:

- The benchmark corpus (ADGM) and the UK PRA corpus are used here for research and benchmarking. A commercial product on either needs permission first. The licence of the ObliQA datasets should be checked before any commercial use.
- The first Indian corpus should be RBI, whose terms allow accurate reproduction with acknowledgement. SEBI content needs permission before use.

### Programmes

| Programme | Facts | Source | Conf. |
|---|---|---|---|
| RBI Regulatory Sandbox | RegTech is eligible; minimum net worth Rs 10 lakh; no funding | rbi.org.in/Scripts/PublicationReportDetails.aspx?ID=1262 | H |
| IFSCA FinTech Incentive Scheme | Grants up to INR 1.5M to 5.0M by stage; needs IFSCA authorisation or sandbox entry. Whether it still runs was not verified | ifsca.gov.in | H |
| Karnataka ELEVATE NxT | Up to Rs 1 crore; winners must be based in Karnataka; deadline 21 Dec 2026 | elevate.startupkarnataka.in | H |

## 8. First customer and a 90-day plan

**First segment: middle-layer NBFCs in India (421 at March 2025).**

- RBI/2023-24/117 names them and asks for workflow-based compliance tools.
- Each must have a Chief Compliance Officer, so there is a named person who owns the problem.
- The closest rival names very large banks as customers. Whether it also sells to mid-size NBFCs is not known.

Compliance consultancies are a possible channel: a tool sold to a consultancy is not the NBFC's own IT outsourcing. That is our reading of the Master Direction, not a ruling.

| Weeks | Step | Why |
|---|---|---|
| 1 to 3 | Load the RBI master directions for NBFCs into the graph, unchanged and credited | RBI's terms allow it |
| 1 to 4 | Write 200 RBI questions that need a cross-reference to answer, and rerun graph against vector search on them | The benchmark result is on ADGM text and may not carry over |
| 2 to 6 | Interview 10 to 15 Chief Compliance Officers at middle-layer NBFCs; measure how long an impact assessment takes today | No neutral figure exists |
| 4 to 10 | Two or three paid pilots built around rule history and impact analysis | These are the features no rival page claims |
| 3 to 8 | Security pack: hosting in India, log retention, answers to the Outsourcing Direction's due-diligence clauses; start ISO 27001 | Section 7 |
| 6 to 12 | Test prices in the pilots | Public price points run from INR tiers to $70k to 180k a year |

## 9. Claims that could not be verified

Do not repeat these as fact.

- Any size for the Indian regulatory change management market.
- The total number of NBFCs.
- RBI's circular count for FY2025-26 and SEBI's for 2025.
- A neutral figure for how long a regulatory impact assessment takes, or for sales-cycle length.
- Prices and typical contract sizes for CUBE, Thomson Reuters, Wolters Kluwer, Corlytics, FinregE and Norm Ai.
- RBI's extensions of the compliance-tool deadline.
- The current terms of RBI Innovation Hub programmes and the Startup India Seed Fund.
- The wording of SEBI's AI consultation paper and of the FREE-AI committee's explainability recommendation.
- The ADGM website terms and the EUR-Lex commercial-reuse wording.
- Rules on unauthorised practice of law outside India.
- Any evidence of willingness to pay for this product. There are no customer conversations behind this document yet.
