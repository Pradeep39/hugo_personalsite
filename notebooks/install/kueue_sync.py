"""JupyterHub managed service: keep one Kueue LocalQueue + ClusterQueue per hub user.

Runs inside the hub pod (started by JupyterHub), polls the hub's REST API and reconciles the
queues, so a user added from the admin panel or through sign-up gets their queues within
seconds, and a deleted user's queues are cleaned up. The hub's pre-spawn hook also calls
ensure() synchronously, so a server never starts before its queue exists.
"""
import asyncio
import json
import logging
import os

from tornado.httpclient import AsyncHTTPClient, HTTPRequest

import kueue_queues

logging.basicConfig(level=logging.INFO, format="[kueue-sync %(asctime)s] %(message)s")
log = logging.getLogger("kueue-sync")
INTERVAL = int(os.environ.get("KUEUE_SYNC_INTERVAL", "15"))


async def hub_usernames():
    base = os.environ["JUPYTERHUB_API_URL"].rstrip("/")
    headers = {"Authorization": f"token {os.environ['JUPYTERHUB_API_TOKEN']}",
               "Accept": "application/jupyterhub-pagination+json"}
    names, offset = [], 0
    while True:
        resp = await AsyncHTTPClient().fetch(HTTPRequest(f"{base}/users?limit=200&offset={offset}", headers=headers))
        page = json.loads(resp.body)
        items = page["items"] if isinstance(page, dict) else page
        names += [u["name"] for u in items]
        nxt = page.get("_pagination", {}).get("next") if isinstance(page, dict) else None
        if not nxt:
            return names
        offset = nxt["offset"]


async def main():
    log.info("started; reconciling every %ss", INTERVAL)
    while True:
        try:
            await kueue_queues.reconcile(await hub_usernames())
        except Exception:  # keep running; the next round retries
            log.exception("reconcile failed")
        await asyncio.sleep(INTERVAL)


if __name__ == "__main__":
    asyncio.run(main())
