"""Runtime settings, read from the environment and an optional .env file."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Paths
    data_dir: Path = Field(default=Path("data"), alias="NIYAM_DATA_DIR")
    cache_dir: Path = Field(default=Path(".cache"), alias="NIYAM_CACHE_DIR")
    results_dir: Path = Field(default=Path("results"), alias="NIYAM_RESULTS_DIR")

    # Benchmark
    corpus: str = Field(default="adgm", alias="NIYAM_CORPUS")
    top_k: int = Field(default=10, alias="NIYAM_TOP_K")

    # HydraDB
    hydradb_uri: str = Field(default="bolt://127.0.0.1:7687", alias="NIYAM_HYDRADB_URI")
    hydradb_user: str = Field(default="neo4j", alias="NIYAM_HYDRADB_USER")
    hydradb_token: str = Field(
        default="local-development-token-32-bytes", alias="NIYAM_HYDRADB_TOKEN"
    )

    # LLM. The same answer model serves every pipeline that is compared.
    anthropic_api_key: str | None = Field(default=None, alias="ANTHROPIC_API_KEY")
    anthropic_base_url: str | None = Field(default=None, alias="ANTHROPIC_BASE_URL")
    answer_model: str = Field(default="claude-haiku-5-5", alias="NIYAM_ANSWER_MODEL")
    judge_model: str = Field(default="claude-sonnet-5-5", alias="NIYAM_JUDGE_MODEL")
    llm_concurrency: int = Field(default=4, alias="NIYAM_LLM_CONCURRENCY")

    # Vector RAG baseline
    embed_model: str = Field(default="BAAI/bge-base-en-v1.5", alias="NIYAM_EMBED_MODEL")

    # Indian-language questions and answers
    sarvam_api_key: str | None = Field(default=None, alias="SARVAM_API_KEY")

    @property
    def corpus_dir(self) -> Path:
        return self.data_dir / self.corpus


@lru_cache
def get_settings() -> Settings:
    return Settings()
