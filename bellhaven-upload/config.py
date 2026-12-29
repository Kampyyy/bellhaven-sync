"""Settings. The token lives in token.txt, which git ignores."""
import os
from pathlib import Path

ROOT = Path(__file__).parent
BASE = os.environ.get("BELLHAVEN_BASE", "https://analyst-assessment-production.up.railway.app").rstrip("/")
DB_PATH = Path(os.environ.get("BELLHAVEN_DB", ROOT / "data" / "state.db"))
TOKEN_FILE = ROOT / "token.txt"
OPERATOR = "Bellhaven Senior Living"


def get_token():
    token = os.environ.get("CRM_TOKEN", "").strip()
    if not token and TOKEN_FILE.exists():
        token = TOKEN_FILE.read_text(encoding="utf-8").strip()
    if not token:
        token = input("Paste your CRM API token, then press Enter: ").strip()
        if not token:
            raise SystemExit("No token given.")
        TOKEN_FILE.write_text(token, encoding="utf-8")
        print("Saved to token.txt (never upload that file).")
    return token
