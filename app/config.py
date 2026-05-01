from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://freight_user:freight_pass@localhost:5432/freight_db"
    sync_database_url: str = "postgresql+psycopg://freight_user:freight_pass@localhost:5432/freight_db"
    checkpointer_setup_timeout_seconds: int = 120
    openai_api_key: str = ""
    load_seed_data: bool = True
    log_level: str = "INFO"
    seed_data_path: str = "seed_data_logistics.json"


settings = Settings()
