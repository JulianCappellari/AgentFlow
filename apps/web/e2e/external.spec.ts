import { expect, test, type Page } from '@playwright/test';
import type { Graph, RunDetail, RunEvent, Workflow } from '../lib/api';
import { newFlow, signIn, startRun } from './flow-actions';

// Opt-in: scripts/test-browser.py maps these aliases to httpbin.org when AGENTFLOW_E2E_EXTERNAL=1.
// Only synthetic payloads leave the machine.
test.skip(process.env.AGENTFLOW_E2E_EXTERNAL !== '1', 'Enable with AGENTFLOW_E2E_EXTERNAL=1.');
test.setTimeout(120_000);
const terminal = { timeout: 45_000 };

function currentId(page: Page) {
  const id = new URL(page.url()).hash.split('/').at(-1)!;
  expect(id).toMatch(/^[0-9a-f-]{36}$/i);
  return id;
}

async function runDetail(page: Page): Promise<RunDetail> {
  const response = await page.request.get(`/api/v1/runs/${currentId(page)}`);
  await expect(response).toBeOK();
  return response.json();
}

async function runEvents(page: Page): Promise<RunEvent[]> {
  const response = await page.request.get(`/api/v1/runs/${currentId(page)}/events`);
  await expect(response).toBeOK();
  return response.json();
}

async function deliveryFlow(page: Page, name: string, connector: string, credential?: string) {
  await newFlow(page, name, 'blank');
  const graph: Graph = {
    nodes: [
      { id: 'aviso', type: 'trigger', label: 'Aviso recibido', position: { x: 0, y: 0 } },
      { id: 'revision', type: 'approval', label: 'Revisar envío', position: { x: 260, y: 0 } },
      { id: 'envio', type: 'http', label: 'Enviar al receptor', position: { x: 520, y: 0 },
        config: credential ? { connector, credential_id: credential } : { connector } },
      { id: 'salida', type: 'output', label: 'Registrar comprobante', position: { x: 780, y: 0 } },
    ],
    edges: [
      { id: 'e1', source: 'aviso', target: 'revision' },
      { id: 'e2', source: 'revision', target: 'envio' },
      { id: 'e3', source: 'envio', target: 'salida' },
    ],
  };
  const path = `/api/v1/workflows/${currentId(page)}`;
  const workflow: Workflow = await (await page.request.get(path)).json();
  const draft = await page.request.put(`${path}/draft`, {
    headers: { Origin: new URL(page.url()).origin },
    data: { revision: workflow.revision, name: workflow.name, description: workflow.description, graph },
  });
  await expect(draft).toBeOK();
  await page.reload();
  await page.getByRole('button', { name: 'Publicar', exact: true }).click();
  await expect(page.getByText('Versión 1 publicada.', { exact: true })).toBeVisible();
}

async function approve(page: Page) {
  await page.getByRole('button', { name: 'Aprobar', exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Confirmar decisión' }).click();
}

async function reconcile(page: Page, choice: 'Lo recibió' | 'No lo recibió') {
  await page.getByRole('button', { name: choice, exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Confirmar', exact: true }).click();
}

const input = { aviso: 'AF-7720', detalle: 'Ticket sintético de prueba de entrega' };

test('Entrega real a un receptor HTTPS externo con credencial y reejecución sin duplicar', async ({ page }) => {
  await signIn(page);
  const credential = await page.request.post('/api/v1/credentials', {
    headers: { Origin: new URL(page.url()).origin },
    data: { name: 'Token sintético', connector: 'eco-externo', token: 'token-sintetico-e2e' },
  });
  await expect(credential).toBeOK();
  await deliveryFlow(page, 'Entrega · receptor externo', 'eco-externo', (await credential.json()).id);
  await startRun(page, input);
  await expect(page.getByText('https://httpbin.org/post', { exact: true })).toBeVisible();
  await approve(page);
  await expect(page.getByText('Ejecución completada', { exact: true })).toBeVisible(terminal);
  const first = await runDetail(page);
  expect(first.result).toEqual({ status: 200, idempotency_key: expect.stringMatching(/^[a-f0-9]{64}$/) });
  expect(first.effects).toEqual([expect.objectContaining({ status: 'succeeded', reconciled_at: null })]);

  await page.getByRole('button', { name: 'Reejecutar versión' }).click();
  await expect(page.getByRole('button', { name: 'Ver corrida original' })).toBeVisible();
  await approve(page);
  await expect(page.getByText('Ejecución completada', { exact: true })).toBeVisible(terminal);
  const replay = await runDetail(page);
  expect(replay.result).toEqual(first.result);
  expect(await runEvents(page)).toContainEqual(expect.objectContaining({
    type: 'node.succeeded', node_id: 'envio', data: expect.objectContaining({ reused: true }),
  }));
  expect((await runEvents(page)).some(({ type }) => type === 'effect.intent_recorded')).toBe(false);
});

test('Un error 500 del receptor queda por reconciliar y se resuelve desde la interfaz', async ({ page }) => {
  await signIn(page);
  await deliveryFlow(page, 'Entrega · receptor con error', 'eco-error');
  await startRun(page, input);
  await approve(page);
  await expect(page.getByRole('heading', { name: 'Confirmá si el destino recibió el envío' })).toBeVisible(terminal);
  const unknown = await runDetail(page);
  expect(unknown.status).toBe('unknown');
  expect(unknown.error_code).toBe('EFFECT_UNCONFIRMED');
  await expect(page.getByText(unknown.effects[0].idempotency_key, { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Reejecutar versión' })).toHaveCount(0);

  await reconcile(page, 'No lo recibió');
  await expect(page.getByText('Ejecución fallida', { exact: true })).toBeVisible(terminal);
  expect((await runDetail(page)).error_code).toBe('EFFECT_NOT_DELIVERED');

  // The replay needs a new approval and resends with the same idempotency key; the receiver fails again.
  await page.getByRole('button', { name: 'Reejecutar versión' }).click();
  await expect(page.getByRole('button', { name: 'Ver corrida original' })).toBeVisible();
  await approve(page);
  await expect(page.getByRole('heading', { name: 'Confirmá si el destino recibió el envío' })).toBeVisible(terminal);
  const again = await runDetail(page);
  expect(again.effects[0].idempotency_key).toBe(unknown.effects[0].idempotency_key);
  await reconcile(page, 'Lo recibió');
  await expect(page.getByText('Ejecución completada', { exact: true })).toBeVisible(terminal);
  const resolved = await runDetail(page);
  expect(resolved.result).toEqual(expect.objectContaining({ status: 'reconciled', delivered: true }));
  expect(resolved.effects[0]).toEqual(expect.objectContaining({ status: 'succeeded', reconciled_at: expect.any(String) }));
  expect(resolved.artifacts).toHaveLength(1);
});

test('Un receptor que no responde a tiempo deja el envío por reconciliar', async ({ page }) => {
  await signIn(page);
  await deliveryFlow(page, 'Entrega · receptor lento', 'eco-lento');
  await startRun(page, input);
  await approve(page);
  await expect(page.getByRole('heading', { name: 'Confirmá si el destino recibió el envío' })).toBeVisible(terminal);
  const run = await runDetail(page);
  expect(run.status).toBe('unknown');
  expect(run.error_code).toBe('EFFECT_UNCONFIRMED');
  expect(run.attempts.filter(({ node_id }) => node_id === 'envio')).toHaveLength(1);
  // The intent is recorded before the request; the outcome is only settled after the 10 s read timeout.
  const events = await runEvents(page);
  const intent = events.find(({ type }) => type === 'effect.intent_recorded')!;
  const settled = events.find(({ type, node_id }) => type === 'node.unknown' && node_id === 'envio')!;
  expect(Date.parse(settled.created_at) - Date.parse(intent.created_at)).toBeGreaterThan(9_000);
  await reconcile(page, 'Lo recibió');
  await expect(page.getByText('Ejecución completada', { exact: true })).toBeVisible(terminal);
});
