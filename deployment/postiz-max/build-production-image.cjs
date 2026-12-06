const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const { spawnSync } = require('node:child_process');
const { UPSTREAM_NEXT_CONFIG, UPSTREAM_NEXT_CONFIG_SHA256 } = require('./patch-production-frontend.cjs');
const { UPSTREAM_BACKEND_MAIN, UPSTREAM_BACKEND_MAIN_SHA256 } = require('./patch-production-backend.cjs');
const { DEFAULT_ORIGIN_PROFILE, securityForOrigin } = require('./production-origin.cjs');
const startup = require('./production-startup.cjs');
const { TextDecoder } = require('node:util');
const POSTIZ_DIGEST = 'sha256:2ddef321724f303f679f8610e4b09dd0fd77fbd5f4e5a77f012a36f9f8d43395';
const POSTIZ_BASE = 'ghcr.io/gitroomhq/postiz-app@' + POSTIZ_DIGEST;
const PAUSED_NEWS_ORIGIN = 'https://postiz-news.vm113.home.arpa';
const PAUSED_NEWS_TAG = 'max-postiz-linux:news-ru-vm113-2.26.0-paused-candidate-digest';

function sourceHash(bytes) {
  const text = new TextDecoder('utf-8', { fatal: true }).decode(bytes);
  return crypto.createHash('sha256').update(text.replace(/\r\n?/g, '\n')).digest('hex');
}

function hasDashboardMethodAllowlist(source) {
  return /if\s*\(\s*this\._integrationManager\.isDashboardCallable\(\s*integrationProvider,\s*body\.name\s*\)\s*\)\s*\{[\s\S]{0,600}?integrationProvider\[body\.name\]\(/.test(source);
}

function argumentsFor(args) {
  const options = {};
  for (let index = 0; index < args.length; index++) {
    const key = args[index];
    if (!['--check', '--build', '--test-only-upstream-candidate', '--paused-news-oci-layout', '--paused-news-registry-port', '--origin', '--origin-profile', '--tag', '--source-root'].includes(key) || key in options) throw Error('PRODUCTION_BUILD_ARGUMENTS_INVALID');
    if (key === '--check' || key === '--build' || key === '--test-only-upstream-candidate') options[key] = true;
    else {
      const value = args[++index];
      if (!value || value.startsWith('--')) throw Error('PRODUCTION_BUILD_ARGUMENTS_INVALID');
      options[key] = value;
    }
  }
  if (Boolean(options['--check']) === Boolean(options['--build'])) throw Error('PRODUCTION_BUILD_ARGUMENTS_INVALID');
  if (options['--test-only-upstream-candidate'] && !options['--build']) throw Error('PRODUCTION_BUILD_SECURITY_FLAG_INVALID');
  if (options['--paused-news-oci-layout'] && (!options['--build'] ||
      options['--test-only-upstream-candidate'])) throw Error('PRODUCTION_BUILD_SECURITY_FLAG_INVALID');
  const registryPort = options['--paused-news-registry-port'];
  if (options['--paused-news-oci-layout'] && !registryPort) {
    throw Error('PRODUCTION_BUILD_REGISTRY_PORT_REQUIRED');
  }
  if (registryPort && (!options['--paused-news-oci-layout'] ||
      !/^[1-9][0-9]{3,4}$/.test(registryPort) || Number(registryPort) > 65535)) {
    throw Error('PRODUCTION_BUILD_REGISTRY_PORT_INVALID');
  }
  if (options['--build'] && (!options['--origin'] || !options['--tag'])) throw Error('PRODUCTION_BUILD_ARGUMENTS_INVALID');
  if (options['--origin-profile'] && !options['--origin']) throw Error('PRODUCTION_BUILD_ARGUMENTS_INVALID');
  if (options['--origin']) {
    securityForOrigin(options['--origin'], options['--origin-profile']);
  }
  if (options['--tag'] && (!/^max-postiz-linux:[A-Za-z0-9][A-Za-z0-9_.-]{0,100}$/.test(options['--tag']) ||
      ['max-postiz-linux:0.5.1', 'max-postiz-linux:0.10.0-editorial', 'max-postiz-linux:0.10.8-reliability', 'max-postiz-linux:0.11.2-illustrated-cas'].includes(options['--tag']))) {
    throw Error('PRODUCTION_BUILD_TAG_INVALID');
  }
  return options;
}

function structuralCheck(adapter, sourceRoot) {
  const upstream = JSON.parse(fs.readFileSync(path.join(adapter, 'source-manifest.json')));
  const editorial = JSON.parse(fs.readFileSync(path.join(adapter, 'editorial-manifest.json')));
  const pinned = POSTIZ_BASE;
  const dockerfile = fs.readFileSync(path.join(adapter, 'Dockerfile.production'), 'utf8').replace(/\r\n/g, '\n');
  const maxPatch = fs.readFileSync(path.join(adapter, 'patch-image.cjs'), 'utf8');
  if (upstream.upstream_version !== '2.26.0' ||
      upstream.upstream_commit !== '132859f32d854830ce44b509da87409c3ec10a77' ||
      upstream.security_status !== 'security-updated-test-candidate' ||
      !Array.isArray(upstream.security_findings) || upstream.security_findings.length !== 3 ||
      upstream.security_findings.some(item => item.status !== 'addressed_in_pinned_upstream') ||
      upstream.base_image !== pinned ||
      !dockerfile.includes('\nFROM ' + pinned + '\n') || editorial.typescript_version !== '5.5.4' ||
      Object.keys(editorial.sources).sort().join('|') !== ['apps/backend/src/api/api.module.ts', 'apps/frontend/src/components/layout/top.menu.tsx'].join('|')) {
    throw Error('PRODUCTION_BUILD_PINS_INVALID');
  }
  const profileSources = ['editorial.controller.ts', 'editorial.page.tsx', 'profiles.page.tsx',
    'editorial-panel.tsx', 'profiles-panel.tsx', 'editorial-form.ts', 'editorial.module.css'];
  if (!editorial.adapter_sources || Object.keys(editorial.adapter_sources).sort().join('|') !== profileSources.slice().sort().join('|')) {
    throw Error('PRODUCTION_ADAPTER_SOURCE_PINS_INVALID');
  }
  for (const [name, expected] of Object.entries(editorial.adapter_sources)) {
    if (!/^[a-f0-9]{64}$/.test(expected) || sourceHash(fs.readFileSync(path.join(adapter, name))) !== expected) {
      throw Error('PRODUCTION_ADAPTER_SOURCE_MISMATCH');
    }
  }
  for (const name of Object.keys(editorial.sources)) {
    if (name in upstream.sha256 || maxPatch.includes(name)) throw Error('PRODUCTION_BUILD_OVERLAYS_CONFLICT');
  }
  if (!upstream.sha256['apps/backend/src/api/routes/integrations.controller.ts']) throw Error('PRODUCTION_SECURITY_ROUTE_PIN_MISSING');
  const stages = ['node /adapter/patch-image.cjs', "planPatch('/app','/adapter',{...m,compiled:{}})",
    'node /adapter/patch-production-backend.cjs',
    'pnpm exec prisma generate --schema', 'pnpm --filter ./apps/backend build',
    'pnpm --filter ./apps/orchestrator build', 'node /adapter/patch-production-frontend.cjs',
    'pnpm --filter ./apps/frontend exec next build --webpack',
    'node /adapter/production-origin.cjs "$PUBLIC_ORIGIN" "$PRODUCTION_NOT_SECURED" "$PRODUCTION_ORIGIN_PROFILE"',
    'ENV NOT_SECURED=$PRODUCTION_NOT_SECURED',
    'COPY production-startup.cjs start-production.sh production-processes.config.cjs /adapter/',
    'node /adapter/production-startup.cjs --check /app',
    'ENTRYPOINT []', 'CMD ["/bin/sh", "/adapter/start-production.sh"]'];
  let previous = -1;
  for (const stage of stages) { const position = dockerfile.indexOf(stage); if (position <= previous) throw Error('PRODUCTION_BUILD_ORDER_INVALID'); previous = position; }
  if (!dockerfile.includes('planPatch') || /FROM max-postiz|prisma (?:db push|migrate)|COPY \. /.test(dockerfile)) throw Error('PRODUCTION_BUILD_RECIPE_INVALID');
  const pins = { ...upstream.sha256, ...editorial.sources, [UPSTREAM_NEXT_CONFIG]: UPSTREAM_NEXT_CONFIG_SHA256,
    [UPSTREAM_BACKEND_MAIN]: UPSTREAM_BACKEND_MAIN_SHA256 };
  if (Object.values(pins).some(value => !/^[a-f0-9]{64}$/.test(value))) throw Error('PRODUCTION_BUILD_PINS_INVALID');
  // Every copied adapter file must exist; COPY uses an explicit list, never private runtime.
  for (const line of dockerfile.split('\n').filter(line => line.startsWith('COPY '))) {
    for (const name of line.split(/\s+/).slice(1, -1)) {
      if (!/^[A-Za-z0-9_.-]+$/.test(name) || !fs.statSync(path.join(adapter, name)).isFile()) throw Error('PRODUCTION_BUILD_SOURCE_MISSING');
    }
  }
  const editorialCopy = dockerfile.split('\n').find(line => line.startsWith('COPY editorial-manifest.json ')) || '';
  if (profileSources.some(name => !editorialCopy.split(/\s+/).slice(2, -1).includes(name))) {
    throw Error('PRODUCTION_ADAPTER_COPY_MISSING');
  }
  if (sourceRoot) {
    const root = path.resolve(sourceRoot);
    const revision = spawnSync('git', ['-C', root, 'rev-parse', 'HEAD'], { encoding: 'utf8' });
    if (revision.status !== 0 || revision.stdout.trim() !== upstream.upstream_commit) {
      throw Error('PRODUCTION_UPSTREAM_REVISION_MISMATCH');
    }
    for (const [name, expected] of Object.entries(pins)) {
      const bytes = fs.readFileSync(path.join(root, name));
      const actual = sourceHash(bytes);
      if (actual !== expected) throw Error('PRODUCTION_UPSTREAM_SOURCE_MISMATCH');
      if (name === 'apps/backend/src/api/routes/integrations.controller.ts' &&
          !hasDashboardMethodAllowlist(new TextDecoder('utf-8', { fatal: true }).decode(bytes))) {
        throw Error('PRODUCTION_DASHBOARD_METHOD_ALLOWLIST_MISSING');
      }
    }
    startup.validateStartup(fs.realpathSync(root));
  }
  return { recipe: 'fresh-pinned-upstream-v1', upstream_source_pin_count: Object.keys(upstream.sha256).length,
    editorial_source_pin_count: Object.keys(editorial.sources).length,
    editorial_adapter_source_pin_count: Object.keys(editorial.adapter_sources).length,
    upstream_source_checked: Boolean(sourceRoot),
    startup_source_checked: Boolean(sourceRoot),
    frontend_config_source_pin_count: 1,
    backend_bootstrap_source_pin_count: 1,
    compiled_artifact_reused: false, full_native_rebuild_required: true, image_built: false,
    build_status: 'NOT_BUILT', runtime_verified: false,
    security_status: upstream.security_status, security_findings: upstream.security_findings,
    production_eligible: false };
}

function main(args, run = spawnSync, adapter = __dirname, environment = process.env) {
  const options = argumentsFor(args), checked = structuralCheck(adapter, options['--source-root']);
  if (options['--check']) return checked; // No Docker, network, files or services are changed.
  const pausedLayout = options['--paused-news-oci-layout'];
  if (!options['--test-only-upstream-candidate'] && !pausedLayout) throw Error('PRODUCTION_BUILD_TEST_ONLY_REQUIRED');
  if (!options['--source-root']) throw Error('PRODUCTION_BUILD_SOURCE_ROOT_REQUIRED');
  const originHost = new URL(options['--origin']).hostname;
  let baseContext = [];
  if (pausedLayout) {
    const port = options['--paused-news-registry-port'];
    if (options['--origin'] !== PAUSED_NEWS_ORIGIN || options['--tag'] !== PAUSED_NEWS_TAG) {
      throw Error('PRODUCTION_BUILD_PAUSED_NEWS_BINDING_INVALID');
    }
    if (!path.posix.isAbsolute(pausedLayout) || !/^\/[A-Za-z0-9._/-]+$/.test(pausedLayout) ||
        fs.realpathSync(pausedLayout) !== pausedLayout) throw Error('PRODUCTION_BUILD_OCI_LAYOUT_INVALID');
    const raw = fs.readFileSync(path.join(pausedLayout, 'blobs', 'sha256', POSTIZ_DIGEST.slice(7)));
    if ('sha256:' + crypto.createHash('sha256').update(raw).digest('hex') !== POSTIZ_DIGEST) {
      throw Error('PRODUCTION_BUILD_OCI_MANIFEST_MISMATCH');
    }
    baseContext = ['--build-context', `${POSTIZ_BASE}=docker-image://127.0.0.1:${port}/gitroomhq/postiz-app@${POSTIZ_DIGEST}`];
  } else {
    if (!['127.0.0.1', '[::1]'].includes(originHost)) throw Error('PRODUCTION_BUILD_TEST_ORIGIN_REQUIRED');
    if (!/-test-only$/i.test(options['--tag'])) throw Error('PRODUCTION_BUILD_TEST_TAG_REQUIRED');
  }
  const originProfile = options['--origin-profile'] || DEFAULT_ORIGIN_PROFILE;
  const cookieMode = securityForOrigin(options['--origin'], originProfile).not_secured;
  const overrides = new Set(['DOCKER_HOST', 'DOCKER_CONTEXT', 'DOCKER_TLS', 'DOCKER_TLS_VERIFY',
    'DOCKER_CERT_PATH', 'BUILDX_BUILDER', 'BUILDKIT_HOST']);
  const childEnv = { ...environment };
  for (const [name, value] of Object.entries(childEnv)) {
    if (name.toUpperCase() === 'PRODUCTION_ORIGIN_PROFILE') {
      if (value !== undefined && value !== originProfile) throw Error('PRODUCTION_ORIGIN_PROFILE_INVALID');
      delete childEnv[name];
    }
    if (['NOT_SECURED', 'PRODUCTION_NOT_SECURED'].includes(name.toUpperCase())) {
      if (value !== undefined && value !== cookieMode) throw Error('PRODUCTION_COOKIE_MODE_INVALID');
      delete childEnv[name];
    }
    if (overrides.has(name.toUpperCase())) {
      if (value !== undefined && value !== '') throw Error('PRODUCTION_DOCKER_ENV_OVERRIDE_FORBIDDEN');
      delete childEnv[name];
    }
  }
  const binary = process.platform === 'win32' ? 'docker.exe' : 'docker';
  const execute = params => run(binary, params, { encoding: 'utf8', env: childEnv });
  const selected = execute(['context', 'show']);
  const context = selected.stdout?.trim();
  if (selected.status !== 0 || !context || !/^[A-Za-z0-9][A-Za-z0-9_.-]{0,80}$/.test(context)) throw Error('PRODUCTION_DOCKER_UNAVAILABLE');
  const inspected = execute(['context', 'inspect', context, '--format', '{{json .Endpoints.docker.Host}}']);
  let endpoint;
  try { endpoint = JSON.parse(inspected.stdout); } catch { throw Error('PRODUCTION_DOCKER_LOCAL_REQUIRED'); }
  if (inspected.status !== 0 || !['unix:///var/run/docker.sock', 'npipe:////./pipe/docker_engine', 'npipe:////./pipe/dockerDesktopLinuxEngine'].includes(endpoint)) throw Error('PRODUCTION_DOCKER_LOCAL_REQUIRED');
  const docker = params => execute(['--context', context, ...params]);
  if (docker(['version', '--format', '{{.Server.Version}}']).status !== 0) throw Error('PRODUCTION_DOCKER_UNAVAILABLE');
  const tag = options['--tag'];
  if (docker(['image', 'inspect', '--format', '{{.Id}}', tag]).status === 0) throw Error('PRODUCTION_TAG_ALREADY_EXISTS');
  const absent = docker(['image', 'ls', '--quiet', '--no-trunc', '--filter', `reference=${tag}`]);
  if (absent.status !== 0) throw Error('PRODUCTION_DOCKER_UNAVAILABLE');
  if (absent.stdout.trim()) throw Error('PRODUCTION_TAG_ALREADY_EXISTS');
  const built = run(binary, ['--context', context, 'build', '--builder', 'default', '--network', 'none',
    ...baseContext,
    '--label', 'org.opencontainers.image.version=2.26.0',
    '--label', 'io.max-postiz.security-status=security-updated-test-candidate',
    '--file', path.join(adapter, 'Dockerfile.production'),
    '--build-arg', `PUBLIC_ORIGIN=${options['--origin']}`, '--build-arg', `PRODUCTION_NOT_SECURED=${cookieMode}`,
    '--build-arg', `PRODUCTION_ORIGIN_PROFILE=${originProfile}`,
    '--tag', tag, adapter], { stdio: 'inherit', env: childEnv });
  if (built.status !== 0) throw Error('PRODUCTION_BUILD_FAILED');
  return { ...checked, image_built: true, build_status: 'BUILT', tag, origin_profile: originProfile,
    test_only: true, runtime_verified: false };
}
module.exports = { argumentsFor, structuralCheck, main, sourceHash, hasDashboardMethodAllowlist };
if (require.main === module) {
  try { console.log(JSON.stringify(main(process.argv.slice(2)))); }
  catch (error) { console.error(/^[A-Z][A-Z0-9_]+$/.test(error.message) ? error.message : 'PRODUCTION_BUILD_INPUT_INVALID'); process.exitCode = 1; }
}
