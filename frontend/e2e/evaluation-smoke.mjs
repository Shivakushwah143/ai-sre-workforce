import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {test} from 'node:test';
import {fileURLToPath} from 'node:url';
import {chromium} from 'playwright';

test('expert review persists through the real API and displays calibration on reload', {timeout: 45000}, async () => {
  const script = fileURLToPath(new URL('../../scripts/evaluation_ui_fixture.py', import.meta.url));
  const env = {...process.env, GROQ_API_KEY: '', SRE_EVAL_SAMPLE_RATE: '1'};
  const server = spawn(process.env.SRE_E2E_PYTHON || 'python', [script], {env, stdio: ['ignore', 'pipe', 'pipe']});
  let browser;
  try {
    const url = await new Promise((resolve, reject) => {
      let stdout = '', stderr = '';
      const deadline = setTimeout(() => reject(Error('Fixture did not start')), 15000);
      server.stdout.on('data', chunk => {
        stdout += chunk;
        const match = stdout.match(/SRE_EVAL_URL=(http:\/\/127\.0\.0\.1:\d+)\r?\n/);
        if (match) {
          clearTimeout(deadline);
          resolve(match[1]);
        }
      });
      server.stderr.on('data', chunk => {stderr += chunk;});
      server.once('error', err => {clearTimeout(deadline); reject(err);});
      server.once('exit', code => {
        clearTimeout(deadline);
        reject(new Error(`Fixture exited ${code}: ${stderr}`));
      });
    });
    browser = await chromium.launch({executablePath: process.env.SRE_E2E_CHROMIUM || undefined, timeout: 10000});
    const page = await browser.newPage();
    page.setDefaultTimeout(10000);
    await page.goto(url);
    await page.getByLabel('Access token').fill('r'.repeat(32));
    await page.getByRole('button', {name: 'Connect'}).click();
    await page.getByRole('heading', {name: 'Online evaluation'}).waitFor();
    assert.equal(await page.getByRole('button', {name: 'Incidents', exact: true}).count(), 0);
    await page.getByRole('button', {name: 'Open expert review'}).click();
    for (const dimension of ['correctness', 'faithfulness', 'remediation']) {
      await page.getByLabel(dimension, {exact: true}).selectOption('2');
    }
    await page.getByLabel('Review annotation').fill('Observed rollout and time correlation.');
    await page.getByLabel('Flag for golden dataset curation').check();
    await page.getByRole('button', {name: 'Record review'}).click();
    await page.getByText('Dataset candidate', {exact: false}).last().waitFor();
    await page.reload();
    await page.getByText('1 paired reviews', {exact: false}).first().waitFor();
    assert.equal(await page.getByRole('button', {name: 'Open expert review'}).count(), 0);
  } finally {
    try { if (browser) await browser.close(); }
    finally { server.kill(); }
  }
});
