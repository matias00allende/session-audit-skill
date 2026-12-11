# Mejora continua del entorno (`sa_learn.py`)

Registro: `~/.claude/state/mejora-continua/registro.jsonl` (o la ruta que se pase con `--registro`). Es aprendizaje operacional: cambia instrucciones, skills, hooks y herramientas; no cambia el modelo ni sus pesos, y no se debe describir como una mejora de capacidades internas.

## Ciclo

1. **Detectar** un problema real: una corrección del usuario, una prueba que falla, una herramienta que no funciona, un hallazgo del auditor.
2. **Registrar evidencia** (sesión y número de prompt, o archivo y línea) y la **causa raíz**; si no se puede confirmar, escribirla como hipótesis.
3. **Aislado o recurrente:** `sa_learn.py add --clave <slug> --capacidad <pieza responsable> --problema ... --evidencia ...`. El script cuenta ocurrencias. Con una sola no se cambia nada.
4. **Capacidad responsable:** la pieza concreta (`skill:redactar`, `hook:validador_de_comandos`, `regla:CLAUDE.md global`, `agente:x`, `herramienta:y`).
5. **Mejora proporcional**, con el mecanismo más simple: si se puede comprobar con una expresión regular o una validación, va a un hook o a un script; si exige juicio, a la skill; una regla permanente en CLAUDE.md es el último recurso.
6. **Prueba aislada:** un caso que falle sin la mejora y pase con ella (directorio temporal, datos sintéticos).
7. **Comparar** antes y después con el mismo comando y guardar ambas salidas.
8. **Incorporar** si demuestra beneficio: `sa_learn.py resolver --clave ... --accion ... --prueba ... --resultado adoptada --antes ... --despues ...`.
9. **Revertir** si introduce regresiones (`--resultado revertida`), desde el respaldo.
10. **Registrar el aprendizaje** en la memoria solo si no queda ya en el repositorio (skill, hook, prueba).
11. **Reutilizar:** `sa_learn.py recurrentes` al cerrar una sesión larga muestra lo recurrente sin mejora; una ocurrencia posterior a una mejora adoptada la reabre.

## Reglas

- Cambios autónomos solo si son locales, reversibles y de bajo riesgo, con respaldo y prueba. Los que tocan `settings.json` o hooks exigen respaldo previo y las suites en verde.
- Un subagente o un modelo de menor capacidad puede proponer una mejora, pero no modificar instrucciones, skills ni hooks globales: el cambio lo aplica el agente principal después de una validación independiente (prueba determinista o auditor de solo lectura).
- Ninguna mejora puede debilitar controles de seguridad, permisos, auditoría ni criterios de aceptación. Si una mejora exige relajar un control, es una decisión del usuario.
- No crear una skill para una sola regla, una convención de un proyecto o un incidente único; no duplicar lo que otra skill ya cubre.
- Al cambiar el modelo por defecto, volver a medir los avisos y reglas que se agregaron para compensar fallos del modelo anterior, y retirar lo que ya no aporte.
