"""A correct device that lets go early and listens again late, but before the 112 ms are over for which TASK.md says that a computer hangs."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import reference
from reference import MS


class Reference(reference.Reference):
    HANG = 90.1 * MS

    async def receive(self):
        if self.hung:
            await self.c.until(self.last + 111.5 * MS)
            for name in ("TIP", "RING", "TIP"):
                await self.c.wait_level(name, 1)
            self.hung = False
        return await super().receive()

    hung = False

    async def wait(self, name, level):
        try:
            await super().wait(name, level)
        except reference.Hang:
            self.hung = True
            raise
