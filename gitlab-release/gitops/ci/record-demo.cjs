const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const { rename } = require('node:fs/promises');
const { chromium } = require('/tmp/fawry-browser/node_modules/playwright');

async function recordArgoCD(context, page) {
  const argocd = 'https://localhost:8443';
  const initialPassword = execFileSync('kubectl', [
    '-n', 'argocd', 'get', 'secret', 'argocd-initial-admin-secret', '-o', 'jsonpath={.data.password}',
  ], { encoding: 'utf8' });
  const session = await context.request.post(`${argocd}/api/v1/session`, {
    data: { username: 'admin', password: Buffer.from(initialPassword, 'base64').toString('utf8') },
  });
  assert.equal(session.status(), 200, 'Argo CD login failed');
  const { token } = await session.json();
  assert.ok(token, 'Argo CD did not issue a session');
  await context.addCookies([{ name: 'argocd.token', value: token, url: argocd, secure: true, httpOnly: true }]);
  await page.goto(`${argocd}/applications`);
  for (const name of ['flaskapp-lab', 'mysql-lab']) {
    await page.getByText(name, { exact: true }).first().waitFor({ timeout: 30000 });
  }
  await page.screenshot({ path: 'evidence/argocd-applications.png' });
  await page.waitForTimeout(3500);
  for (const name of ['flaskapp-lab', 'mysql-lab']) {
    if (!page.url().endsWith('/applications')) await page.goto(`${argocd}/applications`);
    await page.getByText(name, { exact: true }).first().click();
    await page.getByText('Synced', { exact: true }).first().waitFor({ timeout: 20000 });
    await page.getByText('Healthy', { exact: true }).first().waitFor({ timeout: 20000 });
    await page.screenshot({ path: `evidence/argocd-${name}.png` });
    await page.waitForTimeout(3500);
  }
  console.log('Recorded both Synced and Healthy applications in the Argo CD UI.');
}

async function main() {
  const browser = await chromium.launch();
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    recordVideo: { dir: 'evidence', size: { width: 960, height: 540 } },
    viewport: { width: 960, height: 540 },
  });
  const page = await context.newPage();
  const url = 'http://localhost:8080/flask';
  const title = `K3s demo ${process.env.CI_PIPELINE_IID}`;
  const kubectl = (...args) => execFileSync('kubectl', ['-n', 'flaskapp-lab', ...args], { stdio: 'inherit' });
  try {
    await recordArgoCD(context, page);
    const response = await page.goto(url);
    assert.equal(response.status(), 200);
    await page.getByLabel('Wish').fill(title);
    await page.getByLabel('Description').fill('Written through the Flask Ingress and stored in MySQL.');
    await page.getByRole('button', { name: 'Add wish' }).click();
    await page.getByText(title, { exact: true }).waitFor();
    console.log('Browser write succeeded. Replacing the MySQL pod.');
    kubectl('delete', 'pod/mysql-0');
    kubectl('rollout', 'status', 'statefulset/mysql', '--timeout=180s');
    kubectl('rollout', 'status', 'deployment/flaskapp', '--timeout=180s');
    const deadline = Date.now() + 60_000;
    let persisted = false;
    while (Date.now() < deadline) {
      const result = await page.reload();
      persisted = result.status() === 200 && await page.getByText(title, { exact: true }).isVisible();
      if (persisted) break;
      await new Promise(resolve => setTimeout(resolve, 2_000));
    }
    assert.ok(persisted, 'The saved wish did not reappear after MySQL pod replacement.');
    await page.screenshot({ path: 'evidence/persistence.png' });
    console.log('Saved wish is visible after MySQL pod replacement.');
    const commands = [['get', 'nodes'], ['get', 'applications', '-n', 'argocd'], ['get', 'all', '-n', 'flaskapp-lab']];
    const transcript = commands.map(args =>
      `$ kubectl ${args.join(' ')}\n${execFileSync('kubectl', args, { encoding: 'utf8' })}`
    ).join('\n');
    await page.goto('about:blank');
    await page.evaluate(output => {
      const terminal = document.createElement('pre');
      terminal.style.cssText = 'font: 12px monospace; color: #eee; background: #172638; padding: 12px; white-space: pre-wrap';
      terminal.textContent = output;
      document.body.append(terminal);
    }, transcript);
    await page.screenshot({ path: 'evidence/cluster.png', fullPage: true });
    for (let section = 0; section < 3; section++) {
      await page.keyboard.press(section === 0 ? 'Home' : 'PageDown');
      await new Promise(resolve => setTimeout(resolve, 2100));
    }
  } finally {
    const video = page.video();
    await context.close();
    await browser.close();
    await rename(await video.path(), 'evidence/fawry-two-node-demo.webm');
  }
}

main().catch(error => {
  console.error(error.message);
  process.exitCode = 1;
});
