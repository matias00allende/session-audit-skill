---
name: session-audit
description: >
  Cierre de sesión con auditoría real: reconstruye todos los requerimientos desde la
  transcripción original, los contrasta con archivos y sistemas, corrige lo pendiente,
  persiste conocimiento y handoff en el proyecto y dice si es seguro compactar o limpiar.
  Usar cuando el usuario diga "session-audit", "audita la sesión", "cierra la sesión",
  "terminar sesión", "antes de compactar", "antes de /clear", "qué falta", "cumplí todo
  lo pedido", "guardar y limpiar", o cuando el hook PreCompact detenga una compactación.
  Incluye cuatro subcomandos: "/session-audit guardar" (solo
  memoria global; "guardar estado", "dejar registrado"), "/session-audit verificar [tarea]"
  (gate rápido de una tarea; "verifica que funciona", "está listo?"), "/session-audit punto
  [create|status|verify|list|clear]" (punto de control en wip.md; "checkpoint", "dónde íbamos") y "/session-audit contexto" (qué control usar: Esc, /rewind, /compact, /context, /clear; "la conversación está muy larga", "limpia el chat").
argument-hint: "[guardar | verificar [tarea] | punto [create|status|verify|list|clear] | contexto | --forzar-auditor]"
model: sonnet
allowed-tools: Read Glob Grep Edit Write Bash Agent
---

# session-audit - Auditoría y cierre de sesión

Argumentos: **$ARGUMENTS**

## Subcomandos (si el primer argumento es uno de ellos, hacer solo eso)

| Argumento | Qué hacer |
|---|---|
| `guardar` | Leer `references/modo-guardar.md` y seguirlo (memoria global, sin auditoría) |
| `verificar [tarea]` | Leer `references/modo-verificar.md` y seguirlo (gate de una tarea, sin ledger) |
| `punto [sub]` | Leer `references/modo-punto.md` y seguirlo (punto de control en `wip.md`) |
| `contexto` | Leer `references/modo-contexto.md` y seguirlo (qué control nativo usar sobre la conversación) |
| (vacío o `--forzar-auditor`) | Flujo completo de abajo |

Los scripts hacen lo determinista; tú solo decides lo semántico (qué fue un requerimiento, qué evidencia lo prueba).
`S="${CLAUDE_SKILL_DIR}/scripts"` · todos con `python -I "$S/<script>" ...` y `--cwd <carpeta de trabajo>`.

**Regla inviolable:** sin evidencia verificable un requerimiento NO está cumplido. "Demostrado" solo lo calcula `sa_verify.py`; nunca se escribe a mano. No inventes resultados, no ocultes bloqueos, no reduzcas el alcance, no declares 100 % sin demostrarlo. No ejecutes `/clear` ni `/compact`.

## Flujo (en este orden)

1. **Extraer** (sin LLM): `sa_extract.py run` imprime sesión, prompts nuevos sin revisar, compactaciones, archivos y delegaciones. Si es una sesión nueva sobre un proyecto con ledger previo, lee primero `.claude/session-audit/HANDOFF.md`.
2. **Leer solo lo nuevo:** `sa_extract.py show --since <reviewed_upto> --max 500`. Marcas: `M` = posible corrección/cancelación, `N` = lenguaje normativo. Texto completo de un prompt: `show --id P7 --full`. Las decisiones tomadas por el usuario vía AskUserQuestion aparecen como DECISION. No uses el chat ni resúmenes de compactación como fuente.
3. **Descomponer** en requerimientos atómicos y verificables (`sa_ledger.py add` con JSON por stdin: `text`, `origin:"P3"`, `criterio` (obligatorio), `tipo: explicito|restriccion|excepcion`, y opcionales `responsable`, `deps:["R001"]`, `bloques`). Si un prompt trae el campo `full` en el digest, leer ese archivo: es el texto íntegro de un prompt largo. Una restricción ("nunca X") es un requerimiento. No infieras requerimientos no pedidos. Instrucciones cambiadas o anuladas: `sa_ledger.py ciclo R003 --vida modificado|cancelado|reemplazado --por R007 --origen P9`. Ante contradicción, vale la más reciente del usuario; si es ambigua, bloquéalo como `--kind usuario` y pregunta.
4. **Auditar con evidencia real:** por cada requerimiento vigente, `sa_ledger.py evidence R00N --type ...` (tipos en `references/evidencia.md`; preferir los deterministas: `file_contains`, `cmd`, `py_compile`, `no_placeholders`, `file_sha`). Usa la tabla de `references/modo-verificar.md` para elegir la comprobación mínima por tipo de trabajo. Luego `sa_verify.py` (re-ejecuta todo; `--incremental` omite lo no cambiado) y `sa_lint.py` (integridad del registro: sin criterio, evidencia inexistente, dependencias, validaciones obsoletas porque el archivo cambió después, delegaciones abiertas, cobertura de la fuente, cierre incompatible). Ambos deben pasar: uno prueba la implementación, el otro la consistencia del registro.
5. **Corregir sin pedir permiso** todo lo pendiente que esté autorizado: ejecuta, repara, vuelve a `sa_verify.py`. Repite hasta demostrar o hasta un bloqueo real (`sa_ledger.py block R00N --kind herramienta|entorno|usuario --razon ... --evidencia ... --alternativas ... --impacto ... --condicion ...`). `sa_ledger.py siguiente` indica la próxima tarea ejecutable según dependencias. Toda tarea delegada se registra (`sa_ledger.py deleg add T-01 --reqs R00N --agente ... --entregable ...`) y se cierra solo después de verificar su resultado (`deleg close T-01 --estado integrado|fallido|abandonado`). No cuentan como bloqueo la pereza ni "requiere más tiempo". Acciones destructivas, envíos externos, rotación de credenciales, repos y pipelines nuevos: solo con la autorización que ya existe en la sesión.
6. **Auditor independiente** (solo si ≥8 requerimientos, ≥10 archivos tocados, hubo delegaciones o compactaciones, o `--forzar-auditor`): lanza el agente `auditor-sesion` (`session-audit:auditor-sesion` si la skill se instaló como plugin; model sonnet, solo lectura) con las rutas del digest y del ledger; instrucción de `references/auditor.md`. Aplica su veredicto: omisiones nuevas -> `add`; `CONFIRMA` sobre evidencia `observed` -> `sa_ledger.py ratify`; `REFUTA` -> corregir y volver al paso 4. Si `auditor-sesion` aún no está registrado (los agentes nuevos se cargan al iniciar Claude Code), usa `general-purpose` con model sonnet, la misma plantilla y la orden explícita de no modificar nada. Su informe no es prueba; las comprobaciones deterministas sí.
7. **Persistir:** `sa_ledger.py note --objetivo ... --siguiente ... --decision ... --conocimiento ... --bloqueo ...` (sin secretos; solo referencias a dónde viven) y `--reviewed N` con el último prompt revisado. Si la sesión mostró una corrección del usuario o un fallo de una capacidad, registrarlo con `sa_learn.py add` (clave, capacidad, problema, evidencia): un caso aislado no cambia nada; desde la segunda ocurrencia se propone una mejora con su prueba (`references/mejora-continua.md`). Reutiliza la estructura documental del proyecto: actualiza su README/docs/CLAUDE.md si se modificaron scripts, configuración o infraestructura (el control lo avisa), y la memoria con el formato de `references/modo-guardar.md` (léelo solo si hay que escribirla; no dupliques lo que el repositorio ya registra).
8. **Cerrar:** `sa_close.py handoff` y `sa_close.py check` (escribe HANDOFF.md, informe AUDIT-*.md y el bloque CONTEXT de wip.md; valida secretos, guiones, consistencia, docs). Luego `sa_close.py recover` comprueba que HANDOFF.md y el ledger contienen todas las secciones y los requerimientos abiertos, es decir, lo necesario para que una sesión nueva continúe sin el chat. Si `check` da PROBLEMA, corrige y repite 8.

## Salida visible (nada más)

```
Cumplimiento demostrado: NN,N % (k de n)
Omisiones detectadas: ...
Correcciones ejecutadas: ...
Bloqueos reales: ... (tipo)
Registros: <ruta>/.claude/session-audit/ (HANDOFF.md, ledger.json, AUDIT-*.md)
SEGURO /compact y /clear: SI | NO (motivo)
```

## Encargos de larga duración

Un pedido extenso que cruza sesiones (decenas de requerimientos) lleva ledger propio en su carpeta: guardar el pedido íntegro, fijarlo con `sa_ledger.py --cwd <carpeta> fuente --path PROMPT.md [--bloques bloques.json]` (el lint vigila su hash y que cada bloque tenga requerimiento) y registrarlo con `sa_ledger.py --cwd <carpeta> encargo --activar "título" --origen <carpeta de trabajo>`. Mientras tenga requerimientos abiertos, SessionStart lo anuncia en esa carpeta de trabajo y el control de cierre impide declararlo terminado. Al completarlo: `encargo --cerrar`.

## Estados

Derivados, nunca escritos a mano: Pendiente, En ejecución (`start`), Implementado sin validar, Validado con evidencia, Parcialmente cumplido, Incumplido, No verificable, Bloqueado y No aplicable (`ciclo --vida no_aplica --razon ...`, fuera del denominador e informado aparte). El porcentaje es validados sobre aplicables; bloqueados, parciales y no verificables cuentan en el denominador.

## Integración con compactación y cierre (hook `session_audit_hook.py`)

- `/compact` manual sin auditoría vigente queda **bloqueado** con tres rutas: `/session-audit` y luego `/compact`; `/compact directo`; o no hacer nada. Si el control da SEGURO: SI y no hay cambios posteriores, `/compact` pasa sin repetir la auditoría.
- Compactación automática: nunca se bloquea; el hook deja `AUTOBACKUP.md` y el digest sin gastar tokens. Tras compactar, `SessionStart` indica el HANDOFF.
- Las restricciones dichas por el usuario ("no pierdas mis cambios manuales", "no ejecutes sin autorización") se guardan literales en `AUTOBACKUP.md` antes de compactar, se pasan como instrucción del resumen y se reinyectan al reanudar.
- Control de cierre (evento Stop): si el mensaje final declara el trabajo listo y se editó código sin ejecutar nada después, o declara terminado un encargo con requerimientos abiertos, el hook devuelve el motivo una vez para que se verifique o se informe como no verificado. No actúa en turnos sin cambios de código, en subagentes ni más de 3 veces por sesión.
- Detalle y límites: `references/hooks.md`.

## Referencias bajo demanda

`references/evidencia.md` (tipos de evidencia y ejemplos) · `references/mejora-continua.md` (ciclo de aprendizaje y `sa_learn.py`) · `references/auditor.md` (prompt del auditor) · `references/hooks.md` (hook, pruebas, límites) · `references/diseno.md` (decisiones de diseño) · `references/modo-guardar.md`, `modo-verificar.md`, `modo-punto.md`, `modo-contexto.md` (subcomandos).
