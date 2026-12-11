# Modo contexto (subcomando de /session-audit)

**Límites de uso:** No usar para guardar el estado del trabajo (usar `/session-audit guardar` o `/session-audit punto`) ni para recargar la memoria (usar `/arrancar`).

Los controles son acciones del usuario en el teclado o comandos nativos: esta skill elige el adecuado, explica qué se conserva y qué se pierde, y deja el trabajo a salvo antes. No se pueden ejecutar por el usuario.

## Tabla de decisión

| Situación | Control | Qué pasa |
|---|---|---|
| La respuesta va en dirección equivocada | `Esc` | Interrumpe el turno; se conserva lo ya hecho |
| Volver a un punto anterior de la conversación o del código | `Esc` dos veces con el prompt vacío, o `/rewind` | Abre el menú de rewind |
| Depuración larga ya resuelta, misma tarea | `/rewind` y "Summarize from here" | Resume desde ese punto y mantiene el inicio intacto |
| Conversación larga, mismo proyecto | `/session-audit` y luego `/compact [instrucciones]` | Audita y persiste antes; el hook PreCompact bloquea `/compact` sin auditoría vigente (alternativa: `/compact directo`) |
| Saber qué ocupa el contexto | `/context` | Muestra el uso y sugerencias |
| Pregunta lateral que no debe quedar en el historial | `/btw <pregunta>` | Responde sin agregar al historial; sin herramientas |
| Cambio total de tarea o proyecto | `/session-audit` y luego `/clear` | Conversación nueva con contexto vacío |

## Detalle de cada control

**Esc.** Interrumpe el turno en curso. Si el error se repite, no basta corregirlo en cada turno: pedir que la regla quede escrita en el CLAUDE.md del proyecto o en memoria (`/session-audit guardar`).

**Menú de rewind** (`/rewind`, o `Esc` dos veces con el prompt vacío; si hay texto escrito, el doble `Esc` solo borra el borrador). Lista los prompts enviados y, sobre el punto elegido, permite:

- restaurar código y conversación, solo la conversación o solo el código;
- resumir desde ese punto en adelante o hasta ese punto.

Límites: no revierte archivos que solo fueron modificados por comandos Bash ni, en general, las ediciones hechas por subagentes; para eso se usa git. No reemplaza al control de versiones.

**/compact [instrucciones].** Resume la conversación para liberar contexto. Conviene ejecutarlo al cerrar cada tarea o subtarea larga, sin esperar a que la sesión pese: el contexto acumulado se vuelve a pagar en cada turno. Pasar instrucciones de foco, por ejemplo: `/compact conserva el plan aprobado, los IDs de recursos y los pendientes`. La compactación automática ocurre sola cuando el contexto se acerca al límite.

**/clear** (alias `/reset`, `/new`). Inicia una conversación nueva con contexto vacío. La anterior no se borra: se recupera con `/resume`. No guarda nada en memoria por sí solo.

## Procedimiento

1. Identificar la situación del usuario en la tabla. Si no la especificó, recomendar un control con una línea de justificación.
2. Antes de `/compact`, `/clear` o un rewind que descarte trabajo:
   - tarea en curso: `/session-audit punto` para dejar el bloque `<!-- CONTEXT -->` de `wip.md` al día;
   - tarea terminada o cierre de sesión: `/session-audit` (incluye la memoria vía `/session-audit guardar`). Con compactación automática no hay que hacer nada: el hook deja AUTOBACKUP.md sin gastar tokens.
3. Indicar exactamente qué debe teclear el usuario y qué se conserva.

## Casos límite

- **La conversación se compactó y se perdió un dato importante:** leer `wip.md` del proyecto y la memoria (`/arrancar`). Los datos críticos deben vivir ahí, no solo en el historial.
- **No se sabe en qué mensaje estaba el estado correcto:** abrir el menú de rewind y recorrer la lista de prompts.
- **Se quiere probar otro enfoque sin perder la conversación actual:** restaurar con rewind descarta lo posterior; si ambas líneas importan, hacer `/session-audit punto` antes.
