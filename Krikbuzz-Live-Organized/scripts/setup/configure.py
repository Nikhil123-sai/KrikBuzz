"""Create private local configuration in the correct project folder."""
from pathlib import Path
import getpass
import secrets
import os

root=Path(__file__).resolve().parents[2]
target=root/".env"
if target.exists():
    print("A local .env already exists. Edit it directly; it has not been overwritten.")
    raise SystemExit(0)
key=getpass.getpass("New Groq key (blank for deterministic demo): ").strip()
if key and (not key.startswith("gsk_") or any(c.isspace() for c in key)):
    raise SystemExit("Invalid key format. Nothing written.")
text=(root/".env.example").read_text()
text+="\nJWT_SECRET="+secrets.token_hex(32)+"\n"
if key:text+="AI_API_KEY="+key+"\n"
with open(target,"x",encoding="utf-8") as f:f.write(text)
try:os.chmod(target,0o600)
except OSError:pass
print("Private configuration saved in the actual project folder. Do not zip or commit it.")
