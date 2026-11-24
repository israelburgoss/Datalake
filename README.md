# Datalake

Detector de comprobantes electrónicos que están pendientes de enviarse al Data Lake de Azure.

Es un script de consola. **Lee** de SQL Server, **consulta** el Data Lake y **escribe** un Excel con el resultado. No envía comprobantes, no marca `ENVIADO_DATALAKE` y no modifica la base de datos.

---

## 1. Qué resuelve

En Seedbilling los comprobantes se generan en la base transaccional y después deben aparecer en el Data Lake. Este programa toma un suscriptor, revisa varios días de un mes y contesta una pregunta concreta por cada clave:

> ¿Esta clave pendiente ya existe en el Data Lake?

El resultado se muestra en pantalla y se guarda en un reporte `.xlsx`.

### Qué NO hace

- No envía XML ni comprobantes al Data Lake.
- No actualiza `FE_COMPROBANTES_PROC_XML.ENVIADO_DATALAKE`.
- No valida la firma electrónica ni el dígito verificador de la clave.
- No recorre todos los días del mes ni todas las claves: trabaja con una muestra.
- No corrige rutas ni mueve archivos.

---

## 2. Requisitos

- Python 3.9 o superior. El entorno de desarrollo usa **Python 3.14.7** (`.venv/pyvenv.cfg`).
- **ODBC Driver 18 for SQL Server** instalado. La cadena de conexión lo exige con `ENCRYPT=yes` y `TrustServerCertificate=no`.
- Usuario de SQL con permisos de solo lectura sobre `DB_SEED_BILLING_TRX.dbo.FE_COMPROBANTES_PROC_INDIV` y `FE_COMPROBANTES_PROC_XML`.
- Un token SAS de Azure con permiso de **listado** sobre el contenedor del Data Lake. No se usa `DefaultAzureCredential` ni el SDK de Azure: se usa la API REST con `requests`.
- Dependencias:

```powershell
pip install -r requirements.txt
pip install requests openpyxl
```

`requests` y `openpyxl` son necesarios pero no están declarados en `requirements.txt`. Los paquetes `azure-*` sí están declarados, aunque el código actual no los importa.

No hay tests automatizados ni pipeline de CI en el repositorio.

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
| `DL_SAS_TOKEN` | Query string del SAS. Se concatena tal cual al final de la URL; no debe empezar con `?`. |
| `RUTA_SALIDA` | Carpeta local donde se guardan los Excel. Se crea si no existe. |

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

No hay argumentos de línea de comandos.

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
- La conexión se abre con `readonly=True` y se cierra en un `finally`.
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

Luego llama a la API REST de Azure Data Lake:

```text
GET {DL_ACCOUNT_URL}/{DL_FILESYSTEM}?restype=container&comp=list&prefix=<ruta>&<DL_SAS_TOKEN>
```

La respuesta XML se recorre buscando todos los nodos `<Name>`. La clave se considera encontrada si **aparece como substring** en cualquiera de esos nombres, no si el nombre es exactamente igual.

Detalles operativos:

- Hay una sesión de `requests` reutilizable.
- Reintentos: 4 intentos, con esperas de 2, 4 y 6 segundos entre fallos.
- Timeout por petición: 30 segundos.
- `_cache_carpetas` guarda en memoria los nombres ya listados por prefijo. La caché vive solo mientras corre el proceso.

Si el archivo está físicamente en otra fecha distinta a la que indica la clave, el programa dirá `NO FOUND`.

---

## 6. Estados del resultado

| Estado | Significado |
| --- | --- |
| `OK` | La clave tiene 49 dígitos y aparece en el listado del Data Lake. |
| `NO FOUND` | La clave es válida, pero no aparece bajo la ruta calculada. |
| `INVALIDA` | La clave no tiene 49 dígitos. No se consulta el Data Lake; el RUC se muestra como `-`. |
| Sin claves pendientes | La consulta SQL no devolvió filas para ese día. Se imprime el mensaje `Sin claves pendientes`. |

Salida por consola:

```text
==== DIA 05/05/2026 ====
CLAVE: <49 dígitos> | RUC: <13 dígitos> | ID SUSCRIPTOR: 39 | OK
```

---

## 7. Reporte Excel

`src/exportar_excel.py` genera un libro con una sola hoja, nombrada con el mes en español (`Enero` ... `Octubre`).

- Ruta: `RUTA_SALIDA/reporte_suscriptor{id_suscriptor}_{mes}_{anio}.xlsx`.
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
| `main.py` | Entrada del programa y orquestación del flujo. |
| `src/config.py` | Variables de entorno, validación, cadena ODBC y año fijo. |
| `src/entrada.py` | Lectura y validación de `id_suscriptor` y `mes` por consola. |
| `src/fechas.py` | Selección de días y rangos `[inicio, fin)`. |
| `src/base_datos.py` | Conexión de solo lectura y consulta de claves pendientes. |
| `src/clave_acceso.py` | Validación de 49 dígitos y desglose de la clave. |
| `src/data_lake.py` | Construcción de la ruta, listado REST, reintentos, caché y búsqueda. |
| `src/reporte.py` | Impresión de encabezados y resultados en consola. |
| `src/exportar_excel.py` | Construcción y guardado del `.xlsx`. |
| `requirements.txt` | Dependencias declaradas (incompletas, ver sección 2). |
| `Base de datos de Seedbilling.md` | Referencia manual de suscriptores. |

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
| Cambiar la ruta dentro del Data Lake | `src/data_lake.py` (`ruta_carpeta`). |
| Cambiar reintentos, timeout o caché | `src/data_lake.py` (`_descargar_listado`, `listar_nombres`). |
| Cambiar columnas o nombre del Excel | `src/exportar_excel.py`. |
| Cambiar texto de consola | `src/reporte.py` y `main.py`. |

---

## 10. Seguridad y operación

- No subir `.env` a Git. Usar un `.env.example` con nombres de variables y valores ficticios.
- Si una credencial estuvo expuesta, rotarla: cambiar la contraseña de SQL y regenerar el SAS token. Borrar un commit no revoca una credencial.
- El SAS debe tener solamente el permiso de listado necesario.
- La conexión a SQL ya es de solo lectura; mantenerlo así.
- El reporte puede contener RUC y claves de acceso: tratarlo como dato sensible.
- Los días consultados y el `TOP 100` limitan la cobertura: un resultado limpio no garantiza que no existan pendientes fuera de la muestra.
