# Deploying on Vercel (with Neon PostgreSQL and Vercel Blob)

This is the step-by-step guide for hosting the website on **Vercel**. The server/Docker route is in [DEPLOYMENT.md](DEPLOYMENT.md); the code supports both without changes.

> Nothing here happens automatically. You create the accounts, connect the services and change DNS yourself. Never paste passwords or database addresses into chats, tickets or Git.

## How it runs

```
Visitor ─HTTPS─▶ Vercel CDN ──(static files cached at the edge)
                     │
                     ▼
              Vercel Function: the FastAPI app (region fra1, Frankfurt)
                     │                         │
                     ▼                         ▼
        Neon PostgreSQL (Frankfurt)     Vercel Blob (public store)
        News, Careers, admin users,     uploaded news images
        activity log, rate limits
```

What the code does differently on Vercel (it detects Vercel automatically through the `VERCEL` variable that Vercel sets):

| Topic | On a server | On Vercel |
|---|---|---|
| Uploaded images | Disk (`MEDIA_DIR`), served at `/media/…` | Vercel Blob, served from `*.public.blob.vercel-storage.com` |
| Image upload limit | 8 MB | **3.5 MB** (Vercel accepts at most 4.5 MB per request) |
| Contact-form and sign-in rate limits | In memory, with Nginx as the main guard | Stored in the database, shared by every instance |
| Visitor IP address | From Nginx | From Vercel's `x-real-ip` header, which Vercel sets itself and clients can't fake |
| Database migrations | Container start-up | The **build step** (`python -m app.cli init-db`) |
| Safety checks | Production refuses SQLite and console email | Refused in **every** Vercel environment: SQLite, console email, disk storage, uploads over 3.5 MB |

Configuration files: `vercel.json` (region, time limit, files left out of the bundle), `pyproject.toml` (`[tool.vercel]`: entry point and build command; dependencies), `.python-version` (3.13) and `.vercelignore` (keeps `.env` and local data out of uploads).

---

## Step 1: Put the code in a private GitHub repository

Vercel deploys from Git. Create a **private** repository and push the `igo-solutions` folder. `.env`, `.venv/` and `var/` are already excluded by `.gitignore`, so no passwords or local data are uploaded.

## Step 2: Create the Vercel project

1. Sign in at vercel.com with a **Pro** team (the free Hobby plan isn't allowed for company websites).
2. **Add New → Project →** import the GitHub repository.
3. If the repository contains more than the site, set **Root Directory** to `igo-solutions`.
4. Vercel should detect **FastAPI**. Leave the build settings empty; they come from `pyproject.toml`.
5. Under **Environment Variables**, add the values from Step 5 now, or after creating the project.
6. Click **Deploy**. **The first build is expected to fail** with *"On Vercel, DATABASE_URL must point to PostgreSQL"*, because the database doesn't exist yet. Continue with Step 3.

## Step 3: Create the database (Neon)

1. In the project, open **Storage → Create Database → Neon (Postgres)**.
2. Region: **AWS Europe Central 1 (Frankfurt)**, the same place as the website's functions (`fra1`). Keeping them together makes pages faster.
3. Plan: **Free** is enough to start.
4. Connect it to the project for **Production** and **Preview**. If Neon offers a separate *branch* for preview deployments, accept it, so tests never touch live data.

Vercel then adds `DATABASE_URL` (pooled address, used by the website) and `DATABASE_URL_UNPOOLED` (direct address, used for migrations) automatically. Don't type these yourself.

## Step 4: Create the image store (Vercel Blob)

1. **Storage → Create → Blob**.
2. Access: **Public**. News images are shown to every visitor.
3. Connect it to the project for **Production** and **Preview**.

Vercel adds the store's credentials automatically. Nothing else to configure.

## Step 5: Environment variables

**Settings → Environment Variables.** Use a *different* `SECRET_KEY` for Production and Preview.

| Name | Production | Preview |
|---|---|---|
| `ENVIRONMENT` | `production` | `staging` |
| `SITE_URL` | `https://igosolutions.eu` | `https://igosolutions.eu` |
| `SECRET_KEY` | 48+ random characters ① | another random value |
| `EMAIL_BACKEND` | `disabled` until IGO sends SMTP details, then `smtp` | `disabled` |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY`, `SMTP_USERNAME`, `SMTP_PASSWORD` | from IGO's email provider | (none) |
| `MAIL_FROM` | `IGO Solutions Website <no-reply@igosolutions.eu>` | same |
| `MAIL_TO` | `info@igosolutions.eu` | your own address |

① Generate one with `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`.

With `EMAIL_BACKEND=disabled`, the contact form honestly says online enquiries are temporarily unavailable and shows IGO's email address and phone number. It never pretends a message was sent.

Don't set `VERCEL…`, `DATABASE_URL`, `BLOB…`, `MEDIA_STORAGE`, `RATE_LIMIT_BACKEND` or `CLIENT_IP_HEADER`. Vercel and the code handle them.

## Step 6: Deploy

**Deployments → … → Redeploy** (or push a commit). In the build log you should see:

```
Database ready. Imported 2 news article(s), 4 vacancy(ies) and 7 leadership profile(s).
```

The build applied the database tables and imported the starter News, Careers and Leadership profiles. (A table is only filled when it is empty, and never again once staff have deleted its contents on purpose.) Open the `….vercel.app` address Vercel shows.

## Step 7: Copy your local data (admin accounts, vacancies you added)

The starter content is in place, but your **admin/HR accounts** and anything you created locally are still on your Mac. Copy them once:

1. In Vercel, **Storage →** your Neon database **→ .env.local / Quickstart →** copy the value of `DATABASE_URL_UNPOOLED`.
2. On your Mac:
   ```bash
   cd igo-solutions
   .venv/bin/python scripts/transfer_database.py \
       --source "$(grep '^DATABASE_URL=' .env | cut -d= -f2-)" \
       --target "<paste DATABASE_URL_UNPOOLED here>" --replace
   ```
   It prints a count for each table and `ok` when the copy matches. `--replace` removes the starter content the build imported.
3. **Change the test passwords** on the live database:
   ```bash
   DATABASE_URL="<DATABASE_URL_UNPOOLED>" .venv/bin/python -m app.cli set-password --email admin@igosolutions.eu
   DATABASE_URL="<DATABASE_URL_UNPOOLED>" .venv/bin/python -m app.cli set-password --email hr@igosolutions.eu
   ```
   To create IGO's real accounts instead: `… -m app.cli create-user --email name@igosolutions.eu --name "Full Name" --role admin` (or `--role hr`).

> **Do this only before launch.** Once IGO staff start editing on the live site, the live database is the master copy. Never run the transfer with `--replace` against it again.

## Step 8: Test on the `vercel.app` address

- [ ] Home page, About, Services, Products, Customers, Tenders, Resources, Privacy
- [ ] Mobile: open the menu, tap Services and Products (both the top and the bottom of the page)
- [ ] News and Careers lists and detail pages
- [ ] Contact page: shows "temporarily unavailable" while `EMAIL_BACKEND=disabled`; sends a real email once SMTP is set
- [ ] `/admin/login`: sign in, create a draft article **with an image** (stored in Blob), publish it, check the public page, then delete it
- [ ] HR account: can manage Careers only
- [ ] `/healthz` shows `{"status":"ok","database":"ok"}`
- [ ] An old website address (e.g. one listed in `docs/SITEMAP_AND_MIGRATION.md`) redirects with 301

## Step 9: Connect igosolutions.eu

1. Vercel: **Settings → Domains →** add `igosolutions.eu` and `www.igosolutions.eu`. Vercel shows the DNS records to create.
2. Cloudflare (where the domain's DNS is): create exactly those records with **Proxy status: DNS only (grey cloud)**. Vercel provides the HTTPS certificate and its own CDN and DDoS protection. With Cloudflare's proxy (orange cloud) in front, every visitor would appear to come from Cloudflare's addresses, which breaks the per-visitor rate limits.
3. Wait for Vercel to show the domain as **Valid**, then open https://igosolutions.eu.

To use another address for the live site (for example `new.igosolutions.eu` during a trial), also set `ALLOWED_HOSTS` to a JSON list that includes it, e.g. `["new.igosolutions.eu"]`.

## Protecting /admin on Vercel

Cloudflare Access (recommended for the server setup) needs Cloudflare's proxy, so it isn't used here. Instead:

- The sign-in already has lockout, rate limits, CSRF protection and strong password hashing.
- **Vercel Firewall** (Project → Firewall → Custom rule): if IGO's offices have fixed IP addresses, add a rule *"Request path starts with `/admin` and IP address is not in [office IPs] → Deny"*.
- Keep Vercel's **Deployment Protection** on (default). It requires a Vercel login for preview addresses.
- Two-step sign-in (TOTP) for admin accounts is the recommended next improvement.

## Everyday operations

- **Publishing code changes:** push to the main branch. Vercel builds, migrates the database and goes live. Other branches get private preview addresses.
- **Rollback:** Deployments → choose an earlier deployment → **Instant Rollback**. Database changes are additive, so older code keeps working with the newer tables.
- **Logs:** Project → **Logs** (errors, slow requests).
- **Backups:** Neon keeps a restore history (the length depends on the plan; see Neon → Backup & Restore). Also take a monthly copy:
  `pg_dump "<DATABASE_URL_UNPOOLED>" -Fc -f igo-$(date +%F).dump`
- **Dependency updates:** monthly, `make audit`, then update the pins in **both** `requirements.txt` and `pyproject.toml` (a test checks that they match).

## Troubleshooting

| Message or symptom | Cause and fix |
|---|---|
| Build fails: *DATABASE_URL must point to PostgreSQL* | Neon isn't connected to this environment (Step 3). |
| Build fails: *EMAIL_BACKEND must be 'smtp'…* | Set `EMAIL_BACKEND` to `disabled` or `smtp` (Step 5). |
| Build fails: *Set a strong SECRET_KEY* | Add `SECRET_KEY` with 32+ characters. |
| Admin: *The image could not be stored* | The Blob store isn't connected, or isn't public (Step 4). If it is, copy the store's read-write token (Storage → your Blob store → `.env.local`) into an environment variable named `BLOB_READ_WRITE_TOKEN`, then redeploy. Project **Logs** show the exact error. |
| Admin: *The image is larger than 3.5 MB* | Resize the photo (e.g. to 2000 px wide) and upload again. |
| *Invalid host header* (400) | The address isn't in `ALLOWED_HOSTS`; see Step 9. |
| Pages work, News/Careers missing | Check `/healthz` and the Neon database status. |

## Costs (November 2026 estimates)

Vercel Pro: US$20 per month per deploying member (includes US$20 of usage, which covers this site's traffic and image storage). Neon: free plan to start (paid plan about US$15/month if needed). Cloudflare DNS: free.
