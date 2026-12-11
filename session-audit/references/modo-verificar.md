# Modo verificar (subcomando de /session-audit)

**Límites de uso:** No usar para buscar la causa de un fallo (usar `/depurar`) ni para revisar la calidad del código (usar `/revisar-codigo`). Para auditar toda la sesión, usar `/session-audit` sin argumentos.

Tarea a verificar: el texto que sigue al subcomando


## Paso 1 - Definir qué se verifica

Listar los requisitos de la tarea uno por uno, desde la fuente de verdad (el pedido del usuario, el plan aprobado, la especificación o el estándar aplicable), no desde lo que se recuerda haber hecho. Cada requisito lleva su propia comprobación.

| Tipo de trabajo | Comprobación mínima |
|---|---|
| Script o código | Ejecutarlo con un caso real y comparar la salida con la esperada |
| Sintaxis tras editar | `.py`: `python -m py_compile`; `.json`: `python -m json.tool`; `.sh`: `bash -n`; `.js`: `node --check`; TypeScript: `tsc --noEmit`; Rust: `cargo check` |
| Plantilla CloudFormation | `cfn-lint` o `validate-template`, y Change Set revisado antes de ejecutar |
| Despliegue | Estado del stack o del pipeline con el ID de la ejecución actual, más una prueba funcional del cambio. Un despliegue verde no prueba que el cambio funcione |
| Frontend | Servidor local, navegar el flujo real, captura de pantalla y revisión visual |
| Tarea web ya desplegada | Verificar lo que producción añade: `curl -sI` contra la URL pública (CSP, caché, redirecciones), navegador real a través de la CDN y recorrido de punta a punta con una cuenta real del usuario. "Succeeded" del pipeline o un 401 esperado no cierran la tarea. Si no hay acceso, queda NO VERIFICADO con el comando que el usuario debe correr |
| Archivo creado o configuración | Leer el archivo en disco y confirmar el contenido |
| Skill, hook o settings | Leer el archivo, validar frontmatter o JSON, y probar el comando del hook con un caso sintético |
| Documento de más de 3 oraciones | corrector automático (por ejemplo LanguageTool) sobre el archivo |
| Cualquier archivo de texto | Sin em dash ni en dash: `grep -nP "[\x{2013}\x{2014}]" <archivo>` debe dar 0 líneas |
| Generación masiva | Conteo contra la fuente (sin faltantes ni duplicados) y una muestra de casos extremos |
| Documentación | El README o docs del proyecto reflejan el cambio hecho |

Si el tipo de trabajo no está en la tabla, escribir la condición de éxito antes de ejecutar nada.

## Paso 2 - Ejecutar

- Ejecutar la comprobación y capturar la salida real.
- Verificar ejecutando, no leyendo: revisar el código no reemplaza correrlo.
- El reporte de un subagente ("tests OK") no es evidencia. Repetir la comprobación o cruzarla contra una fuente determinista (listado en disco, salida de `describe-*` o `list-*`, conteo).
- Un estado documentado (ficha, informe, memoria) se contrasta con el código y el recurso real antes de darlo por vigente.
- Si falla: la tarea no está completa. Corregir, o pasar a `/depurar`, y volver al Paso 1.

## Paso 3 - Adjuntar evidencia

```
## Verificación
Tarea: [qué se hizo]

| Requisito | Comprobación | Resultado |
|---|---|---|
| [requisito] | [comando o lectura exacta] | [salida real resumida] |

Estado: VERIFICADO
```

Estados posibles, sin intermedios:

- **VERIFICADO:** todas las comprobaciones se ejecutaron y pasaron.
- **PARCIAL:** indicar por requisito cuál pasó, cuál falló y cuál no se probó.
- **NO VERIFICADO:** no se pudo ejecutar. Indicar la razón exacta, separando bloqueado por herramienta (falta algo en este entorno) de bloqueado por entorno (acceso, credenciales, TTY), y el comando que el usuario debe correr para confirmarlo.

## Reglas

- No declarar "listo", "completado" ni "100 %" sin evidencia ejecutada en esta sesión. "Debería funcionar" no es verificación.
- Si estás por escribir "listo", "perfecto" o "debería funcionar" sin una comprobación ejecutada después del último cambio, detente y ejecútala; el apuro o el largo de la sesión no son excepción. El hook de cierre (Stop) bloquea ese caso una vez cuando hubo edición de código y ningún comando posterior.
- Una prueba nueva debe poder fallar: si es barato, comprueba que falla sin el arreglo (revertir, ejecutar, restaurar) antes de darla por válida.
- No inferir resultados: lo que no se ejecutó se reporta como no verificado.
- Distinguir siempre Verificado (evidencia), Inferido (deducción) y Asumido (sin evidencia).
- Reportar los fallos con su salida, sin presentarlos como aceptables.
- Al resumir un rango de ítems, verificar cada uno; el resumen no puede ocultar estados distintos.
- No modificar producción para probar; usar datos sintéticos y limpiarlos.

## Casos límite

- **La comprobación pasa pero el comportamiento observado es incorrecto:** la comprobación no cubría el caso real. Redefinirla y ejecutarla de nuevo.
- **La comprobación necesita credenciales o acceso no disponibles:** estado NO VERIFICADO con la instrucción concreta para el usuario; no omitir el paso.
- **Alcance mayor que lo tocado:** barrer todos los archivos del alcance con conteo antes y después, no solo los editados en la última ronda.
