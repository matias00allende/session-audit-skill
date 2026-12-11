# Modo punto (subcomando de /session-audit)

**Límites de uso:** No usar para cerrar la sesión (usar `/session-audit` sin argumentos o `/session-audit guardar`) ni para deshacer ediciones (menú nativo `/rewind`).

Argumentos: lo que sigue a `punto` (sin subcomando se ejecuta `create`).

El punto de control vive en `<proyecto>/.claude/wip.md`, dentro del bloque `<!-- CONTEXT -->`. No es el checkpointing nativo de Claude Code: `/rewind` deshace ediciones dentro de una sesión; este bloque guarda el estado de la tarea en disco y sobrevive a la sesión.

## Regla del archivo

Si un hook propio regenera `wip.md` (por ejemplo, para anexar un registro de actividad), debe conservar el primer bloque entre `<!-- CONTEXT -->` y `<!-- /CONTEXT -->`. Por eso:

- Escribir únicamente dentro de ese bloque, con `Edit`. Todo lo que quede fuera se pierde.
- Hay un solo punto de control vigente por proyecto. Un `create` nuevo reemplaza al anterior; no existe historial dentro de `wip.md`.

## create

Reemplazar el contenido del bloque por:

```markdown
<!-- CONTEXT -->
**Checkpoint:** [nombre] - [YYYY-MM-DD HH:MM]
**Tarea en curso:** [descripción]
**Paso completado:** [N de M] - [qué se terminó y cómo se verificó]
**Siguiente paso:** [acción específica y ejecutable]
**Archivos modificados:**
- [ruta] - [qué cambió]
**Datos clave:** [IDs, ARNs, nombres de recursos, decisiones tomadas; nunca secretos]
**Advertencias:** [qué no hacer, qué puede romperse, qué falta confirmar]
<!-- /CONTEXT -->
```

- "Siguiente paso" debe poder ejecutarlo alguien que no vio la conversación.
- Antes de un cambio riesgoso, agregar en "Advertencias" cómo revertirlo.
- Si no existe `.claude/` o `wip.md` en el proyecto, crearlos con el bloque.

Confirmar al usuario en una línea: nombre, proyecto y siguiente paso.

## status

Leer el bloque y comparar con la sesión: qué se completó desde el punto de control, qué falta y si el trabajo se desvió del plan. Si hay desviación, proponer actualizar el bloque.

## verify

1. Leer el bloque.
2. Comprobar con `Glob` que cada archivo listado existe.
3. Confirmar que el "Siguiente paso" sigue siendo válido con el estado real: releer el archivo o recurso involucrado, no asumirlo.
4. Informar qué sigue vigente y qué cambió.

## list

Mostrar el bloque vigente del proyecto y, como historial de actividad, las últimas líneas del registro de actividad del espacio de trabajo (`.claude/checkpoint.log`, si un hook propio lo escribe) que mencionan el proyecto. Si no hay `wip.md`, decir que el proyecto no tiene punto de control.

## clear

Al terminar la tarea, dejar el bloque así y luego, si es cierre de sesión, ejecutar el flujo completo de `/session-audit` (o `/session-audit guardar` si solo hace falta la memoria). El flujo completo también escribe un puntero al HANDOFF dentro de este bloque:

```markdown
<!-- CONTEXT -->
[Sin contexto guardado]
<!-- /CONTEXT -->
```

## Cuándo crear uno sin que lo pidan

- Tarea de más de 3 pasos o de más de 5 minutos: al iniciar y al cerrar cada paso.
- Antes de un cambio destructivo o difícil de revertir.
- Antes de lanzar un subagente de trabajo largo, de `/compact` o de `/clear`.
- Cuando una sesión de credenciales está por expirar con trabajo en curso.
- Al cambiar de proyecto dentro de la misma sesión.

## Casos límite

- **No se puede determinar el proyecto activo:** preguntar; no escribir en el `wip.md` de otro proyecto.
- **El bloque trae un punto de control de otra tarea sin cerrar:** mostrarlo y confirmar con el usuario antes de reemplazarlo.
