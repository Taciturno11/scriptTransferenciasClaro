# verificar_etl_llamadas.py
import requests, pandas as pd, pyodbc, pytz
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
SQL_TABLE    = "TransferenciasClaro2"

# Zonas horarias
TZ_LIMA = pytz.timezone("America/Lima")
TZ_UTC  = pytz.utc

# Consulta de prueba para las últimas 24 horas
RAW_SQL_TEST = """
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

def verificar_conexion_grafana():
    """Verifica la conexión a Grafana"""
    try:
        s = requests.Session()
        s.post(LOGIN_URL, json={"user": USUARIO, "password": CLAVE},
               headers={"Content-Type": "application/json"}).raise_for_status()
        print(f"{datetime.now()} – ✅ Conexión a Grafana exitosa")
        return s
    except Exception as e:
        print(f"{datetime.now()} – ❌ Error conectando a Grafana: {e}")
        return None

def verificar_conexion_sql():
    """Verifica la conexión a SQL Server"""
    try:
        with conectar_sql() as cnx:
            cursor = cnx.cursor()
            cursor.execute("SELECT 1")
            print(f"{datetime.now()} – ✅ Conexión a SQL Server exitosa")
        return True
    except Exception as e:
        print(f"{datetime.now()} – ❌ Error conectando a SQL Server: {e}")
        return False

def verificar_tabla_existe():
    """Verifica si la tabla existe"""
    try:
        with conectar_sql() as cnx:
            cursor = cnx.cursor()
            cursor.execute(f"""
            SELECT COUNT(*) 
            FROM sysobjects 
            WHERE name='{SQL_TABLE}' AND xtype='U'
            """)
            existe = cursor.fetchone()[0] > 0
            if existe:
                print(f"{datetime.now()} – ✅ Tabla {SQL_TABLE} existe")
                
                # Verificar estructura
                cursor.execute(f"""
                SELECT COLUMN_NAME, DATA_TYPE 
                FROM INFORMATION_SCHEMA.COLUMNS 
                WHERE TABLE_NAME = '{SQL_TABLE}'
                ORDER BY ORDINAL_POSITION
                """)
                columnas = cursor.fetchall()
                print(f"{datetime.now()} – 📊 Estructura de tabla:")
                for col in columnas:
                    print(f"  - {col[0]}: {col[1]}")
            else:
                print(f"{datetime.now()} – ⚠️ Tabla {SQL_TABLE} NO existe")
            return existe
    except Exception as e:
        print(f"{datetime.now()} – ❌ Error verificando tabla: {e}")
        return False

def consultar_datos_prueba(sess):
    """Consulta datos de prueba de las últimas 24 horas"""
    try:
        # Calcular rango de últimas 24 horas
        ahora_local = datetime.now(TZ_LIMA)
        hace_24h = ahora_local - timedelta(hours=24)
        
        start_utc = hace_24h.astimezone(TZ_UTC).strftime("%Y-%m-%d %H:%M:%S")
        end_utc = ahora_local.astimezone(TZ_UTC).strftime("%Y-%m-%d %H:%M:%S")
        
        print(f"{datetime.now()} – 📥 Consultando datos de prueba: {start_utc} → {end_utc}")
        
        payload = {
            "queries": [{
                "refId": "A",
                "datasource": {"type": "mssql", "uid": "PZT_sj4Gz"},
                "rawSql": RAW_SQL_TEST.format(start=start_utc, end=end_utc),
                "format": "table"
            }],
            "range": {"from": start_utc, "to": end_utc}
        }
        
        r = sess.post(API_URL, json=payload)
        r.raise_for_status()
        return r.json()
        
    except Exception as e:
        print(f"{datetime.now()} – ❌ Error consultando datos: {e}")
        return None

def procesar_datos_prueba(j):
    """Procesa los datos de prueba"""
    try:
        frame = j["results"]["A"]["frames"][0]
        cols = [f["name"] for f in frame["schema"]["fields"]]
        df = pd.DataFrame(list(zip(*frame["data"]["values"])), columns=cols)
        
        # DEBUG: Mostrar valores exactos del timestamp antes de procesar
        if not df.empty and 'time' in df.columns:
            print(f"{datetime.now()} – 🔍 DEBUG: Valores de timestamp antes de procesar:")
            print(f"  - Tipo de datos: {df['time'].dtype}")
            print(f"  - Primeros 5 valores: {df['time'].head().tolist()}")
            print(f"  - Valor mínimo: {df['time'].min()}")
            print(f"  - Valor máximo: {df['time'].max()}")
            
            # Intentar diferentes conversiones para debug
            try:
                # Opción 1: Segundos desde epoch
                test1 = pd.to_datetime(df['time'].iloc[0], unit='s', utc=True)
                print(f"  - Conversión segundos: {test1}")
            except Exception as e:
                print(f"  - ❌ Error segundos: {e}")
            
            try:
                # Opción 2: Milisegundos desde epoch
                test2 = pd.to_datetime(df['time'].iloc[0], unit='ms', utc=True)
                print(f"  - Conversión milisegundos: {test2}")
            except Exception as e:
                print(f"  - ❌ Error milisegundos: {e}")
            
            try:
                # Opción 3: Nanosegundos desde epoch
                test3 = pd.to_datetime(df['time'].iloc[0], unit='ns', utc=True)
                print(f"  - Conversión nanosegundos: {test3}")
            except Exception as e:
                print(f"  - ❌ Error nanosegundos: {e}")
        
        # Convertir timestamp usando milisegundos
        df["time"] = pd.to_datetime(df["time"], unit='ms', utc=True).dt.tz_convert(TZ_LIMA).dt.tz_localize(None)
        
        print(f"{datetime.now()} – 📊 Datos procesados:")
        print(f"  - Total registros: {len(df)}")
        print(f"  - Columnas: {list(df.columns)}")
        
        if not df.empty:
            print(f"  - Rango de fechas: {df['time'].min()} a {df['time'].max()}")
            print(f"  - Colas únicas: {df['Cola'].nunique()}")
            print(f"  - Usuarios únicos: {df['Usuario'].nunique()}")
            
            # Mostrar algunas colas
            colas_sample = df['Cola'].value_counts().head(5)
            print(f"  - Top 5 colas:")
            for cola, count in colas_sample.items():
                print(f"    * {cola}: {count}")
        
        return df
        
    except Exception as e:
        print(f"{datetime.now()} – ❌ Error procesando datos: {e}")
        return None

def verificar_datos_sql():
    """Verifica datos en la tabla SQL"""
    try:
        with conectar_sql() as cnx:
            cursor = cnx.cursor()
            
            # Contar registros totales
            cursor.execute(f"SELECT COUNT(*) FROM {SQL_TABLE}")
            total = cursor.fetchone()[0]
            print(f"{datetime.now()} – 📊 Total registros en {SQL_TABLE}: {total}")
            
            if total > 0:
                # Última fecha
                cursor.execute(f"SELECT MAX(time) FROM {SQL_TABLE}")
                ultima_fecha = cursor.fetchone()[0]
                print(f"{datetime.now()} – 📅 Última fecha registrada: {ultima_fecha}")
                
                # Primer fecha
                cursor.execute(f"SELECT MIN(time) FROM {SQL_TABLE}")
                primera_fecha = cursor.fetchone()[0]
                print(f"{datetime.now()} – 📅 Primera fecha registrada: {primera_fecha}")
                
                # Colas únicas
                cursor.execute(f"SELECT COUNT(DISTINCT Cola) FROM {SQL_TABLE}")
                colas_unicas = cursor.fetchone()[0]
                print(f"{datetime.now()} – 📊 Colas únicas: {colas_unicas}")
                
                # Usuarios únicos
                cursor.execute(f"SELECT COUNT(DISTINCT Usuario) FROM {SQL_TABLE}")
                usuarios_unicos = cursor.fetchone()[0]
                print(f"{datetime.now()} – 👥 Usuarios únicos: {usuarios_unicos}")
                
                # Muestra de datos recientes
                cursor.execute(f"""
                SELECT TOP 5 InteractionIDKey, Numero, Usuario, Cola, time 
                FROM {SQL_TABLE} 
                ORDER BY time DESC
                """)
                muestras = cursor.fetchall()
                print(f"{datetime.now()} – 📋 Muestra de datos recientes:")
                for muestra in muestras:
                    print(f"  - {muestra[0]}: {muestra[1]} | {muestra[2]} | {muestra[3]} | {muestra[4]}")
            
        return True
        
    except Exception as e:
        print(f"{datetime.now()} – ❌ Error verificando datos SQL: {e}")
        return False

def main():
    """Función principal de verificación"""
    print(f"{datetime.now()} – 🚀 Iniciando verificación del ETL Transferencias Claro")
    print("=" * 80)
    
    # 1. Verificar conexiones
    print(f"{datetime.now()} – 🔍 PASO 1: Verificando conexiones")
    grafana_ok = verificar_conexion_grafana()
    sql_ok = verificar_conexion_sql()
    
    if not grafana_ok or not sql_ok:
        print(f"{datetime.now()} – ❌ Error en conexiones. Abortando verificación.")
        return
    
    print("=" * 80)
    
    # 2. Verificar tabla
    print(f"{datetime.now()} – 🔍 PASO 2: Verificando tabla")
    tabla_existe = verificar_tabla_existe()
    
    print("=" * 80)
    
    # 3. Consultar datos de prueba
    print(f"{datetime.now()} – 🔍 PASO 3: Consultando datos de prueba")
    sess = verificar_conexion_grafana()
    if sess:
        datos_json = consultar_datos_prueba(sess)
        if datos_json:
            df = procesar_datos_prueba(datos_json)
        else:
            df = None
    else:
        df = None
    
    print("=" * 80)
    
    # 4. Verificar datos en SQL
    print(f"{datetime.now()} – 🔍 PASO 4: Verificando datos en SQL")
    verificar_datos_sql()
    
    print("=" * 80)
    
    # 5. Resumen
    print(f"{datetime.now()} – 🎯 RESUMEN DE VERIFICACIÓN:")
    print(f"  ✅ Grafana: {'OK' if grafana_ok else 'ERROR'}")
    print(f"  ✅ SQL Server: {'OK' if sql_ok else 'ERROR'}")
    print(f"  ✅ Tabla {SQL_TABLE}: {'EXISTE' if tabla_existe else 'NO EXISTE'}")
    print(f"  ✅ Datos de prueba: {'OK' if df is not None and not df.empty else 'ERROR/VACÍO'}")
    
    if grafana_ok and sql_ok and tabla_existe and df is not None and not df.empty:
        print(f"{datetime.now()} – 🎉 ¡VERIFICACIÓN EXITOSA! El ETL de Transferencias está listo para usar.")
    else:
        print(f"{datetime.now()} – ⚠️ Verificación incompleta. Revisar errores antes de usar el ETL.")

if __name__ == "__main__":
    main() 