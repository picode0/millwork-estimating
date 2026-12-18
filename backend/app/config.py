from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """App settings, read from environment variables or a .env file."""

    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    database_url: str = "postgresql+psycopg://millwork:millwork@localhost:5432/millwork"
    redis_url: str = "redis://localhost:6379/0"
    s3_endpoint: str = "http://localhost:9000"
    s3_access_key: str = "millwork"
    s3_secret_key: str = "millwork-secret"
    s3_bucket: str = "millwork-files"
    anthropic_api_key: str = ""
    # Local folder for uploaded drawings until S3/MinIO is wired in. Never commit it.
    storage_dir: str = "../data/files"
    # Printed at the top of bid documents.
    company_name: str = "Rich Asset Projects Inc."


settings = Settings()
