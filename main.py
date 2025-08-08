# etl_reportes_llamadas.py
import requests, pandas as pd, pyodbc, pytz, time
from datetime import datetime, timedelta

# ───────── CONFIGURACIÓN ────────────────────────────────────────────────
LOGIN_URL    = "http://10.106.17.135:3000/login"
API_URL      = "http://10.106.17.135:3000/api/ds/query"

USUARIO      = "CONRMOLJ"
CLAVE        = "Claro2024"

SQL_SERVER   = "172.16.248.48"
SQL_DATABASE = "Partner"
SQL_USER     = "anubis"
SQL_PASSWORD = "Tg7#kPz9@rLt2025"
SQL_TABLE    = "TransferenciasClaro2"  # ← NUEVA TABLA

# Zonas horarias
TZ_LIMA = pytz.timezone("America/Lima")
TZ_UTC  = pytz.utc

# ── CONSTANTES ──────────────────────────────────────────────────────────
ALMOHADA_HORAS = 2
FECHA_INICIO   = datetime(2025, 8, 1, 0, 0, 0, tzinfo=TZ_LIMA)  # Desde 1 de agosto

# Plantilla SQL para reportes de llamadas
RAW_SQL_TEMPLATE = """
SELECT
  CONCAT('IDK ',IW.InteractionIDKey) as InteractionIDKey,
  I.RemoteID as Numero,
  I.RemoteName as Nombre,
  ICA.CustomString4 as Cédula,
  DATEDIFF(second, '1970-01-01', IW.WrapupStartDateTimeUTC) AS time,
  IW.UserID as Usuario,
  IW.WorkgroupID as Cola,
  IW.WrapupCategory as Categoria,
  IW.WrapupCode as Codigo,
  ICA.CustomString3 as 'Perfil Trasnfer.',
  LastAssignedWorkgroupID as 'Ultima Cola',
  i.DNIS_LocalID
FROM [I3_IC_2020].[dbo].[InteractionWrapup] IW
  LEFT JOIN [I3_IC_2020].[dbo].[InteractionSummary] I ON IW.InteractionIDKey = I.InteractionIDKey
  LEFT JOIN [I3_IC_2020].[dbo].[InteractionCustomAttributes] ICA ON IW.InteractionIDKey = ICA.InteractionIDKey
WHERE
  IW.WrapupStartDateTimeUTC BETWEEN '{start}' AND '{end}'
  AND Direction =('1')
  AND (MediaType=('0') or MediaType=('1')) 
  AND IW.WorkgroupID IS NOT NULL
  AND IW.UserID IS NOT NULL
  AND (IW.WorkgroupID like ('%_POST') or IW.WorkgroupID LIKE ('%_Potenciales_InbVentas_HogarVentas') or IW.WorkgroupID LIKE ('%_PPA')
    or IW.WorkgroupID LIKE ('%BloqueoEquiposCobranza%') or IW.WorkgroupID LIKE ('%_Datos') or  IW.WorkgroupID LIKE ('%_FrontHogar')
    or  IW.WorkgroupID LIKE ('%_SACIntTelfHogar') or  IW.WorkgroupID LIKE ('%_SoporteTecnicoHogar') or IW.WorkgroupID LIKE ('%_Soporte_Tecnico_Hogar') or IW.WorkgroupID = ('Chat_MiClaro') or IW.WorkgroupID = ('Whatsapp_CLARO1') or IW.WorkgroupID like ('%renovinb%') or IW.WorkgroupID like ('%InbVent%') or IW.WorkgroupID like ('%Vent_Hogar_In%') or IW.WorkgroupID like ( '%BackDowngrade%')  or IW.WorkgroupID like ('%Vent_Hogar_In%') or IW.WorkgroupID like ('%InbVent_CrossHogar%') or  IW.WorkgroupID LIKE ('%_FrontDTH')  or  IW.WorkgroupID LIKE ('%_MOVILVENT_IVR'))
   AND NOT (IW.WorkgroupID LIKE ('%_Ret_POST') or IW.WorkgroupID LIKE ('%_Por_PPA') or IW.WorkgroupID LIKE ('%Corp%') or IW.WorkgroupID LIKE ('%Blindaje_Upgrade%') or IW.WorkgroupID LIKE ('Vent_%')  or IW.WorkgroupID LIKE ('%Vent%'))
ORDER BY IW.WrapupStartDateTimeUTC ASC
"""

def conectar_sql():
    return pyodbc.connect(
        f"DRIVER={{SQL Server}};SERVER={SQL_SERVER},1433;DATABASE={SQL_DATABASE};"
        f"UID={SQL_USER};PWD={SQL_PASSWORD};TrustServerCertificate=yes;"
    )

def crear_tabla_si_no_existe():
    """Crea la tabla si no existe"""
    with conectar_sql() as cnx:
        cursor = cnx.cursor()
        
        # Verificar si la tabla existe
        cursor.execute(f"""
        IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='{SQL_TABLE}' AND xtype='U')
        CREATE TABLE {SQL_TABLE} (
            [InteractionIDKey] varchar(100) NOT NULL,
            [Numero] varchar(50) NULL,
            [Nombre] varchar(200) NULL,
            [Cédula] varchar(50) NULL,
            [time] datetime NOT NULL,
            [Usuario] varchar(50) NULL,
            [Cola] varchar(100) NOT NULL,
            [Categoria] varchar(100) NULL,
            [Codigo] varchar(100) NULL,
            [Perfil Trasnfer.] varchar(100) NULL,
            [Ultima Cola] varchar(100) NULL,
            [DNIS_LocalID] varchar(50) NULL,
            [fechaCarga] datetime DEFAULT GETDATE(),
            PRIMARY KEY ([InteractionIDKey], [Cola], [time])
        )
        """)
        cnx.commit()
        print(f"{datetime.now()} – ✅ Tabla {SQL_TABLE} verificada/creada")

def ultima_fecha_registrada():
    """Obtiene la última fecha registrada"""
    with conectar_sql() as cnx:
        cursor = cnx.cursor()
        cursor.execute(f"SELECT MAX(time) FROM {SQL_TABLE}")
        ts = cursor.fetchone()[0]
    if ts is None:
        return FECHA_INICIO
    if ts.tzinfo is None:
        ts = TZ_LIMA.localize(ts)
    else:
        ts = ts.astimezone(TZ_LIMA)
    return ts

def login():
    s = requests.Session()
    s.post(LOGIN_URL, json={"user": USUARIO, "password": CLAVE},
           headers={"Content-Type": "application/json"}).raise_for_status()
    print(f"{datetime.now()} – ✅ Login exitoso")
    return s

def consultar_api(sess, start, end, raw_sql):
    payload = {
        "queries": [{
            "refId": "A",
            "datasource": {"type": "mssql", "uid": "PZT_sj4Gz"},
            "rawSql": raw_sql,
            "format": "table"
        }],
        "range": {"from": start, "to": end}
    }
    r = sess.post(API_URL, json=payload); r.raise_for_status()
    return r.json()

def procesar_datos(j):
    frame = j["results"]["A"]["frames"][0]
    cols  = [f["name"] for f in frame["schema"]["fields"]]
    df    = pd.DataFrame(list(zip(*frame["data"]["values"])), columns=cols)
    
    # Convertir timestamp de milisegundos desde epoch a datetime
    df["time"] = pd.to_datetime(df["time"], unit='ms', utc=True).dt.tz_convert(TZ_LIMA).dt.tz_localize(None)
    
    # Limpiar valores nulos
    for col in df.columns:
        if col != 'time' and col != 'InteractionIDKey':
            df[col] = df[col].replace(['', 'NULL', 'null'], None)
    
    return df

def insertar_datos(df):
    if df.empty:
        return 0, 0
    with conectar_sql() as cnx:
        cur = cnx.cursor()
        
        # Consulta para verificar duplicados
        verificar_duplicado = f"""
        SELECT COUNT(*) 
        FROM {SQL_TABLE} 
        WHERE InteractionIDKey = ? AND Cola = ? AND time = ?
        """
        
        insert = f"""
        INSERT INTO {SQL_TABLE} (
            InteractionIDKey, Numero, Nombre, Cédula, time, Usuario, 
            Cola, Categoria, Codigo, [Perfil Trasnfer.], [Ultima Cola], 
            DNIS_LocalID, fechaCarga
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE())
        """
        nuevos = dup = 0
        for row in df.itertuples(index=False):
            try:
                # Convertir valores vacíos o nulos a None
                valores = []
                for value in row:
                    if pd.isna(value) or value == '' or value == 'NULL' or value == 'null' or str(value).strip() == '':
                        valores.append(None)
                    else:
                        valores.append(value)
                
                # Verificar duplicados por InteractionIDKey, Cola y time
                valores_clave = valores[0], valores[6], valores[4]  # InteractionIDKey, Cola, time
                cur.execute(verificar_duplicado, valores_clave)
                existe = cur.fetchone()[0] > 0
                
                if existe:
                    dup += 1
                else:
                    cur.execute(insert, valores)
                    nuevos += 1
                    
            except Exception as e:
                print(f"{datetime.now()} – ⚠️ Error insertando fila: {e}")
                dup += 1
        cnx.commit()
    return nuevos, dup

def calcular_rango():
    """Calcula el rango de fechas para la consulta"""
    ahora_local  = datetime.now(TZ_LIMA)
    ult          = ultima_fecha_registrada()
    
    # Si no hay datos o la última fecha es muy antigua, usar FECHA_INICIO
    if ult == FECHA_INICIO:
        inicio_local = FECHA_INICIO
    else:
        # Usar la última fecha registrada como punto de partida
        inicio_local = ult - timedelta(hours=ALMOHADA_HORAS)
    
    start_utc    = inicio_local.astimezone(TZ_UTC).strftime("%Y-%m-%d %H:%M:%S")
    end_utc      = ahora_local.astimezone(TZ_UTC).strftime("%Y-%m-%d %H:%M:%S")
    return start_utc, end_utc

def debug_datos_procesados(df):
    """Función de debug para verificar datos procesados"""
    if not df.empty:
        colas_unicas = df['Cola'].unique().tolist()
        usuarios_unicos = df['Usuario'].unique().tolist()
        print(f"{datetime.now()} – 🔍 DEBUG: {len(df)} registros procesados")
        print(f"{datetime.now()} – 📊 Colas encontradas: {len(colas_unicas)}")
        print(f"{datetime.now()} – 👥 Usuarios únicos: {len(usuarios_unicos)}")
        print(f"{datetime.now()} – 📅 Rango de fechas: {df['time'].min()} a {df['time'].max()}")
    else:
        print(f"{datetime.now()} – ⚠️ DEBUG: DataFrame vacío")

def ciclo():
    start, end = calcular_rango()
    print(f"{datetime.now()} – 📥 Consulta: {start} → {end} (UTC)")
    sess    = login()
    raw_sql = RAW_SQL_TEMPLATE.format(start=start, end=end)
    df      = procesar_datos(consultar_api(sess, start, end, raw_sql))
    
    # Debug: verificar datos procesados
    debug_datos_procesados(df)
    
    nuevos, dup = insertar_datos(df)
    print(f"{datetime.now()} – 📊 Total:{len(df)} | 🆕 {nuevos} | ⚠️ Dup {dup}")

def proxima_ejecucion():
    """Calcula la próxima ejecución (cada hora)"""
    while True:
        now = datetime.now(TZ_LIMA)
        # Calcular la próxima hora exacta
        proxima_hora = now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        espera = (proxima_hora - now).total_seconds()
        
        print(f"{datetime.now()} – ⏳ Esperando {int(espera)} segundos hasta {proxima_hora.strftime('%Y-%m-%d %H:%M:%S')}")
        time.sleep(espera)
        yield

def ejecutar_ciclo_completo():
    """Ejecuta un ciclo completo"""
    print(f"{datetime.now()} – 🚀 Iniciando ciclo de procesamiento")
    
    try:
        ciclo()
        print(f"{datetime.now()} – ✅ Procesamiento completado")
    except Exception as e:
        print(f"{datetime.now()} – ❌ Error en procesamiento: {e}")
    
    print(f"{datetime.now()} – 🎯 Ciclo completado")

if __name__ == "__main__":
    print(f"{datetime.now()} – 🚀 Iniciando ETL Transferencias Claro")
    print(f"{datetime.now()} – 📅 Procesando datos desde: {FECHA_INICIO.strftime('%Y-%m-%d %H:%M:%S')} hasta la actualidad")
    print(f"{datetime.now()} – 🎯 Objetivo: Cargar transferencias de llamadas cada hora")
    
    # Crear tabla si no existe
    crear_tabla_si_no_existe()
    
    # Ejecutar inmediatamente la primera vez
    ejecutar_ciclo_completo()
    
    # Luego ejecutar cada hora
    for _ in proxima_ejecucion():
        ejecutar_ciclo_completo() 