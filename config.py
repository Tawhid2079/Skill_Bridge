import os

class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "change-this-secret-key")
    # MySQL by default. For a quick test without MySQL set DATABASE_URL=sqlite:///skillbridge.db
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL", "mysql+pymysql://root:@localhost/skillbridge?charset=utf8mb4")
    SESSION_PERMANENT = False          # cookie dies when the browser closes
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    IDLE_MINUTES = int(os.environ.get("IDLE_MINUTES", 30))   # auto logout when inactive
    ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "")           # set your own admin email
