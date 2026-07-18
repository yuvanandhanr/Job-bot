import os
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables from a .env file if it exists
load_dotenv()

# Base directory
BASE_DIR = Path(__file__).resolve().parent

# API Configurations
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_API_BASE = os.getenv("OPENAI_API_BASE", "https://api.openai.com/v1")
MODEL_NAME = os.getenv("MODEL_NAME", "gpt-4o-mini")

# Proxy Configurations (optional for IP rotation)
PROXY_HOST = os.getenv("PROXY_HOST")
PROXY_PORT = os.getenv("PROXY_PORT")
PROXY_USERNAME = os.getenv("PROXY_USERNAME")
PROXY_PASSWORD = os.getenv("PROXY_PASSWORD")

# Playwright & Scraping Configurations
HEADLESS = os.getenv("HEADLESS", "true").lower() in ("true", "1", "yes")
PLAYWRIGHT_TIMEOUT = int(os.getenv("PLAYWRIGHT_TIMEOUT", "30000"))

# Path to the source of truth json database
CANDIDATE_DATA_PATH = os.getenv("CANDIDATE_DATA_PATH", str(BASE_DIR / "source_of_truth.json"))

# CAPTCHA Autoresolver Configurations (e.g. 2Captcha API)
CAPTCHA_SOLVER_SERVICE = os.getenv("CAPTCHA_SOLVER_SERVICE", "2captcha")
CAPTCHA_SOLVER_API_KEY = os.getenv("CAPTCHA_SOLVER_API_KEY", "")

def get_proxy_settings():
    """
    Returns Playwright-compatible proxy settings dictionary if PROXY_HOST is set.
    """
    if not PROXY_HOST:
        return None
    
    proxy = {
        "server": f"http://{PROXY_HOST}:{PROXY_PORT}" if PROXY_PORT else f"http://{PROXY_HOST}"
    }
    if PROXY_USERNAME and PROXY_PASSWORD:
        proxy["username"] = PROXY_USERNAME
        proxy["password"] = PROXY_PASSWORD
    return proxy
