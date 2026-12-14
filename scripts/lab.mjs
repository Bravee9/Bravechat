// Isolated local launcher. Does not modify the project's normal .env or runtime.
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { randomBytes } from 'node:crypto';
import { spawn } from 'node:child_process';
import path from 'node:path';

const root = fileURLToPath(new URL('../', import.meta.url));
const require = createRequire(new URL('../apps/api/package.json', import.meta.url));
const action = process.argv[2] || 'help';
const envPath = path.join(root, '.env.lab');
mkdirSync(path.join(root, '.local'), { recursive: true });
if (!existsSync(envPath)) {
  const password = randomBytes(24).toString('hex');
  writeFileSync(envPath, [
    'NODE_ENV=development', 'HOST=127.0.0.1', 'PORT=4100',
    `DATABASE_URL=postgresql://bravechat_lab:${password}@127.0.0.1:55432/bravechat_lab`,
    `JWT_SECRET=${randomBytes(48).toString('hex')}`, 'REDIS_ENABLED=false',
    'FRONTEND_URL=http://localhost:3100', 'API_PUBLIC_URL=http://localhost:4100',
    'NEXT_PUBLIC_API_URL=http://localhost:4100/api',
    'NEXT_PUBLIC_WS_URL=ws://localhost:4100/api/ws', 'NEXT_PUBLIC_USE_MOCKS=false',
    'NEXT_PUBLIC_SITE_URL=http://localhost:3100', 'COOKIE_SAME_SITE=auto', '',
  ].join('\n'), { mode: 0o600 });
}
// Explicit lab config only. No production .env is loaded by this launcher.
const parsed = require('dotenv').parse(readFileSync(envPath));
const env = { ...process.env, ...parsed };
if (env.NODE_ENV !== 'development') throw new Error('Lab launcher requires NODE_ENV=development.');
const database = new URL(env.DATABASE_URL);
if (!['localhost', '127.0.0.1'].includes(database.hostname) || !database.pathname.startsWith('/bravechat_lab')) {
  throw new Error('Lab launcher only supports an isolated localhost bravechat_lab* database.');
}

async function child(command, args, cwd = root) {
  return new Promise((resolve, reject) => {
    const proc = spawn(command, args, { cwd, env, stdio: 'inherit', windowsHide: true });
    proc.once('error', reject);
    proc.once('exit', (code) => code === 0 ? resolve() : reject(new Error(`Command failed (${code}).`)));
    const stop = () => proc.kill();
    process.once('SIGINT', stop);
    proc.once('exit', () => process.off('SIGINT', stop));
  });
}
const prisma = require.resolve('prisma/build/index.js');
switch (action) {
  case 'prepare':
    if (process.platform === 'win32') {
      await child('powershell.exe', ['-NoProfile', '-File', 'scripts/local-db.ps1']);
    }
    await child(process.execPath, [prisma, 'generate', '--schema=packages/database/prisma/schema.prisma']);
    await child(process.execPath, [prisma, 'migrate', 'deploy', '--schema=packages/database/prisma/schema.prisma']);
    break;
  case 'api':
    await child(process.execPath, [require.resolve('tsx/cli'), 'src/index.ts'], path.join(root, 'apps/api'));
    break;
  case 'postgres': {
    const bin = env.POSTGRES_BIN || 'C:/Program Files/PostgreSQL/18/bin';
    await child(path.join(bin, 'postgres.exe'), ['-D', path.join(root, '.local/pgdata'), '-h', '127.0.0.1', '-p', database.port || '55432']);
    break;
  }
  case 'web': {
    const webRequire = createRequire(new URL('../apps/web/package.json', import.meta.url));
    await child(process.execPath, [webRequire.resolve('next/dist/bin/next'), 'dev', '--hostname', '127.0.0.1', '-p', '3100'], path.join(root, 'apps/web'));
    break;
  }
  case 'studio':
    await child(process.execPath, [prisma, 'studio', '--schema=packages/database/prisma/schema.prisma', '--hostname=127.0.0.1', '--port=5555', '--browser=none']);
    break;
  case 'viewer':
    await child(process.execPath, ['scripts/create-lab-viewer.mjs', ...process.argv.slice(3)]);
    break;
  case 'stop': {
    if (process.platform !== 'win32') throw new Error('Use your PostgreSQL service manager on this platform.');
    const bin = env.POSTGRES_BIN || 'C:/Program Files/PostgreSQL/18/bin';
    await child(path.join(bin, 'pg_ctl.exe'), ['-D', path.join(root, '.local/pgdata'), '-m', 'fast', '-w', 'stop']);
    break;
  }
  case 'plan': case 'import': case 'status':
    await child('python', ['scripts/import-synthetic.py', action, ...process.argv.slice(3)]);
    break;
  case 'seed': case 'seed-plan': case 'seed-verify':
    await child('python', ['scripts/seed-database.py', {seed:'generate','seed-plan':'plan','seed-verify':'verify'}[action], ...process.argv.slice(3)]);
    break;
  case 'init':
    console.log('Isolated .env.lab ready (credentials are not printed).');
    break;
  default:
    console.log('node scripts/lab.mjs init|prepare|postgres|api|web|viewer|studio|seed|seed-plan|seed-verify|plan|import|status|stop');
}
