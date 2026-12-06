# API and application security review

**Scope:** every HTTP endpoint of the IGO Solutions website and its admin dashboard: 61 routes plus 2 static-file mounts (updated the same day for the Leadership pages).
**Date:** 16 November 2026.
**Method:** code review against the OWASP API Security Top 10 (2023) and the OWASP ASVS, active probing of every endpoint, and an automated regression suite (`tests/test_api_security.py`, 128 checks, plus 78 Leadership checks in `tests/test_leadership.py`).

**Result:** one critical and seven lower-severity issues were found and fixed. All 373 backend tests (including the Vercel-hosting and Leadership checks added the same day) pass on SQLite and PostgreSQL, and all 27 browser tests pass. `pip-audit` reports no known vulnerable dependencies. **Still to do:** the Vercel Blob packages added for Vercel hosting (`vercel-blob` and its pinned dependencies) haven't been installed or audited yet. Run `pip install -r requirements.txt && make audit` before deploying.

---

## 1. Endpoint inventory

Every route must appear in `SECURITY_INVENTORY` in `tests/test_api_security.py`. **The test suite fails if a route is added without a security classification**, so a new endpoint can't ship without a deliberate decision about who may call it.

| Policy | Routes | Protection |
|---|---|---|
| **public** (read-only) | `GET /`, `/about`, `/customers`, `/partners`, `/tenders`, `/resources…`, `/privacy-policy`, `/services[/{slug}]`, `/products[/{slug}]`, `/careers[/{slug}]`, `/news[/{slug}]`, `/leadership[/{slug}]`, `/contact`, `/contact/thank-you`, `/sitemap.xml`, `/robots.txt`, `/site.webmanifest`, `/healthz`, `/favicon.ico`, `/.well-known/security.txt`; static mounts `/static`, `/media` (`/media` only with local storage; on Vercel, images are served by Vercel Blob) | GET only. Security headers. Slugs are looked up, never used in file paths or SQL. Traversal is blocked by the static file handlers. |
| **public form** | `POST /contact` | Signed CSRF token (double-submit cookie); honeypot field; minimum fill time; Pydantic validation; at most 3 links; no file parts; 40 fields maximum; 64 KB body limit; per-IP rate limit (app) plus `limit_req` (Nginx); never reports success unless the email was actually sent |
| **login** | `GET/POST /admin/login` | CSRF token; generic error messages; timing equalised for unknown accounts; account lockout (5 failures → 15 minutes); per-IP limit (10 per 10 minutes, app) plus Nginx `limit_req`; no file parts; 256 KB limit |
| **admin: dashboard** (any signed-in user) | `GET /admin`, `GET/POST /admin/account…`, `POST /admin/logout` | Session check before anything else; CSRF on every POST |
| **admin: careers** (Admin and HR) | `/admin/careers…` (6 routes) | as above |
| **admin: news** (Admin only) | `/admin/news…` (6 routes) | as above; create/update accept one image upload |
| **admin: leadership** (Admin and HR) | `/admin/leadership…` (6 routes) | as above; create/update accept one image upload. Strict field validation (section 4) |
| **admin: users** (Admin only) | `/admin/users…` (5 routes) | as above, plus guards for "last admin" and "can't deactivate yourself" |
| **admin: activity** (Admin only) | `GET /admin/activity` | as above; page number is bounded |
| **admin: by kind** | `POST /admin/{kind}/{id}/trash\|restore\|delete` | Signed-in check first, then the permission for `kind` (news requires Admin; careers and leadership allow HR); unknown kinds return 404 |

There is **no JSON API, no CORS, and no OpenAPI or `/docs` endpoint**. These are disabled and tested.

---

## 2. Findings and fixes (16 November 2026)

| # | Severity | Finding | Fix | Regression tests |
|---|---|---|---|---|
| 1 | **Critical** | Any admin or HR user could enter a real page address as an "old address" (`/`, `/admin/login`, `/contact`, `/about`; case variants such as `/ADMIN/LOGIN` too, because matching was case-insensitive). Every visitor to that page would then be redirected: homepage defacement, a broken contact form, and **all administrators locked out of `/admin/login`**. | Three layers: (a) the admin forms reject protected addresses with a clear message; (b) the redirect map drops any entry that matches the homepage, `/admin`, `/static`, `/media`, `/contact`, any fixed route or any live page, even if such data reaches the database directly; (c) the redirect middleware never looks up protected areas. | `test_editors_cannot_hijack_real_pages` (13 cases), `test_redirect_map_ignores_protected_paths_even_if_stored` |
| 2 | High | The trash, restore and delete routes parsed the request body *before* checking sign-in, so anonymous users could make the server parse and store multipart uploads. The contact form accepted file parts (up to 1,000). There was no request-size limit in the app when running without Nginx. | The sign-in dependency now runs first on every admin route (structural test). Forms reject file parts, except the news image field (1 file). `BodySizeLimitMiddleware` returns 413 for oversized bodies (64 KB public, 256 KB admin, 10 MB news upload), including chunked bodies. | `test_admin_routes_check_sign_in_before_reading_the_body`, `test_contact_form_rejects_file_uploads`, `test_admin_forms_reject_unexpected_files`, `test_oversized_*` |
| 3 | Medium | The Host header wasn't validated, a prerequisite for cache-poisoning and host-header attacks. | `TrustedHostMiddleware` in production (`ALLOWED_HOSTS`, defaulting to the site's host, `www.`, and `localhost` for the health check). Nginx now drops unknown hosts (`return 444` / `ssl_reject_handshake`). | `test_trusted_host_rejects_unknown_hosts`, `test_production_defaults` |
| 4 | Medium | Admin pages were gzip-compressed while containing a secret CSRF token alongside reflected input (a BREACH side-channel). | No compression for `/admin` in the app or in Nginx, and `Cache-Control: no-store, no-transform`, so Cloudflare doesn't compress them either. | `test_admin_pages_are_private`, `test_security_headers_on_admin_pages` |
| 5 | Low | `/healthz` showed internal content counts; the 500 error page lacked security headers; the admin flash cookie wasn't marked `Secure`. | `/healthz` returns only status and database state in production; 500 pages carry the full header set; the flash cookie is `Secure` in production. `security.txt` added (RFC 9116). | `test_healthz_reveals_nothing_in_production`, `test_error_pages_do_not_leak_details_and_keep_headers`, `test_production_cookies_are_secure`, `test_security_txt` |

| 6 | Low | Numeric form fields (sort order) accepted any integer; a value beyond PostgreSQL's integer range caused a server error (500). | Every number is bounded (sort order 0–9999, photo framing 0–100 / 100–250) with a clear message. | `test_profile_validation[sort_order-…]` |
| 7 | Low | Starter News/Careers were re-imported whenever a table was empty, so content staff had deliberately deleted would reappear after the next restart or deploy. | Seeding is skipped once the activity log records a permanent deletion for that content type. | `test_deleted_profiles_are_not_reseeded` |
| 8 | Low | The supplied leadership photos were placed under `app/static/`, which would publish the originals (up to 4 MB, with camera metadata) and add them to the deployment bundle. | Originals moved to `content/leadership/originals/` (not served, not deployed). The site uses re-encoded 4:5 WebP copies without metadata (`scripts/build_leadership_photos.py`). | `test_original_photos_are_not_public`, `test_bundled_portraits_are_small_and_metadata_free` |

The tests were verified to **fail when the protections are switched off** (17 of 17 failed in a mutation run; 7 of 7 for the Leadership validation), so they really guard these fixes.

---

## 3. Controls mapped to the OWASP API Security Top 10 (2023)

| Risk | Status | How |
|---|---|---|
| API1 Broken object-level authorization | ✅ | Every admin object route checks the role permission for that object type. HR can't reach news, users or activity, even through the generic trash/restore/delete routes (tested for every route). |
| API2 Broken authentication | ✅ | Argon2id hashes; 256-bit session tokens, stored only as SHA-256 in the database; `HttpOnly`, `Secure` (production), `SameSite=Strict` cookies scoped to `/admin`; 30-minute idle and 12-hour absolute timeouts; sessions revoked on password reset, role change or deactivation; the old session is destroyed on new sign-in; lockout and rate limits. |
| API3 Broken object property-level authorization | ✅ | No mass assignment: forms read named fields only. Users can't change their own role or email; admins can't demote the last admin. |
| API4 Unrestricted resource consumption | ✅ | Body-size limits; form field and file limits; capped search length and page numbers; image pixel cap (40 MP, decompression-bomb safe); rate limits on the contact form and sign-in. |
| API5 Broken function-level authorization | ✅ | Every `/admin` route is denied to anonymous users (tested for all 31); role checks are tested for HR. |
| API6 Unrestricted access to sensitive business flows | ✅ | The contact form has CSRF, honeypot, minimum fill time, link limit and rate limit; sign-in has lockout and rate limits. |
| API7 Server-side request forgery | ✅ N/A | The app never fetches URLs supplied by users. The SMTP host comes from configuration only. |
| API8 Security misconfiguration | ✅ | Strict CSP with per-request nonces and no third-party origins; `nosniff`, `X-Frame-Options: DENY` / `frame-ancestors 'none'`, Referrer-Policy, Permissions-Policy, COOP, HSTS (production); `noindex` outside production and on `/admin`; debug off and production guardrails (refuses weak `SECRET_KEY`, console email, SQLite); no CORS; unexpected methods return 405; generic error pages with no stack traces. |
| API9 Improper inventory management | ✅ | The route inventory test above; no hidden or legacy API surface; `/docs` and `/openapi.json` disabled. |
| API10 Unsafe consumption of APIs | ✅ N/A | No third-party APIs are consumed. |

Other measures:
- **XSS:** Jinja autoescaping everywhere; `|safe` only on developer-written attributes; JSON-LD serialised with `tojson`; stored and reflected payloads tested.
- **SQL injection:** SQLAlchemy ORM with bound parameters only; hostile search strings tested.
- **Open redirects:** the sign-in `next` parameter is restricted to `/admin`; slash-based tricks are tested.
- **Path traversal:** tested on `/static` and `/media`.
- **Uploads:** re-encoded to WebP with random names and no metadata; served with `nosniff`.
- **Email header injection:** single-line fields; values from fixed lists.
- **Dependencies:** pinned, `pip-audit` clean, front-end files hash-locked.

---

## 4. Leadership profiles: how input is validated

Admin and HR can create and edit leadership profiles, so these forms get the strictest validation on the site. All checks run on the server (`app/admin/forms.py: parse_leader`, `app/validation.py`); browser hints are a convenience only.

| Layer | Control |
|---|---|
| Access | Session check before the body is read; `leadership` permission (Admin, HR); CSRF token on every POST; activity log with before/after snapshot of each change. |
| Request size | Body limit before parsing (image limit + 0.5 MB on create/update, 256 KB elsewhere); at most 1 file and 100 fields. |
| Text hygiene | Every admin text field is Unicode-normalised (NFC); control characters, bidirectional overrides ("Trojan Source" spoofing) and byte-order marks are removed. |
| Allow-lists | Name: letters of any alphabet plus space ' ’ - . only. Job title: letters, digits and & , . ' ( ) / + - only. Section: Founders or Leadership team. |
| Plain text | Introduction, biography, list items and photo description refuse HTML tags and entity codes (output is escaped anyway; this keeps data clean). |
| Lengths and counts | Name and title 2–120; introduction 40–320; biography 100–8,000 characters and at most 20 paragraphs; each list has a maximum item count and item length (e.g. focus areas: 8 × 60). |
| Links | LinkedIn only: `https`, host `linkedin.com` or a subdomain, path `/in/<name>`, no credentials or port; stored in normalised form and re-checked when the page is rendered; opened with `rel="noopener noreferrer"`. |
| Photos | Same pipeline as news images: type check by content, pixel cap, re-encoded to WebP (metadata and payloads stripped), random file names; replaced or deleted photos are removed from storage. |
| Framing | Three integers (0–100, 0–100, 100–250), clamped again when rendered, so the inline CSS variables can only ever contain numbers. |
| Abuse limits | At most 100 profiles; unique web address; no mass assignment (fields not on the form, such as the bundled photo path, owner or timestamps, are ignored). |
| Defence in depth | If bad data reaches the database directly, rendering still escapes all text, drops an invalid LinkedIn link, ignores a bundled-photo path that isn't `images/leadership/<name>`, and clamps framing values (`test_bad_database_values_are_neutralised`). |

---

## 5. Remaining risks and recommendations

| Item | Recommendation |
|---|---|
| The admin sign-in page is reachable from the internet | **Put `/admin*` behind Cloudflare Access** (free; allow only `@igosolutions.eu`). This is the single most effective additional control. |
| Passwords only | Add two-step verification (TOTP) for admin accounts. This is a planned next step. |
| Rate limits across several app instances | On a server, the in-memory limits sit behind Nginx `limit_req`. On Vercel (many short-lived instances) the contact-form and sign-in limits are stored in the database and shared by every instance (`RATE_LIMIT_BACKEND=database`, automatic on Vercel); visitor IPs are kept only as keyed hashes and deleted after the window. If the database is briefly unavailable, each instance falls back to its own limit rather than dropping the limit altogether. |
| Visitor IP on Vercel | Taken from `x-real-ip`, which Vercel sets and overwrites itself; the header is trusted **only** when running on Vercel (or when `CLIENT_IP_HEADER` is set explicitly). Keep Cloudflare in *DNS only* mode in front of Vercel, so this is the real visitor address. |
| Admin protection on Vercel | Cloudflare Access needs Cloudflare's proxy, so on Vercel use a **Vercel Firewall** rule restricting `/admin` to office IPs where possible, and add two-step sign-in. Preview deployments stay behind Vercel's Deployment Protection. See `docs/DEPLOYMENT_VERCEL.md`. |
| The lockout message reveals that an account exists | This is an accepted trade-off for usability with only a few staff accounts. Cloudflare Access removes the exposure. |
| CSP allows inline styles (`style-src 'unsafe-inline'`) | Needed by animation libraries; scripts remain nonce-only. Low risk. |
| The activity log stores IP addresses (personal data) | Add a retention period (e.g. 12 months) to the privacy policy, and a scheduled purge. |
| `security.txt` contact | Uses `info@igosolutions.eu`. Confirm, or provide a dedicated security address. |
| Not tested in this environment | A Docker build and an Nginx config check (`nginx -t`); Docker isn't running on the development machine. Run both on the server before go-live. |
| Before launch | Run an external vulnerability scan (e.g. OWASP ZAP baseline) against staging; keep dependencies updated monthly (`make audit`). |

---

## 6. Re-running the checks

```bash
make test                    # 373 backend tests, including the 128 API security checks
make e2e                     # browser tests
make audit                   # pip-audit + vendored file hashes
pytest tests/test_api_security.py -v   # security suite only, with a per-endpoint report
```
