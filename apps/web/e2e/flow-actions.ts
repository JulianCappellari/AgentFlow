import { expect, type Page } from '@playwright/test';

type Template = 'support_demo' | 'support_ai' | 'blank';

export async function signIn(page: Page) {
  const key = process.env.AGENTFLOW_ACCESS_KEY;
  if (!key) throw new Error('Run scripts/test-browser.py to provision the isolated browser suite.');
  await page.goto('/');
  await page.getByLabel('Clave de acceso').fill(key);
  await page.getByRole('button', { name: 'Ingresar', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Tus flujos' })).toBeVisible();
}

export async function newFlow(page: Page, name: string, template: Template = 'support_demo') {
  await page.getByRole('button', { name: 'Nuevo flujo', exact: true }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByLabel('Plantilla').selectOption(template);
  await dialog.getByLabel('Nombre', { exact: true }).fill(name);
  await dialog.getByRole('button', { name: 'Crear flujo', exact: true }).click();
  await expect(page.getByRole('heading', { name, exact: true })).toBeVisible();
}

export async function startRun(page: Page, input?: unknown) {
  await page.getByRole('button', { name: 'Ejecutar', exact: true }).click();
  if (input !== undefined) await page.getByLabel('Entrada JSON').fill(JSON.stringify(input));
  await page.getByRole('button', { name: 'Iniciar ejecución' }).click();
  await expect(page.getByRole('heading', { name: 'Eventos' })).toBeVisible();
}
