import { expect, test, type Page } from '@playwright/test';
import type { Graph, RunDetail, RunEvent, Workflow } from '../lib/api';
import { newFlow, signIn, startRun } from './flow-actions';

const callbackDestination = 'https://127.0.0.1/tickets';
const localModel = process.env.AGENTFLOW_E2E_OLLAMA === '1';
const terminalTimeout = 45_000;

async function publish(page: Page, version = 1) {
  await page.getByRole('button', { name: 'Publicar', exact: true }).click();
  await expect(page.getByText(`Versión ${version} publicada.`, { exact: true })).toBeVisible();
}

function currentId(page: Page) {
  const id = new URL(page.url()).hash.split('/').at(-1);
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

async function replaceGraph(page: Page, graph: Graph) {
  // Seed stable graph IDs through the authenticated API. The browser still publishes and runs the graph.
  const path = `/api/v1/workflows/${currentId(page)}`;
  const response = await page.request.get(path);
  await expect(response).toBeOK();
  const workflow: Workflow = await response.json();
  const draft = await page.request.put(`${path}/draft`, {
    headers: { Origin: new URL(page.url()).origin },
    data: { revision: workflow.revision, name: workflow.name, description: workflow.description, graph },
  });
  await expect(draft).toBeOK();
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Inspector' })).toBeVisible();
}

async function decide(page: Page, action: 'Aprobar' | 'Rechazar') {
  await page.getByRole('button', { name: action, exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Confirmar decisión' }).click();
}

async function expectOutput(page: Page, expected: unknown) {
  await expect(page.getByText('Ejecución completada', { exact: true })).toBeVisible({ timeout: terminalTimeout });
  const summary = page.getByText('Resultado', { exact: true });
  await summary.click();
  const output = page.locator('details').filter({ has: summary }).locator('pre');
  await expect(output).toBeVisible();
  expect(JSON.parse(await output.innerText())).toEqual(expected);
  const run = await runDetail(page);
  expect(run.artifacts).toHaveLength(1);
  expect(run.artifacts[0].sha256).toMatch(/^[a-f0-9]{64}$/);
  return run;
}

test.describe('UC02 · Triage de soporte con Ollama real', () => {
  test.skip(!localModel, 'Enable with AGENTFLOW_E2E_OLLAMA=1.');

  for (const scenario of [
    {
      label: 'Falla de acceso individual',
      ticket: 'Tras cambiar mi contraseña no me llega el correo para recuperar mi cuenta. Mis colegas siguen entrando y los pedidos se procesan con normalidad.',
      priority: 'normal',
    },
    {
      label: 'Información incompleta',
      ticket: 'Revisar el ticket 778 cuando tengan tiempo. Todavía no tengo información sobre qué pasó ni a quién afecta.',
      priority: 'unknown',
    },
  ]) {
    test(scenario.label, async ({ page }) => {
      await signIn(page);
      await newFlow(page, `Mesa de ayuda · ${scenario.label}`, 'support_ai');
      await publish(page);
      const input = { ticket: scenario.ticket };
      await startRun(page, input);
      await expect(page.getByText('Ejecución completada', { exact: true })).toBeVisible({ timeout: terminalTimeout });
      const run = await runDetail(page);
      expect(run.input).toEqual(input);
      expect(run.result).toEqual({ priority: scenario.priority, summary: expect.any(String) });
      expect(run.approvals).toHaveLength(0);
      expect(run.artifacts).toHaveLength(1);
      expect(run.attempts).toContainEqual(expect.objectContaining({ node_id: 'review', status: 'skipped' }));
      expect(await runEvents(page)).toContainEqual(expect.objectContaining({
        node_id: 'classify', type: 'node.succeeded',
        data: expect.objectContaining({ model: expect.any(String), output_tokens: expect.any(Number) }),
      }));
    });
  }

  for (const scenario of [
    {
      label: 'Caída de cobros confirmada',
      ticket: 'Desde las 09:10 el procesador de pagos de producción rechaza todas las compras. Afecta la web y todas las sucursales. El equipo de operaciones confirmó la caída en dos regiones.',
      action: 'Aprobar' as const,
    },
    {
      label: 'Incidente rechazado en revisión',
      ticket: 'Se confirmó que se perdieron todos los pedidos de esta semana en la base de producción. La réplica también está vacía y el último respaldo verificable es del lunes.',
      action: 'Rechazar' as const,
    },
  ]) {
    test(scenario.label, async ({ page }) => {
      await signIn(page);
      await newFlow(page, `Incidentes · ${scenario.label}`, 'support_ai');
      await publish(page);
      await startRun(page, { ticket: scenario.ticket });
      await expect(page.getByRole('button', { name: scenario.action, exact: true })).toBeVisible({ timeout: terminalTimeout });
      const paused = await runDetail(page);
      expect(paused.status).toBe('waiting_approval');
      expect(paused.approvals).toHaveLength(1);
      expect(paused.approvals[0].review.payload).toEqual({ priority: 'critical', summary: expect.any(String) });
      expect(paused.artifacts).toHaveLength(0);
      expect(paused.attempts.some(({ node_id }) => node_id === 'output')).toBe(false);
      await page.reload();
      await decide(page, scenario.action);
      if (scenario.action === 'Aprobar') {
        const completed = await expectOutput(page, paused.approvals[0].review.payload);
        expect(completed.approvals[0].status).toBe('approved');
      } else {
        await expect(page.getByText('La revisión se rechazó.', { exact: false }).first()).toBeVisible();
        await expect(page.getByText('Ejecución fallida', { exact: true })).toBeVisible();
        const rejected = await runDetail(page);
        expect(rejected.error_code).toBe('APPROVAL_REJECTED');
        expect(rejected.approvals[0].status).toBe('rejected');
        expect(rejected.artifacts).toHaveLength(0);
      }
    });
  }

  test('Modelo ausente en una instalación nueva', async ({ page }) => {
    await signIn(page);
    await newFlow(page, 'Soporte · modelo faltante', 'support_ai');
    await page.getByLabel('Modelo de Ollama').fill('agentflow-modelo-de-prueba-no-instalado:0');
    await publish(page);
    await startRun(page, { ticket: 'La factura del mes contiene un cargo que necesito revisar.' });
    await expect(page.getByText('El modelo configurado no está instalado en Ollama.', { exact: false }).first())
      .toBeVisible({ timeout: terminalTimeout });
    const run = await runDetail(page);
    expect(run.status).toBe('failed');
    expect(run.error_code).toBe('MODEL_NOT_INSTALLED');
    expect(run.attempts.filter(({ node_id }) => node_id === 'classify')).toHaveLength(1);
    expect(run.artifacts).toHaveLength(0);
  });
});

test('UC03 · El operador cancela un pedido que seguía en revisión', async ({ page }) => {
  await signIn(page);
  await newFlow(page, 'Despacho · pedido cancelado');
  await publish(page);
  await startRun(page, { ticket: 'El operador necesita detener el despacho del pedido AF-3011 antes de la revisión.', priority: 'critical' });
  await expect(page.getByRole('button', { name: 'Aprobar', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Cancelar', exact: true }).click();
  await page.getByRole('dialog', { name: 'Cancelar ejecución' }).getByRole('button', { name: 'Confirmar' }).click();
  await expect(page.getByText('Ejecución cancelada', { exact: true })).toBeVisible();
  const run = await runDetail(page);
  expect(run.status).toBe('cancelled');
  expect(run.approvals[0].status).toBe('cancelled');
  expect(run.artifacts).toHaveLength(0);
});

test('UC01 · Un despacho combina dos ramas y conserva la versión al reejecutar', async ({ page }) => {
  await signIn(page);
  await newFlow(page, 'Despacho · emisión de guía', 'blank');
  const graph: Graph = {
    nodes: [
      { id: 'orden', type: 'trigger', label: 'Pedido confirmado', position: { x: 0, y: 0 } },
      { id: 'preparacion', type: 'transform', label: 'Identificar el pedido', position: { x: 260, y: -120 },
        config: { operation: 'select', path: 'pedido' } },
      { id: 'transporte', type: 'transform', label: 'Elegir transporte', position: { x: 260, y: 120 },
        config: { operation: 'select', path: 'entrega' } },
      { id: 'guia', type: 'transform', label: 'Componer la guía', position: { x: 520, y: 0 }, config: {
        operation: 'template',
        template: { id: '$value.preparacion.id', cantidad: '$value.preparacion.unidades', destino: '$value.transporte.localidad', estado: 'pendiente' },
      } },
      { id: 'salida', type: 'output', label: 'Registrar guía', position: { x: 780, y: 0 } },
    ],
    edges: [
      { id: 'e1', source: 'orden', target: 'preparacion' },
      { id: 'e2', source: 'orden', target: 'transporte' },
      { id: 'e3', source: 'preparacion', target: 'guia' },
      { id: 'e4', source: 'transporte', target: 'guia' },
      { id: 'e5', source: 'guia', target: 'salida' },
    ],
  };
  await replaceGraph(page, graph);
  const editorUrl = page.url();
  await page.getByRole('button', { name: 'Validar', exact: true }).click();
  await expect(page.getByText('El grafo es válido.')).toBeVisible();
  await publish(page);
  const input = { pedido: { id: 'AF-3011', unidades: 3 }, entrega: { localidad: 'Rosario' } };
  const expected = { id: 'AF-3011', cantidad: 3, destino: 'Rosario', estado: 'pendiente' };
  await startRun(page, input);
  const firstUrl = page.url();
  const first = await expectOutput(page, expected);
  const events = await runEvents(page);
  const join = events.find((item) => item.type === 'node.started' && item.node_id === 'guia')!;
  for (const parent of ['preparacion', 'transporte']) {
    expect(events.find((item) => item.type === 'node.succeeded' && item.node_id === parent)!.seq).toBeLessThan(join.seq);
  }

  await page.goto(editorUrl);
  await page.getByLabel('Nodo seleccionado').selectOption('guia');
  const template = page.getByLabel('Plantilla JSON');
  const mapping = JSON.parse(await template.inputValue());
  await template.fill(JSON.stringify({ ...mapping, estado: 'listo' }));
  await publish(page, 2);
  await startRun(page, input);
  const second = await expectOutput(page, { ...expected, estado: 'listo' });
  expect(second.version).toBe(2);
  expect(second.version_id).not.toBe(first.version_id);

  await page.goto(firstUrl);
  await page.getByRole('button', { name: 'Reejecutar versión' }).click();
  await expect(page.getByRole('button', { name: 'Ver corrida original' })).toBeVisible();
  const replay = await expectOutput(page, expected);
  expect(replay.id).not.toBe(first.id);
  expect(replay.origin_id).toBe(first.id);
  expect(replay.version_id).toBe(first.version_id);
  expect(replay.input).toEqual(input);
});

test('UC03 · Una aprobación no habilita un destino de red privado', async ({ page }) => {
  test.skip(!process.env.AGENTFLOW_TEST_ROOT, 'Requires the isolated browser runner connector fixture.');
  await signIn(page);
  await newFlow(page, 'Incidentes · entrega a receptor', 'blank');
  await replaceGraph(page, {
    nodes: [
      { id: 'incidente', type: 'trigger', label: 'Informe recibido', position: { x: 0, y: 0 } },
      { id: 'revision', type: 'approval', label: 'Revisar informe', position: { x: 260, y: 0 } },
      { id: 'envio', type: 'http', label: 'Entregar el informe', position: { x: 520, y: 0 }, config: { connector: 'receptor-local-prueba' } },
      { id: 'salida', type: 'output', label: 'Registrar recepción', position: { x: 780, y: 0 } },
    ],
    edges: [
      { id: 'e1', source: 'incidente', target: 'revision' },
      { id: 'e2', source: 'revision', target: 'envio' },
      { id: 'e3', source: 'envio', target: 'salida' },
    ],
  });
  await publish(page);
  const input = { incidente: 'AF-6041', clase: 'interrupción de servicio' };
  await startRun(page, input);
  await expect(page.getByText(callbackDestination, { exact: true })).toBeVisible();
  const pending = await runDetail(page);
  expect(pending.status).toBe('waiting_approval');
  expect(pending.approvals[0].review.payload).toEqual(input);
  expect(pending.attempts.some(({ node_id }) => node_id === 'envio')).toBe(false);
  await decide(page, 'Aprobar');
  await expect(page.getByText('El conector resolvió una dirección no permitida.', { exact: false }).first()).toBeVisible();
  const blocked = await runDetail(page);
  expect(blocked.status).toBe('failed');
  expect(blocked.error_code).toBe('CONNECTOR_ADDRESS_BLOCKED');
  expect(blocked.artifacts).toHaveLength(0);
});

test('UC02 · Sin Ollama, la ejecución agota dos reintentos y muestra el error', async ({ page }) => {
  test.skip(process.env.AGENTFLOW_E2E_OLLAMA_OFFLINE !== '1', 'Requires the isolated offline Ollama run.');
  await signIn(page);
  await newFlow(page, 'Soporte · servicio de IA detenido', 'support_ai');
  await publish(page);
  await startRun(page, { ticket: 'No figura el pago de la factura de este mes en mi cuenta.' });
  await expect(page.getByText('Ejecución fallida', { exact: true })).toBeVisible({ timeout: terminalTimeout });
  const run = await runDetail(page);
  expect(run.error_code).toBe('MODEL_UNAVAILABLE');
  expect(run.artifacts).toHaveLength(0);
  expect(run.attempts.filter(({ node_id }) => node_id === 'classify').map(({ attempt }) => attempt)).toEqual([1, 2, 3]);
  const scheduled = (await runEvents(page)).filter(({ type }) => type === 'node.retry_scheduled');
  expect(scheduled.map(({ data }) => data.delay_seconds)).toEqual([1, 2]);
});
