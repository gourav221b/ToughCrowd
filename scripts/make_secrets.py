"""Write .env from .env.example with fresh random values. Uses only Python itself."""
import base64
import os
import re
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
text = (ROOT / ".env.example").read_text(encoding="utf-8")
values = {"MASTER_KEY": base64.urlsafe_b64encode(os.urandom(32)).decode(), "POSTGRES_PASSWORD": secrets.token_urlsafe(24)}
for name, value in values.items():
    text = re.sub(rf"^{name}=$", f"{name}={value}", text, flags=re.M)
descriptor = os.open(ROOT / ".env", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(descriptor, "w", encoding="utf-8") as file:
    file.write(text)
print("Created .env. Keep it private. Add a GROQ_API_KEY to it if you have one.")
