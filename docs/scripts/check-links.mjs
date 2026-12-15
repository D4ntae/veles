import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import { dirname, extname, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..', 'dist');

if (!existsSync(root)) {
  console.error('docs/dist does not exist; run npm run build first.');
  process.exit(1);
}

function filesUnder(directory) {
  return readdirSync(directory, { withFileTypes: true }).flatMap((entry) => {
    const path = join(directory, entry.name);
    return entry.isDirectory() ? filesUnder(path) : [path];
  });
}

function decodeHtml(value) {
  return value
    .replaceAll('&amp;', '&')
    .replaceAll('&quot;', '"')
    .replaceAll('&#39;', "'")
    .replaceAll('&lt;', '<')
    .replaceAll('&gt;', '>');
}

function resolveTarget(source, pathname) {
  const decoded = decodeURIComponent(pathname);
  const candidate = decoded.startsWith('/')
    ? join(root, decoded.slice(1))
    : resolve(dirname(source), decoded);

  if (!candidate.startsWith(root)) return null;
  if (existsSync(candidate) && statSync(candidate).isFile()) return candidate;
  if (existsSync(candidate) && statSync(candidate).isDirectory()) {
    const index = join(candidate, 'index.html');
    return existsSync(index) ? index : null;
  }
  if (!extname(candidate)) {
    const index = join(candidate, 'index.html');
    if (existsSync(index)) return index;
    const html = `${candidate}.html`;
    if (existsSync(html)) return html;
  }
  return null;
}

const htmlFiles = filesUnder(root).filter((path) => path.endsWith('.html'));
const idCache = new Map();
const failures = [];
let checked = 0;

for (const source of htmlFiles) {
  const html = readFileSync(source, 'utf8');
  const links = [...html.matchAll(/\b(?:href|src)=(['"])(.*?)\1/gi)].map((match) => match[2]);

  for (const rawLink of links) {
    const link = decodeHtml(rawLink.trim());
    if (
      !link ||
      link.startsWith('http://') ||
      link.startsWith('https://') ||
      link.startsWith('//') ||
      link.startsWith('mailto:') ||
      link.startsWith('tel:') ||
      link.startsWith('data:') ||
      link.startsWith('javascript:')
    ) {
      continue;
    }

    const [pathAndQuery, fragment] = link.split('#', 2);
    const pathname = pathAndQuery.split('?', 1)[0];
    const target = pathname ? resolveTarget(source, pathname) : source;
    checked += 1;

    if (!target) {
      failures.push(`${relative(root, source)}: missing target ${link}`);
      continue;
    }

    if (fragment && target.endsWith('.html')) {
      let ids = idCache.get(target);
      if (!ids) {
        const targetHtml = readFileSync(target, 'utf8');
        ids = new Set(
          [...targetHtml.matchAll(/\bid=(['"])(.*?)\1/gi)].map((match) => decodeHtml(match[2])),
        );
        idCache.set(target, ids);
      }
      const decodedFragment = decodeURIComponent(fragment);
      if (!ids.has(decodedFragment)) {
        failures.push(`${relative(root, source)}: missing fragment ${link}`);
      }
    }
  }
}

if (failures.length) {
  console.error(`Found ${failures.length} broken internal link(s):`);
  for (const failure of failures) console.error(`- ${failure}`);
  process.exit(1);
}

console.log(`Checked ${checked} internal links across ${htmlFiles.length} HTML files.`);
