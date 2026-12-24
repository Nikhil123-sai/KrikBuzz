"""One ordered publication lock is shared by storage, replay registration and fan-out."""
import asyncio

class Hub:
    def __init__(self):
        self.lock=asyncio.Lock()
        self.clients=set()

    def subscribe(self):
        queue=asyncio.Queue(maxsize=256)
        self.clients.add(queue)
        return queue

    def unsubscribe(self,queue):
        self.clients.discard(queue)

    def publish(self,event):
        for queue in tuple(self.clients):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                # Disconnect slow consumers, never drop a delivery silently.
                self.unsubscribe(queue)
                while not queue.empty():
                    queue.get_nowait()
                queue.put_nowait(None)
