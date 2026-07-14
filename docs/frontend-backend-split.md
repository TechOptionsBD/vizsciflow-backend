# VizSciFlow Frontend / Backend Split

VizSciFlow was a single Flask container (`vizsciflowweb`) that rendered HTML **and**
served the data API, DSL engine, and Celery jobs. It is now split into two
**separate repositories**, each with its **own Docker image**:

| Repo | Image | Size | Role |
|------|-------|------|------|
| `~/projects/vizsciflow-backend` | `vizsciflow-backend:latest` | ~6.4 GB | API + auth + DSL + DB + Celery |
| `~/projects/vizsciflow-frontend` | `vizsciflow-frontend:latest` (python:3.10-slim) | ~240 MB | presentation: templates, static, proxy |

They run as independent compose stacks on the shared external
`vizsciflownetwork`; the frontend reaches the backend at
`http://vizsciflow-backend:5000`. Bring the **backend** stack up first (it owns
the db/redis/celery and the network host). Both `.env` files must carry the
**same `SECRET_KEY`** so the shared session cookie validates on both.

## Topology

```
                       browser
                          │  :5000
                          ▼
              ┌───────────────────────────┐
              │     vizsciflow-frontend    │  (public)
              │  Flask · Gunicorn          │
              │  • owns templates/ static/ │
              │  • renders the biowl shell │
              │  • resolves current_user   │
              │    via backend /api/whoami │
              │  • reverse-proxies all     │
              │    data + /auth/* + DB-page│
              │    requests to the backend │
              └───────────┬───────────────┘
                          │  http://vizsciflow-backend:5000  (internal network)
                          ▼
              ┌───────────────────────────┐
              │     vizsciflow-backend     │  (internal; :5001 published for debug)
              │  Flask · Gunicorn          │
              │  API + auth service:        │
              │  • JSON/AJAX data endpoints │
              │  • auth (session issue)     │
              │  • auth/profile page render │
              │  • DSL engine, DB access    │
              │  • does NOT serve app UI    │
              └───┬───────────┬───────────┘
                  │           │
          vizsciflowdb   vizsciflowredis ── vizsciflowcelery
```

## How the boundary works

* **The main UI is a thin shell.** `/` and `/biowl` render `biowl.html`, which
  hydrates itself through same-origin AJAX. The frontend renders that shell and
  serves `/static`; it needs no database access.
* **Everything dynamic is proxied.** All ~100 JSON/AJAX endpoints, `/auth/*`, and
  the secondary DB-backed pages (profile, followers, moderate, posts) are
  reverse-proxied to `vizsciflow-backend`. Because the browser only ever talks to
  the frontend origin and the JS uses relative paths, **no JavaScript or CORS
  changes were needed**.
* **Auth is shared, not rewritten.** Both services load the same `SECRET_KEY` from
  `.env`, so the flask-login session cookie is valid on both. On login the
  frontend proxies `/auth/login` to the backend, which authenticates and sets the
  session cookie; the frontend relays it to the browser. The frontend resolves
  `current_user` for template rendering by calling the backend's
  session-authenticated `GET /api/whoami` (added in `app/main/views.py`).

## Key files

| File | Repo | Role |
|------|------|------|
| `frontend_app.py` | frontend | The presentation service (shell render, static, BFF proxy, whoami-backed `user_loader`). |
| `templates/`, `static/` | frontend | The frontend's own copy of the UI assets, baked into its image. |
| `Dockerfile`, `requirements.txt` | frontend | Lean `python:3.10-slim` image with only Flask + Bootstrap/login/moment/pagedown + requests + gunicorn. |
| `src/app/main/views.py` → `whoami()` | backend | Session-authenticated identity endpoint the frontend calls. |
| `docker-compose.yml` | each | Backend repo: `vizsciflow-backend` (:5001 debug) + db/redis/celery. Frontend repo: `vizsciflow-frontend` (:5000 public) only. |

The frontend image is fully self-contained: it ships its own `templates/` and
`static/` and contains **no** backend source, DB, or DSL code (verified: `import
app` fails inside the frontend container).

## Running

```bash
docker compose up -d            # brings up frontend, backend, db, redis, celery
curl -s localhost:5000/healthz  # frontend liveness
```

The app is served at `http://localhost:5000` (frontend). `http://localhost:5001`
reaches the backend directly and exists only for debugging.

## Verified (2026-07-14)

* Login/logout through the frontend (session cookie round-trips the proxy).
* `GET /api/whoami` resolves `current_user` on the frontend.
* Authenticated biowl shell renders with the correct user in the navbar.
* Data endpoints (`/functions`, `/runnables`, `/activities`, `/samples`) → 200.
* `POST /graphs` (build graph) → 200 with graph JSON.
* Static assets served by the frontend; Celery worker responds to `inspect ping`.

## Known limitations / follow-ups

1. **Secondary pages are still backend-rendered** (proxied), not re-implemented as
   frontend-rendered-from-JSON. The primary workflow UI is fully frontend-owned;
   the profile/social/moderate pages render on the backend and are relayed. Fully
   migrating them would require JSON APIs for that data.
2. **Backend is the API + auth service, not strictly zero-HTML.** It no longer
   serves the workflow UI (`/` and `/biowl` return JSON; the shell is rendered by
   the frontend), but it still renders the auth pages (`/auth/*`) and the DB-backed
   profile/social pages, which the frontend proxies. Making the backend *strictly*
   zero-HTML is all-or-nothing: because auth CSRF and the login session share one
   cookie, moving login to the frontend forces moving the entire auth surface and
   all social pages there, with the frontend as sole session authority. That was a
   deliberate scope decision, not an oversight.
3. **Lean frontend image.** The frontend currently reuses the heavy backend image.
   A dedicated slim image (Flask + Bootstrap + login + requests + gunicorn) would
   cut its size substantially.
4. **Proxy streaming.** `frontend_app._forward` buffers request/response bodies.
   For very large uploads/downloads, switch to streamed proxying.
5. **Production deployment** belongs in a `vizsciflow-deployment` repo following the
   shared deployment-toolkit pattern, with the frontend behind
   `central-reverse-proxy` rather than publishing ports directly.
