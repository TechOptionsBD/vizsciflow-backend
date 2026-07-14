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
              │  REST/JSON API only:        │
              │  • JSON/AJAX data endpoints │
              │  • /api/auth/*, /api/profile │
              │  • DSL engine, DB access    │
              │  • renders NO web HTML      │
              │  • 401 (JSON) on unauth     │
              └───┬───────────┬───────────┘
                  │           │
          vizsciflowdb   vizsciflowredis ── vizsciflowcelery
```

## How the boundary works

* **The frontend renders every page.** The workflow shell (`/`, `/biowl`), the
  auth pages (`/auth/*`), the profile pages (`/user`, `/edit-profile`,
  `/workflow`, `/followers`), the static pages (`/about`, `/contact`) and the
  HTML error pages are all rendered by `vizsciflow-frontend`. The backend renders
  **no web HTML** (`grep render_template` over the backend hits only email bodies).
* **The backend is REST only.** All ~100 JSON/AJAX data endpoints, plus
  `/api/auth/*` (verify, register, reset, change-password/email, confirm),
  `/api/profile/*`, `/api/workflow/<id>` and `/api/whoami`. Unauthenticated
  requests get a JSON **401**, never an HTML redirect.
* **The frontend is the sole session authority.** It renders the auth forms with
  its own Flask-WTF CSRF, calls the backend to verify/mutate accounts, then does
  its own `login_user` / `logout_user`. Both services share `SECRET_KEY`, so the
  backend reads the frontend-set `_user_id` from the session cookie to
  authenticate data calls. The backend's `session_protection` is off (it only
  ever sees the proxy, not the client), and the frontend proxy **strips
  `Set-Cookie`** from backend responses so only the frontend writes the session.
  `current_user` on the frontend is resolved via the backend's `/api/whoami`.
* **Data/AJAX is still proxied** transparently — the browser talks only to the
  frontend origin and the JS uses relative paths, so no JavaScript or CORS
  changes were needed.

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

1. **Simplified profile/social pages.** The Flask-blog-tutorial scaffolding
   (posts, comments, followers, moderate) that ships with the app is backed by
   empty/vestigial data, and several of those routes were already dead (returned
   empty JSON). When moving rendering to the frontend, the profile page was
   simplified to the real, functional data (identity + edit-profile); the
   vestigial posts/followers/comments widgets were dropped. `/followers` renders
   an empty list.
2. **CAS (usask SSO) is wired but untested in dev.** `/auth/login?ticket=...`
   posts to the backend `/api/auth/cas`; there is no CAS server in dev to exercise
   it end-to-end.
3. **Password reset / change-email depend on SMTP.** The flows and REST endpoints
   exist, but email delivery needs a real mail server (not configured in dev).
4. **Proxy streaming.** `frontend_app._forward` buffers request/response bodies.
   For very large uploads/downloads, switch to streamed proxying.
5. **Production deployment** lives in the `vizsciflow-deployment` repo (shared
   deployment-toolkit), with the frontend behind `central-reverse-proxy`.
