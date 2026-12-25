"""Paikallinen web-käyttöliittymä.

Kuori on ohut: se tuntee moduulit, työjonon ja tiedostoselaimen. Kaikki
muu on moduulien omissa reitittimissä, jotka liitetään ``/api/<avain>``
-polkuun. Selainpuoli tekee saman: ``app.js`` on kuori ja ``mod_*.js``
rekisteröi paneelin.
"""

from __future__ import annotations

import os

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from speechmix import localweb

from .. import __version__, pick
from ..binaries import has_binary
from ..jobs import RUNNER
from ..modules import MODULES, to_list
from ..paths import get_resource_path

STATIC_DIR = get_resource_path("server/static")


def create_app(start_dir: str = "", session: str = "",
               host: str = "127.0.0.1") -> FastAPI:
    app = FastAPI(title="Podcast Magic", docs_url=None, redoc_url=None)

    @app.middleware("http")
    async def only_own_page(request, call_next):
        """Vain oma sivu ja paikalliset asiakkaat: rajapinta koskee levyyn."""
        if localweb.refused(request.method, request.url.path, request.headers, host):
            return JSONResponse({"detail": "Forbidden"}, status_code=403,
                                headers=localweb.RESPONSE_HEADERS)
        response = await call_next(request)
        response.headers.update(localweb.RESPONSE_HEADERS)
        return response

    @app.get("/")
    def index():
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/api/state")
    def state():
        job = RUNNER.current()
        return {
            "version": __version__,
            "modules": to_list(),
            "ffmpeg": has_binary("ffmpeg"),
            # Selain avautuu sinne missä työ on: annetun istunnon kansioon,
            # ei siihen hakemistoon josta komento sattui lähtemään.
            "startDir": (os.path.dirname(session) if session else start_dir) or os.getcwd(),
            "session": session,
            "job": job.snapshot() if job else None,
        }

    @app.get("/api/job")
    def job_state():
        job = RUNNER.current()
        return job.snapshot() if job else JSONResponse({"running": False, "id": 0})

    @app.post("/api/job/cancel")
    def job_cancel():
        return {"cancelled": RUNNER.cancel()}

    @app.get("/api/browse")
    def browse(dir: str = ""):
        return pick.browse(dir or start_dir or os.getcwd())

    @app.get("/api/exists")
    def exists(path: str = ""):
        """Onko polku olemassa. Käytetään kun polku kirjoitetaan käsin."""
        target = os.path.abspath(os.path.expanduser(path))
        return {"path": target, "file": os.path.isfile(target), "dir": os.path.isdir(target)}

    @app.post("/api/reveal")
    def reveal(body: dict):
        """Näyttää tuloksen Finderissa.

        Viennin jälkeen seuraava käyttäjä on aina Hindenburg, ja polun
        etsiminen käsin on se kohta jossa työ katkeaa.
        """
        import subprocess
        import sys

        path = str(body.get("path") or "")
        if not path or "\0" in path:
            raise HTTPException(404, "Tiedostoa ei löydy.")
        # Käyttöliittymä näyttää vain työn tuloksen. Muu polku ei ole sovelluksen
        # oma pyyntö, vaan mitä tahansa paikalliselle portille kirjoitettua.
        known = RUNNER.written_path(path)
        if not known:
            raise HTTPException(403, "Polku ei ole sallittu.")
        path = known
        if not os.path.exists(path):
            raise HTTPException(404, "Tiedostoa ei löydy.")
        if sys.platform == "darwin":
            subprocess.run(["open", "-R", path], check=False)
        elif sys.platform.startswith("win"):
            subprocess.run(["explorer", "/select,", path], check=False)
        else:
            subprocess.run(["xdg-open", os.path.dirname(path)], check=False)
        return {"ok": True}

    for module in MODULES:
        app.include_router(module.router, prefix=f"/api/{module.key}")

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    return app
