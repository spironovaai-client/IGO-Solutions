# Deployment guide (Ubuntu VPS, Docker, Nginx, Cloudflare)

> Nothing in this repository deploys automatically, and no DNS changes are made for you. Every step below is run by an operator with access to the server and to Cloudflare.

## Architecture

```
Visitor ─HTTPS─▶ Cloudflare (proxy, DDoS, edge cache) ─HTTPS (Origin CA)─▶ nginx :443
                                                               │  serves /static/* from disk
                                                               │  limits POST /contact
                                                               ▼
                                                         app (uvicorn :8000, 2 workers)
                                                               │
                                                               ▼
                                                         PostgreSQL 17 (News, Careers, admin users, activity log)
```

Most site copy ships in `app/content/*.json`, inside the image. News and Careers live in PostgreSQL and are edited in the admin dashboard at `/admin`. Uploaded images are stored in the `media` Docker volume and served by nginx.

## 1. Server prerequisites

- Ubuntu 24.04 LTS, 1 vCPU and 1 GB RAM minimum (2 GB recommended).
- Docker Engine with the Compose plugin, installed from Docker's official apt repository.
- Firewall: allow 22/tcp from your admin IPs only, and 80/443 (ideally from [Cloudflare IP ranges](https://www.cloudflare.com/ips/) only).
  ```bash
  sudo ufw default deny incoming && sudo ufw allow from <admin-ip> to any port 22 proto tcp
  sudo ufw allow 80/tcp && sudo ufw allow 443/tcp && sudo ufw enable
  ```
- Automatic security updates: `sudo apt install unattended-upgrades`.

## 2. Get the code and configure

```bash
git clone <repository-url> /opt/igo-solutions && cd /opt/igo-solutions
cp .env.example .env
python3 -c "import secrets; print(secrets.token_urlsafe(48))"   # paste as SECRET_KEY
nano .env
```

Production `.env` must contain:

```
ENVIRONMENT=production
SITE_URL=https://igosolutions.eu
SECRET_KEY=<48+ random characters>
POSTGRES_PASSWORD=<random, URL-safe: python3 -c "import secrets; print(secrets.token_urlsafe(32))">
EMAIL_BACKEND=smtp
SMTP_HOST=<smtp host>   SMTP_PORT=587   SMTP_SECURITY=starttls
SMTP_USERNAME=<user>    SMTP_PASSWORD=<password>
MAIL_FROM="IGO Solutions Website <no-reply@igosolutions.eu>"
MAIL_TO=info@igosolutions.eu
```

The app refuses to start in production with a weak `SECRET_KEY`, with `DEBUG=true`, with the console email backend, or without PostgreSQL. `docker-compose.yml` builds `DATABASE_URL` from `POSTGRES_PASSWORD`. Protect the file with `chmod 600 .env`.

## 3. TLS certificates (Cloudflare Origin CA)

1. In Cloudflare, go to **SSL/TLS → Origin Server → Create certificate** for `igosolutions.eu` and `*.igosolutions.eu`.
2. Save the files as `deployment/certs/origin.pem` and `deployment/certs/origin.key`, then run `chmod 600 deployment/certs/*`.
3. Optional, recommended: enable **Authenticated Origin Pulls**, download Cloudflare's origin-pull CA as `deployment/certs/cloudflare-origin-pull-ca.pem`, and uncomment the two `ssl_client_certificate` lines in `deployment/nginx.conf`.

## 4. Start

```bash
docker compose up -d --build
docker compose ps                       # db and app must report "healthy"
curl -k https://127.0.0.1/healthz -H 'Host: igosolutions.eu'
```

On every start, the container entrypoint runs `python -m app.cli init-db`. That applies database migrations and, the first time only, imports the starter News and Careers content.

### Create the first administrator

```bash
docker compose exec app python -m app.cli create-user \
    --email someone@igosolutions.eu --name "Full Name" --role admin
# you'll be asked for a password (12+ characters)
```

After that, administrators add further users, including HR, from **Admin → Users**. If someone is locked out, run `python -m app.cli set-password --email …`.

## 5. Cloudflare settings

| Setting | Value |
|---|---|
| DNS | `A igosolutions.eu → <server IP>` (proxied, orange cloud); `CNAME www → igosolutions.eu` (proxied) |
| SSL/TLS mode | **Full (strict)** |
| Always Use HTTPS | On |
| Minimum TLS | 1.2 |
| HSTS | The app already sends `Strict-Transport-Security` in production. Enable preload only once you are sure. |
| Cache rules | Cache `/static/*` (respect origin headers). **Bypass cache** for `/contact*` and `/healthz`. |
| Brotli | On |
| WAF / Bot Fight Mode | On. Consider a rate-limiting rule on `POST /contact` as well. |
| **Cloudflare Access** (Zero Trust, free for up to 50 users) | **Recommended:** create an application for `igosolutions.eu/admin*` that allows only `@igosolutions.eu` email addresses (one-time PIN or Google/Microsoft sign-in). Strangers then can't even reach the admin sign-in page. |
| Cache rules | Also **bypass cache** for `/admin*`. |

Before switching DNS, refresh the Cloudflare IP list in `deployment/nginx.conf` (`set_real_ip_from`).

## 6. Go-live checklist

- [ ] Content approvals in `docs/CONTENT_VERIFICATION_REPORT.md` are resolved, or accepted for launch.
- [ ] `ENVIRONMENT=production`: `robots.txt` allows crawling, placeholders are hidden, and the `X-Robots-Tag` header is absent.
- [ ] A contact form test message arrives at `MAIL_TO`. Check SPF and DKIM for the `MAIL_FROM` domain.
- [ ] Spot-check legacy URLs, for example `/Business%20Consulting.html` and `/JAVA.html`, which should return 301 to their new pages.
- [ ] Submit `https://igosolutions.eu/sitemap.xml` in Google Search Console and Bing Webmaster Tools.
- [ ] Run PageSpeed Insights or Lighthouse against the live URL and record the scores.
- [ ] Set up an uptime monitor on `https://igosolutions.eu/healthz`.
- [ ] Create the administrator and HR accounts, and turn on Cloudflare Access for `/admin*`.
- [ ] Confirm the nightly database and media backups run, and test a restore.

## 7. Logs

- App: `docker compose logs -f app`. Uvicorn access logs plus `igo.*` application logs go to stdout. Logs rotate at 10 MB × 5 files (json-file driver).
- Nginx: `docker compose logs -f nginx`.
- Contact form outcomes are logged without message contents. Delivery failures log the exception class only, never credentials.
- To ship logs elsewhere (Loki, CloudWatch), change the `logging:` driver in `docker-compose.yml`.

## 8. Updates and rollback

```bash
cd /opt/igo-solutions
git fetch && git checkout <release-tag>
docker compose up -d --build            # rebuilds and replaces containers; nginx keeps serving
docker image prune -f
```

To roll back, `git checkout <previous-tag>` and run `docker compose up -d --build` again. Content edits are ordinary code changes: edit the JSON, run `pytest`, then tag and deploy.

## 9. Backups

Back up the following:

1. **The database (nightly).** It holds News, Careers, admin users and the activity log.
   ```bash
   # /etc/cron.d/igo-backup  (runs 02:30 every night, keeps 30 days)
   30 2 * * * root cd /opt/igo-solutions && docker compose exec -T db pg_dump -U igo -Fc igo > /var/backups/igo/db-$(date +\%F).dump && find /var/backups/igo -name 'db-*.dump' -mtime +30 -delete
   ```
2. **Uploaded images (nightly).**
   ```bash
   docker run --rm -v igo-solutions_media:/m -v /var/backups/igo:/b alpine tar czf /b/media-$(date +%F).tgz -C /m .
   ```
3. **Secrets:** `.env` and `deployment/certs/`. Store them in a password manager or vault.
4. **Off-site copies.** Copy `/var/backups/igo` to off-site storage, such as Cloudflare R2 or S3 with `rclone`.

**Restore test (quarterly):**
```bash
docker compose exec -T db pg_restore -U igo -d igo --clean --if-exists < db-YYYY-MM-DD.dump
```

## 10. Security notes

- The container runs as a non-root user, on a read-only root filesystem, with all capabilities dropped and `no-new-privileges` set.
- The app port is not published. Only nginx can reach it, which is why Uvicorn trusts `X-Forwarded-*` headers (`FORWARDED_ALLOW_IPS`).
- The CSP uses per-request nonces, and there are no third-party script or font origins.
- Dependencies are pinned. Run `pip-audit -r requirements.txt` before each release. The last run, on 15 November 2026, found no known vulnerabilities after upgrading Starlette to 1.10.0.
- Vendored front-end files are hash-locked. Run `python scripts/fetch_vendor.py --verify`.
- Admin security:
  - Argon2id passwords; sessions stored hashed server-side (30-minute idle and 12-hour absolute limits)
  - CSRF on every form; account lockout plus per-IP and Nginx rate limits on sign-in
  - `noindex` and `no-store` on admin pages; `/admin` disallowed in robots.txt
  - Every change is recorded in the activity log
- The last pip-audit run (16 November 2026), including SQLAlchemy, Alembic, psycopg, argon2-cffi and Pillow, found no known vulnerabilities.
