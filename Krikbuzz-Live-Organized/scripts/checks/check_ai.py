"""Make one harmless LLM health request using the new, private local .env."""
import asyncio
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from backend.krikbuzz.services import ai
from backend.krikbuzz.core import config

async def check():
    if not config.AI_API_KEY:
        print("No private AI_API_KEY configured. Run configure.cmd or edit .env.")
        return 1
    response=await ai.choose("Provider health check. Reply only with ok.",{"check":"cricket"},["ok"])
    if response=="ok":
        print("PASS: configured provider accepted a real request and the output validated.")
        return 0
    print("FAIL: provider returned no valid response. Check model access, key, quota and connectivity.")
    return 1

raise SystemExit(asyncio.run(check()))
