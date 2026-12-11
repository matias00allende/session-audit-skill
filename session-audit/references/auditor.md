# Prompt del auditor independiente

Lanzar con el agente `auditor-sesion` (model sonnet, solo lectura). Plantilla:

```
Audita la sesion <sid>. Digest de prompts: <ruta>/.claude/session-audit/digest/<sid>.jsonl
Ledger: <ruta>/.claude/session-audit/ledger.json
Artefactos: rutas absolutas en el ledger (evidencia.path). Proyecto: <raiz>.
Primero deriva tu propia lista de requerimientos desde el digest; despues abre el ledger y comparalo.
Devuelve OMISIONES y VEREDICTOS en el formato de tu definicion. No modifiques nada.
```

Para un encargo de larga duración (ledger con `meta.fuente`), cambiar la primera línea por la fuente de verdad y, si el pedido es extenso, repartirlo entre dos auditores por rango de líneas, cada uno con los requerimientos de su parte:

```
Audita el encargo cuya fuente de verdad es <ruta>/PROMPT-ORIGINAL.md (tu parte: lineas A a B).
Ledger: <ruta>/.claude/session-audit/ledger.json   Indice de artefactos (solo para ubicar archivos): <ruta>/INDICE.md
Primero deriva tu propia lista de requerimientos desde la fuente; despues abre el ledger y comparalo.
Devuelve OMISIONES, AGRUPACIONES_QUE_OCULTAN, VEREDICTOS, EVIDENCIA_DEBIL, OTROS_HALLAZGOS y MUESTRA. No modifiques nada.
```

Guardar en el registro del encargo el prompt de lanzamiento, el informe literal y el tratamiento de cada hallazgo (corregido, refutado con evidencia o abierto).

No pasar conclusiones propias ni el porcentaje: el auditor debe formar su juicio sin ancla. Condición de uso: 8 o más requerimientos, 10 o más archivos, delegaciones, compactaciones o `--forzar-auditor`. Una sola invocación por auditoría; si REFUTA, corregir y re-verificar de forma determinista en vez de relanzarlo.
