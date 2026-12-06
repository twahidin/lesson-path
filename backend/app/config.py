from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PRODUCT_NAME = "Lesson Path"  # a working name; renaming is one edit here and one in the frontend


class Settings(BaseSettings):
    """Every setting is read from a `TLP_`-prefixed environment variable (or `.env`)."""

    model_config = SettingsConfigDict(env_prefix="TLP_", env_file=".env", extra="ignore")

    database_path: str = "./tlp.sqlite"
    files_dir: str = "./files"
    allowed_origins: str = "http://localhost:5173"
    # the largest request body any route accepts (an upload is at most 50 MB, plus overhead)
    max_body_mb: int = Field(default=51, ge=1)
    # The admin account, created or brought up to date at every start-up; an empty password
    # means no admin is seeded (and the server warns once).
    admin_username: str = "admin"
    admin_password: str = ""
    # Slide conversion (LibreOffice, then poppler's pdftoppm): at most this many at once, each
    # killed after this many seconds.
    convert_max_concurrent: int = Field(default=2, ge=1)
    convert_timeout_seconds: int = Field(default=180, ge=10)
    soffice_path: str = "soffice"
    pdftoppm_path: str = "pdftoppm"
    # test and demo only: a converter that makes plain placeholder slides, no LibreOffice needed
    fake_converter: bool = False


settings = Settings()
