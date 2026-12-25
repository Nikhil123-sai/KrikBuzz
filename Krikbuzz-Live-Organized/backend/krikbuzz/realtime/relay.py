"""Durable transactional outbox -> each instance's socket hub.

Redis pub/sub is only a low-latency wake-up signal. Polling the durable outbox
recovers lost broker messages as well as commits made by other instances.
All cloud instances share PostgreSQL; local instances share a SQLite volume.
"""
import asyncio
import logging
from backend.krikbuzz.core import config
from backend.krikbuzz.storage import store
from backend.krikbuzz.storage.db import connect

log=logging.getLogger("krikbuzz.relay")

class Relay:
    def __init__(self, hub):
        self.hub=hub
        self.wake=asyncio.Event()
        self.cursor=0
        self.redis=None
        self.tasks=[]

    async def start(self):
        with connect() as conn:
            self.cursor=store.event_cursor(conn)
        self.tasks=[asyncio.create_task(self.dispatch())]
        if config.REDIS_URL:
            try:
                from redis.asyncio import Redis
                self.redis=Redis.from_url(config.REDIS_URL,socket_connect_timeout=1,socket_timeout=2)
                self.tasks.append(asyncio.create_task(self.listen()))
            except ImportError:
                log.warning("Redis extras unavailable; durable polling remains active.")

    async def close(self):
        for task in self.tasks:task.cancel()
        await asyncio.gather(*self.tasks,return_exceptions=True)
        if self.redis:
            await self.redis.aclose()

    def signal(self):
        self.wake.set()
        if self.redis:
            async def notify():
                try: await self.redis.publish("krikbuzz.events","new")
                except Exception: pass  # durable polling handles outages
            job=asyncio.create_task(notify())
            job.add_done_callback(lambda task: task.exception() if not task.cancelled() else None)

    async def listen(self):
        while True:
            try:
                async with self.redis.pubsub() as pubsub:
                    await pubsub.subscribe("krikbuzz.events")
                    async for message in pubsub.listen():
                        if message["type"]=="message":self.wake.set()
            except asyncio.CancelledError:
                raise
            except Exception:
                await asyncio.sleep(1)

    async def dispatch(self):
        while True:
            try:
                self.wake.clear()
                if config.ON_DEMAND and not self.hub.clients:
                    await asyncio.sleep(config.POLL_INTERVAL)
                    continue
                async with self.hub.lock:
                    rows=await asyncio.to_thread(store.events_after,self.cursor)
                    if rows and rows[0][0] > self.cursor + 1:
                        # A suspended process fell outside the relay window.
                        # Force replay from each client's durable sequence.
                        for queue in tuple(self.hub.clients):
                            self.hub.unsubscribe(queue)
                            while not queue.empty():
                                queue.get_nowait()
                            queue.put_nowait(None)
                    for cursor,event in rows:
                        self.hub.publish((cursor,event))
                        self.cursor=cursor
                if len(rows)==500:continue
                try:await asyncio.wait_for(self.wake.wait(),config.POLL_INTERVAL)
                except asyncio.TimeoutError:pass
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("Outbox read failed; will retry")
                await asyncio.sleep(.15)
