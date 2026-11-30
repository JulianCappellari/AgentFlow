# Guía de práctica de AgentFlow (desde cero)

Esta guía es para practicar el uso de AgentFlow sin conocimientos previos. Tiene 8 ejercicios cortos, de menor a mayor dificultad. En cada uno se indica qué hacer, qué copiar y qué resultado deberías ver. Calculá entre 60 y 90 minutos para hacerla completa.

---

## 1. Qué es AgentFlow, en dos minutos

AgentFlow arma **automatizaciones visuales**. Dibujás un camino de pasos conectados (un **flujo**) y la app lo ejecuta en orden, uno por uno.

Un ejemplo: llega un mensaje de un cliente → una **IA** que corre en tu PC lo lee y decide si es urgente → si es urgente, **una persona lo aprueba** → el resultado **se guarda**.

Todo funciona en tu computadora: no hay que pagar servicios ni mandar datos a internet.

### Palabras que vas a ver

| Palabra | Qué significa |
| --- | --- |
| **Flujo** | El diagrama completo, con sus pasos y conexiones. |
| **Nodo** | Cada paso (cada caja) del flujo. |
| **Conexión** | La línea que une dos nodos e indica el orden. |
| **Disparador** o **Inicio manual** | El primer nodo. Recibe los datos con los que arranca el flujo. |
| **Modelo de IA** | Nodo que le pide algo a la IA local (Ollama). |
| **Condición** | Nodo que elige un camino, **Sí** o **No**, según un dato. |
| **Aprobación** | Nodo que frena el flujo hasta que una persona apruebe o rechace. |
| **Salida** | Último nodo. Guarda el resultado. |
| **Publicar** | Congelar una versión del flujo para poder ejecutarla. Una versión publicada no cambia más. |
| **Ejecución** (o corrida) | Cada vez que hacés funcionar un flujo con ciertos datos. |
| **JSON** | El formato en que se cargan los datos. Ver el punto 3. |

---

## 2. Encender la app

Hacé esto cada vez que quieras practicar.

1. Abrí **Docker Desktop** desde el menú Inicio de Windows. Esperá a que diga *Engine running* o que el ícono de la ballena quede quieto.
2. Abrí **Ollama** desde el menú Inicio. Es la IA local, y aparece como un ícono de llama junto al reloj.
3. Abrí PowerShell y pegá estas dos líneas:

```powershell
cd "C:\Users\Cappellari\OneDrive\Documents\Programacion\Proyecto Personal\Proyectos con IA\AgentFlow"
docker compose --env-file .env -f infra/compose.yaml up -d --wait
```

4. Abrí el navegador en **http://127.0.0.1:3000**.

> **Si el puerto 3000 está ocupado.** Otro programa puede estar usando el 3000, por ejemplo Remotion Studio u otro proyecto. En ese caso, usá el 3001:
>
> ```powershell
> $env:AGENTFLOW_WEB_PORT = '3001'; $env:PUBLIC_ORIGIN = 'http://127.0.0.1:3001'
> docker compose --env-file .env -f infra/compose.yaml up -d --wait
> ```
>
> Y entrá a **http://127.0.0.1:3001**.

### Iniciar sesión

La app no tiene usuario: solo pide una **clave de acceso**, que está en el archivo `.env` (no en `.env.example`). Este comando la copia al portapapeles:

```powershell
(Select-String -Path .env -Pattern '^AGENTFLOW_ACCESS_KEY=').Line.Split('=',2)[1] | Set-Clipboard
```

Pegala en **Clave de acceso** con Ctrl+V y apretá **Ingresar**.

### Apagar la app cuando termines

```powershell
docker compose --env-file .env -f infra/compose.yaml stop
```

Tus flujos y ejecuciones quedan guardados.

---

## 3. Lo único de JSON que necesitás saber

Los datos de entrada se escriben en **JSON**. Para esta guía alcanza con este molde:

```json
{"nombre_del_dato": "el texto que quieras"}
```

Reglas:

- Todo va entre llaves `{ }`.
- El nombre del dato y el texto van **entre comillas dobles** `" "`.
- Entre el nombre y el texto va un **dos puntos** `:`.
- Si hay varios datos, se separan con **coma**: `{"ticket": "No anda el login", "priority": "normal"}`.

Si escribís texto suelto, sin este formato, la app avisa *"La entrada debe ser JSON válido."*. No es un error grave: corregí el formato y volvé a probar.

---

## 4. Recorrido por la pantalla

Columna izquierda:

- **Flujos**: tus flujos. El **+** crea uno nuevo.
- **Ejecuciones**: el historial de todo lo que se ejecutó.
- **Aprobaciones**: lo que espera una decisión tuya. El número indica cuántas hay pendientes.
- **Integraciones**: estado de la IA (Ollama) y de los conectores externos.

Dentro de un flujo:

- **Lienzo**: el diagrama. Se puede mover arrastrando el fondo. Los botones **− / ⤢ / +** acercan, ajustan y alejan.
- **Inspector**, a la derecha: la configuración del nodo seleccionado.
- Botones de arriba: **Guardar**, **Validar** (revisa que el flujo esté bien armado), **Publicar** y **Ejecutar**.

---

## Ejercicio 1 · Tu primer flujo, sin IA (10 min)

**Objetivo:** entender el circuito crear → publicar → ejecutar → ver el resultado.

1. En **Tus flujos**, hacé clic en la plantilla **Soporte sin modelo**. Ponele de nombre `Práctica 1` y apretá **Crear flujo**.
2. Mirá el lienzo: **Nuevo ticket → Leer prioridad → ¿Es crítico? → Revisar ticket → Guardar resultado**. Hacé clic en cada nodo y mirá qué muestra el Inspector.
3. Apretá **Validar**. Debería decir *El grafo es válido.*
4. Apretá **Publicar**. Debería aparecer *Versión 1 publicada.*
5. Apretá **Ejecutar**. Borrá lo que tenga el campo **Entrada JSON** y pegá:

```json
{"ticket": "Quiero cambiar mi plan mensual", "priority": "normal"}
```

6. Apretá **Iniciar ejecución**.

**Qué deberías ver:** la ejecución termina como **Completada**. En **Eventos** aparece **Rama omitida** en *Revisar ticket*: como no era crítico, se salteó la aprobación. Abrí **Resultado** a la derecha para ver lo guardado.

---

## Ejercicio 2 · Aprobar, rechazar y cancelar (10 min)

**Objetivo:** practicar el control humano.

1. Volvé a `Práctica 1`, haciendo clic en su nombre en la columna izquierda.
2. **Ejecutar** con:

```json
{"ticket": "Se cayó el sistema de pagos para todos", "priority": "critical"}
```

3. La ejecución queda en **Requiere aprobación**. Abrí **Ver contenido a aprobar** para revisar qué se va a guardar.
4. Apretá **Aprobar** y después **Confirmar decisión**. Pasa a **Completada**.
5. Ejecutá de nuevo con los mismos datos. Esta vez entrá a **Aprobaciones**, en la columna izquierda, y apretá **Rechazar** y **Confirmar decisión**. La ejecución queda **Fallida**, con el motivo *La revisión se rechazó.*
6. Ejecutá una tercera vez. Cuando pida aprobación, apretá **Cancelar**, arriba a la derecha, y confirmá. Queda **Cancelada**.

**Qué deberías ver:** en **Ejecuciones** están las cuatro, con estados distintos.

---

## Ejercicio 3 · La IA clasifica tickets (15 min)

**Objetivo:** usar la IA local.

> Antes de empezar, entrá a **Integraciones** y confirmá que Ollama diga **Disponible** y que aparezca `qwen3.5:9b`.

1. Creá un flujo con la plantilla **Soporte con IA**, con el nombre `Práctica IA`.
2. Hacé clic en el nodo **Clasificar ticket**. En el Inspector vas a ver las **Instrucciones** que recibe la IA (están en inglés, es normal) y el **Esquema JSON de salida**, que obliga a la IA a responder con una prioridad y un resumen.
3. **Publicar** y después **Ejecutar**. En esta plantilla **la IA decide la prioridad**, así que borrá la entrada de ejemplo y escribí solo el ticket. Probá estos tres, uno por ejecución:

```json
{"ticket": "No me llega el correo para cambiar mi contraseña"}
```
```json
{"ticket": "Desde las 10 ningún cliente puede pagar en la tienda online, todas las tarjetas son rechazadas"}
```
```json
{"ticket": "Revisar después"}
```

**Qué deberías ver:**

| Ticket | Prioridad esperada | Qué pasa |
| --- | --- | --- |
| Correo de contraseña | `normal` | Se completa solo. |
| Nadie puede pagar | `critical` | Pide aprobación. Aprobalo. |
| Revisar después | `unknown` | Se completa: la IA indica que no hay información suficiente. |

4. Mientras la IA trabaja, mirá **Eventos**: aparece un recuadro violeta **Generando** con el texto que va escribiendo. Es rápido, así que puede que lo veas solo un instante. Al terminar, el evento **Nodo completado** de *Clasificar ticket* muestra el modelo, cuánto tardó y cuántos tokens usó.
5. Inventá tus propios tickets y fijate si la IA acierta.

---

## Ejercicio 4 · Armar un flujo desde cero (15 min)

**Objetivo:** construir un flujo propio: la IA lee el mensaje de un cliente y dice si es un **reclamo** o una **consulta**.

1. Apretá **Nuevo flujo**, elegí **Flujo en blanco**, ponele de nombre `Reclamo o consulta` y creá el flujo. Solo aparece el nodo **Inicio manual**.
2. **Agregar nodo → Modelo de IA**. El nodo aparece en el lienzo, todavía sin conectar.
3. **Conectar:** arrastrá desde el **puntito del borde derecho** de *Inicio manual* hasta el **puntito del borde izquierdo** del nodo nuevo. Aparece una línea.
   - Otra forma: seleccioná *Inicio manual* y, en el Inspector, sección **Conexiones**, elegí el destino en **Conectar a…** y apretá la flecha.
4. Seleccioná el nodo de IA y, en **Instrucciones**, escribí:

```text
Leé el mensaje del cliente. Respondé en el campo "tipo" con "reclamo" si es una queja o un problema, o "consulta" si es una pregunta. En "resumen" escribí una frase breve en español.
```

5. En **Esquema JSON de salida**, borrá lo que tenga y pegá este molde, que define exactamente qué tiene que devolver la IA:

```json
{
  "type": "object",
  "properties": {
    "tipo": {"type": "string", "enum": ["reclamo", "consulta"]},
    "resumen": {"type": "string", "maxLength": 200}
  },
  "required": ["tipo", "resumen"],
  "additionalProperties": false
}
```

6. **Agregar nodo → Salida** y conectá la IA con la Salida, igual que en el paso 3.
7. Si un nodo quedó fuera de la vista, apretá **⤢** para ajustar el lienzo.
8. **Validar → Publicar → Ejecutar** con:

```json
{"mensaje": "Compré una heladera, llegó rota y nadie me responde"}
```

Y después con:

```json
{"mensaje": "¿Hacen envíos a Córdoba los fines de semana?"}
```

**Qué deberías ver:** `"tipo": "reclamo"` en la primera ejecución y `"tipo": "consulta"` en la segunda.

> Si **Validar** muestra errores, leelos: suelen indicar un nodo sin conectar ("nodo huérfano") o que falta una Salida.

---

## Ejercicio 5 · Ramas: separar reclamos de consultas (15 min)

**Objetivo:** usar una **Condición** para que los reclamos pasen por una aprobación y las consultas no. Seguí trabajando en `Reclamo o consulta`.

1. Quitá la conexión entre la IA y la Salida: seleccioná el nodo de IA y, en el Inspector, sección **Conexiones**, apretá el **tacho** que aparece junto a la conexión. También podés hacer clic sobre la línea en el lienzo y apretar **Supr**. Después eliminá esa Salida con **Eliminar nodo**: en el paso 5 vas a crear dos nuevas.
2. **Agregar nodo → Condición** y conectá la IA con la Condición.
3. Seleccioná la Condición y completá:
   - **Ruta del valor:** `tipo`
   - **Comparación:** `Es igual a`
   - **Valor a comparar (JSON):** `"reclamo"`. Va **con comillas**, porque es JSON.
4. **Agregar nodo → Aprobación**. Ponele de nombre `Revisar reclamo`.
5. Agregá dos nodos **Salida** y ponéles de nombre `Reclamos` y `Consultas`.
6. Conectá desde la Condición con el Inspector (**Conexiones**), que te deja elegir la rama:
   - **Rama Sí → Revisar reclamo**
   - **Rama No → Consultas**
7. Conectá **Revisar reclamo → Reclamos**.
8. **Validar → Publicar** (va a ser la **Versión 2**) **→ Ejecutar** con los dos mensajes del ejercicio 4.

**Qué deberías ver:** el reclamo pide aprobación y termina en *Reclamos*. La consulta termina directo en *Consultas*, con la rama del reclamo marcada como **Rama omitida**.

---

## Ejercicio 6 · Versiones y reejecuciones (10 min)

**Objetivo:** entender que cada versión publicada queda congelada.

1. En **Ejecuciones**, abrí una ejecución de `Reclamo o consulta` hecha con la **v1**, la del ejercicio 4.
2. Apretá **Reejecutar versión**. Se crea una ejecución nueva con **los mismos datos y la misma versión v1**, aunque ahora exista la v2. Arriba aparece **Ver corrida original**.
3. Entrá al flujo y bajá hasta **Versiones publicadas**. Apretá **Archivar** en la v1 y confirmá.
4. Intentá ejecutar: el selector de versión ya no ofrece la v1. Una versión archivada conserva su historial, pero no admite ejecuciones nuevas.

---

## Ejercicio 7 · Romper cosas a propósito (10 min)

Equivocarse sin miedo es la mejor forma de aprender. Probá:

| Prueba | Qué deberías ver |
| --- | --- |
| Ejecutar con texto suelto, sin `{ }` | *La entrada debe ser JSON válido.* |
| Crear un flujo en blanco y apretar **Validar** sin agregar nada | Errores: falta una Salida y el disparador no lleva a ninguna parte. |
| Agregar un nodo, no conectarlo y **Validar** | Aviso de nodo huérfano. |
| En **Integraciones**, cerrar Ollama y apretar **Comprobar** | **Sin conexión**. Una ejecución con IA reintenta dos veces y termina con *Ollama no está disponible*. Volvé a abrir Ollama. |
| En un nodo de IA, cambiar el modelo por `modelo-inventado:1`, publicar y ejecutar | *El modelo configurado no está instalado en Ollama.* |
| Aprobar algo y volver a intentar aprobarlo | No se puede: cada decisión se registra una sola vez. |

---

## Ejercicio 8 · Ordenar y limpiar (5 min)

1. En una ejecución terminada, el **ícono de tacho** la elimina junto con sus datos.
2. Para eliminar un flujo entero, entrá al flujo, hacé clic en la **flecha junto al título** y, abajo de todo, en **Eliminar flujo**. La app no lo permite si hay ejecuciones esperando aprobación: cancelalas o resolvelas primero.

---

## Si algo no funciona

| Síntoma | Solución |
| --- | --- |
| El navegador no abre la página | Revisá que Docker Desktop esté encendido y volvé a correr el comando del punto 2. |
| *Ports are not available … 3000* al iniciar | Otro programa usa el puerto. Usá el 3001, como indica el punto 2. |
| *La clave de acceso es incorrecta* | Copiala de `.env` (no de `.env.example`) con el comando del punto 2, sin espacios. |
| *Esperá un minuto para volver a intentar* | Hubo muchos intentos de clave fallidos. Esperá un minuto. |
| La IA no responde o *Ollama no está disponible* | Abrí Ollama desde el menú Inicio y revisá **Integraciones**. |
| *El modelo configurado no está instalado* | En PowerShell: `ollama pull qwen3.5:9b`. Descarga varios GB. |
| *El borrador cambió. Recargá el flujo* | El flujo estaba abierto en dos pestañas. Recargá la página (F5). |
| *Por reconciliar* en una ejecución | Pasa solo con conectores HTTP externos, que esta guía no usa. Ver la sección de seguridad del README. |

---

## Checklist final

- [ ] Encendí y apagué la app, e inicié sesión.
- [ ] Ejecuté un flujo sin IA, con y sin aprobación.
- [ ] Aprobé, rechacé y cancelé ejecuciones.
- [ ] La IA clasificó tickets normales, críticos y sin información.
- [ ] Armé un flujo desde cero con IA, esquema y salida.
- [ ] Usé una condición con ramas Sí y No.
- [ ] Publiqué una segunda versión, reejecuté la primera y la archivé.
- [ ] Provoqué errores a propósito y entendí los mensajes.

Si completaste todo, ya usaste las funciones principales de AgentFlow. Para profundizar, mirá el [README](../README.md) y la [arquitectura](ARCHITECTURE.md).
