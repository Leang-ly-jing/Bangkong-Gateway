from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    bakong_base_url: str = "https://api-bakong.nbc.gov.kh"
    bakong_token: str
    bakong_email: str
    bakong_account_id: str
    merchant_name: str
    merchant_city: str = "Phnom Penh"
    khqr_ttl_seconds: int = 300
    qr_dir: str = "qr_images"
    stripe_secret_key: str = ""
    stripe_publishable_key: str = ""
    stripe_webhook_secret: str = ""

    order_service_url: str = "http://localhost:9191"
    internal_secret: str = ""

    jwks_url: str = "http://localhost:9000/oauth2/jwks"
    jwt_issuer: str = "http://localhost:9000"

    frontend_url: str = "http://localhost:3000"
    cors_origins: str = "http://localhost:3000,http://localhost:8000"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()
