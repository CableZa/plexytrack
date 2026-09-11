FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Cap every plexapi HTTP call (PlexServer and MyPlexAccount) at 15s so a slow or
# unreachable Plex server can't pin a request/worker thread for the full 30s
# default per call. plexapi reads this at import (config key plexapi.timeout).
ENV PLEXAPI_PLEXAPI_TIMEOUT=15

# Serve with the waitress production WSGI server (not the Werkzeug dev server)
# so the app is safe to expose behind a reverse proxy. wsgi.py runs the same
# startup initialization as `python app.py`.
CMD ["waitress-serve", "--host=0.0.0.0", "--port=5030", "--threads=16", "wsgi:app"]

