# Modo guardar (subcomando de /session-audit)

**Límites de uso:** No usar para un punto de control de una tarea en curso (usar `/session-audit punto`), para generar documentación del proyecto (usar `/doc`) ni para cerrar la sesión con auditoría (usar `/session-audit` sin argumentos).

Memoria: `~/.claude/projects/<proyecto>/memory/` (índice en `MEMORY.md`).


## Qué capturar

1. Proyecto activo: nombre y ruta.
2. Qué se hizo: cambios, análisis y decisiones concretas.
3. Estado: qué funciona y está verificado, qué queda pendiente, qué está bloqueado y por qué.
4. Próximo paso: una acción específica.
5. Decisiones no obvias con su razón.
6. Contexto que no está en el código ni en la documentación y se perdería.

## Qué no guardar

- Lo que el repositorio ya registra: estructura de código, historial de git, contenido de README o CLAUDE.md. Si lo aprendido es una regla del proyecto, va en su documentación, no en memoria.
- Secretos, contraseñas, tokens, OTP ni datos personales (números de identificación, salud). Solo la referencia a dónde viven.
- Estados sin evidencia. Lo verificado se anota como verificado; lo demás como "por confirmar". Nunca "100 %" ni "terminado" sin la evidencia que lo respalda.

## Procedimiento

1. Leer `MEMORY.md` y buscar si ya existe un archivo para el proyecto o tema (`Grep` por nombre).
2. Si existe: leerlo y actualizarlo con `Edit`. Corregir o eliminar lo que quedó obsoleto en vez de agregar una versión contradictoria debajo.
3. Si no existe: crear un archivo con un solo tema, nombrado `project_<tema>.md`, `feedback_<tema>.md`, `reference_<tema>.md` o `user_<tema>.md`.
4. Actualizar la línea del índice en `MEMORY.md` (una línea por memoria, bajo la sección que corresponda). El índice no lleva contenido, solo el puntero y el estado en pocas palabras.
5. Si la tarea terminó, vaciar el bloque de `<proyecto>/.claude/wip.md` dejando `[Sin contexto guardado]` entre las marcas `<!-- CONTEXT -->`.
6. Confirmar al usuario qué archivos se crearon o actualizaron, con su ruta.

## Formato del archivo de memoria

```markdown
---
name: <slug-corto-en-kebab-case>
description: <una línea: estado actual y qué queda pendiente; se usa para decidir relevancia>
metadata:
  type: project
---

[Hecho, decisión o estado principal]

**Why:** [razón]
**How to apply:** [qué hacer con esto en la próxima sesión]

**Pendiente:**
- [tarea]

**Próximo paso:** [acción específica]
```

- `type`: `project` (trabajo en curso, metas, restricciones), `feedback` (cómo quiere trabajar el usuario, con su porqué), `reference` (punteros a recursos externos), `user` (rol y preferencias).
- Fechas absolutas (`2026-11-25`), nunca "ayer" o "la próxima semana".
- Enlazar memorias relacionadas con `[[slug]]`.
- Línea del índice: `- [Título](archivo.md) - estado en pocas palabras`.
- Solo guion simple `-`; texto con tildes y ñ; rutas y claves en ASCII.

## Casos límite

- **MEMORY.md no existe:** crearlo con el encabezado `# Memory Index` y agregar la primera entrada.
- **Contexto insuficiente para saber qué se hizo:** guardar al menos proyecto, estado y próximo paso, con la nota "contexto parcial, completar en la próxima sesión". No rellenar con supuestos.
- **Una memoria existente resulta falsa:** corregirla o borrarla y decirlo al usuario; una memoria errónea es peor que ninguna.
- **Varias tareas de proyectos distintos en la sesión:** un archivo por proyecto, no uno combinado.
