# session-audit

Skill de [Claude Code](https://docs.claude.com/en/docs/claude-code/skills) para
cerrar una sesión de trabajo con una auditoría real: reconstruye lo que el
usuario pidió desde la transcripción, lo contrasta con evidencia que se puede
volver a ejecutar, deja un relevo en el proyecto y dice si es seguro compactar
o limpiar la conversación.

Regla central: sin evidencia verificable, un requerimiento no cuenta como
cumplido. El porcentaje de cumplimiento lo calcula un script, nunca el modelo.

## Qué hace

1. **Extrae** los pedidos del usuario desde la transcripción de la sesión, sin
   usar el modelo y sin depender del resumen de una compactación.
2. **Registra** cada pedido como requerimiento atómico con su criterio de
   aceptación, en un `ledger.json` dentro del proyecto.
3. **Verifica** cada requerimiento con evidencia determinista (un archivo que
   existe o contiene algo, un comando que termina bien, un script que compila)
   y la vuelve a ejecutar en cada cierre.
4. **Audita** con un agente independiente de solo lectura, cuando la sesión es
   grande o hubo delegaciones.
5. **Deja un relevo** (`HANDOFF.md`) para que otra sesión continúe sin el chat.

Salida visible, y nada más:

```
Cumplimiento demostrado: NN,N % (k de n)
Omisiones detectadas: ...
Correcciones ejecutadas: ...
Bloqueos reales: ... (tipo)
Registros: <ruta>/.claude/session-audit/ (HANDOFF.md, ledger.json, AUDIT-*.md)
SEGURO /compact y /clear: SI | NO (motivo)
```

## Subcomandos

| Comando | Qué hace |
|---|---|
| `/session-audit` | Auditoría y cierre completos |
| `/session-audit verificar [tarea]` | Gate rápido de una tarea: exige una comprobación ejecutada y su salida |
| `/session-audit punto [create\|status\|verify\|list\|clear]` | Punto de control de la tarea en curso, en `.claude/wip.md` |
| `/session-audit guardar` | Guarda en la memoria persistente lo que no queda en el repositorio |
| `/session-audit contexto` | Indica qué control usar sobre la conversación: Esc, `/rewind`, `/compact`, `/context` o `/clear` |

## Contenido

| Carpeta | Qué trae |
|---|---|
| `session-audit/SKILL.md` | Instrucciones de la skill |
| `session-audit/scripts/` | Siete scripts Python (extracción, registro, verificación, integridad del registro, cierre, aprendizaje). Solo biblioteca estándar |
| `session-audit/references/` | Tipos de evidencia, subcomandos, hook, auditor y decisiones de diseño |
| `session-audit/hooks/` | Hook opcional para `PreCompact`, `SessionStart` y `Stop` |
| `session-audit/agents/` | Agente auditor de solo lectura, opcional |
| `session-audit/tests/` | 47 pruebas de los scripts y del hook |

## Instalación

Como plugin de Claude Code, desde una sesión:

```
/plugin marketplace add matias00allende/claude-code-skills-toolkit
/plugin install session-audit@matias-allende
```

El plugin instala la skill, el agente auditor y registra el hook.

Por copia: pasos completos en [`session-audit/INSTALAR.md`](session-audit/INSTALAR.md). En
resumen: copiar la carpeta `session-audit/` a `~/.claude/skills/` y, si se
quiere el control antes de compactar, copiar el hook y registrarlo en
`~/.claude/settings.json`.

Con el hook activo, un `/compact` manual sin auditoría vigente se detiene y
ofrece tres rutas: auditar y luego compactar, escribir `/compact directo` para
compactar sin auditar, o no hacer nada. La compactación automática nunca se
bloquea: solo deja un respaldo.

## Límites

- La extracción lee la transcripción local de Claude Code; no funciona con
  sesiones de otro equipo.
- El control de cierre reconoce afirmaciones como "listo" por expresión
  regular: es una heurística, con falsos positivos posibles.
- Los cambios hechos solo por comandos de shell no alteran la huella que
  invalida una auditoría.

Otras skills del mismo autor citadas en las referencias (`/depurar`,
`/revisar-codigo`, `/doc`, `/arrancar`) están en
[`claude-code-skills-toolkit`](https://github.com/matias00allende/claude-code-skills-toolkit).

## Autor

Matías Allende
[LinkedIn](https://www.linkedin.com/in/matiasallende/) · [GitHub](https://github.com/matias00allende)

## Licencia

MIT. Ver [LICENSE](LICENSE).
