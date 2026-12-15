import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';

const site = process.env.DOCS_SITE_URL ?? 'http://localhost:4321';

export default defineConfig({
  site,
  integrations: [
    starlight({
      title: 'Veles Docs',
      description: 'Learn how to configure, extend, integrate, and deploy Veles.',
      customCss: ['./src/styles/custom.css'],
      components: {
        Head: './src/components/Head.astro',
        SkipLink: './src/components/SkipLink.astro',
      },
      lastUpdated: true,
      pagination: true,
      disable404Route: true,
      tableOfContents: false,
      sidebar: [
        {
          label: 'Start here',
          items: [{ autogenerate: { directory: 'start-here' } }],
        },
        {
          label: 'Use Veles',
          items: [
            { label: 'CLI', collapsed: true, items: [{ autogenerate: { directory: 'cli' } }] },
            { label: 'Configuration', collapsed: true, items: [{ autogenerate: { directory: 'configuration' } }] },
            { label: 'Tutorials', collapsed: true, items: [{ autogenerate: { directory: 'tutorials' } }] },
          ],
        },
        {
          label: 'Plugins',
          collapsed: true,
          items: [{ autogenerate: { directory: 'plugins' } }],
        },
        {
          label: 'Build plugins',
          collapsed: true,
          items: [{ autogenerate: { directory: 'creating-plugins' } }],
        },
        {
          label: 'Deploy & integrate',
          collapsed: true,
          items: [{ autogenerate: { directory: 'integrations' } }],
        },
        {
          label: 'Reference',
          collapsed: true,
          items: [{ autogenerate: { directory: 'reference' } }],
        },
      ],
    }),
  ],
});
