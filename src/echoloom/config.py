from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "sqlite:///./work/echoloom.db"
    image_directory: Path = Path("work/portraits")
    llm_provider: str = "openai"
    llm_model: str = ""
    llm_api_key: SecretStr = SecretStr("")
    image_provider: str = "openai"
    image_model: str = ""
    # First portrait only: low is faster, medium balances quality/speed.
    # Set IMAGE_INITIAL_QUALITY=auto to retain provider defaults.
    image_initial_quality: Literal["auto", "low", "medium", "high"] = "medium"
    image_api_key: SecretStr = SecretStr("")
    max_profile_input_chars: int = Field(5000, ge=100, le=20000)
    max_chat_context_tokens: int = Field(12000, ge=2000, le=64000)
    max_output_tokens: int = Field(1500, ge=128, le=8000)
    max_image_bytes: int = Field(10 * 1024 * 1024, ge=1024, le=25 * 1024 * 1024)
    image_requests_per_hour: int = Field(6, ge=1, le=100)
    api_timeout_seconds: float = Field(90, ge=1, le=300)
    story_max_output_tokens: int = Field(3500, ge=1000, le=8000)
    story_max_context_tokens: int = Field(24000, ge=6000, le=64000)

    # Off by default for baseline comparison and existing deployments.
    rehearsal_consistency_enabled: bool = False
    rehearsal_quality_timeout_seconds: float = Field(150, ge=60, le=300)

    # Optional rehearsal experiment. No Mem0 import, files or API calls when off.
    memory_enabled: bool = False
    memory_directory: Path = Path("work/memory")
    memory_llm_model: str = "gpt-4.1-mini"
    memory_embedding_model: Literal["text-embedding-3-small"] = "text-embedding-3-small"
    memory_top_k: int = Field(5, ge=1, le=20)
    memory_context_bytes: int = Field(3000, ge=500, le=12000)
    memory_timeout_seconds: float = Field(15, ge=1, le=60)
    memory_index_batch_size: int = Field(4, ge=1, le=20)

    # Independent, off-by-default Character Chat memory experiment.
    chat_memory_enabled: bool = False
    chat_memory_directory: Path = Path("work/chat-memory")
    chat_memory_context_bytes: int = Field(2400, ge=300, le=12000)
    chat_memory_backfill_limit: int = Field(50, ge=0, le=2000)

    app_origin: str = "http://127.0.0.1:3000"
    google_client_id: str = ""
    google_client_secret: SecretStr = SecretStr("")
    google_redirect_uri: str = (
        "http://127.0.0.1:8000/api/integrations/google-calendar/callback"
    )
    calendar_key_file: Path = Path("work/secrets/calendar.key")
    calendar_encryption_key: SecretStr = SecretStr("")
    companion_worker_enabled: bool = False
    allow_additional_accounts: bool = False

    # Solana payments remain disabled until every network and signer setting
    # is supplied. The defaults below describe the proposed Devnet policy;
    # they do not identify a deployed program or mint.
    payments_enabled: bool = False
    payments_cluster: Literal["devnet"] = "devnet"
    payments_rpc_url: str = "https://api.devnet.solana.com"
    payments_expected_genesis_hash: str = "EtWTRABZaYq6iMfeYKouRu166VU2xqa1wcaWoxPkrZBG"
    payments_program_id: str = ""
    payments_mint: str = ""
    payments_mint_decimals: int = Field(6, ge=6, le=6)
    payments_token_program: str = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
    payments_treasury_wallet: str = ""
    payments_deployment_domain_hash: str = ""
    payments_quote_price_minor: int = Field(1_000_000, ge=3, le=2**64 - 1)
    payments_creator_a_percent: int = Field(45, ge=1, le=98)
    payments_creator_b_percent: int = Field(45, ge=1, le=98)
    payments_quote_ttl_seconds: int = Field(900, ge=60, le=900)
    payments_submit_grace_seconds: int = Field(1800, ge=0, le=7200)
    payments_finality: Literal["confirmed", "finalized"] = "finalized"
    payments_product_identifier: str = "scene_sentences_40_v1"
    payments_signer_key_version: str = "1"
    payments_signer_private_key: SecretStr = SecretStr("")
    payments_signer_key_path: Path | None = None
    payments_reconciliation_token: SecretStr = SecretStr("")
    payments_rpc_timeout_seconds: float = Field(8, ge=1, le=30)
