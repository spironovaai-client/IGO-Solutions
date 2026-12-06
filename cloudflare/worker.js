import { DurableObject, WorkerEntrypoint } from "cloudflare:workers";

const PORT = 8000;
const MEDIA_HOST = "igo-media.internal";
const MEDIA_PATH = /^\/media\/([a-f0-9]{32})(?:-800)?\.webp$/;
const UPLOAD_CACHE = "public, max-age=31536000, immutable";
const CLIENT_IP_HEADER = "X-IGO-Client-IP";

const RUNTIME_SETTINGS = [
  "DATABASE_URL", "DATABASE_URL_UNPOOLED", "SECRET_KEY",
  "EMAIL_BACKEND", "SMTP_HOST", "SMTP_PORT", "SMTP_SECURITY",
  "SMTP_USERNAME", "SMTP_PASSWORD", "MAIL_FROM", "MAIL_TO",
];

export class IgoContainer extends DurableObject {
  starting;
  ready = false;

  async fetch(request) {
    const container = this.ctx.container;
    try {
      if (!container.running || !this.ready) {
        this.starting ??= this.startAndWait(container).finally(() => { this.starting = undefined; });
        await this.starting;
      }

      const url = new URL(request.url);
      const headers = new Headers(request.headers);
      headers.delete("host");
      headers.delete("forwarded");
      headers.delete("x-forwarded-for");
      headers.delete("x-forwarded-host");
      headers.set("x-forwarded-proto", url.protocol.slice(0, -1));
      headers.delete(CLIENT_IP_HEADER);
      const visitorIp = headers.get("cf-connecting-ip");
      if (visitorIp) headers.set(CLIENT_IP_HEADER, visitorIp);
      url.protocol = "http:";
      const forwarded = new Request(new Request(url, request), { headers, redirect: "manual" });
      return await container.getTcpPort(PORT).fetch(forwarded);
    } catch (error) {
      this.ready = false;
      console.error("IGO container unavailable", error);
      return new Response("Website temporarily unavailable. Please try again shortly.\n", {
        status: 503,
        headers: { "Cache-Control": "no-store", "Retry-After": "5" },
      });
    }
  }

  async startAndWait(container) {
    if (!container.running) {
      const env = this.containerEnvironment();
      await container.interceptOutboundHttp(MEDIA_HOST, this.ctx.exports.MediaGateway);
      container.start({ image: container.images.base, instance: "basic", enableInternet: true, env });
    }
    await container.setInactivityTimeout(120_000);
    const port = container.getTcpPort(PORT);
    const deadline = Date.now() + 45_000;
    while (Date.now() < deadline) {
      try {
        const response = await port.fetch("http://container/healthz", { signal: AbortSignal.timeout(1500) });
        await response.body?.cancel();
        if (response.ok) {
          this.ready = true;
          return;
        }
      } catch {
        // The port does not accept connections until migrations and app startup finish.
      }
      if (!container.running) break;
      await scheduler.wait(250);
    }
    throw new Error("IGO did not pass its startup health check");
  }

  containerEnvironment() {
    for (const key of ["DATABASE_URL", "SECRET_KEY"]) {
      if (!this.env[key]) throw new Error(`Set the ${key} Worker runtime secret`);
    }
    const site = new URL(this.env.SITE_URL || "https://igosolutions.eu");
    const env = {
      ENVIRONMENT: "production",
      SITE_URL: site.origin,
      ALLOWED_HOSTS: JSON.stringify([
        "container", site.hostname, `www.${site.hostname}`, "*.workers.dev", "localhost", "127.0.0.1",
      ]),
      MEDIA_STORAGE: "r2",
      RATE_LIMIT_BACKEND: "database",
      CLIENT_IP_HEADER,
      EMAIL_BACKEND: "disabled",
    };
    for (const key of RUNTIME_SETTINGS) {
      if (this.env[key]) env[key] = this.env[key];
    }
    return env;
  }
}

// Only the container's outbound intercept invokes this entrypoint.
export class MediaGateway extends WorkerEntrypoint {
  async fetch(request) {
    const url = new URL(request.url);
    const match = MEDIA_PATH.exec(url.pathname);
    if (url.hostname !== MEDIA_HOST || !match) return new Response(null, { status: 404 });

    if (request.method === "PUT" && request.headers.get("content-type") === "image/webp" && request.body) {
      await this.env.MEDIA.put(url.pathname.slice(1), await request.arrayBuffer(), {
        httpMetadata: { contentType: "image/webp", cacheControl: UPLOAD_CACHE },
      });
      return new Response(null, { status: 204 });
    }
    if (request.method === "DELETE") {
      const stem = `media/${match[1]}`;
      await this.env.MEDIA.delete([`${stem}.webp`, `${stem}-800.webp`]);
      return new Response(null, { status: 204 });
    }
    return new Response(null, { status: 405, headers: { Allow: "PUT, DELETE" } });
  }
}

async function readMedia(request, bucket, path) {
  if (request.method !== "GET" && request.method !== "HEAD") {
    return new Response(null, { status: 405, headers: { Allow: "GET, HEAD" } });
  }
  if (!MEDIA_PATH.test(path)) return new Response(null, { status: 404 });
  const key = path.slice(1);
  const object = request.method === "HEAD" ? await bucket.head(key) : await bucket.get(key);
  if (!object) return new Response(null, { status: 404 });
  return new Response(object.body ?? null, {
    headers: {
      "Content-Type": "image/webp",
      "Content-Length": String(object.size),
      "Cache-Control": UPLOAD_CACHE,
      "X-Content-Type-Options": "nosniff",
      "ETag": object.httpEtag,
    },
  });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname.startsWith("/media/")) return readMedia(request, env.MEDIA, url.pathname);
    const response = await env.SITE.getByName("website").fetch(request);
    if (url.hostname.endsWith(".workers.dev")) {
      const preview = new Response(response.body, response);
      preview.headers.set("X-Robots-Tag", "noindex, nofollow");
      return preview;
    }
    return response;
  },
};
