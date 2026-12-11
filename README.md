# Datalake

Detector de comprobantes electrónicos que están pendientes de enviarse al Data Lake de Azure.

El CLI **lee** de SQL Server, **consulta** el Data Lake y **escribe** un Excel con el resultado. La web agrega un modo que, para una clave concreta, **descarga el XML autorizado del SRI** y lo **sube al segundo Data Lake**. Ninguno de los dos modos modifica la base de datos ni marca `ENVIADO_DATALAKE`.

---

## 1. Qué resuelve

En Seedbilling los comprobantes se generan en la base transaccional y después deben aparecer en el Data Lake. Este programa toma un suscriptor, revisa varios días de un mes y contesta una pregunta concreta por cada clave:

> ¿Esta clave pendiente ya existe en el Data Lake?

El resultado se muestra en pantalla y se guarda en un reporte `.xlsx`.

### Qué NO hace

- El CLI no envía XML ni comprobantes al Data Lake. El modo **Enviar XML** de la web sí sube un XML puntual.
- No actualiza `FE_COMPROBANTES_PROC_XML.ENVIADO_DATALAKE`.
- No valida la firma electrónica ni el dígito verificador de la clave.
- No recorre todos los días del mes ni todas las claves: trabaja con una muestra.
- No corrige rutas ni mueve archivos. El envío solo reemplaza el XML de la clave pedida.

---

## 2. Requisitos

- Python 3.9 o superior. El entorno de desarrollo usa **Python 3.14.7** (`.venv/pyvenv.cfg`).
- **ODBC Driver 18 for SQL Server** instalado. La cadena de conexión lo exige con `ENCRYPT=yes` y `TrustServerCertificate=no`.
- Usuario de SQL con permisos de solo lectura sobre `DB_SEED_BILLING_TRX.dbo.FE_COMPROBANTES_PROC_INDIV` y `FE_COMPROBANTES_PROC_XML`, y sobre `SEED_BILLING.dbo.FE_COMPROBANTES_PROVEEDOR` y `GE_DATOS_COMPANIAS` para el envío.
- Un token SAS de Azure por cada Data Lake: permiso de **listado** para el primero y de **escritura/creación** para el segundo. Un SAS no sirve en otra cuenta ni en otro contenedor, porque la firma los incluye.
- Salida a internet hacia `https://cel.sri.gob.ec` para descargar el XML autorizado. El WS del SRI es público y no usa credenciales.
- Dependencias:

```powershell
pip install -r requirements.txt
```

`requirements.txt` declara `requests`, `openpyxl`, `fastapi`, `uvicorn`, `python-multipart` y `httpx`. `azure-storage-blob` se usa para subir al segundo Data Lake; `azure-storage-file-datalake` y `azure-identity` están declarados pero el código no los importa.

No hay pipeline de CI. Las verificaciones lógicas están en `scripts/verificar_*.py`; por ejemplo:

```powershell
.venv\Scripts\python.exe scripts/verificar_nocturno.py
```

---

## 3. Configuración

El código carga `.env` con `python-dotenv` usando `load_dotenv(override=True)`: **el archivo `.env` gana sobre las variables ya definidas en el sistema**. Si falta cualquiera de estas variables, el módulo `src/config.py` termina el proceso con `SystemExit` al importarse.

| Variable | Para qué sirve |
| --- | --- |
| `SQL_SERVER` | Host de SQL Server. |
| `SQL_DATABASE` | Base permitida. Es la única que `cadena_conexion()` acepta. |
| `SQL_USER` | Usuario de SQL. |
| `SQL_PASSWORD` | Contraseña. Se escribe entre llaves en la cadena ODBC. |
| `DL_ACCOUNT_URL` | URL de la cuenta de Data Lake, por ejemplo `https://<cuenta>.dfs.core.windows.net`. |
| `DL_FILESYSTEM` | Contenedor ("filesystem") donde están los comprobantes. |
| `DL_SAS_TOKEN` | Query string del SAS del primer Data Lake. Se concatena tal cual al final de la URL; no debe empezar con `?`. Solo se usa para listar el DL1. |
| `DL_ACCOUNT_URL_2` | URL de la cuenta del segundo Data Lake (recepción de XML). Opcional: solo se usa en el modo envío. |
| `DL_FILESYSTEM_2` | Contenedor del segundo Data Lake. Opcional, junto con la variable anterior. |
| `DL_SAS_TOKEN_2` | SAS generado en la cuenta y el contenedor del segundo Data Lake. Obligatorio en el modo envío. Tampoco debe empezar con `?`. |
| `RUTA_SALIDA` | Carpeta local donde se guardan los Excel. Se crea si no existe. |
| `WEB_HOST` | Interfaz donde escucha la API. Por defecto `127.0.0.1`. En el servidor Ubuntu, la IP de la VPN. |
| `WEB_PORT` | Puerto de la API. Por defecto `8000`. |
| `WEB_ESTADO_DIR` | Carpeta de trabajos. Por defecto `estado/web/trabajos`. |
| `WEB_MAX_LIGEROS` | Trabajos ligeros simultáneos (archivo y suscriptor). Por defecto `2`. |
| `WEB_MAX_PESADOS` | Análisis completos simultáneos. Por defecto `1`. |
| `WEB_TTL_HORAS` | Horas que se conservan los trabajos terminados. Por defecto `24`. |

El año se fija en código, en `src/config.py`:

```python
ANIO_PROCESO = 2026
```

Ese mismo año se usa para consultar SQL, armar la fecha del reporte y nombrar el archivo Excel.

`.env` **no debe versionarse**. Contiene credenciales reales.

---

## 4. Ejecución

Desde la raíz del proyecto:

```powershell
python main.py
```

El programa pide dos datos por consola:

- `id_suscriptor`: cualquier número, sin validar contra la tabla de suscriptores.
- `mes`: entero entre `2` y `10`. Si el valor no es válido, vuelve a preguntar.

Ejemplo:

```text
id_suscriptor: 39
mes (2-10): 5
```

Argumentos disponibles:

- `--modo-nocturno`: ejecuta la ventana programada sin preguntar nada.
- `--id-suscriptor 40`: junto con `--modo-nocturno`, procesa solo ese suscriptor de forma manual.

La ejecución programada se describe en la sección 11.

Para ver los suscriptores disponibles, el documento `Base de datos de Seedbilling.md` indica la consulta de referencia:

```sql
SELECT ID_SUSCRIPTOR, COD_CUENTA
FROM SEED_BILLING.dbo.GE_SUSCRIPTORES
WHERE ESTADO = 'A'
```

Ese documento es una guía manual; el código no lo lee.

---

## 5. Flujo completo

`main.py` es el único orquestador. El recorrido es:

1. **`src/entrada.py`** pide `id_suscriptor` y `mes`.
2. **`src/fechas.py`** calcula los días a consultar y el rango de cada día.
3. **`src/base_datos.py`** obtiene las claves pendientes de ese día.
4. **`src/clave_acceso.py`** valida el formato de la clave y extrae el RUC.
5. **`src/data_lake.py`** calcula la carpeta y pregunta si el archivo existe.
6. **`src/reporte.py`** imprime el resultado de cada clave.
7. **`src/exportar_excel.py`** guarda el reporte final.

### 5.1 Días consultados

Para el año fijo y el mes elegido se consultan:

```text
1, 5, 10, 15, 20, 25, 30 y el último día del mes
```

Los duplicados se eliminan. En febrero, por ejemplo, el último día es 28, así que no se consulta el día 30.

Cada día se transforma en un rango semiabierto:

```python
inicio = date(ANIO_PROCESO, mes, dia)
fin = inicio + timedelta(days=1)
```

La consulta SQL usa `FECHA_EMISION >= inicio AND FECHA_EMISION < fin`, así que el día siguiente no se duplica.

### 5.2 Consulta a SQL Server

`src/base_datos.py` ejecuta:

```sql
SELECT TOP 100
    FCPI.CLAVE_ACCESO,
    FCPI.ID_SUSCRIPTOR,
    FCPI.COMPANIA
FROM DB_SEED_BILLING_TRX.dbo.FE_COMPROBANTES_PROC_INDIV FCPI with (nolock)
WHERE FCPI.ID_SUSCRIPTOR = ?
  AND FCPI.FECHA_EMISION >= ?
  AND FCPI.FECHA_EMISION < ?
  AND FCPI.ESTADO = 'A'
  AND EXISTS (
      SELECT 1
      FROM DB_SEED_BILLING_TRX.dbo.FE_COMPROBANTES_PROC_XML FCPX with (nolock)
      WHERE FCPX.CLAVE_ACCESO = FCPI.CLAVE_ACCESO
        AND (
            FCPX.ENVIADO_DATALAKE = '0'
            OR FCPX.ENVIADO_DATALAKE IS NULL
        )
  );
```

Puntos importantes:

- `TOP 100`: como máximo 100 claves por día. El reporte es una muestra, no un inventario completo.
- `with (nolock)`: lectura sin bloqueo; puede ver datos no confirmados.
- `ESTADO = 'A'`: solo comprobantes activos.
- `ENVIADO_DATALAKE` en `0` o `NULL`: es la condición que define "pendiente".
- La conexión se abre con `readonly=True`, activa `SET ARITHABORT ON` y se cierra en un `finally`.
- `src/config.py` solo permite conectarse al nombre de base definido en `SQL_DATABASE`.

Aunque la consulta trae `ID_SUSCRIPTOR` y `COMPANIA`, `main.py` solo usa `CLAVE_ACCESO`.

### 5.3 Formato de la clave de acceso

`src/clave_acceso.py` exige exactamente **49 dígitos** con `re.fullmatch(r"\d{49}", clave)`. Cualquier otro valor se marca `INVALIDA` y no se consulta en el Data Lake.

Estructura que se extrae de la clave:

| Posiciones | Dato | Uso |
| --- | --- | --- |
| `0:2` | día | Ruta del Data Lake. |
| `2:4` | mes | Ruta del Data Lake. |
| `4:8` | año | Ruta del Data Lake. |
| `8:10` | tipo | Ruta del Data Lake. |
| `10:23` | RUC (13 dígitos) | Ruta del Data Lake y columna del Excel. |
| `23:49` | resto | No se usa. |

Esquema: `DDMMAAAA` + `TT` + `RRRRRRRRRRRRR` + ... hasta 49 dígitos.

`desglosarRUC()` existe, pero no se usa en el flujo actual.

### 5.4 Búsqueda en el Data Lake

`src/data_lake.py` arma esta carpeta con los datos **de la clave**, no con `FECHA_EMISION` de SQL:

```text
{id_suscriptor}/{ruc}/{anio}/{mes}/{dia}/{tipo}/
```

Luego llama a la API REST de Azure Data Lake pidiendo **solo el archivo de esa clave**, usando la clave como prefijo:

```text
GET {DL_ACCOUNT_URL}/{DL_FILESYSTEM}?restype=container&comp=list&prefix=<carpeta>/<clave>&<DL_SAS_TOKEN>
```

La respuesta XML se recorre buscando todos los nodos `<Name>`. La clave se considera encontrada si **aparece como substring** en cualquiera de esos nombres, no si el nombre es exactamente igual.

Se consulta por prefijo de clave y no por la carpeta completa a propósito: una sola carpeta de día y tipo puede tener decenas de miles de archivos, y la API entrega como máximo 5.000 nombres por página. Listar la carpeta sin seguir `NextMarker` dejaba invisibles los archivos fuera de la primera página y producía falsos `NOT FOUND`. Con el prefijo de la clave la respuesta trae 0 o 1 nombre y no hay paginación que perder.

Detalles operativos:

- Hay una sesión de `requests` reutilizable.
- Reintentos: 4 intentos, con esperas de 2, 4 y 6 segundos entre fallos.
- Timeout por petición: 30 segundos.
- `_cache_carpetas` guarda en memoria los nombres ya consultados por prefijo. La caché vive solo mientras corre el proceso.

Si el archivo está físicamente en otra fecha distinta a la que indica la clave, el programa dirá `NOT FOUND`.

#### Carpeta firmada

Cada tipo de comprobante tiene una carpeta hermana terminada en `_FIRMADO`:

```text
{id_suscriptor}/{ruc}/{anio}/{mes}/{dia}/{tipo}_FIRMADO/
```

La búsqueda es un respaldo: primero se consulta la carpeta normal y, solo si la clave no aparece ahí, se consulta `{tipo}_FIRMADO`. El prefijo firmado usa el mismo `tipo` de la clave, no se deduce del nombre del archivo.

---

## 6. Estados del resultado

| Estado | Significado |
| --- | --- |
| `OK` | La clave tiene 49 dígitos y aparece en la carpeta normal del Data Lake. |
| `OK-FIRMADO` | La clave no aparece en la carpeta normal, pero sí en `{tipo}_FIRMADO`. |
| `NOT FOUND` | La clave es válida, pero no aparece ni en la carpeta normal ni en la firmada. |
| `INVALIDA` | La clave no tiene 49 dígitos. No se consulta el Data Lake; el RUC se muestra como `-`. |
| Sin claves pendientes | La consulta SQL no devolvió filas para ese día. Se imprime el mensaje `Sin claves pendientes`. |

Salida por consola:

```text
==== DIA 05/05/2026 ====
CLAVE: <49 dígitos> | RUC: <13 dígitos> | ID SUSCRIPTOR: 39 | OK
```

---

## 7. Reporte Excel

`src/exportar_excel.py` genera un libro con una sola hoja, nombrada con el mes en español (`Enero` ... `Diciembre`).

- Ruta: `RUTA_SALIDA/Suscriptor {id_suscriptor}/reporte_suscriptor{id_suscriptor}_{mes}_{anio}.xlsx`.
- La carpeta se crea con `mkdir(parents=True, exist_ok=True)`.
- Título en `A1:E1`, centrado y en negrita.
- Fila 2 con encabezados: `FECHA`, `CLAVE DE ACCESO`, `RUC`, `ID_SUSCRIPTOR`, `ESTADO EN EL DATALAKE`.
- Datos desde la fila 3.
- La fecha usa formato `d-mmm`.
- Si el archivo ya existe, se sobrescribe sin avisar.

Comportamiento actual de las filas sin claves: se guarda la fecha del día y las demás columnas quedan vacías. La rama que escribiría `"Sin Datos"` no se alcanza, porque `main.py` siempre deja una fecha válida en esas filas.

---

## 8. Estructura del proyecto

| Archivo | Responsabilidad |
| --- | --- |
| `main.py` | Entrada del programa, modo interactivo y modo nocturno. |
| `src/config.py` | Variables de entorno, validación, cadena ODBC y año fijo. |
| `src/entrada.py` | Lectura y validación de `id_suscriptor` y `mes` por consola. |
| `src/fechas.py` | Selección de días y rangos `[inicio, fin)`. |
| `src/base_datos.py` | Conexión de solo lectura, consulta de pendientes y consulta del comprobante a enviar. |
| `src/clave_acceso.py` | Validación de 49 dígitos y desglose de la clave. |
| `src/data_lake.py` | Listado REST del primer Data Lake, reintentos, caché y búsqueda. |
| `src/sri.py` | Cliente SOAP del SRI: descarga la autorización y el XML del comprobante de una clave. |
| `src/datalake_envio.py` | Ruta destino y subida con sobrescritura al segundo Data Lake. |
| `src/reporte.py` | Impresión de encabezados y resultados en consola. |
| `src/exportar_excel.py` | Construcción y guardado del `.xlsx`. |
| `src/suscriptores.py` | Los 118 suscriptores activos, del 5 al 146. |
| `src/estado.py` | Lectura y escritura de `estado/finalizadas.json`. |
| `src/ciclo.py` | Recorrido de meses, log por suscriptor y bucle nocturno. |
| `src/claves_manuales.py` | Lectura, clasificación y exportación de lotes manuales (dominio compartido). |
| `src/analisis.py` | Clasificación y análisis por suscriptor/mes (dominio compartido). |
| `api/main.py` | Aplicación FastAPI y publicación del frontend compilado. |
| `api/dependencias.py` | Construcción del motor de trabajos y dependencia de FastAPI. |
| `api/modelos.py` | Modelos Pydantic de entrada y salida. |
| `api/rutas/salud.py` | `GET /api/salud`. |
| `api/rutas/trabajos.py` | Crear, listar, consultar, log, archivos, descarga, cancelar y reanudar trabajos. |
| `api/servicios/trabajos.py` | Motor en disco: colas ligera/pesada, estados, log, cancelación y TTL. |
| `api/servicios/analisis_archivo.py` | Worker del modo archivo: clasifica y genera un Excel por suscriptor. |
| `api/servicios/analisis_suscriptor.py` | Worker del modo suscriptor: valida meses y genera un Excel por mes. |
| `api/servicios/analisis_completo.py` | Worker del modo completo: recorre todos los suscriptores y reanuda tras un reinicio. |
| `api/servicios/envio.py` | Worker del modo envío: SQL, SRI, ruta y subida al segundo Data Lake. |
| `api/servicios/formato.py` | Enmascarado de claves para el log. |
| `frontend/src/app/app.ts` | Pantalla interna: formularios, progreso, log y descargas. |
| `frontend/src/app/api.ts` | Cliente HTTP de la API de trabajos. |
| `frontend/proxy.conf.json` | Proxy `/api` hacia `127.0.0.1:8000` para desarrollo. |
| `scripts/verificar_trabajos.py` | Verifica el motor, las colas, la cancelación, la API y la descarga. |
| `scripts/verificar_archivo.py` | Verifica el modo archivo con `.txt`, `.xlsx`, límites y API. |
| `scripts/verificar_suscriptor.py` | Verifica el modo suscriptor: meses, rango, cancelación y API. |
| `scripts/verificar_completo.py` | Verifica el modo completo, la cola pesada y la reanudación. |
| `scripts/verificar_envio.py` | Verifica el cliente SRI, la ruta destino, la subida, el worker y el endpoint de envío. |
| `scripts/verificar_base_datos.py` | Verifica `ARITHABORT ON`, la consulta de pendientes y la del comprobante a enviar. |
| `scripts/verificar_frontend.py` | Compila Angular y verifica que FastAPI publica la pantalla. |
| `scripts/ejecutar_datalake_nocturno.ps1` | Script que ejecuta `main.py --modo-nocturno` y escribe el log global. |
| `scripts/instalar_tarea_nocturna.ps1` | Crea o actualiza la tarea `Datalake-Nocturna`. |
| `scripts/verificar_nocturno.py` | Verificaciones con `assert`, sin credenciales. |
| `scripts/verificar_api.py` | Verifica que la API responde y publica su OpenAPI. |
| `scripts/consolidar_excels.py` | Une los Excel mensuales de cada suscriptor en un solo archivo. |
| `scripts/verificar_consolidado.py` | Verifica que el consolidado conserva celdas, estilos y hojas. |
| `scripts/claves_manuales.py` | CLI que verifica un lote desde `.txt` o `.xlsx` y genera un Excel por suscriptor. |
| `scripts/verificar_claves_manuales.py` | Verifica la cola, los formatos de entrada y los reportes por suscriptor. |
| `requirements.txt` | Dependencias de CLI y API. |
| `Base de datos de Seedbilling.md` | Referencia manual local, ignorada por Git; sus IDs están copiados en `src/suscriptores.py`. |

`src/reporte.py` también contiene `mostrar_claves()`, que no se usa en el flujo actual.

---

## 9. Dónde tocar para cada cambio

| Necesidad | Archivo |
| --- | --- |
| Cambiar el año procesado | `src/config.py` (`ANIO_PROCESO`). |
| Cambiar el rango de meses permitidos | `src/entrada.py`. |
| Cambiar los días muestreados | `src/fechas.py` (`dias_a_consultar`). |
| Cambiar filtros o límite de la consulta | `src/base_datos.py` (`CONSULTA_PENDIENTES`). |
| Cambiar validación o campos de la clave | `src/clave_acceso.py`. |
| Cambiar la ruta dentro del Data Lake | `src/data_lake.py` (`ruta_carpeta`, `ruta_carpeta_firmado`). |
| Cambiar reintentos, timeout o caché | `src/data_lake.py` (`_descargar_listado`, `listar_nombres`). |
| Cambiar la URL o los reintentos del SRI | `src/sri.py`. |
| Cambiar la ruta, el contenedor o la sobrescritura del XML | `src/datalake_envio.py`. |
| Cambiar los filtros de la consulta de envío | `src/base_datos.py` (`CONSULTA_ENVIO` y `CONSULTA_ENVIO_RANGO`). |
| Cambiar columnas o nombre del Excel | `src/exportar_excel.py`. |
| Cambiar texto de consola | `src/reporte.py` y `main.py`. |
| Cambiar la lista de suscriptores | `src/suscriptores.py`. |
| Cambiar el archivo de finalizados | `src/estado.py`. |
| Cambiar meses, intervalo o fin de ventana | `src/ciclo.py` (`MESES`, `ejecutar_nocturno`). |
| Cambiar el horario de la tarea | `scripts/instalar_tarea_nocturna.ps1`. |
| Cambiar el log global | `scripts/ejecutar_datalake_nocturno.ps1`. |
| Cambiar el consolidado por suscriptor | `scripts/consolidar_excels.py`. |
| Cambiar la clasificación de un lote manual | `src/claves_manuales.py` (`clasificar`). |
| Cambiar el análisis por suscriptor/mes | `src/analisis.py`. |
| Agregar una ruta a la API | `api/rutas/` y `api/main.py`. |

---

## 10. Seguridad y operación

- No subir `.env` a Git. Usar un `.env.example` con nombres de variables y valores ficticios.
- Si una credencial estuvo expuesta, rotarla: cambiar la contraseña de SQL y regenerar el SAS token. Borrar un commit no revoca una credencial.
- Cada Data Lake necesita su propio SAS: listado en el primero (`DL_SAS_TOKEN`) y escritura/creación en el segundo (`DL_SAS_TOKEN_2`). No se puede reutilizar uno en la otra cuenta. El mínimo del segundo es `cw` (create y write); el modo envío sobrescribe archivos existentes.
- El XML descargado del SRI y las claves de acceso son datos sensibles: no se registran completos en el log.
- La conexión a SQL ya es de solo lectura; mantenerlo así.
- El reporte puede contener RUC y claves de acceso: tratarlo como dato sensible.
- Los días consultados y el `TOP 100` limitan la cobertura: un resultado limpio no garantiza que no existan pendientes fuera de la muestra.

---

## 11. Ejecución nocturna programada

El uso actual es la web (sección 14). El Programador de tareas de Windows conserva `Datalake-Nocturna`, diaria a las 00:00, pero está **deshabilitada desde el 30/11/2026** y no se programa ninguna ejecución nueva. La configuración no se borró por si hace falta reactivarla; mientras esté deshabilitada no dispara ninguna corrida. La tarea no guarda contraseña y evita iniciar una segunda instancia si la anterior sigue corriendo.

Cuando está habilitada, la tarea lanza `scripts/ejecutar_datalake_nocturno.ps1`. Ese script entra a la raíz del proyecto, usa `.venv\Scripts\python.exe`, corre `python main.py --modo-nocturno` y anexa la salida a `logs/nocturno_yyyyMMdd.log`.

### 11.1 Cola y estado

- `src/suscriptores.py` contiene 118 IDs: del 5 al 146, tal como aparecen en `Base de datos de Seedbilling.md`.
- `estado/finalizadas.json` guarda los IDs ya procesados. Es un archivo local, ignorado por Git.
- Si el archivo no existe, arranca vacío. Si está corrupto, el programa se detiene para no repetir consultas a ciegas.
- En cada ciclo se procesan todos los suscriptores pendientes. Después de cada suscriptor correcto se guarda el JSON de inmediato.
- Si un suscriptor falla, su traceback queda en su log, no se marca como finalizado y queda para el siguiente ciclo.

### 11.2 Ventana y repetición

- El bucle arranca a las 00:00 y termina a las 03:00.
- Al terminar un ciclo, espera hasta el siguiente corte de 30 minutos (`:00` o `:30`) y vuelve a consultar solo los pendientes.
- Si un suscriptor está en curso cuando llegan las 03:00, se termina y recién después se detiene el bucle.
- Si no quedan pendientes, se registra y se termina antes de las 03:00.
- Si se ejecuta fuera de la ventana, no consulta nada.

### 11.3 Salida por suscriptor

Cada suscriptor tiene su carpeta:

```text
RUTA_SALIDA/Suscriptor {id}/
├── ejecucion_yyyyMMdd_HHMM.log
├── reporte_suscriptor{id}_febrero_2026.xlsx
├── reporte_suscriptor{id}_marzo_2026.xlsx
└── ... hasta octubre
```

El `.log` contiene los encabezados de día, las claves evaluadas y sus estados. El log global `logs/nocturno_yyyyMMdd.log` guarda la salida de la tarea: rutas de Excel, avisos de fallos y mensajes de inicio/fin.

### 11.4 Instalar, verificar y desinstalar

Instalar o actualizar la tarea:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "scripts\instalar_tarea_nocturna.ps1"
```

Verificar:

```powershell
Get-ScheduledTask -TaskName "Datalake-Nocturna" | Format-List TaskName,State
(Get-ScheduledTask -TaskName "Datalake-Nocturna").Triggers
```

Ejecutar manualmente sin esperar a las 00:00:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "scripts\ejecutar_datalake_nocturno.ps1"
```

Procesar un solo suscriptor de forma manual:

```powershell
.venv\Scripts\python.exe main.py --modo-nocturno --id-suscriptor 40
```

Desinstalar:

```powershell
Unregister-ScheduledTask -TaskName "Datalake-Nocturna" -Confirm:$false
```

### 11.5 Verificación local

```powershell
.venv\Scripts\python.exe scripts/verificar_nocturno.py
```

Ese script valida la cola, el estado, el recorrido de meses, las rutas, los logs por suscriptor, la reanudación, el corte de las 03:00 y el contenido de los `.ps1`. No hace consultas a SQL ni a Azure.

---

## 12. Consolidado por suscriptor

`scripts/consolidar_excels.py` recorre las carpetas `Suscriptor {id}` de `RUTA_SALIDA` y genera `Suscriptor {id}.xlsx` en la raíz de `RUTA_SALIDA`.

- Solo lee `reporte_suscriptor*_2026.xlsx`; ignora los Excel sueltos de la raíz y los propios `Consolidado_*`.
- Copia cada hoja mensual tal cual: valores, fechas, estilos, celdas combinadas, anchos y alturas.
- Ordena las hojas de febrero a octubre. Si un suscriptor no tiene algún mes, conserva solo los que existen.
- No modifica ni borra los Excel originales. Los consolidados quedan fuera de las carpetas de suscriptor. Al repetirlo, sobrescribe el consolidado.

Ejecutar:

```powershell
.venv\Scripts\python.exe scripts/consolidar_excels.py
```

Verificar:

```powershell
.venv\Scripts\python.exe scripts/verificar_consolidado.py
```

---

## 13. Lote de claves manuales

`scripts/claves_manuales.py` verifica un lote de claves de uno o varios suscriptores sin consultar SQL Server. Construye una cola en memoria con pares `(id_suscriptor, clave)`, consulta el Data Lake y genera un Excel por suscriptor.

### 13.1 Entrada `.txt`

Una clave por línea, con el ID en la misma línea separado por tabulación o espacios:

```text
5	0112202601179141513200120940500003001944126153313
33	0112202601179001356100120225010002465793637504618
```

Si todas las claves pertenecen al mismo suscriptor, se puede dejar solo la clave y pasar el ID por argumento:

```powershell
.venv\Scripts\python.exe scripts/claves_manuales.py --id-suscriptor 40 --archivo claves.txt
```

- Debe ser UTF-8 **sin BOM**; con BOM la primera clave resulta `INVALIDA`.
- Las líneas vacías se ignoran.
- Una línea con más de dos columnas o un ID no numérico detiene el proceso con el número de línea.

### 13.2 Entrada `.xlsx`

Se leen **todas las hojas** del libro. En cada hoja:

- Se buscan las columnas por cabecera: `ID_SUSCRIPTOR` y `CLAVE DE ACCESO` (también acepta `ID`, `CLAVE` y `CLAVE ACCESO`), sin distinguir mayúsculas.
- La cabecera puede estar en cualquiera de las primeras 5 filas; las filas anteriores se ignoran.
- Si no se encuentra cabecera, se usan las columnas A (ID) y B (clave) y todas las filas son datos.
- Así sirve tanto una lista propia de dos columnas como un `reporte_suscriptor*.xlsx` o un `Suscriptor {id}.xlsx` del proyecto, donde el ID está en la columna D.

La clave debe estar guardada como **texto**. Si Excel la guarda como número, pierde dígitos y el resultado será `INVALIDA`.

### 13.3 Cola y salida

```text
Cola: 68 claves, 10 suscriptores
[1/68] CLAVE: ... | RUC: ... | ID SUSCRIPTOR: 5 | OK
...
Resumen: OK 40 | OK-FIRMADO 10 | NOT FOUND 17 | INVALIDA 1
```

- Las claves se procesan en el orden del archivo y no se deduplican.
- Se agrupan por suscriptor y cada grupo se guarda en:

```text
RUTA_SALIDA/Suscriptor {id}/reporte_claves_manuales_YYYYMMDD_HHMMSS.xlsx
```

- Todos los archivos de una ejecución comparten el mismo timestamp.
- Cada libro tiene una hoja `Claves` con los encabezados del reporte mensual (`FECHA`, `CLAVE DE ACCESO`, `RUC`, `ID_SUSCRIPTOR`, `ESTADO EN EL DATALAKE`).
- `FECHA` sale de los primeros 8 dígitos de la clave; si la fecha es imposible, la celda queda vacía.
- Estados: los mismos de la sección 6 (`OK`, `OK-FIRMADO`, `NOT FOUND`, `INVALIDA`).
- No modifica los reportes mensuales ni el consolidado.
- Si no hay claves, el programa termina sin generar archivos.
- Los `.txt` y `.xlsx` de entrada se ignoran en Git por `.gitignore`.

### 13.4 Verificación

```powershell
.venv\Scripts\python.exe scripts/verificar_claves_manuales.py
```

---

## 14. API web

La API usa FastAPI y comparte el dominio con el CLI (`src/claves_manuales.py`, `src/analisis.py`). Están registrados cuatro modos: **archivo**, **suscriptor**, **completo** y **envío**.

**Iniciar el backend.** Desde la raíz del proyecto, con `.env` completo (sección 3) y la salida de red hacia SQL y Azure:

```powershell
# Solo la primera vez, si no existe .venv
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt

# Cada vez que quieras trabajar
.venv\Scripts\python.exe -m uvicorn api.main:app --reload --host 127.0.0.1 --port 8000
```

- Si falta alguna variable obligatoria de `.env`, el proceso no arranca y nombra la variable.
- `GET http://127.0.0.1:8000/docs` abre la documentación interactiva y `GET /api/salud` responde `{"estado":"ok"}`.
- `--reload` reinicia solo al guardar código, útil en desarrollo; en el servidor se omite.
- En desarrollo, Angular usa `frontend/proxy.conf.json` para enviar `/api` a `127.0.0.1:8000`.
- CORS habilitado solo para `http://localhost:4200` (por si se llama a la API sin proxy).
- En el servidor Ubuntu, `WEB_HOST` y `WEB_PORT` definen la interfaz y el puerto.
- Verificación: `.venv\Scripts\python.exe scripts/verificar_api.py`, `scripts/verificar_trabajos.py` y `scripts/verificar_envio.py`.

### 14.1 Motor de trabajos

Cada ejecución crea una carpeta en `estado/web/trabajos/{id}/`:

```text
trabajo.json   # tipo, parámetros, estado, progreso, resumen, resultado y error
log.txt        # líneas con hora, solo se agregan
salida/        # Excel generados
```

- Estados: `pendiente`, `ejecutando`, `completado`, `fallido`, `cancelado`.
- Cola ligera: hasta `WEB_MAX_LIGEROS` trabajos de archivo/suscriptor/envío a la vez.
- Cola pesada: hasta `WEB_MAX_PESADOS` análisis completos a la vez (por defecto uno).
- La cancelación es cooperativa: el worker la revisa entre unidades de trabajo.
- Al iniciar la API se recuperan los trabajos interrumpidos: los reanudables (el completo y el envío) se reencolan con una línea `Reanudado tras reinicio del servidor`; el resto se marca `fallido`.
- Los trabajos terminales se borran al superar `WEB_TTL_HORAS`.
- Los IDs son UUID hexadecimales de 32 caracteres; cualquier otro valor responde `404`.

### 14.2 Endpoints

```text
GET  /api/salud
POST /api/trabajos                     {tipo, parametros}
POST /api/trabajos/archivo             multipart: archivo (.txt/.xlsx) e id_suscriptor opcional
POST /api/trabajos/suscriptor          {id_suscriptor, anio, mes_desde, mes_hasta}
POST /api/trabajos/completo            {anio}
POST /api/trabajos/envio               {id_suscriptor, clave} o {id_suscriptor, desde, hasta}
GET  /api/trabajos/opciones            años, meses y cantidad de suscriptores
GET  /api/trabajos?limite=20
GET  /api/trabajos/{id}
GET  /api/trabajos/{id}/log?desde=N    líneas nuevas y siguiente índice
GET  /api/trabajos/{id}/archivos
GET  /api/trabajos/{id}/resumen-suscriptores  conteo por suscriptor y por mes
GET  /api/trabajos/{id}/descarga       Excel único o ZIP con todos
POST /api/trabajos/{id}/cancelar
POST /api/trabajos/{id}/reanudar       completos y envíos fallidos o cancelados
```

La descarga decide el formato por la cantidad real de archivos en `salida/`: uno devuelve el `.xlsx`; varios devuelven un `.zip`.

Un completo que se cortó por una desconexión se reanuda desde el botón **Reanudar** o con `POST /api/trabajos/{id}/reanudar`. Mantiene los suscriptores ya guardados en `progreso.json` y sus Excel; continúa por el primero que no terminó. Los tipos que no son reanudables devuelven `400`.

Un envío fallido o cancelado también se reanuda. Saltea las claves que ya están en `enviados.txt` y reintenta las que dieron `ERROR`. Si el trabajo se creó antes de existir ese archivo, reconstruye el avance desde el log y verifica que las máscaras coincidan con la lista actual; si no coinciden, reenvía el rango completo.

### 14.3 Modo archivo

`POST /api/trabajos/archivo` recibe un `.txt` o `.xlsx` con el mismo formato de la sección 13. Si el `.txt` trae solo claves, se debe enviar `id_suscriptor` en el formulario.

Validaciones antes de crear el trabajo:

- Extensión `.txt` o `.xlsx`.
- Tamaño máximo: **5 MB**.
- Máximo **500 claves**.
- El archivo debe poder leerse y no puede quedar vacío.
- `id_suscriptor`, si viene, debe ser numérico.

El worker:

- Lee la cola con `src.claves_manuales.leer_cola`.
- Clasifica cada clave con los mismos estados del CLI.
- Escribe el log con la clave enmascarada: primeros 8 y últimos 4 dígitos.
- Reporta progreso por clave y resumen por estado.
- Genera un Excel por suscriptor en `salida/Suscriptor {id}/`.
- Si se cancela entre claves, no guarda reportes parciales.

Los reportes tienen el mismo formato del lote manual: hoja `Claves`, `FECHA`, `CLAVE DE ACCESO`, `RUC`, `ID_SUSCRIPTOR` y `ESTADO EN EL DATALAKE`.

### 14.4 Modo suscriptor

`POST /api/trabajos/suscriptor` recibe el suscriptor, el año y un mes o rango de meses:

```json
{"id_suscriptor": "5", "anio": 2026, "mes_desde": 2, "mes_hasta": 3}
```

- `anio` es opcional; por defecto usa el año actual.
- `mes_hasta` es opcional; si falta se analiza solo `mes_desde`.

Meses disponibles (`GET /api/trabajos/opciones`):

- Año actual: febrero hasta el mes anterior (meses cerrados). No incluye enero ni el mes en curso.
- Año anterior: enero a diciembre.
- Cualquier otro año: no disponible.

Con fecha 3/12/2026, 2026 ofrece febrero a noviembre y 2025 ofrece enero a diciembre.

El worker reutiliza `src.analisis.procesar_suscriptor_mes` y los días muestreados de `src.fechas` (1, 5, 10, 15, 20, 25, 30 y el último del mes). Por cada mes escribe un Excel con el mismo formato del CLI: hoja con el nombre del mes, encabezado y una fila por clave; los días sin comprobantes quedan con la fecha y sin datos.

- Progreso por mes y resumen por estado.
- Log con la clave enmascarada.
- La descarga es `.xlsx` si el rango tiene un mes y `.zip` si tiene varios.
- La cancelación corta entre días y entre meses; los meses ya guardados se conservan y el mes en curso no se guarda.

### 14.5 Modo completo

`POST /api/trabajos/completo` recibe solo el año; si falta, usa el actual:

```json
{"anio": 2026}
```

Procesa **los 118 suscriptores activos** de `src/suscriptores.py` por **todos los meses disponibles** de ese año, con la misma regla de la sección 14.4. Para 2026 eso es febrero a noviembre; para 2025, enero a diciembre. Va a la cola pesada, así que nunca corre junto con otro completo.

La consulta de pendientes (`src.base_datos.obtener_claves_pendientes`) no cambia: se sigue ejecutando un día a la vez por cada suscriptor y mes.

- Genera un libro por suscriptor: `salida/Suscriptor {id}.xlsx`, con una hoja por mes. Es el mismo resultado que `scripts/consolidar_excels.py`, pero directo.
- Log por suscriptor, por mes y por día consultado, y resumen de cada mes; no escribe una línea por clave.
- Progreso en unidades `suscriptores`.
- Guarda el avance en `progreso.json` dentro de la carpeta del trabajo (suscriptores terminados, total, resumen global, conteo `por_suscriptor` y conteo `por_suscriptor_mes`) y lo escribe de forma atómica.
- El conteo por suscriptor y por mes queda también en `resultado.por_suscriptor` y `resultado.por_suscriptor_mes` al terminar.

Reanudación:

- Al reiniciar la API, un completo que quedó `pendiente` o `ejecutando` se reencola solo.
- El worker salta los suscriptores que ya están en `progreso.json` y continúa con el siguiente.
- Un suscriptor se considera terminado solo cuando su libro quedó guardado y anotado en `progreso.json`; si se corta a mitad, se reprocesa completo.
- La cancelación conserva los suscriptores ya guardados.
- La descarga contiene los libros en un `.zip` (son varios).

### 14.6 Modo envío

`POST /api/trabajos/envio` descarga del SRI la autorización y la sube al segundo Data Lake, reemplazando el archivo que ya exista. Tiene dos modos:

**Por clave** (un comprobante):

```json
{"id_suscriptor": "16", "clave": "0912202607099037901700120010042013511570000000111"}
```

**Por rango de días** (todos los VAS del suscriptor, con ambas fechas incluidas):

```json
{"id_suscriptor": "16", "desde": "2026-12-09", "hasta": "2026-12-10"}
```

- `id_suscriptor` debe ser numérico.
- Modo clave: la clave es obligatoria y debe tener 49 dígitos con una fecha real; se rechaza, por ejemplo, el mes 13. La fecha y el tipo de documento salen de la propia clave.
- Modo rango: `desde` y `hasta` son obligatorias, en formato `AAAA-MM-DD`, y `desde` no puede ser mayor que `hasta`. `2026-12-09` y `2026-12-10` incluyen los dos días completos.
- Si se envía `clave`, se usa el modo clave y las fechas se ignoran.
- Las validaciones ocurren antes de crear el trabajo; un error devuelve `400`.
- Va a la cola ligera.

El worker:

1. Verifica `DL_ACCOUNT_URL_2`, `DL_FILESYSTEM_2` y `DL_SAS_TOKEN_2`; si falta alguna, el trabajo termina `fallido` y el log nombra las que faltan.
2. Modo clave: busca el comprobante en SQL por suscriptor y clave, con `ORIGEN_INI = 'SRI'` y `ESTADO = 'VAS'`.
   Modo rango: trae todas las claves del suscriptor con `ORIGEN_INI = 'SRI'` y `ESTADO = 'VAS'` dentro del rango. `FECHA_EMISION` es `datetime2`, así que el fin se consulta como `< hasta + 1 día` para incluir el día completo.
3. Consulta `autorizacionComprobante` del WS del SRI: 3 intentos ante red o 5xx, esperas de 2 y 4 s y timeout de 30 s.
4. Arma la ruta con la fecha de la clave y sube el XML con `overwrite=True`.
5. Después de cada subida correcta agrega la clave a `enviados.txt` en la carpeta del trabajo. Al reanudar saltea esas claves; un trabajo anterior sin ese archivo reconstruye el avance desde el log y, si no coincide con la lista actual, reenvía todo el rango.

El archivo guardado es el bloque `<autorizacion>` que devuelve el SRI, con el comprobante en CDATA, igual que los XML que ya están en el contenedor:

```xml
<?xml version="1.0" encoding="utf-8" standalone="yes"?>
<autorizacion>
  <estado>AUTORIZADO</estado>
  <numeroAutorizacion>...</numeroAutorizacion>
  <fechaAutorizacion>...</fechaAutorizacion>
  <ambiente>PRODUCCIÓN</ambiente>
  <comprobante><![CDATA[<?xml ...?><factura ...>...</factura>]]></comprobante>
  <mensajes/>
</autorizacion>
```

Ruta destino, con `DL_SAS_TOKEN_2`, el SAS generado en la cuenta y el contenedor del segundo Data Lake:

```text
{id_suscriptor}/{RUC_DESTINATARIO}/{AAAA}/{MM}/{DD}/{tipo}/{clave}.xml
```

- `RUC_DESTINATARIO` viene de SQL.
- `AAAA/MM/DD/tipo` salen de la clave.
- Si el XML ya existe, se **reemplaza**. El objetivo es corregir comprobantes con fallas, no conservar el anterior.

Resumen y errores:

- Subida correcta: `{"ENVIADO": 1, "ERROR": 0}`.
- Comprobante inexistente o fuera de `VAS`, clave no autorizada, RUC inválido o fallo de Azure: `{"ENVIADO": 0, "ERROR": 1}`, con el detalle en el log. El trabajo igual termina `completado`.
- Modo rango: procesa una clave por vez con progreso `n/total`; cada falla suma `ERROR` y sigue con la siguiente. Al final el resumen cuenta los `ENVIADO` y `ERROR` del lote, incluidos los ya enviados en una corrida anterior.
- Un error inesperado en una clave se registra con su tipo (`ERROR: RuntimeError: ...`) y no aborta el rango.
- Reanudar saltea las claves de `enviados.txt`, reintenta las que dieron `ERROR` y no vuelve a consultar el SRI por las ya subidas.
- Un rango sin comprobantes VAS termina `completado` con `{"ENVIADO": 0, "ERROR": 0}` y lo deja en el log.
- Cancelar termina el comprobante en curso y no empieza el siguiente; lo ya enviado queda enviado y en `enviados.txt`.
- Un `AuthenticationFailed` de Azure casi siempre significa que `DL_SAS_TOKEN_2` está vencido, mal pegado o generado en otra cuenta o contenedor.
- Un fallo de SQL o la falta de configuración del DL2 marcan el trabajo `fallido`.
- En modo rango, un fallo de SQL al traer la lista aborta el trabajo; los fallos del SRI, de Azure o inesperados por clave solo suman `ERROR`.
- La clave se registra enmascarada: primeros 8 y últimos 4 dígitos.

El envío no genera archivos de salida, así que no tiene descarga. No actualiza `ENVIADO_DATALAKE` ni hace una sola consulta al SRI con todas las claves; en modo rango las consulta de a una.

### 14.7 Frontend

`frontend/` es una aplicación Angular 21 standalone, sin router: una sola pantalla con cuatro pestañas (**Por archivo**, **Por suscriptor**, **Completo** y **Enviar XML**). Usa signals y `HttpClient`.

La pantalla:

- Formularios de los cuatro modos; los años y meses salen de `GET /api/trabajos/opciones`.
- Pestaña **Enviar XML**: elige entre **Por clave** y **Por rango de días**. Por clave pide los 49 dígitos y toma fecha y tipo de la clave. Por rango pide **Desde** y **Hasta** (hoy por defecto), valida el orden y pide confirmación antes de reemplazar los XML del periodo. Reutiliza el panel de trabajo, el progreso, el log y el resumen `ENVIADO`/`ERROR`, sin descarga.
- Trabajo activo: estado, progreso, resumen por estado, archivos generados y descarga (`.xlsx` o `.zip`). El completo muestra los libros parciales a medida que termina cada suscriptor, sin esperar al final.
- En un completo, al hacer click en los conteos `OK`, `OK-FIRMADO` o `NOT FOUND` se abre una ventana emergente con el desglose por suscriptor y una fila de totales. Al hacer click en un suscriptor, la misma ventana muestra su desglose por mes, con **Volver** para regresar al listado. Se cierra con **Cerrar**, click afuera o `Esc`.
- Log de solo lectura en un recuadro tipo terminal; consulta `GET /api/trabajos/{id}/log?desde=N` cada 1,5 s y solo pide las líneas nuevas.
- Botón Cancelar mientras el trabajo no terminó. **Reanudar** aparece en un completo o en un envío fallido/cancelado; en el envío saltea los XML ya subidos.
- Lista de trabajos recientes; al elegir uno se retoma su log y su descarga.

Desarrollo:

```powershell
cd frontend
npm install
npm start
```

`http://localhost:4200` con proxy de `/api` a `http://127.0.0.1:8000`.

Compilado:

```powershell
cd frontend
npm run build
```

Genera `frontend/dist/frontend/browser/`. Si esa carpeta existe al arrancar FastAPI, `api/main.py` la publica en `/`, así el servidor Ubuntu sirve pantalla y API en el mismo origen y puerto. Sin compilar, la API funciona igual y `/docs` sigue disponible.

Verificación:

```powershell
.venv\Scripts\python.exe scripts/verificar_frontend.py
```

Compila el frontend y comprueba el `index.html`, los bundles, el proxy y que FastAPI responde `/` y `/api/salud`.
