# Tipos de evidencia (sa_ledger.py evidence)

Todos se re-ejecutan en `sa_verify.py`. Un requerimiento es "demostrado" si tiene al menos una evidencia y todas pasan.

| Tipo | Parámetros | Pasa si |
|---|---|---|
| file_exists / file_absent | --path | el archivo o carpeta existe / ya no existe |
| file_contains | --path --pattern [--min N] | el regex aparece N o más veces (por defecto 1) |
| file_not_contains | --path --pattern | el regex no aparece (detecta restos prohibidos) |
| no_placeholders | --path | sin TODO, FIXME, lorem ipsum, PLACEHOLDER, datos de ejemplo |
| json_valid / py_compile / sh_syntax | --path | el archivo parsea o compila |
| no_dash | --path | sin em dash ni en dash |
| file_sha | --path [--sha] | el contenido no cambió desde que se registró (congela un entregable) |
| cmd | --cmd [--expect TXT] | el comando termina con exit 0 y la salida contiene TXT |
| observed | --observado "salida real" | solo cuenta tras `ratify` del auditor independiente |

`cmd` solo admite verificación de lectura: python, node, bash, grep, rg, ls, cat, test, wc, head, tail, diff, cmp, jq, git (status, diff, log, show, ls-files, rev-parse, branch), npm (test, run, view, ls), pytest, cargo, tsc. Se rechazan `;`, `&`, `>`, `$(`, `rm`, `mv`, `cp`, `curl`, `aws`, `sudo`, `git push/commit/reset`. Para algo fuera de esa lista (por ejemplo el estado de un pipeline), ejecútalo con la herramienta Bash, pega la salida real en `observed` y deja que el auditor la ratifique.

Cada requerimiento debe llevar la comprobación más fuerte posible: ejecutar un caso real vale más que `file_exists`.
