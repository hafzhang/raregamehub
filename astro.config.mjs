import { defineConfig } from 'astro/config';
import tailwind from '@astrojs/tailwind';
import { fileURLToPath } from 'node:url';
import fs from 'node:fs';
import path from 'node:path';

// 全站唯一域名来源：以后换域名只改这一处
export const SITE = 'https://raregamehub.vercel.app';

// 暂不进 sitemap 的页面（内容还没攒够，避免薄页被重点抓取）
const SITEMAP_EXCLUDE = new Set(['/archive/']);

function sitemapWithLastmod() {
  return {
    name: 'sitemap-with-lastmod',
    hooks: {
      'astro:build:done': ({ pages, dir, logger }) => {
        const lastmod = new Date().toISOString();
        const urls = [...new Set(
          pages.map((page) => {
            const p = page.pathname.startsWith('/') ? page.pathname : `/${page.pathname}`;
            return p.endsWith('/') ? p : `${p}/`;
          })
        )]
          .filter((p) => !SITEMAP_EXCLUDE.has(p))
          .sort();

        const body = urls
          .map((u) => `  <url><loc>${new URL(u, SITE).href}</loc><lastmod>${lastmod}</lastmod></url>`)
          .join('\n');

        const xml = `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${body}\n</urlset>\n`;
        fs.writeFileSync(path.join(fileURLToPath(dir), 'sitemap.xml'), xml);
        logger.info(`sitemap.xml generated with ${urls.length} urls`);
      },
    },
  };
}

export default defineConfig({
  site: SITE,
  integrations: [
    tailwind({
      applyBaseStyles: false,
    }),
    sitemapWithLastmod(),
  ],
});
