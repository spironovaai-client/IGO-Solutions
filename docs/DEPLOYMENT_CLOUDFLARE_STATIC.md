# Publish the IGO Solutions public website on Cloudflare Free

Workers Static Assets serves the public site on Cloudflare. The build renders the existing templates with the content committed to GitHub. Visitors can browse Services, Products, Leadership, Careers, News, and the brochure, or contact IGO by email or phone. For the hosted staff dashboard and online contact form, use the separate [Cloudflare Tunnel deployment](DEPLOYMENT_CLOUDFLARE.md).

## Cloudflare Workers Builds settings

In Workers & Pages, connect the `spironovaai-client/IGO-Solutions` GitHub repository to the `igo-solutions` Worker. Under **Settings → Builds** on an existing Worker, enter these values.

| Setting | Value |
| --- | --- |
| Production branch | `main` after the static deployment code is merged |
| Root directory | Repository root |
| Build command | Leave blank. Wrangler runs the build defined in the repository. |
| Deploy command | `npx wrangler deploy` |

After the repository dependencies are installed, `wrangler deploy` runs the Python build from `wrangler.jsonc`. The build creates `var/cloudflare-static`, which Wrangler uploads. Test the resulting `workers.dev` address before connecting the custom domain. [Workers Builds settings](https://developers.cloudflare.com/workers/ci-cd/builds/configuration/) · [Workers Static Assets](https://developers.cloudflare.com/workers/static-assets/)

Update public text and catalogue entries in `app/content/`. Edit the starter News, Careers and Leadership entries in `app/content/seed/`. Push the updated content to GitHub to rebuild the public site.
