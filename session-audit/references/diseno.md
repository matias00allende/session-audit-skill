# Decisiones de diseño

## Un solo punto de entrada

`session-audit` reúne cuatro tareas que antes eran skills separadas y competían por los mismos disparadores. Cada una quedó como subcomando, con sus límites de uso en su propio archivo de referencia:

| Subcomando | Qué conserva | Referencia |
|---|---|---|
| `verificar` | Tabla de comprobaciones por tipo de trabajo y la regla "evidencia ejecutada, no leída". Es el gate por tarea; la auditoría completa lo aplica a toda la sesión. | `modo-verificar.md` |
| `guardar` | Formato de memoria persistente y política de qué no guardar. | `modo-guardar.md` |
| `punto` | Bloque `<!-- CONTEXT -->` de `.claude/wip.md`, donde además se deja un puntero al HANDOFF. | `modo-punto.md` |
| `contexto` | Tabla para elegir entre Esc, `/rewind`, `/compact`, `/context` y `/clear`; recomienda auditar antes de compactar o limpiar. | `modo-contexto.md` |

Los subcomandos corren con el modelo de la skill. Si el costo pesa, `verificar` y `punto` se pueden separar otra vez como skills propias con un modelo más económico.

## Relación con otras piezas

- `/goal` (comando nativo de Claude Code): no se duplica. Un `/goal` puede usar "`sa_close.py check` da SEGURO: SI" como criterio verificable de término.
- Otros hooks de `PreCompact`, `SessionStart` o `Stop` ya registrados se conservan: el hook de esta skill es adicional y no los modifica.
- No depende de plugins ni de skills externas.

## Patrones aplicados

- Scripts deterministas para la extracción y la verificación: el porcentaje de cumplimiento lo calcula `sa_verify.py`, nunca el modelo.
- Carga selectiva: solo se leen los prompts nuevos desde la última revisión.
- Evaluador separado del generador: el auditor es un agente de solo lectura con contexto limpio, y su informe no cuenta como prueba por sí solo.
- Estado en archivos recuperables (`ledger.json`, `HANDOFF.md`, `AUTOBACKUP.md`) en vez de memoria del chat.
