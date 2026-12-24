# MediFlow PWA and deployment guide

## What is included

MediFlow is now a responsive web application with an installable Progressive Web App (PWA) shell. It uses the same Python backend and SQLite database for desktop and mobile. It is not a separate native Android/iOS app.

PWA files:
- `frontend/manifest.webmanifest` — app name, icons, colors and standalone display mode.
- `frontend/sw.js` — service worker for the application shell and offline fallback.
- `frontend/offline.html` — offline message.
- `frontend/icons/` — 192px, 512px and maskable app icons.

The service worker deliberately does **not** cache `/api/` responses, authentication, appointment data, patient information or notifications. Offline mode only makes the application shell available; booking, queue, login and all database actions still require a live connection. Push notifications are not configured.

## Run on Windows

1. Install Python 3.10 or newer.
2. Extract the ZIP and open the `MediFlow` folder in PowerShell or VS Code.
3. Run `python app.py`.
4. Open `http://127.0.0.1:8000`.
5. In Chrome or Edge, use the install icon in the address bar or the **Install app** button when the browser offers it.

PWA installation and service workers require HTTPS on public websites. `localhost` and `127.0.0.1` are treated as secure development origins.

## Free public hosting: important compatibility note

The bundled server uses Python's standard-library `http.server`; it is suitable for local demonstration. It is **not** a production-grade public server and it is not a WSGI callable. PythonAnywhere's standard WSGI setup cannot run this `app.py` unchanged. Do not upload this server to a public host without adapting the server interface and reviewing security.

For a public deployment, the recommended next production step is to adapt the HTTP handler to a WSGI/ASGI server, replace process-local sessions with durable server-side sessions, configure a persistent database (preferably managed PostgreSQL), enable HTTPS, set secure cookies, add rate limiting, backups and audit logging, and run the tests. Free hosting plans may sleep, limit usage, or use ephemeral storage; confirm current plan limits before choosing one.

## Install on Android

1. Open the HTTPS MediFlow website in Chrome.
2. Tap **Install app** or use the browser menu → **Install app** / **Add to Home screen**.
3. Confirm installation. MediFlow appears in the app launcher.

## Install on iPhone/iPad

1. Open the HTTPS MediFlow website in Safari.
2. Tap Share.
3. Choose **Add to Home Screen** and confirm.

## Updating the PWA

When the app shell changes, increment `CACHE_NAME` in `frontend/sw.js` (for example `mediflow-shell-v2`). The new service worker installs a new cache and removes the old one during activation.

## Testing

From the project root run:

```powershell
python -m unittest discover -s tests -v
```

Then inspect Chrome DevTools → Application → Manifest and Service Workers. Confirm the manifest is valid and the service worker is activated. Test offline mode only for the shell; API actions should fail safely while offline.

## Security boundary

This project is a portfolio demonstration using synthetic data, not a certified hospital information system. Do not store real patient records or expose the seeded demo accounts on the public internet. A production launch requires professional security, privacy, reliability and healthcare compliance review.
