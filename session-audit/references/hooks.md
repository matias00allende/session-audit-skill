# Hook PreCompact / SessionStart de session-audit

Script: `hooks/session_audit_hook.py` de esta skill, copiado a `~/.claude/hooks/` y registrado en `~/.claude/settings.json` (pasos en `INSTALAR.md`).

## Qué documenta Claude Code (documentación oficial de hooks, consultada 2026-11-29; versión instalada 2.1.332)

- PreCompact recibe `trigger` (manual o auto), `custom_instructions`, `transcript_path`, `session_id` y `cwd`.
- Exit 2 o `decision: block` bloquean la compactación (manual y auto); stderr es el motivo. El stdout plano se usa como instrucciones del resumen.
- Un hook no puede pedir interacción (no hay terminal). Por eso el "menú" se implementa como bloqueo explicativo con tres rutas.

## Comportamiento

| Caso | Resultado |
|---|---|
| manual, auditoría vigente (check SEGURO y misma huella de prompts y ediciones) | permite |
| manual, `/compact directo` | permite, deja respaldo y registra `compactacion_directa` |
| manual, sin auditoría vigente | bloquea (exit 2) con las tres rutas; cancelar = no hacer nada |
| auto | nunca bloquea; escribe AUTOBACKUP.md y digest (sin LLM); lock de 20 s evita duplicados |
| error propio del hook | permite (exit 0) |
| SessionStart | puntero de una línea al HANDOFF si hay requerimientos abiertos o tras compactar; tras compactar reinyecta las restricciones del usuario guardadas en AUTOBACKUP.md; anuncia un encargo activo ligado a la carpeta (solo si tiene requerimientos abiertos) |
| Stop, mensaje final que declara cierre total y hay un encargo activo con abiertos | bloquea una vez con `{"decision":"block","reason":...}` e indica el comando `siguiente` |
| Stop, mensaje final que declara listo, con código editado y ningún comando no trivial posterior | bloquea una vez; pide ejecutar la comprobación mínima o informar NO VERIFICADO; advierte no ejecutar generadores sobre documentos editados a mano |
| Stop con `stop_hook_active`, dentro de un subagente, sin afirmación de cierre o tras 3 bloqueos en la sesión | no actúa |

Sin recursión: el hook no invoca al modelo ni a otros hooks. Sin bucle de bloqueo: `/compact directo` siempre pasa. Cambiar la sesión (nuevos prompts o ediciones) invalida el sello y vuelve a exigir auditoría para compactar manualmente.

## Contrato del evento Stop (guía oficial de hooks, consultada el 2026-11-30)

El JSON de entrada trae `stop_hook_active` y `last_assistant_message`. Para impedir el cierre se responde `{"decision": "block", "reason": "..."}`; el motivo vuelve a Claude. Claude Code anula el hook si bloquea ocho veces seguidas sin una llamada a herramienta entre medio, por eso el hook sale de inmediato con `stop_hook_active` y lleva su propio tope de 3. Registrado con `--soft`: un error del hook nunca detiene la sesión. Probado con una suite adversarial y en una sesión real.

## Límites conocidos

- La huella cuenta prompts reales y ediciones de archivo; cambios hechos solo por Bash no la alteran.
- El control de cierre es una heurística: reconoce afirmaciones de cierre por expresión regular y considera comprobación cualquier comando posterior que no sea trivial (`ls`, `cat`, `git status`...). No sabe si ese comando probaba lo correcto; eso sigue siendo tarea de `/session-audit verificar`.
- Las restricciones se detectan por expresión regular sobre prompts de menos de 3.000 caracteres; una restricción dicha con otras palabras puede no capturarse.
- El hook no ejecuta la skill: auditar sigue siendo un paso del usuario.
- Para desactivarlo: quitar sus entradas de `settings.json` (o restaurar el respaldo hecho al instalar).
