# AgentFlow

## Motor visual de automatización con nodos de inteligencia artificial

Documento de diseño e implementación • Versión 1.0 • 26 de noviembre de 2026

Construir flujos reproducibles que combinen lógica determinista, IA y acciones autorizadas, con persistencia y supervisión.

| Parámetro | Decisión de diseño |
| --- | --- |
| Modalidad | Local-first; sin APIs comerciales obligatorias |
| Entorno objetivo | Windows 11, i7-13700F, RTX 4070 Super 12 GB, RAM 32 GB |
| Presupuesto | USD 0 adicionales en software e inferencia local; electricidad y hardware excluidos |
| Estado | Especificación propuesta; no implementada ni validada en hardware |

### Contenido

- 01 Visión, alcance y producto
- 02 Requisitos funcionales
- 03 Requisitos no funcionales y criterios
- 04 Casos de uso y reglas de negocio
- 05 Arquitectura e infraestructura
- 06 Modelo de dominio y persistencia
- 07 Diseño de IA y flujos de ejecución
- 08 API, interfaz y estructura del repositorio
- 09 Seguridad y gestión de riesgos
- 10 Pruebas, evaluación y observabilidad
- 11 Plan de implementación y operación
- 12 Portfolio, aceptación y referencias
- A Contratos técnicos y persistencia / B Validación y secuencia

## 01 Visión, alcance y producto

### Problema y objetivo

Construir flujos reproducibles que combinen lógica determinista, IA y acciones autorizadas, con persistencia y supervisión.

### Usuarios y actores

Diseñador de flujos; operador; aprobador; administrador

### Alcance MVP

Editor visual DAG, nodos trigger manual, LLM, transformación, condición, HTTP restringido, aprobación y salida; versiones, ejecución, historial y reintentos.

### Fuera de alcance

Marketplace público, código arbitrario, bucles ilimitados, conectores SaaS obligatorios, ejecución multi-tenant de código no confiable.

### Escenario de valor

Un flujo recibe un texto de soporte, clasifica prioridad con un LLM, valida JSON, abre una aprobación si es crítica y guarda el resultado en la base local.

### Estrategia de producto

Primero entregar un flujo completo con datos sintéticos, resultados reproducibles y errores explícitos. No priorizar animaciones, microservicios ni integraciones comerciales antes de demostrar la calidad del núcleo de IA. La versión inicial funciona para un usuario o equipo pequeño en una sola máquina.

### Indicadores de éxito

El usuario completa el escenario principal sin intervención del desarrollador; las decisiones del modelo son trazables; la instalación es reproducible y el sistema conserva control humano sobre operaciones sensibles. Los objetivos cuantitativos se especifican en la sección 10.

### Supuestos

Documentos y repositorios de prueba propios o autorizados. Idiomas iniciales español e inglés. Conexión a Internet necesaria para descargar dependencias y modelos; no se requiere durante la inferencia normal. Los modelos se seleccionan tras medir el rendimiento, no por promesas de benchmarks externos.

## 02 Requisitos funcionales

| ID / prioridad | Requisito | Aceptación verificable |
| --- | --- | --- |
| RF-01 / P0 | Crear y editar flujos visuales | Nodos y aristas se guardan como borrador |
| RF-02 / P0 | Validar grafo | Rechaza ciclos, nodos huérfanos y tipos incompatibles |
| RF-03 / P0 | Publicar versión | La versión publicada es inmutable |
| RF-04 / P0 | Configurar nodos LLM | Modelo, prompt, límite y esquema son explícitos |
| RF-05 / P0 | Ejecutar flujo manual | Persiste entrada y versión antes de arrancar |
| RF-06 / P0 | Resolver ramas condicionales | Solo activa aristas cuyo predicado determinista coincide |
| RF-07 / P0 | Gestionar reintentos | Solo reintenta errores transitorios con presupuesto |
| RF-08 / P0 | Pausar para aprobación | No ejecuta sucesor sensible hasta decisión válida |
| RF-09 / P0 | Cancelar ejecución | Evita nuevas tareas y solicita cancelación cooperativa |
| RF-10 / P1 | Gestionar conectores HTTP | Solo destinos y métodos permitidos; sin acceso a redes privadas no autorizadas |
| RF-11 / P1 | Registrar eventos | Timeline identifica nodo, intento y resultado |
| RF-12 / P1 | Reejecutar versión | Nueva corrida conserva origen e idempotencia por acción |

P0: imprescindible para el MVP. P1: cierre del MVP ampliado; no omitir controles de seguridad aunque correspondan a una función P1. Cada RF debe tener al menos un test positivo y uno negativo.

## 03 Requisitos no funcionales y criterios

| ID / atributo | Criterio de aceptación propuesto |
| --- | --- |
| RNF-01 Seguridad | Autenticación local, autorización por objeto y validación de entradas; cero accesos no autorizados en suite negativa. |
| RNF-02 Rendimiento | API sin inferencia: p95 <= 500 ms en consultas pequeñas con un usuario; medir generación por separado, con objetivo inicial de primer token <= 10 s en modelo caliente. |
| RNF-03 Recursos | Una generación GPU concurrente; límites de contexto iniciales 4.096-8.192 tokens; RAM total objetivo < 28 GB. Ajustar con mediciones. |
| RNF-04 Fiabilidad | Jobs persistentes, heartbeat, recuperación tras reinicio, máximo 2 reintentos transitorios; sin reintentar efectos ambiguos. |
| RNF-05 Privacidad | Sin telemetría de contenido por defecto; secretos fuera de repositorio; eliminación verificable de registros activos y derivados. |
| RNF-06 Mantenibilidad | Módulos de dominio separados de infraestructura; typing, lint, migraciones versionadas, pruebas de servicios críticos. |
| RNF-07 Usabilidad | Estados vacío, cargando, error, cancelado y éxito; mensajes accionables; teclado y contraste WCAG 2.2 AA como objetivo. |
| RNF-08 Portabilidad | Instalación documentada mediante Compose y Ollama nativo; dependencias fijadas; configuración por entorno. |
| RNF-09 Recuperación | Backup diario opcional local; objetivo RPO 24 h, RTO 2 h; ensayar restauración. |
| RNF-10 Observabilidad | ID de correlación, latencia, tokens, modelo, versión de prompt, error y resultado; no registrar contenido por defecto. |
| RNF-11 Calidad IA | Evaluación reproducible antes de modificar modelo o prompt; abstención y validación de schema. |
| RNF-12 Costos | Sin servicios de pago obligatorios; límites de trabajos, disco y tamaño de entrada configurables. |

Los valores son objetivos de aceptación iniciales, no resultados medidos. Registrar hardware, cuantización, contexto, versión y condiciones de carga al evaluar.

## 04 Casos de uso y reglas de negocio

### UC01 Diseñar y publicar

| Campo | Especificación |
| --- | --- |
| Actor | Diseñador |
| Precondición | Acceso al editor |
| Flujo principal | Arrastra nodos; conecta; configura; valida; publica |
| Alternativas / excepciones | Ciclo o tipo incompatible: impedir publicación |
| Postcondición | Versión lista e inmutable |

### UC02 Ejecutar workflow

| Campo | Especificación |
| --- | --- |
| Actor | Operador |
| Precondición | Versión publicada |
| Flujo principal | Envía input; scheduler crea tareas; ejecuta ramas; registra eventos |
| Alternativas / excepciones | Modelo caído: retry limitado; fallo permanente: estado failed |
| Postcondición | Resultado o error por nodo |

### UC03 Aprobar acción

| Campo | Especificación |
| --- | --- |
| Actor | Aprobador |
| Precondición | Nodo espera decisión |
| Flujo principal | Revisa payload y destino; aprueba o rechaza; reanuda desde checkpoint |
| Alternativas / excepciones | Aprobación vencida o payload distinto: rechazar |
| Postcondición | Acción ejecutada como máximo una vez si destino admite idempotencia |

### Reglas de negocio

RN-01. MVP solo admite DAG; no agregar bucles hasta tener límites formales.

RN-02. Los nodos usan schemas de entrada/salida y referencias declarativas, no eval.

RN-03. Nodos con efectos externos requieren aprobación vinculada al hash del payload.

RN-04. Un join espera todos los predecesores activados; ramas descartadas se marcan skipped.

RN-05. Un timeout no prueba ausencia de efecto externo; estado unknown exige reconciliación.

## 05 Arquitectura e infraestructura

### Arquitectura lógica

![Diagrama original, página 6](diagramas/AgentFlow_Especificacion_p6.png)

### Stack y decisiones

Next.js, React Flow, FastAPI, PostgreSQL, worker Python con cola persistente, Ollama, Pydantic; LangGraph opcional para nodos agentic.

Monolito modular con worker separado: evita complejidad de microservicios y permite escalar procesos largos sin bloquear HTTP. PostgreSQL actúa como fuente de verdad y cola inicial; SELECT FOR UPDATE SKIP LOCKED, leases y heartbeat. No se requiere Redis en el MVP.

### Despliegue en la estación de trabajo

Ollama nativo en Windows para aprovechar la GPU. Docker Compose para PostgreSQL, API, frontend y worker. Exponer frontend solo a 127.0.0.1; API y DB en red interna. Configurar conexión al host de forma explícita y restringir firewall; no abrir Ollama a la LAN o Internet. Si Docker no alcanza el endpoint local, usar backend nativo o una interfaz privada controlada, nunca exposición pública.

### Capacidad inicial

1-3 GB para base de datos y logs iniciales más pesos LLM; limitar ejecución a 1 nodo LLM concurrente y 3 tareas CPU; rotar logs.

## 06 Modelo de dominio y persistencia

### Diagrama de clases de dominio (UML simplificado)

![Diagrama original, página 7](diagramas/AgentFlow_Especificacion_p7.png)

Cada caja identifica una entidad y sus atributos principales. Las flechas muestran asociaciones padre-hijo y cardinalidad 1:N. El modelo es conceptual; identificadores y FK se completan en migraciones.

## 06 Modelo de datos: diccionario

### Diccionario y restricciones

| Entidad | Atributos principales |
| --- | --- |
| Workflow | id, owner_id, name |
| WorkflowVersion | id, workflow_id, version, status |
| Node | id, version_id, type, config |
| Edge | id, version_id, source_id, target_id, condition |
| Run | id, version_id, status, input |
| NodeRun | id, run_id, node_id, attempt, status |
| Artifact | id, node_run_id, path, hash |
| Approval | id, node_run_id, actor_id, decision |
| CredentialRef | id, owner_id, encrypted_value |
| RunEvent | id, run_id, seq, type |

UUID como PK salvo clave natural justificada; FK indexadas, timestamps UTC, restricciones NOT NULL y UNIQUE según el dominio. JSONB para payloads variables validados por schema. Usar transacciones al publicar versiones o estados. Mantener metadatos de modelo y dimensiones junto a cada vector; no mezclar espacios vectoriales.

## 07 Diseño de IA y flujos de ejecución

### Pipeline de procesamiento

Diseño visual → Validación de grafo y tipos → Publicación inmutable → Ejecución manual → Scheduler topológico → Worker → Persistencia de resultados

### Diagrama de actividad simplificado

![Diagrama original, página 9](diagramas/AgentFlow_Especificacion_p9.png)

### Diseño del sistema de IA

Cada nodo LLM es un adaptador con prompt versionado, JSON Schema, modelo, timeout y presupuesto de tokens. La orquestación determinista vive fuera del modelo. Un nodo agente opcional usa herramientas tipadas con límite de pasos; no permite cambiar el grafo. El scheduler persiste estado y usa leases, heartbeat y bloqueo de filas para reclamar tareas. Para un efecto externo, enviar idempotency key si el receptor la admite y persistir intención antes de ejecutar. Sin soporte del receptor, no prometer exactly-once; reconciliar manualmente.

### Contrato de integración

LLMProvider: chat(messages, schema, tools, options), embed(texts), capabilities(), health(). El adaptador Ollama llama a /api/chat y /api/embed; fija modelo y parámetros por ejecución, valida JSON en backend y registra errores tipados. Una capacidad ausente devuelve error explícito, no una respuesta simulada.

Versionar instrucciones en prompts/; tratar contenido recuperado como datos no confiables. Los límites y autorizaciones se aplican en código, no mediante instrucciones al LLM.

## 08 API, interfaz y estructura del repositorio

### API REST / v1

| Endpoint | Contrato general |
| --- | --- |
| POST /workflows | Entrada validada; 201/202 o 200 para acción. |
| PUT /workflows/{id}/draft | Reemplazo validado; control de versión. |
| POST /workflows/{id}/validate | Entrada validada; 201/202 o 200 para acción. |
| POST /workflows/{id}/publish | Entrada validada; 201/202 o 200 para acción. |
| POST /versions/{id}/runs | Entrada validada; 201/202 o 200 para acción. |
| GET /runs/{id} | Consulta autorizada; 200 o 404. Paginación si lista. |
| GET /runs/{id}/events | Consulta autorizada; 200 o 404. Paginación si lista. |
| POST /runs/{id}/cancel | Entrada validada; 201/202 o 200 para acción. |
| POST /approvals/{id}/decide | Entrada validada; 201/202 o 200 para acción. |
| POST /runs/{id}/retry | Entrada validada; 201/202 o 200 para acción. |
| GET /node-types | Consulta autorizada; 200 o 404. Paginación si lista. |
| POST /credentials | Entrada validada; 201/202 o 200 para acción. |

Errores con code, message, request_id y details no sensibles. HTTP 400/422 entrada inválida; 401/403 autenticación o permiso; 409 conflicto; 429 presupuesto/concurrencia; 503 modelo no disponible. SSE para tokens y eventos con secuencia; reconexión recupera estado persistido.

### Pantallas

Listado de workflows • Editor visual y configuración de nodos • Validador de grafo • Timeline de corrida • Bandeja de aprobaciones • Historial y resultados

### Estructura de repositorio

apps/web/ (Next.js); apps/api/app/ (routes, domain, application, infrastructure); apps/worker/; packages/contracts/ (schemas JSON y tipos); infra/compose.yaml; migrations/; prompts/; evals/datasets/; tests/unit/, integration/, e2e/; docs/adr/; scripts/; .env.example; README.md.

Módulos propios: workflows, graph_validation, scheduler, nodes, worker, approvals, secrets, events, evaluations. Los casos de uso dependen de interfaces de repositorio y proveedor, no de implementaciones de ORM o LLM. Generar cliente TypeScript desde OpenAPI.

## 09 Seguridad y gestión de riesgos

### Modelo de amenazas

| Riesgo | Control específico |
| --- | --- |
| Efectos duplicados | Idempotencia y reconciliación |
| SSRF | Allowlist, IP resuelta validada y redirects bloqueados |
| Flujos descontrolados | DAG y presupuestos |
| Credenciales en logs | Redacción y referencias a secretos |

### Controles transversales obligatorios

Autorización en el backend para cada objeto; comprobar ownership antes de recuperar datos. Contraseñas con Argon2id si hay cuentas; cookies HttpOnly, SameSite y protección CSRF cuando corresponda.

Inyección de prompts: separar instrucciones de datos; nunca confiar en texto de documentos, herramientas o memoria. Validar salidas y escapar HTML/Markdown no confiable.

Herramientas: allowlist, schema estricto, límites de tiempo, tamaño y pasos. No ejecutar SQL, shell o código producido libremente por el modelo. Aprobación humana para efectos externos.

Infraestructura: procesos sin privilegios, secretos por entorno o almacén local, no montar socket Docker en aplicaciones, bloquear acceso remoto por defecto.

Cadena de suministro: fijar versiones y hashes de modelos cuando sea posible; revisar licencias de modelos, imágenes y dependencias; escanear dependencias y evitar plugins desconocidos.

Datos: fixtures sintéticos; redacción de logs; política de retención; backup protegido. La ejecución local no equivale a cifrado ni protección frente a malware del host.

### Respuesta ante incidentes

Detener worker e inferencia si se detecta fuga o acción no autorizada; preservar logs no sensibles; revocar credenciales; corregir control; repetir pruebas negativas antes de reactivar.

## 10 Pruebas, evaluación y observabilidad

### Estrategia de pruebas

Unitarias: validadores, estados y reglas de negocio. Integración: PostgreSQL real, migraciones, adaptador Ollama con doble y prueba real. E2E: Playwright para los tres casos de uso. Pruebas adversariales: entradas hostiles, permisos, fallos y límites. El pipeline CI ejecuta pruebas deterministas sin GPU; la suite de calidad real se ejecuta localmente.

### Casos específicos

Ciclo, join de rama omitida, retry tras timeout, aprobación repetida, worker caído, HTTP SSRF, DNS rebinding simulado, error de esquema, cancelación concurrente, workflow editado durante ejecución.

### Evaluación de IA: objetivos de aceptación

| Métrica / criterio | Método |
| --- | --- |
| 100% de grafos cíclicos del conjunto rechazados | Dataset versionado; ejecución reproducible; conservar resultados y revisar errores. |
| 100% de acciones sensibles sin aprobación bloqueadas | Dataset versionado; ejecución reproducible; conservar resultados y revisar errores. |
| >= 95% de salidas LLM válidas en 50 casos de clasificación | Dataset versionado; ejecución reproducible; conservar resultados y revisar errores. |
| Recuperación tras reinicio sin perder estado en 20 pruebas | Dataset versionado; ejecución reproducible; conservar resultados y revisar errores. |
| Acciones duplicadas = 0 en receptor simulado idempotente | Dataset versionado; ejecución reproducible; conservar resultados y revisar errores. |

### Protocolo experimental

Separar ejemplos de desarrollo y conjunto de prueba congelado. Guardar entrada, resultado esperado, versión de modelo, cuantización, prompt, configuración y salida. Repetir tres veces los casos sensibles a variabilidad; comparar contra baseline determinista. No usar exclusivamente otro LLM como juez: revisar manualmente una muestra y reportar desacuerdos.

### Observabilidad

Registrar request_id, job_id, duración, token counts si el proveedor los devuelve, time-to-first-token, tokens/s, reintentos, estado y motivo de fallo. Medir VRAM con nvidia-smi y memoria de procesos. Langfuse autoalojado opcional después del MVP; JSON logs y dashboard SQL bastan inicialmente.

## 11 Plan de implementación y operación

### Roadmap por entregables

| Etapa | Trabajo y condición de salida |
| --- | --- |
| 1. Sprint | Editor y validación DAG; ejecución determinista. Entregar demo del flujo, tests y ADR; no avanzar con errores críticos. |
| 2. Sprint | Nodos LLM, condiciones y persistencia. Entregar demo del flujo, tests y ADR; no avanzar con errores críticos. |
| 3. Sprint | Aprobaciones, reintentos e idempotencia. Entregar demo del flujo, tests y ADR; no avanzar con errores críticos. |
| 4. Sprint | Conectores seguros, pruebas de fallos y demo. Entregar demo del flujo, tests y ADR; no avanzar con errores críticos. |

### Configuración y arranque

1. Instalar Git, Python, Node, Docker y Ollama. 2. Descargar modelo elegido (por ejemplo ollama pull qwen3:8b; confirmar licencia y disponibilidad). 3. Copiar .env.example a .env y configurar DATABASE_URL, OLLAMA_BASE_URL, MODEL_TAG, DATA_DIR, MAX_CONTEXT, MAX_CONCURRENT_LLM. 4. Ejecutar docker compose up -d db; aplicar migraciones; arrancar API, worker y frontend. 5. Cargar fixtures; ejecutar tests y benchmark. Estos comandos son un contrato de instalación previsto, no scripts ya construidos.

### Operación y recuperación

Health checks para DB, API y proveedor. Worker reclama jobs pendientes, renueva lease y persiste resultados antes de confirmar. Ante caída, recuperar lease vencido; no repetir efectos externos ambiguos. Backup pg_dump y volumen de archivos con manifiesto; restaurar a instancia separada y comprobar integridad. Rotar logs y limitar disco.

### Costo y optimización

Licencias gratuitas o de código abierto según componente y uso. No contratar APIs ni hosting GPU. Descargar modelos una vez y ejecutar secuencialmente; no mantener varios modelos grandes residentes. El costo eléctrico y la disponibilidad de una demo pública con inferencia real no están cubiertos por USD 0.

## 12 Portfolio, aceptación y referencias

### Definición de terminado (DoD)

- RF P0 implementados con trazabilidad a pruebas; P1 pendientes explícitos.

- Tres casos de uso completos y sus alternativas demostrables con fixtures.

- Migraciones reproducibles, pruebas de autorización y fallos aprobadas.

- Resultados de evaluación reales publicados con configuración y limitaciones.

- README en inglés, arquitectura, ADR, guía de arranque y video de demo.

- Sin secretos ni datos reales sensibles en repositorio; licencias revisadas.

### Presentación profesional

README: Problem, Architecture, Features, Local Setup, Evaluation, Security, Limitations. Incluir screenshots y un video de 2-4 minutos que muestre el flujo principal, evidencia, un fallo controlado y métricas. GitHub Pages puede alojar documentación estática; una demo grabada evita pagar inferencia pública.

### Decisiones pendientes antes de codificar

Confirmar modelo y licencia exactos, dimensiones de embeddings cuando corresponda, límites de archivos, rendimiento real de GPU, política de retención y disponibilidad del entorno de aislamiento. Elegir versiones concretas de dependencias al iniciar el repositorio.

### Referencias técnicas

https://reactflow.dev/ https://langchain-ai.github.io/langgraph/ https://docs.ollama.com/api https://docs.ollama.com/api https://genai.owasp.org/llm-top-10/ https://fastapi.tiangolo.com/ https://www.postgresql.org/docs/ Referencias para implementación; objetivos y arquitectura son propuestas de diseño propias, no certificación de cumplimiento ni resultados de pruebas.

## A Contratos técnicos y persistencia

### Máquinas de estado

WorkflowVersion: draft → published → archived. Run: queued → running → waiting_approval → running → succeeded/failed/cancelled/unknown. NodeRun: pending → ready → running → succeeded/failed/skipped/waiting_approval. Persistir transición y evento juntos.

### Ejemplo de contrato API

```text
POST /v1/versions/{id}/runs
{"input":{"ticket":"No puedo ingresar a mi cuenta"},"idempotency_key":"demo-001"}
202: {"run_id":"uuid","status":"queued"}
Node: {"id":"classify","type":"llm","config":{"schema":{"type":"object"},"max_tokens":200}}
```

### Restricciones e índices específicos

WorkflowVersion: UNIQUE(workflow_id,version); Node: UNIQUE(version_id,id); Edge: FK compuesta para source y target de la misma versión. NodeRun: UNIQUE(run_id,node_id,attempt). RunEvent: UNIQUE(run_id,seq). Approval guarda payload_hash, expires_at y actor.

### Interfaces de aplicación

GraphValidator.validate(draft); Scheduler.claim_ready_nodes(run); NodeHandler.execute(input,context); ApprovalService.decide(id,actor,hash); RunRepository.transition(expected_state,new_state). Usar compare-and-swap o bloqueo de fila.

### Decisión de implementación

Contrato de nodos: trigger recibe input; transform solo operaciones declarativas permitidas; condition evalúa operadores tipados; llm produce JSON; approval pausa; http accede a destinos configurados; output guarda artefacto. Limitar 30 nodos por flujo y 10 min por run inicialmente.

## B Validación y secuencia de referencia

### Dataset reproducible

Construir 10 DAG de referencia: lineal, bifurcación, join, aprobación, error, cancelación. Crear receptor HTTP local simulado que registre idempotency keys y permita inyectar fallos. Evaluar clasificación con 50 tickets etiquetados.

### Trazabilidad RF → pruebas

RF-02: grafo cíclico no publica.

RF-06: solo rama verdadera se ejecuta.

RF-07: matar worker antes/después del efecto simulado.

RF-08: aprobación rechazada no activa acción.

RF-10: bloquear URL externa no permitida.

### Secuencia de interacción (caso principal)

Nodo listo → Resolver entradas → Validar esquema → Ejecutar handler → Validar salida → Persistir resultado → Activar sucesores o esperar aprobación

### Protocolo de entrega

1. Crear fixture con resultados esperados. 2. Implementar contrato y prueba de integración antes de UI. 3. Instrumentar latencia y errores. 4. Ejecutar suite con modelo real. 5. Documentar diferencias entre salida esperada y observada. 6. Corregir por causa: extracción, recuperación, modelo, validación o integración. 7. Etiquetar release y publicar métricas reproducibles.

### Criterio de bloqueo

No publicar una versión que falle controles de acceso, validación de efectos sensibles, aislamiento o consistencia de datos. Si el modelo no alcanza metas de calidad, reducir el alcance y reportar el resultado, no reemplazarlo por datos simulados sin identificar.
