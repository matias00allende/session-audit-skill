# Instalación de session-audit

## Como plugin

Desde una sesión de Claude Code:

```
/plugin marketplace add matias00allende/claude-code-skills-toolkit
/plugin install session-audit@matias-allende
```

El plugin instala la skill (`/session-audit:session-audit`), el agente `session-audit:auditor-sesion` y registra el hook en `PreCompact`, `SessionStart` y `Stop` sin editar `settings.json`. El comando del hook llama a `python`, que debe estar en el `PATH`. No combinar con la instalación por copia: el hook correría dos veces.

## Por copia

La skill funciona sola con sus scripts. El hook y el agente son opcionales: agregan el control antes de compactar, el aviso al iniciar sesión, el control de cierre y el auditor independiente.

## 1. Skill (obligatorio)

Copiar la carpeta completa a `~/.claude/skills/session-audit/`. Los scripts usan solo la biblioteca estándar de Python 3.9 o superior.

## 2. Agente auditor (opcional)

Copiar `agents/auditor-sesion.md` a `~/.claude/agents/`. Es de solo lectura (Read, Glob, Grep). Claude Code lo reconoce al reiniciar.

## 3. Hook (opcional)

Copiar `hooks/session_audit_hook.py` a `~/.claude/hooks/` y registrar los tres eventos en `~/.claude/settings.json`. Respaldar antes ese archivo: un hook mal registrado puede bloquear las herramientas.

```json
{
  "hooks": {
    "PreCompact": [
      { "hooks": [ { "type": "command", "command": "python \"$HOME/.claude/hooks/session_audit_hook.py\"", "timeout": 30 } ] }
    ],
    "SessionStart": [
      { "hooks": [ { "type": "command", "command": "python \"$HOME/.claude/hooks/session_audit_hook.py\"" } ] }
    ],
    "Stop": [
      { "hooks": [ { "type": "command", "command": "python \"$HOME/.claude/hooks/session_audit_hook.py\"" } ] }
    ]
  }
}
```

Si ya hay hooks registrados en esos eventos, agregar la entrada a la lista existente en vez de reemplazarla. El hook busca los scripts junto a su propia carpeta y, si no están, en `~/.claude/skills/session-audit/scripts`; ante un error propio sale con 0 y no bloquea.

Con el hook activo, `/compact` manual sin una auditoría vigente se detiene y ofrece tres rutas: ejecutar `/session-audit` y luego `/compact`, escribir `/compact directo` para compactar sin auditar, o no hacer nada. La compactación automática nunca se bloquea. Detalle en `references/hooks.md`.

## 4. Comprobar

```bash
python ~/.claude/skills/session-audit/tests/test_session_audit.py
```

Debe terminar con `FAIL 0`. Las pruebas del hook requieren el paso 3.

## Desinstalar

Quitar las tres entradas de `settings.json` (o restaurar el respaldo) y borrar la carpeta de la skill, el hook y el agente. El estado de cada proyecto queda en `<proyecto>/.claude/session-audit/` y se puede borrar aparte.
