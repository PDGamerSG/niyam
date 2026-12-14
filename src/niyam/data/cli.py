from __future__ import annotations

import typer
from rich import print

from niyam.config import get_settings
from niyam.data.download import download_corpus
from niyam.data.loaders import load_corpus, load_items

app = typer.Typer(help="Benchmark data.", no_args_is_help=True)


@app.command()
def download(corpus: str = typer.Option(None, help="Corpus name. Default: NIYAM_CORPUS.")):
    """Download the pinned ObliQA-XRef files and check their hashes."""
    settings = get_settings()
    name = corpus or settings.corpus
    for path in download_corpus(name, settings.data_dir):
        print(f"ok  {path}")


@app.command()
def stats(corpus: str = typer.Option(None)):
    """Print the size of the corpus and of each split."""
    settings = get_settings()
    corpus_dir = settings.data_dir / (corpus or settings.corpus)
    passages = load_corpus(corpus_dir)
    print(f"passages   {len(passages)}")
    print(f"documents  {len({p.document_id for p in passages})}")
    for split in ("train", "dev", "test"):
        print(f"{split:<10} {len(load_items(corpus_dir, split))}")
