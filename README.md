# IGO Solutions website

Server-rendered corporate website for **IGO Solutions**, a provider of consulting, software and terminal automation for ports, shipping and logistics.

**Stack:** Python 3.12+ · FastAPI · Jinja2 · Pydantic · Bootstrap 5 · GSAP and ScrollTrigger · Lenis · Lottie · Three.js (lazy-loaded) · Docker · Nginx · Cloudflare. There is no SPA framework and no JavaScript build step.

> **Status:** feature-complete development build. All 33 pages, the contact form backend, SEO, legacy redirects, security controls, tests and deployment configuration are implemented. Some content is waiting on client approval: see [docs/CONTENT_VERIFICATION_REPORT.md](docs/CONTENT_VERIFICATION_REPORT.md).

## Quick start

```bash
python3.13 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
python -m playwright install chromium     # only needed for browser tests and screenshots
cp .env.example .env                      # development defaults work as-is
python -m app.cli init-db                 # creates var/igo.db (SQLite) and imports starter news/careers
python -m app.cli create-user --email you@igosolutions.eu --name "Your Name" --role admin
uvicorn app.main:app --reload --reload-dir app
# website: http://127.0.0.1:8000    admin: http://127.0.0.1:8000/admin
```

In development, contact-form messages are written to `var/outbox/*.eml`, not emailed. Pages show orange "content pending" placeholders wherever client input is missing.

## Commands

| Command | What it does |
|---|---|
| `make dev` | Run the dev server with auto-reload (code and content) |
| `make test` | Backend tests (pytest): routes, SEO, security headers, contact form, content, redirects |
| `make e2e` | Browser tests (Playwright): navigation, dropdowns, mobile menu, tabs, form, overflow at 375/768/1024/1440, reduced motion, no-JS |
| `make audit` | `pip-audit` of runtime dependencies, plus verification of vendored files against `vendor.lock.json` |
| `make inventory` | Regenerate the migration inventory, `docs/SITEMAP_AND_MIGRATION.md` and `docs/content-pending-items.md` |
| `make screenshots` | Full-page screenshots and an overflow and console-error report (`scripts/visual_check.py`) |
| `make perf` | Lab LCP, CLS and FCP and transfer sizes under mobile throttling (`scripts/perf_check.py`) |
| `make vendor` | Re-download pinned front-end libraries, fonts and icons (`scripts/fetch_vendor.py`) |

## Admin dashboard (News, Careers & Leadership)

`/admin` is a built-in, server-rendered dashboard for IGO staff (see [docs/ADMIN_GUIDE.md](docs/ADMIN_GUIDE.md)):

- **Roles:** *Administrator* (news, careers, leadership, users, activity log) and *HR* (careers and leadership).
- **Workflow:** draft → preview → publish; unpublish; trash → restore → delete forever. Changes appear on the live site immediately (other server workers pick them up within about 1 second).
- **Careers:** vacancy status (open / closed / to be confirmed), closing date, responsibilities and skills. Open roles get Google `JobPosting` structured data.
- **News:** cover images. Uploads are validated, re-encoded to WebP (which strips metadata) at 1600 px and 800 px, and require alt text.
- **Leadership:** profiles for `/leadership`, `/leadership/<name>` and the About page: founders and leadership team, biography, highlights (focus areas, terminal programmes, previous roles, education, awards), optional LinkedIn link, and a portrait with framing controls (position and zoom) and a live preview. Strict server-side validation: see [docs/SECURITY.md](docs/SECURITY.md) section 4.
- **Safety:** web-address changes keep old URLs working (301); the activity log records every sign-in and change.
- **Security:**
  - Argon2id password hashing and server-side sessions (idle and absolute timeouts, revocation)
  - CSRF tokens on every form; lockout after repeated failures; per-IP sign-in rate limit
  - `noindex` and `no-store` on all admin pages
- **Storage:** News, Careers and Leadership live in the database (PostgreSQL in production, SQLite for local development). All other copy stays in `app/content/*.json`. If the database is unreachable, the site keeps serving the last loaded content.

Command-line helpers: `python -m app.cli init-db | create-user | set-password | list-users`.

Moving data between databases (e.g. local SQLite → PostgreSQL, or local → Neon/Supabase): `python scripts/transfer_database.py --source <from-url> [--target <to-url>] [--replace]`. The target defaults to `DATABASE_URL` from `.env`.

## Project structure

```text
app/
  main.py               app factory: middleware, routers, error pages
  config.py             settings from env (.env), with production guardrails
  security.py           CSRF tokens, rate limiter, CSP nonce + security headers
  redirects.py          301 map from legacy igosolutions.eu URLs
  seo.py                page meta, canonical URLs, JSON-LD
  templating.py         Jinja env, cache-busted static_url(), icon() sprite helper
  dependencies.py       render() helper and shared singletons
  validation.py         input hygiene shared by admin forms and rendering (names, LinkedIn links, control characters)
  admin/                admin dashboard: auth (sessions, CSRF, roles), forms, media uploads, routes
  routers/              pages, services, products, careers, news, leadership, contact, system (sitemap/robots/health)
  db.py, models.py      SQLAlchemy engine/session and tables (users, sessions, news, jobs, leaders, media, audit log)
  cli.py, migrate.py    init-db / create-user / set-password; Alembic runner
  schemas/              Pydantic models for content and the contact form
  services/             content_loader (JSON -> validated repository), email_service (console/SMTP)
  content/*.json        site copy edited in the repo (pages, services, products, tenders)
  content/seed/         starter News, Careers & Leadership, imported into the database once
  templates/            base, macros (component library), components/, page templates
  static/               css (variables/style/animations/responsive), js, icons, images, animations, vendor
content/migration/      source-package parser and generated inventory.json
content/leadership/     original leadership photos (not served; scripts/build_leadership_photos.py makes the web copies)
migrations/             Alembic database migrations
docker/entrypoint.sh    runs migrations + seed before starting the app
deployment/             nginx.conf, proxy_params.inc, certs/ (git-ignored)
docs/                   content report, sitemap and migration, design system, deployment, pending items
scripts/                vendor fetch, Lottie and OG image generation, visual QA, performance check
tests/                  pytest suites; tests/e2e = Playwright
```

## Editing content

**News and Careers** are edited in the admin dashboard. All other copy lives in `app/content/*.json` and is validated against `app/schemas/content.py` when it loads:

- An invalid item (bad slug, missing SEO description, wrong type) is **skipped and logged**, and the rest of the site keeps working. `/healthz` reports the error count.
- Dangling cross-references, such as an unknown related product, are removed with a warning.
- In development, files reload automatically when saved.
- `"published": false` hides an item from pages, navigation, the sitemap and redirects.
- Each item records `legacy_urls` (its 301 redirects), `sources` and `pending` (open content items).

Adding a product or service only needs a new JSON entry. The navigation, footer, index pages, sitemap, contact form options and structured data all update automatically.

## Key behaviours

- **Progressive enhancement.** Every page works without JavaScript: content is visible, the mobile menu renders inline, all product panels show, and the contact form posts normally. Animations never hide content if scripts fail (a 2.5s fallback timer).
- **Reduced motion.** Smooth scroll, GSAP entrances, loops, the marquee and the 3D globe are all disabled.
- **Contact form.** It uses Pydantic validation, signed double-submit CSRF tokens, a honeypot, a minimum fill time, a link limit, a per-IP rate limit (plus an Nginx `limit_req`), and accessible errors. **It never reports success unless delivery succeeded**: SMTP failure returns a 502 with alternative contact details.
- **Security headers.** A CSP with per-request nonces (no third-party origins), HSTS in production, nosniff, frame denial, a strict referrer policy and a permissions policy. Non-production environments send `X-Robots-Tag: noindex` and a disallow-all `robots.txt`.
- **SEO.** Unique titles and descriptions (tested), canonical URLs, Open Graph and Twitter cards, JSON-LD (Organization, WebSite, BreadcrumbList, Service, SoftwareApplication, NewsArticle), `sitemap.xml`, and 301s for all 28 legacy URLs, matched case-insensitively and never pointed at the homepage.

## Testing

```bash
pytest                 # 373 backend tests incl. 128 API security, 78 Leadership and 26 Vercel checks (SQLite)
make test-pg TEST_DATABASE_URL=postgresql://…/igo_test   # same suite on PostgreSQL
pytest -m e2e          # 27 Playwright browser tests incl. admin journeys (starts its own server)
```

## Deployment

Three deployment options use the same FastAPI application.

- **Cloudflare Free + a Linux server:** [docs/DEPLOYMENT_CLOUDFLARE.md](docs/DEPLOYMENT_CLOUDFLARE.md) covers Cloudflare Tunnel, a free-tier VM option, and automatic updates from GitHub.
- **Cloudflare Free, directly from GitHub:** [docs/DEPLOYMENT_CLOUDFLARE_STATIC.md](docs/DEPLOYMENT_CLOUDFLARE_STATIC.md) covers the static public site with email and phone contact.
- **Vercel + Neon PostgreSQL + Vercel Blob:** [docs/DEPLOYMENT_VERCEL.md](docs/DEPLOYMENT_VERCEL.md), a step-by-step guide covering accounts, environment variables, copying local data, the custom domain and troubleshooting.
- **Your own server (Docker Compose, Nginx, Cloudflare):** [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for Full (strict) TLS, environment variables, the go-live checklist, logging, rollback and backups.

## Documentation

- [Security review](docs/SECURITY.md): endpoint inventory, findings fixed, OWASP API Top 10 mapping, residual risks
- [Admin guide](docs/ADMIN_GUIDE.md): for IGO staff using the dashboard
- [Content verification report](docs/CONTENT_VERIFICATION_REPORT.md): what's verified, what's pending, and decisions taken
- [Pending content items](docs/content-pending-items.md): per-page list, generated from the JSON
- [Sitemap and migration](docs/SITEMAP_AND_MIGRATION.md): source file → legacy URL → new page (generated)
- [Design system](docs/DESIGN_SYSTEM.md): colour and contrast, typography, components, motion, accessibility
- [Deployment on Vercel](docs/DEPLOYMENT_VERCEL.md) · [Deployment on a server](docs/DEPLOYMENT.md)
