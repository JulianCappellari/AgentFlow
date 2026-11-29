import { expect, test, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import { mkdir } from 'node:fs/promises';
import { resolve } from 'node:path';
import { newFlow, signIn, startRun } from './flow-actions';

async function capture(page: Page, name: string) {
  const out = process.env.AGENTFLOW_CAPTURE_DIR;
  if (!out) return;
  await mkdir(resolve(out), { recursive: true });
  await page.screenshot({ path: resolve(out, name), fullPage: true, animations: 'disabled' });
}

test('publish, execute, approve and inspect the real result', async ({ page }) => {
  const faults: string[] = [];
  page.on('pageerror', (error) => faults.push(error.message));
  await signIn(page);
  await newFlow(page, 'Soporte determinista E2E');
  await page.getByRole('button', { name: 'Validar', exact: true }).click();
  await expect(page.getByText('El grafo es válido.')).toBeVisible();
  await page.getByRole('button', { name: 'Publicar', exact: true }).click();
  await expect(page.getByText('Versión 1 publicada.')).toBeVisible();
  await capture(page, 'editor-published.png');
  await startRun(page);
  await expect(page.getByText('Aprobación solicitada')).toBeVisible();
  await capture(page, 'approval-pending.png');
  await page.getByRole('button', { name: 'Aprobar', exact: true }).click();
  await page.getByRole('button', { name: 'Confirmar decisión' }).click();
  await expect(page.getByText('Ejecución completada')).toBeVisible();
  await page.getByText('Resultado', { exact: true }).click();
  const result = page.locator('details').filter({ has: page.getByText('Resultado', { exact: true }) });
  await expect(result.getByText(/"priority": "critical"/)).toBeVisible();
  const artifact = page.getByText(/SHA-256/);
  await expect(artifact).toBeVisible();
  expect(faults).toEqual([]);
  await capture(page, 'execution-1280.png');
});

test('reject an invalid graph and create a connection using the inspector', async ({ page }) => {
  await signIn(page);
  await newFlow(page, 'Editor E2E', 'blank');
  await page.getByRole('button', { name: 'Publicar', exact: true }).click();
  await expect(page.getByText('Agregá al menos un nodo de salida.')).toBeVisible();
  await capture(page, 'validation-error.png');
  await page.getByRole('button', { name: 'Agregar nodo' }).click();
  await page.getByRole('button', { name: /Salida Guarda el resultado/ }).click();
  await page.getByLabel('Nombre del nodo').fill('Salida sintética');
  await page.getByLabel('Nodo seleccionado').selectOption('input');
  await page.getByRole('combobox', { name: 'Nodo de destino' }).selectOption({ label: 'Salida sintética' });
  await page.getByRole('button', { name: 'Crear conexión' }).click();
  await page.getByRole('button', { name: 'Guardar', exact: true }).click();
  await expect(page.getByText('Borrador guardado.')).toBeVisible();
  await page.reload();
  await expect(page.getByText('1 conexión', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Publicar', exact: true }).click();
  await startRun(page, { value: 42 });
  await expect(page.getByText('Ejecución completada')).toBeVisible();
});

test('responsive editor, keyboard and accessibility checks', async ({ page }) => {
  await signIn(page);
  const flowName = 'Clasificación de soporte';
  await newFlow(page, flowName, 'support_demo');
  await page.getByRole('button', { name: 'Publicar', exact: true }).click();
  await expect(page.getByText('Versión 1 publicada.')).toBeVisible();
  const navigation = page.getByRole('navigation', { name: 'Navegación principal' });
  const current = navigation.getByRole('list', { name: 'Flujos recientes' }).getByRole('link', { name: /Clasificación de soporte/ });
  await expect(current).toHaveAttribute('aria-current', 'page');
  await expect(current).toContainText('v1');
  await navigation.getByRole('link', { name: 'Integraciones' }).focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('heading', { name: 'Integraciones', exact: true })).toBeVisible();
  await page.goBack();
  await expect(page.getByRole('heading', { name: flowName, exact: true })).toBeVisible();
  for (const width of [1440, 1024, 768, 390]) {
    await page.setViewportSize({ width, height: 900 });
    await expect(page.getByRole('heading', { name: 'Inspector' })).toBeVisible();
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    await page.getByRole('button', { name: 'Ajustar al lienzo' }).click();
    await capture(page, `editor-${width}.png`);
  }
  await page.setViewportSize({ width: 320, height: 800 });
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
  await expect(navigation.getByRole('link', { name: /^Aprobaciones/ })).toBeVisible();
  const report = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze();
  expect(report.violations.map((issue) => ({ id: issue.id, nodes: issue.nodes.map((node) => node.target) }))).toEqual([]);
  await page.getByRole('button', { name: 'Nuevo flujo', exact: true }).focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('dialog')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog')).toBeHidden();
  await expect(page.getByRole('button', { name: 'Nuevo flujo', exact: true })).toBeFocused();
});

test('execute with real Ollama through browser and worker', async ({ page }) => {
  test.skip(process.env.AGENTFLOW_E2E_OLLAMA !== '1', 'Enable with AGENTFLOW_E2E_OLLAMA=1.');
  await signIn(page);
  await newFlow(page, 'Soporte con Ollama E2E', 'support_ai');
  await page.getByRole('button', { name: 'Publicar', exact: true }).click();
  await startRun(page, { ticket: '¿Cómo cambio el idioma de la app?' });
  await expect(page.getByText('Ejecución completada')).toBeVisible({ timeout: 45_000 });
  await page.getByText('Resultado', { exact: true }).click();
  await expect(page.getByText(/"priority": "normal"/).first()).toBeVisible();
  await capture(page, 'execution-ollama.png');
});

test('archive a published version and delete the workflow with its history', async ({ page }) => {
  await signIn(page);
  const name = 'Ciclo de vida E2E';
  await newFlow(page, name);
  await page.getByRole('button', { name: 'Publicar', exact: true }).click();
  await expect(page.getByText('Versión 1 publicada.')).toBeVisible();
  await startRun(page, { ticket: 'Consulta sintética', priority: 'normal' });
  await expect(page.getByText('Ejecución completada')).toBeVisible();
  await page.getByRole('link', { name }).click();
  await page.getByRole('button', { name: 'Archivar', exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Archivar versión' }).click();
  await expect(page.locator('.version-row').getByText('Archivada')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Ejecutar', exact: true })).toBeDisabled();
  await page.getByRole('button', { name: 'Editar nombre y descripción' }).click();
  await page.getByRole('button', { name: 'Eliminar flujo' }).click();
  await page.getByRole('button', { name: 'Eliminar definitivamente' }).click();
  await expect(page.getByRole('heading', { name: 'Tus flujos' })).toBeVisible();
  await expect(page.getByRole('link', { name })).toHaveCount(0);
  await page.getByRole('link', { name: 'Ejecuciones' }).click();
  await expect(page.getByText(name)).toHaveCount(0);
});
