"""Generate a private VAPID key locally; never archive it."""
from pathlib import Path
import base64
import getpass
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import serialization

root=Path(__file__).resolve().parents[2]
data=root/"data"
data.mkdir(exist_ok=True)
p=data/"vapid.pem"
if p.exists():
    raise SystemExit("Existing key preserved; remove it manually only if you want to invalidate prior subscriptions.")
private=ec.generate_private_key(ec.SECP256R1())
with p.open("xb") as f:
    f.write(private.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
try:p.chmod(0o600)
except OSError:pass
public=base64.urlsafe_b64encode(private.public_key().public_bytes(
    serialization.Encoding.X962,serialization.PublicFormat.UncompressedPoint)).decode().rstrip("=")
print("Add these lines to the PRIVATE .env file:")
print("PUSH_PUBLIC_KEY="+public)
print("PUSH_PRIVATE_KEY="+p.as_posix())
print("PUSH_SUBJECT=mailto:your-email@example.com")
