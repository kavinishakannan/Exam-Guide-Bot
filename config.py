import os

from dotenv import load_dotenv

load_dotenv()


class Config:
    """Base configuration for Exam Guide Bot."""

    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-key-change-me")

    DB_HOST = os.getenv("DB_HOST", "localhost")
    DB_USER = os.getenv("DB_USER", "root")
    DB_PASSWORD = os.getenv("DB_PASSWORD", "")
    DB_NAME = os.getenv("DB_NAME", "exam_guide_bot")

    # Admin secret code required for admin registration
    ADMIN_SECRET_CODE = os.getenv("ADMIN_SECRET_CODE", "ADMIN123")
    GEMINI_API_KEY = os.getenv(
        "GEMINI_API_KEY",
        "AIzaSyBwzZf7cqdxFOwhsXpU20VKlPg5pUmcHpk",
    )


config = Config()


