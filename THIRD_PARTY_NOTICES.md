# Third-party notices

Niyam is licensed under Apache-2.0 (see [LICENSE](LICENSE)). The web app build bundles the fonts and code below. Python and npm dependencies are installed from their registries and keep their own licenses; the main ones are listed in the README's tech stack.

## Fonts

Bundled into `web/dist` through Fontsource packages.

| Font | Package | License |
| --- | --- | --- |
| Schibsted Grotesk | `@fontsource-variable/schibsted-grotesk` | SIL Open Font License 1.1 |
| Source Serif 4 | `@fontsource-variable/source-serif-4` | SIL Open Font License 1.1 |
| Tiro Devanagari Hindi | `@fontsource/tiro-devanagari-hindi` | SIL Open Font License 1.1 |

The full license text is in each package's `LICENSE` file under `web/node_modules` after `pnpm install`.

## Icons and code

| Component | Package | License |
| --- | --- | --- |
| Lucide icons | `lucide-react` | ISC |
| React, React Router, Base UI, shadcn/ui components, Tailwind CSS, Recharts, Motion, NumberFlow, cmdk, Sonner | npm packages in `web/package.json` | MIT |

## Data

The ADGM regulations and the ObliQA-XRef, ObliQA and ObliQA-MP benchmarks belong to their owners. They are downloaded at pinned revisions from the benchmark's own hosting by `niyam data download` and are not redistributed in this repository. Files generated from them for the web app (`web/src/data/`, `web/public/data/graph.json`) hold passage identifiers, the graph structure, benchmark scores, and the questions and quoted passages of six recorded example answers.

## Services

HydraDB runs from the `ghcr.io/hydra-db/hydradb` image under the Elastic License 2.0. It is not part of this repository's source.
