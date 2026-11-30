# AgentFlow · capturas para portfolio

Capturas de la aplicación real (Next.js + FastAPI + PostgreSQL + worker + Ollama `qwen3.5:9b` en RTX 4070 SUPER), tomadas el 30/11/2026 sobre una instancia aislada con datos sintéticos. Escritorio a 1440×900 con densidad 2× (2880×1800). Móvil a 390×844 con densidad 3×.

| Archivo | Qué muestra |
| --- | --- |
| `01-inicio-de-sesion.png` | Acceso local con clave, junto a un esquema de flujo. |
| `02-biblioteca-de-flujos.png` | Cuatro flujos publicados (IA, despacho, CRM, reglas) y plantillas. |
| `03-editor-nodo-ia.png` | Editor visual con el nodo de IA seleccionado: modelo, instrucciones, límite de tokens y esquema JSON. |
| `04-versiones-y-ejecuciones-recientes.png` | Versiones publicadas (v1 archivada, v2 activa) y ejecuciones recientes del flujo. |
| `05-editor-ramas-y-union.png` | Dos ramas en paralelo que se unen, condición y dos salidas. Plantilla JSON con referencias `$value`. |
| `06-editor-conector-http.png` | Nodo HTTP con conector autorizado y credencial cifrada, después de una aprobación. |
| `07-ejecucion-ia-completada.png` | Ticket crítico clasificado por la IA local, aprobado y guardado. Métricas del modelo en la línea de tiempo. |
| `08-ejecucion-ia-detalle-completo.png` | La misma ejecución, página completa con todos los eventos. |
| `09-aprobacion-con-destino-http.png` | Revisión humana que muestra el destino HTTP y el contenido exacto antes de enviarlo. |
| `10-bandeja-de-aprobaciones.png` | Bandeja con decisiones pendientes de dos flujos distintos. |
| `11-historial-de-ejecuciones.png` | Historial con estados: completada, fallida, cancelada, requiere aprobación y por reconciliar. |
| `12-reconciliacion-de-envio.png` | Envío con resultado incierto: el operador confirma con la clave de idempotencia si el destino lo recibió.¹ |
| `13-integraciones.png` | Estado de Ollama y modelos locales, conectores HTTP permitidos y credenciales. |
| `14-generacion-en-vivo.png` | El modelo generando: texto parcial y cantidad de tokens transmitidos por SSE. |
| `15-validacion-con-errores.png` | Validación del grafo que bloquea la publicación de un flujo incompleto. |
| `16-movil-editor.png` | Editor en un teléfono. |
| `17-movil-aprobacion.png` | Aprobación pendiente en un teléfono. |

¹ El estado "Por reconciliar" de esta captura se preparó en la base de datos, porque los destinos de demostración (`*.example.com`) no existen. El mismo estado surge de forma real ante un error 500 o un timeout del receptor; las pruebas de `apps/web/e2e/external.spec.ts` lo verifican contra un receptor público.

Las clasificaciones de las capturas 07, 10, 14 y 17 las produjo el modelo local en tiempo real.
