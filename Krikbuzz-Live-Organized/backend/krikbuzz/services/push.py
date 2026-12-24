"""Optional real Web Push, separate from the live delivery path."""
import asyncio
import json
import importlib.util
from urllib.parse import urlsplit
from backend.krikbuzz.core import config
from backend.krikbuzz.storage.db import connect

def available():
    return bool(config.PUSH_PUBLIC_KEY and config.PUSH_PRIVATE_KEY and
                config.PUSH_SUBJECT and importlib.util.find_spec("pywebpush"))

def valid_subscription(data):
    try:
        endpoint=urlsplit(data["endpoint"])
        host=endpoint.hostname or ""
        # Limit outbound destinations to standard browser push gateways.
        allowed=(host in ("fcm.googleapis.com","updates.push.services.mozilla.com","web.push.apple.com")
                 or host.endswith(".notify.windows.com"))
        if endpoint.scheme!="https" or not allowed or endpoint.username or endpoint.password or endpoint.port not in (None,443) or endpoint.fragment:
            return False
        keys=data["keys"]
        import base64
        p=base64.urlsafe_b64decode(keys["p256dh"]+"="*(-len(keys["p256dh"])%4))
        a=base64.urlsafe_b64decode(keys["auth"]+"="*(-len(keys["auth"])%4))
        return len(p)==65 and p[0]==4 and len(a)==16
    except (KeyError,ValueError,TypeError,IndexError):
        return False

async def send_wicket(ball):
    if not available():return
    from pywebpush import webpush, WebPushException
    with connect() as conn:
        rows=[dict(r) for r in conn.execute("SELECT endpoint,payload FROM push_subscriptions")]
    data=json.dumps({"title":"Wicket! "+ball["state"]["team"],
        "body":ball["commentary"],"seq":ball["seq"],"url":"/"})
    slots=asyncio.Semaphore(5)
    async def deliver(row):
        async with slots:
            try:
                subscription=json.loads(row["payload"])
                if not valid_subscription(subscription):return
                await asyncio.to_thread(webpush,subscription_info=subscription,data=data,
                    vapid_private_key=config.PUSH_PRIVATE_KEY,vapid_claims={"sub":config.PUSH_SUBJECT},
                    ttl=30,timeout=4)
            except WebPushException as error:
                if error.response is not None and error.response.status_code in (404,410):
                    with connect() as conn:conn.execute("DELETE FROM push_subscriptions WHERE endpoint=?",(row["endpoint"],))
            except Exception:
                pass
    await asyncio.gather(*(deliver(row) for row in rows))
