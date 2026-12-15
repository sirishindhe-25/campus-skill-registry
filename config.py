import os
from dotenv import load_dotenv

load_dotenv()
BASE_DIR = os.path.abspath(os.path.dirname(__file__))


class Config:
    # ---- College branding ----
    COLLEGE_NAME = "A P S COLLEGE OF ENGINEERING"
    COLLEGE_ADDRESS = "Anantha Gnana Gangothri, Somanahalli, Kanakapura Road, Bangalore-82"

    # ---- Core ----
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-change-this-secret")
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL", "sqlite:///campus_skill_registry.db")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"

    # ---- Certificate uploads (stored outside /static so they are not public) ----
    UPLOAD_FOLDER = os.getenv("UPLOAD_FOLDER") or os.path.join(BASE_DIR, "instance", "uploads", "certificates")
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # 5 MB per upload

    # ---- Professor sign-up protection ----
    # Professors must enter this code to create an account. Leave empty to disable
    # self-registration (then use:  flask --app app create-professor)
    PROFESSOR_ACCESS_CODE = os.getenv("PROFESSOR_ACCESS_CODE", "")

    # ---- Forgot-password e-mail (SMTP) ----
    MAIL_SERVER = os.getenv("MAIL_SERVER", "")
    MAIL_PORT = int(os.getenv("MAIL_PORT", "587"))
    MAIL_USE_TLS = os.getenv("MAIL_USE_TLS", "true").lower() == "true"
    MAIL_USERNAME = os.getenv("MAIL_USERNAME", "")
    MAIL_PASSWORD = os.getenv("MAIL_PASSWORD", "")
    MAIL_FROM = os.getenv("MAIL_FROM", "") or os.getenv("MAIL_USERNAME", "")
    RESET_TOKEN_MAX_AGE = int(os.getenv("RESET_TOKEN_MAX_AGE", "1800"))  # seconds (30 min)
