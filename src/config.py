import os
from pathlib import Path
import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

with open(ROOT / "config.yaml") as f:
    CFG = yaml.safe_load(f)

LB     = CFG["leaderboard"]
SIG    = CFG["signal"]
PLAY   = CFG["playbook"]
EXEC   = CFG["execution"]
ALERT  = CFG["alerts"]

POLY_FUNDER          = os.environ["POLY_FUNDER"]
POLY_SIGNER_ADDRESS  = os.environ["POLY_SIGNER_ADDRESS"]
POLY_PRIVATE_KEY     = os.environ["POLY_PRIVATE_KEY"]
POLY_RELAYER_API_KEY = os.environ.get("POLY_RELAYER_API_KEY", "")
TG_BOT_TOKEN         = os.environ["TG_BOT_TOKEN"]
TG_CHAT_ID           = int(os.environ["TG_CHAT_ID"])
AUTO_TRADE           = os.environ.get("AUTO_TRADE", "false").lower() == "true"

DATA = ROOT / "data"
LOGS = ROOT / "logs"
DATA.mkdir(exist_ok=True)
LOGS.mkdir(exist_ok=True)
