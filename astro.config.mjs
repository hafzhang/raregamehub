import { defineConfig } from 'astro/config';
import tailwind from '@astrojs/tailwind';
import { fileURLToPath } from 'node:url';
import fs from 'node:fs';
import path from 'node:path';

// 全站唯一域名来源：以后换域名只改这一处
export const SITE = 'https://raregamehub.vercel.app';

// 归档页只有在真的积累了已公布 dive 后才进 sitemap，避免薄页
function archivePagesToExclude() {
  try {
    const hist = JSON.parse(
      fs.readFileSync(path.join(process.cwd(), 'src/data/krillion-history.json'), 'utf8')
    );
    const hasData = (hist.dives || []).some((d) => d.status === 'published');
    return new Set(hasData ? [] : ['/archive/', '/archive/krillion/']);
  } catch {
    return new Set(['/archive/', '/archive/krillion/']);
  }
}

function sitemapWithLastmod() {
  return {
    name: 'sitemap-with-lastmod',
    hooks: {
      'astro:build:done': ({ pages, dir, logger }) => {
        const excluded = archivePagesToExclude();
        const lastmod = new Date().toISOString();
        const urls = [...new Set(
          pages.map((page) => {
            const p = page.pathname.startsWith('/') ? page.pathname : `/${page.pathname}`;
            return p.endsWith('/') ? p : `${p}/`;
          })
        )]
          .filter((p) => !excluded.has(p))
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
