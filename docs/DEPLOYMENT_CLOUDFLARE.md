# Deploy IGO Solutions with Cloudflare Free

Cloudflare Tunnel publishes the website over HTTPS on the Cloudflare Free plan. A Linux server runs FastAPI, PostgreSQL and the Tunnel connector with Docker Compose. News, Careers, Leadership, staff accounts and uploaded images use persistent Docker volumes. The server pulls updates from GitHub `main`. [Cloudflare Tunnel](https://developers.cloudflare.com/tunnel/)

## 1. Prepare a server

Use an existing Linux machine that stays online, or provision an **Always Free Eligible** Oracle Cloud VM in your home region. An Ubuntu Ampere A1 VM with 1 OCPU and 6 GB of RAM fits within the Always Free allowance. Oracle may require a card for verification, and eligible shapes are subject to availability and idle reclamation. [Oracle Always Free resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm) · [Oracle Free Tier signup](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier.htm)

On the server, install Docker Engine with Compose v2, Git and `flock` (part of `util-linux` on Ubuntu). Use a Linux account that can run Docker commands for both setup and deployment.

```sh
git clone https://github.com/spironovaai-client/IGO-Solutions.git "$HOME/igo-solutions"
cd "$HOME/igo-solutions"
umask 077
cp .env.example .env
```

Edit `.env` on the server. Set `SITE_URL=https://igosolutions.eu` and replace the defaults for `SECRET_KEY` and `POSTGRES_PASSWORD` with two distinct random values. Run `openssl rand -hex 32` separately for each value. Set `EMAIL_BACKEND=disabled` until the SMTP settings for the IGO mailbox are ready, then use `EMAIL_BACKEND=smtp` and the provider's authenticated submission settings. The Compose file supplies the production database URL and uses the on-server media volume.

## 2. Create the Cloudflare Tunnel

1. In the Cloudflare account that manages `igosolutions.eu`, go to **Networking → Tunnels → Create Tunnel** and name it `igo-solutions`.
2. Select **Docker** and copy the token from the install command. On the server, create `.env.tunnel` with mode 600 and put the token there as `TUNNEL_TOKEN=<token>`. The app container receives its own `.env`. The connector receives `.env.tunnel`.
3. Start the stack. The first run applies database migrations and imports the starter content.

   ```sh
   chmod 600 .env .env.tunnel
   bash deployment/deploy-cloudflare.sh
   docker compose -f docker-compose.cloudflare.yml ps
   ```

4. When the Tunnel is **Healthy**, add a **Published application** route for `igosolutions.eu` with service URL `http://app:8000`. The connector can resolve `app` on the Compose network. If the domain already serves a website, coordinate the DNS cutover and preserve the existing mail DNS records. [Cloudflare Tunnel setup](https://developers.cloudflare.com/tunnel/get-started/)
5. Open `https://igosolutions.eu/healthz` and check for HTTP 200 and `"status":"ok"`. Create the first administrator on a fresh database, then sign in to `/admin`.

   ```sh
   docker compose -f docker-compose.cloudflare.yml exec app \
     python -m app.cli create-user --email admin@igosolutions.eu --name "IGO Administrator" --role admin
   ```

The database and application ports are private to Docker. The Tunnel makes outbound connections to Cloudflare over port 7844. If the site already has a separate Workers Builds project from an earlier deployment attempt, disconnect that project's Git connection under **Settings → Builds** so future commits use the server deployment below. [Disconnecting Workers Builds](https://developers.cloudflare.com/workers/ci-cd/builds/#disconnecting-builds)

## 3. Deploy updates from GitHub

The Linux server checks GitHub `main` every five minutes. The script only fast-forwards, waits for the Compose services to pass their health checks, and retries a failed deployment on subsequent runs.

```sh
mkdir -p "$HOME/.config/systemd/user"
cp deployment/systemd/igo-cloudflare-deploy.{service,timer} "$HOME/.config/systemd/user/"
sudo loginctl enable-linger "$(id -un)"
systemctl --user daemon-reload
systemctl --user enable --now igo-cloudflare-deploy.timer
```

For an immediate update, run `systemctl --user start igo-cloudflare-deploy.service`. Read its output with `journalctl --user -u igo-cloudflare-deploy.service -n 60`. To apply local secret or SMTP changes, run `docker compose -f docker-compose.cloudflare.yml up -d --wait`.

## Backups

Back up both PostgreSQL and the media volume to storage outside the VM. The existing [backup and restore commands](DEPLOYMENT.md#9-backups) apply with `-f docker-compose.cloudflare.yml` on each Compose command. Keep copies of `.env` and `.env.tunnel` in your secret store so a replacement server can restore the site.
