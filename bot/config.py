import os
from dotenv import load_dotenv

load_dotenv()

# ==================== Core ====================

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
SERVER_URL = os.getenv("SERVER_URL", "http://localhost:8080")
API_KEY = os.getenv("API_KEY", "")  # برای X-API-Key header
CHANNEL_ID = os.getenv("CHANNEL_ID", "")  # اختیاری

# ==================== Validation ====================

def validate():
    errors = []
    if not BOT_TOKEN:
        errors.append("❌ BOT_TOKEN is required")
    if ADMIN_ID == 0:
        errors.append("❌ ADMIN_ID is required (should be a number)")
    if not SERVER_URL:
        errors.append("❌ SERVER_URL is required")
    if errors:
        raise SystemExit("\n".join(errors))

# ==================== Timeouts ====================

TIMEOUT_DEFAULT = 30
TIMEOUT_UPLOAD = 120
TIMEOUT_BUILD = 180
TIMEOUT_DOWNLOAD = 60
TIMEOUT_BUILD_INSTALL = 300
