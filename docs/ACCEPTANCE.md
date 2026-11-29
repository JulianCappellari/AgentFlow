# Aceptación con casos de uso

Las pruebas usan Edge, la API, PostgreSQL, el worker y Ollama locales. Los datos son sintéticos y representan solicitudes de soporte y despacho. Cada tanda tiene su propia base de datos. El operador usa los mismos controles de la aplicación que usaría para publicar, ejecutar, revisar y reejecutar un flujo.

## Resultados por escenario

| Caso | Qué se comprobó | Resultado |
| --- | --- | --- |
| Acceso individual a una cuenta | El modelo devuelve `normal`, se omite la revisión y se guarda un resultado con su traza. | PASS |
| Ticket sin descripción | El modelo devuelve `unknown` y la ejecución conserva el resultado de abstención. | PASS con el prompt v2 |
| Caída general de cobros | El modelo devuelve `critical`, el resultado queda bloqueado hasta la revisión, la solicitud sobrevive a recargar la página y aprobar guarda el mismo contenido revisado. | PASS |
| Pérdida de pedidos y rechazo | El modelo devuelve `critical`. Tras rechazar, la ejecución queda fallida con el motivo correspondiente y sin resultado final. | PASS |
| Cancelación durante revisión | El operador cancela, se cierra la aprobación y queda registrado el estado cancelado. | PASS |
| Despacho a partir de dos ramas | La guía combina los datos del pedido y el transporte después de terminar ambas ramas. Una nueva publicación cambia la salida. Reejecutar la corrida original conserva su entrada, versión y resultado. | PASS |
| Modelo ausente | La interfaz muestra qué falta. El error permanente termina tras un intento. | PASS |
| Ollama inaccesible | El worker hace un intento inicial y programa dos reintentos. Luego muestra el fallo y conserva los intentos en el historial. | PASS |
| Destino de red privado | El destino y el contenido son visibles durante la revisión. Tras aprobar, el worker detecta la dirección privada y bloquea el envío. | PASS |

Los casos de despacho y conector cargan el grafo inicial mediante la API autenticada. La validación, la publicación, la edición de la plantilla del despacho, la ejecución, la revisión y la reejecución se realizan en el navegador. La suite de regresión también comprueba la creación de nodos y conexiones desde el editor, y el rechazo de una publicación inválida.

## Hallazgo y corrección

En la primera ejecución, el prompt v1 clasificó como `normal` un ticket que solo pedía revisar un caso más tarde y decía que todavía no había detalles. El resultado esperado era `unknown`. El prompt v2 da prioridad explícita a la falta de evidencia y mantiene las categorías para incidentes críticos y solicitudes concretas. El caso pasó al repetirlo con Ollama. Las versiones ya publicadas conservan el prompt con el que se publicaron. Los flujos nuevos creados con la plantilla **Soporte con IA** usan v2.

V2 también obtuvo 50 de 50 respuestas válidas y 50 de 50 prioridades correctas en el conjunto fijo con `qwen3.5:9b`. El primer token en caliente tuvo una mediana de 262 ms y p95 de 1.998 ms. El objetivo de la especificación es hasta 10 s. [Reporte por ticket](../evals/support-v2.json)

## Dictamen

El MVP cumple los tres casos de uso centrales de la especificación para operación local con un solo operador. Pasaron 9 casos nuevos de aceptación, 4 pruebas de navegador de regresión y 46 pruebas de backend. El 29 de noviembre de 2026 se verificó el envío real a un receptor público (httpbin.org, datos sintéticos): entrega con credencial, reejecución sin segundo envío, y un error 500 y un timeout reales que dejaron la ejecución **Por reconciliar** y se resolvieron desde la interfaz. También se verificó el bloqueo de un destino privado con el worker real.

## Repetir las pruebas

Desde la raíz del proyecto, con Docker Desktop y Ollama iniciados:

```powershell
$env:AGENTFLOW_DB_PORT = '5544'
docker compose -p agentflow-ui-check --env-file .env -f infra/compose.yaml -f infra/compose.native.yaml up -d --wait db
$env:AGENTFLOW_E2E_OLLAMA = '1'
.venv\Scripts\python.exe scripts/test-browser.py
.venv\Scripts\python.exe scripts/test-backend.py -q
```

El caso de indisponibilidad de Ollama se ejecuta por separado, con un puerto local sin servicio:

```powershell
$env:OLLAMA_BASE_URL = 'http://127.0.0.1:1'
$env:AGENTFLOW_E2E_OLLAMA_OFFLINE = '1'
.venv\Scripts\python.exe scripts/test-browser.py --grep 'Sin Ollama'
Remove-Item Env:OLLAMA_BASE_URL, Env:AGENTFLOW_E2E_OLLAMA_OFFLINE
```

Para repetir la evaluación del modelo:

```powershell
$env:PYTHONPATH = 'apps/api'
.venv\Scripts\python.exe scripts/evaluate.py
```

Código de prueba en [acceptance.spec.ts](../apps/web/e2e/acceptance.spec.ts). La cobertura de requisitos y el resto de la evidencia están en [VERIFICATION.md](VERIFICATION.md).
