import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { mkdir } from 'node:fs/promises';
import { homedir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { setTimeout } from 'node:timers/promises';

const installation = process.env.AEGIS_PLAYWRIGHT_DIR ?? join(homedir(), '.aegis/browser-mcp');
const { chromium } = await import(pathToFileURL(join(installation, 'node_modules/playwright/index.mjs')));
const root = fileURLToPath(new URL('../../../', import.meta.url));

const base = 'http://127.0.0.1:3300';
const settings = base + '/?workspace=settings&section=ai';
const password = 'Synthetic-Aegis-Acceptance-2026!';
const initialKey = 'synthetic-only-aegis-browser-key-initial';
const replacementKey = 'synthetic-only-aegis-browser-key-replacement';
const evidence = process.env.AEGIS_EVIDENCE ?? join(homedir(), 'Downloads/Aegis_Test_Evidence');
await mkdir(evidence, { recursive: true, mode: 0o700 });
const endpoint = '/api/agent/settings/provider-credentials';
const docker = (...args) => execFileSync('docker', [
  'compose', '--project-directory', root, '-p', 'aegis-browser-synthetic',
  '-f', join(root, 'deploy/browser-test.compose.yaml'), ...args,
], {stdio:['ignore','pipe','pipe'],encoding:'utf8'});
const browser = await chromium.launch({
  channel:'chrome', headless:true, chromiumSandbox:true,
  proxy:{server:'http://127.0.0.1:9',bypass:'<-loopback>,127.0.0.1:3300'},
});
const context = await browser.newContext({serviceWorkers:'block', reducedMotion:'reduce',viewport:{width:1440,height:900}});
await context.route('**/*', route => new URL(route.request().url()).origin === base ? route.continue() : route.abort());
const page = await context.newPage();
const failed = new Set();
let consoleErrors = 0;
page.on('console', msg => { if (msg.type() === 'error') consoleErrors++; });
page.on('pageerror', () => { consoleErrors++; });
page.on('response', response => {
  if (response.status() >= 400) failed.add(response.status() + ' ' + new URL(response.url()).pathname);
});
page.on('requestfailed', request => failed.add('failed ' + new URL(request.url()).pathname));
const providerName = process.env.AEGIS_SYNTHETIC_PROVIDER_NAME ?? 'OpenRouter';
const provider = page.getByRole('article', {name:providerName,exact:true});
const modal = page.locator('.as-provider-dialog');
const reveal = modal.getByLabel('Revealed credential');
const auth = modal.getByLabel('Owner password');
const btn = (target, name) => target.getByRole('button',{name,exact:true});
async function login() {
  await page.goto(settings);
  const owner = btn(page, 'Owner Login');
  await btn(page, 'Get started').click({timeout:20000});
  await page.getByLabel('Username',{exact:true}).fill('browser-fixture', {timeout:20000});
  await page.getByLabel('Password',{exact:true}).fill(password);
  await owner.click();
  await btn(page,'Sign out').first().waitFor({timeout:12000});
  await page.goto(settings);
  await btn(provider,'Set credential').waitFor({timeout:12000});
}
async function doAction(action, submit, key) {
  await btn(provider, action).click();
  if (key) {
    const input = modal.getByLabel('API key');
    assert.equal(await input.getAttribute('type'), 'password');
    await input.fill(key);
  }
  assert.equal(await auth.getAttribute('type'), 'password');
  await auth.fill(password);
  await btn(modal, submit).click();
  await modal.waitFor({state:'hidden'});
}
async function assertNoSecretMetadata() {
  const result = await page.evaluate(async path => {
    const session = await fetch('/api/auth/session',{cache:'no-store'});
    const res = await fetch(path, {method:'POST',headers:{'content-type':'application/json','x-aegis-session-binding':session.headers.get('x-aegis-session-binding')},body:JSON.stringify({action:'list'})});
    return {status:res.status, body:await res.text(), persisted:JSON.stringify([localStorage,sessionStorage])};
  },endpoint);
  assert.equal(result.status,200);
  for (const secret of [initialKey,replacementKey,password]) assert(!result.body.includes(secret) && !result.persisted.includes(secret));
}
async function assertLayout() {
  assert(await page.evaluate(() => {
    const root = document.documentElement;
    const cards = Array.from(document.querySelectorAll('.as-provider'));
    return root.scrollWidth <= root.clientWidth + 1 &&
      cards.length === 5 && cards.every(card => card.scrollWidth <= card.clientWidth + 1);
  }));
}

async function waitForGateway() {
  const probe = [
    'import ssl, urllib.request',
    'tls = ssl.create_default_context(cafile="/rpc-config/ca.crt")',
    'urllib.request.urlopen("https://ai-gateway:8443/health", context=tls, timeout=2).close()',
  ].join('\n');
  for (let attempt = 0; attempt < 10; attempt++) {
    try {
      docker('exec', '-T', 'ai-gateway', 'python', '-c', probe);
      return;
    } catch {
      await setTimeout(1000);
    }
  }
  throw new Error('Synthetic vault gateway did not become ready after restart');
}
try {
  await login();
  assert.equal(await page.getByText('Automatic fallback',{exact:true}).count(),1);
  await assertLayout();
  await page.screenshot({path:join(evidence,'provider-settings-desktop.png')});
  await btn(provider,'Set credential').click();
  const bounds = await modal.boundingBox();
  assert(bounds && bounds.width < 500);
  await page.screenshot({path:join(evidence,'provider-configure-empty.png')});
  await page.keyboard.press('Escape');
  await modal.waitFor({state:'hidden'});
  await doAction('Set credential','Authenticate and save',initialKey);
  await provider.getByText('Stored',{exact:false}).waitFor();
  await doAction('Replace','Authenticate and save',replacementKey);
  await btn(provider,'Reveal').click();
  await auth.fill('synthetic-incorrect-password');
  await btn(modal,'Authenticate and reveal').click();
  await modal.getByRole('alert').waitFor();
  assert.equal(await reveal.count(),0);
  await auth.fill(password);
  await btn(modal,'Authenticate and reveal').click();
  await reveal.waitFor();
  assert.equal(await reveal.evaluate((node, expected) => node.textContent === expected,replacementKey),true);
  await modal.waitFor({state:'hidden',timeout:34000});
  assert.equal(await reveal.count(),0);
  await assertNoSecretMetadata();
  console.log('PASS configure, replace, masking, wrong-password rejection, reveal, automatic remasking and ordinary data redaction');

  docker('restart','ai-gateway');
  await waitForGateway();
  await page.reload();
  await provider.getByText('Stored',{exact:false}).waitFor({timeout:15000});
  await btn(provider,'Connection details').click();
  await modal.getByText('Runtime status',{exact:true}).waitFor();
  await btn(modal,'Close dialog').click();
  await modal.waitFor({state:'hidden'});
  await page.setViewportSize({width:390,height:844});
  const theme = btn(page,'Toggle color theme').first();
  const beforeTheme = await page.locator('.app-shell').getAttribute('data-theme');
  await theme.click();
  await page.waitForFunction(before => document.querySelector('.app-shell')?.dataset.theme !== before,beforeTheme);
  await assertLayout();
  await provider.scrollIntoViewIfNeeded();
  await page.screenshot({path:join(evidence,'provider-settings-mobile.png')});
  await btn(provider,'Reveal').click();
  const mobileDialog = await modal.boundingBox();
  assert(mobileDialog && mobileDialog.x >= 0 && mobileDialog.x + mobileDialog.width <= 390);
  await page.screenshot({path:join(evidence,'provider-authentication-empty-mobile.png')});
  await btn(modal,'Cancel').click();
  await modal.waitFor({state:'hidden'});
  await doAction('Remove','Authenticate and remove');
  await provider.getByText('Not configured',{exact:true}).waitFor();
  await btn(page,'Sign out').click();
  await btn(page,'Get started').waitFor({timeout:15000});
  const signedOut = await page.evaluate(async path => (
    await fetch(path,{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({action:'list'})})
  ).status,endpoint);
  assert.equal(signedOut,401);
  await btn(page,'Get started').click({timeout:15000});
  await btn(page,'Explore as Guest').click({timeout:15000});
  await btn(page,'End session').waitFor({timeout:20000});
  await page.goto(base);
  await btn(page,'End session').waitFor({timeout:20000});
  const guest = await page.evaluate(async path => {
    const session = await fetch('/api/auth/session',{cache:'no-store'});
    const {role} = await session.json();
    const response = await fetch(path,{
      method:'POST',
      headers:{'content-type':'application/json','x-aegis-session-binding':session.headers.get('x-aegis-session-binding')},
      body:JSON.stringify({action:'list'}),
    });
    return {role,status:response.status};
  },endpoint);
  assert.deepEqual(guest,{role:'guest',status:403});
  console.log('PASS restart persistence, details, mobile layout, theme toggle, removal, logout denial and Guest denial');
  console.log('Failed requests by status and path:', JSON.stringify([...failed]));
  console.log('Console errors:',consoleErrors);
  const logs = docker('logs','--no-color','backend','ai-gateway','frontend');
  assert(![initialKey,replacementKey,password].some(secret => logs.includes(secret)));
  console.log('PASS fixture secrets absent from service logs');
} catch (error) {
  console.log('Failed requests:', JSON.stringify([...failed]));
  throw error;
} finally {
  await browser.close();
}
