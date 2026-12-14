"""Build and inspect retrieval indexes."""

import typer

from niyam.config import get_settings
from niyam.data import load_corpus
from niyam.retrieve.registry import build_retriever

app = typer.Typer(help="Build and search the passage index.", no_args_is_help=True)


@app.command()
def build():
    """Embed the corpus or reuse the cached passage matrix."""
    settings = get_settings()
    passages = load_corpus(settings.corpus_dir)
    typer.echo(f"Indexing {len(passages)} passages with {settings.embed_model}")
    build_retriever("vector", passages)
    typer.echo(f"Vector index ready in {settings.cache_dir}")


@app.command()
def search(
    question: str,
    retriever: str = "vector",
    k: int = typer.Option(10, "-k", "--top-k", min=1),
):
    """Show the highest ranking passages for a question."""
    passages = load_corpus(get_settings().corpus_dir)
    result = build_retriever(retriever, passages).retrieve(question, k)
    for hit in result.passages:
        typer.echo(f"{hit.rank}. {hit.passage.pid} ({hit.score:.5f}, {hit.origin})")
        typer.echo(hit.passage.text)
