# Deploy IGO Solutions to Cloudflare from GitHub

Cloudflare Workers Builds deploys the site when you push to the production branch. A Worker forwards requests to the existing FastAPI Docker image. The container runs the Alembic migrations and imports starter content on first startup. PostgreSQL stores staff accounts and published content. A private R2 bucket stores uploaded WebP images, which the Worker serves at `/media/` on the site's domain.

## 1. Prepare Cloudflare and PostgreSQL

1. Enable the **Workers Paid** plan for the Cloudflare account. Containers have usage charges beyond the included allowance. [Container pricing](https://developers.cloudflare.com/containers/platform/pricing/)
2. Create an R2 bucket named `igo-solutions-media`. Keep public bucket access disabled. The Worker uses the `MEDIA` binding in `wrangler.jsonc` to read and write objects. [R2 Worker bindings](https://developers.cloudflare.com/r2/get-started/workers-api/)
3. Provision PostgreSQL reachable from the container, such as Neon, and obtain a TLS connection string. A compatible existing database can be reused if the container can reach it. To move local staff accounts and edits to a fresh database, run `scripts/transfer_database.py` before the container first seeds the target.

If you are migrating uploads currently stored in `var/media/`, copy both WebP sizes to R2 under `media/`, preserving their names. The database transfer copies media records. The image files travel separately. This example copies the default local media directory after authenticating with `npx wrangler login`.

```sh
for image in var/media/*.webp; do
  [ -f "$image" ] || continue
  npx wrangler r2 object put "igo-solutions-media/media/$(basename "$image")" --file "$image" --remote || break
done
```

## 2. Connect GitHub

Push the contents of `igo-solutions/` to a private GitHub repository. With that directory at the repository root, leave the Cloudflare **Root directory** setting empty. If it sits inside the repository, set the root directory to `igo-solutions`.

In Cloudflare, open **Workers & Pages → Create application → GitHub** and select the repository. Use these settings. [Git integration](https://developers.cloudflare.com/workers/ci-cd/builds/git-integration/) · [Container deployments from Git](https://developers.cloudflare.com/containers/guides/deploy/#deploy-with-workers-builds)

| Setting | Value |
| --- | --- |
| Worker name | `igo-solutions`, matching `wrangler.jsonc` |
| Production branch | `main`, or your repository's release branch |
| Build command | Leave empty |
| Deploy command | `npm run deploy` |

Workers Builds uses Node 24 from `.node-version`, installs the pinned Wrangler dependency, and builds the Dockerfile at deploy time. You can also connect GitHub under **Settings → Builds** on an existing Worker with the same name.

## 3. Add runtime secrets and settings

In the Worker, open **Settings → Variables and Secrets**. These are runtime settings. [Cloudflare variables and secrets](https://developers.cloudflare.com/workers/ci-cd/builds/configuration/#environment-variables)

| Name | Type | Value |
| --- | --- | --- |
| `DATABASE_URL` | Secret | PostgreSQL URL with TLS, for example `postgresql://USER:PASSWORD@HOST/DB?sslmode=require` |
| `SECRET_KEY` | Secret | A stable random value. Generate one with `python -c 'import secrets; print(secrets.token_urlsafe(48))'`. |
| `DATABASE_URL_UNPOOLED` | Optional secret | Direct PostgreSQL URL for migrations if your runtime URL uses a transaction pooler |
| `SITE_URL` | Optional variable | Canonical HTTPS URL. Defaults to `https://igosolutions.eu`. |

The site returns HTTP 503 until the database URL and secret key are configured and startup completes. A first request after inactivity can take longer while the container starts. Updated runtime settings take effect when the container restarts. The app runs with production cookie and security settings. The Worker adds `noindex` on its `workers.dev` hostname.

The contact form defaults to disabled until SMTP is configured. To turn it on, add `EMAIL_BACKEND=smtp`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY`, `SMTP_USERNAME`, `MAIL_FROM`, and `MAIL_TO` as runtime variables and `SMTP_PASSWORD` as a secret. Use the provider's authenticated submission settings, typically port `587` with `starttls` or port `465` with `ssl`. A successful form submission after launch should reach the configured inbox.

## 4. Verify and connect the live domain

1. Open the deployed `workers.dev` URL and visit `/healthz`. Expect HTTP 200 and `{"status":"ok","database":"ok"}`. Test the homepage, an old `.html` redirect, and the brochure download.
2. For a fresh database, create the first administrator with the existing CLI. Run it from `igo-solutions/` with the project's Python environment active. Enter the Cloudflare database URL when prompted by the shell's `read` command, then choose the admin password at the CLI prompt.

   ```sh
   printf 'Cloudflare PostgreSQL URL: '
   read -rs IGO_CLOUDFLARE_DATABASE_URL
   printf '\n'
   DATABASE_URL="$IGO_CLOUDFLARE_DATABASE_URL" python -m app.cli create-user \
     --email admin@igosolutions.eu --name "IGO Administrator" --role admin
   unset IGO_CLOUDFLARE_DATABASE_URL
   ```

3. Sign in at `/admin`. Publish a test article or leadership photo and confirm both image sizes load. Test the contact form after adding SMTP settings.
4. When you're ready to switch traffic, confirm the domain is in the same Cloudflare account. Set `workers_dev` to `false` in `wrangler.jsonc`, add the following top-level `routes` property, and push to your production branch. Review any existing DNS record for the site before changing it. Keep the email DNS records in place. [Cloudflare Custom Domains](https://developers.cloudflare.com/workers/configuration/routing/custom-domains/)

   ```json
   "routes": [{ "pattern": "igosolutions.eu", "custom_domain": true }]
   ```

   If the old site also served `www.igosolutions.eu`, configure its Cloudflare redirect to the apex domain and preserve paths and query strings.

## Troubleshooting

- For a failed build, check the Git root directory, Worker name, Node version and the R2 bucket name in `wrangler.jsonc`.
- For HTTP 503, check **Observability → Logs** for missing runtime secrets, PostgreSQL connectivity, or migration errors. Confirm the credentials are in **Variables and Secrets** under the Worker settings.
- For a missing uploaded image, check the R2 bucket for both file sizes under `media/` and check the container logs for any upload failure.
- For a local bundle check, run `npm ci` followed by `npx wrangler deploy --dry-run`. Docker is required to build the application image.
