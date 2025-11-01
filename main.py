# OCR Vehicular Avanzado - Sistema de extracción de datos de documentos vehiculares
# Desarrollado con Flask, pytesseract y SQLite

from flask import Flask, render_template, request, redirect, url_for, send_file, jsonify
from werkzeug.utils import secure_filename
import pytesseract
from PIL import Image
import cv2
import os
import sqlite3
import re
from datetime import datetime
from dateutil import parser
import pandas as pd
import io

app = Flask(__name__)
app.secret_key = os.environ.get('SESSION_SECRET', 'clave-secreta-ocr-2024')

# Configuración de carpetas
UPLOAD_FOLDER = 'uploads'
RESULTS_FOLDER = 'resultados'
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg'}

app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['RESULTS_FOLDER'] = RESULTS_FOLDER
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB max

# Lista de estados de México para validación
ESTADOS_MEXICO = [
    'AGUASCALIENTES', 'BAJA CALIFORNIA', 'BAJA CALIFORNIA SUR', 'CAMPECHE',
    'CHIAPAS', 'CHIHUAHUA', 'CIUDAD DE MEXICO', 'COAHUILA', 'COLIMA',
    'DURANGO', 'GUANAJUATO', 'GUERRERO', 'HIDALGO', 'JALISCO', 'MEXICO',
    'MICHOACAN', 'MORELOS', 'NAYARIT', 'NUEVO LEON', 'OAXACA', 'PUEBLA',
    'QUERETARO', 'QUINTANA ROO', 'SAN LUIS POTOSI', 'SINALOA', 'SONORA',
    'TABASCO', 'TAMAULIPAS', 'TLAXCALA', 'VERACRUZ', 'YUCATAN', 'ZACATECAS'
]

# Crear carpetas si no existen
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(RESULTS_FOLDER, exist_ok=True)

# Inicializar y migrar base de datos SQLite
def init_db():
    """Inicializa y migra la base de datos SQLite con todos los campos necesarios"""
    conn = sqlite3.connect('registro_vehicular.db')
    cursor = conn.cursor()
    
    # Crear tabla base si no existe
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS documentos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nombre TEXT,
            fecha_nacimiento TEXT,
            direccion TEXT,
            estado TEXT,
            codigo_postal TEXT,
            serie_vehiculo TEXT,
            estado_titulo TEXT,
            sexo TEXT,
            edad INTEGER,
            tipo_documento TEXT,
            fecha_procesamiento TEXT,
            nombre_archivo TEXT,
            ocr_texto TEXT,
            confidence_promedio REAL,
            notas TEXT
        )
    ''')
    
    # Obtener columnas existentes
    cursor.execute("PRAGMA table_info(documentos)")
    columnas_existentes = {row[1] for row in cursor.fetchall()}
    
    # Lista de nuevas columnas a agregar
    nuevas_columnas = {
        'curp': 'TEXT',
        'rfc': 'TEXT',
        'folio': 'TEXT',
        'placa': 'TEXT',
        'modelo_vehiculo': 'TEXT',
        'marca_vehiculo': 'TEXT',
        'color_vehiculo': 'TEXT',
        'anio_vehiculo': 'TEXT',
        'numero_motor': 'TEXT',
        'numero_licencia': 'TEXT',
        'vigencia': 'TEXT',
        'fecha_expedicion': 'TEXT',
        'nacionalidad': 'TEXT',
        'lugar_nacimiento': 'TEXT',
        'estatura': 'TEXT',
        'peso': 'TEXT',
        'tipo_sangre': 'TEXT',
        'ocupacion': 'TEXT',
        'calle': 'TEXT',
        'numero_exterior': 'TEXT',
        'numero_interior': 'TEXT',
        'colonia': 'TEXT',
        'municipio': 'TEXT',
        'entidad_federativa': 'TEXT',
        'observaciones': 'TEXT'
    }
    
    # Agregar columnas faltantes (migración automática)
    for columna, tipo in nuevas_columnas.items():
        if columna not in columnas_existentes:
            try:
                cursor.execute(f"ALTER TABLE documentos ADD COLUMN {columna} {tipo}")
                print(f"✅ Columna '{columna}' agregada exitosamente")
            except sqlite3.OperationalError as e:
                print(f"⚠️ No se pudo agregar columna '{columna}': {e}")
    
    conn.commit()
    conn.close()
    print("✅ Base de datos inicializada y migrada correctamente")

# Inicializar BD al arrancar
init_db()

def allowed_file(filename):
    """Verifica si el archivo tiene una extensión permitida"""
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def extraer_fecha_nacimiento(texto):
    """Extrae y normaliza fecha de nacimiento del texto OCR"""
    # Patrones de fecha: DD/MM/YYYY, DD-MM-YYYY, DD MM YYYY
    patron_fecha = r'\b(0?[1-9]|[12]\d|3[01])[-\/ ](0?[1-9]|1[0-2])[-\/ ]((?:19|20)\d{2})\b'
    matches = re.findall(patron_fecha, texto)
    
    if matches:
        # Tomar la primera fecha encontrada
        dia, mes, anio = matches[0]
        try:
            # Normalizar a formato YYYY-MM-DD
            fecha = f"{anio}-{mes.zfill(2)}-{dia.zfill(2)}"
            # Validar que sea una fecha válida
            datetime.strptime(fecha, '%Y-%m-%d')
            return fecha
        except:
            return None
    return None

def calcular_edad(fecha_nacimiento):
    """Calcula la edad a partir de la fecha de nacimiento"""
    if not fecha_nacimiento:
        return None
    try:
        fecha_nac = datetime.strptime(fecha_nacimiento, '%Y-%m-%d')
        hoy = datetime.now()
        edad = hoy.year - fecha_nac.year - ((hoy.month, hoy.day) < (fecha_nac.month, fecha_nac.day))
        return edad
    except:
        return None

def extraer_codigo_postal(texto):
    """Extrae código postal (5 dígitos) del texto"""
    patron_cp = r'\b\d{5}\b'
    matches = re.findall(patron_cp, texto)
    if matches:
        return matches[0]
    return None

def extraer_vin(texto):
    """Extrae VIN (Vehicle Identification Number) - 17 caracteres alfanuméricos"""
    patron_vin = r'\b[A-HJ-NPR-Z0-9]{17}\b'
    matches = re.findall(patron_vin, texto)
    if matches:
        return matches[0]
    return None

def extraer_estado(texto):
    """Busca coincidencias con estados de México"""
    texto_upper = texto.upper()
    for estado in ESTADOS_MEXICO:
        if estado in texto_upper:
            return estado
    return None

def extraer_sexo(texto):
    """Extrae el sexo del documento"""
    texto_upper = texto.upper()
    if re.search(r'\bM\b|\bMASCULINO\b|\bHOMBRE\b', texto_upper):
        return 'M'
    elif re.search(r'\bF\b|\bFEMENINO\b|\bMUJER\b', texto_upper):
        return 'F'
    return None

def extraer_nombre(texto):
    """Intenta extraer el nombre completo del documento con múltiples estrategias"""
    lineas = texto.strip().split('\n')
    texto_upper = texto.upper()
    
    # Estrategia 1: Buscar después de palabras clave específicas
    patrones_con_etiqueta = [
        r'(?:NOMBRE\s*COMPLETO|NOMBRE)[\s:\.]+([A-ZÁÉÍÓÚÑ][A-ZÁÉÍÓÚÑa-záéíóúñ\s]{8,60})',
        r'(?:APELLIDOS?)[\s:\.]+([A-ZÁÉÍÓÚÑ][A-ZÁÉÍÓÚÑa-záéíóúñ\s]{5,60})',
        r'(?:TITULAR|PROPIETARIO)[\s:\.]+([A-ZÁÉÍÓÚÑ][A-ZÁÉÍÓÚÑa-záéíóúñ\s]{8,60})',
    ]
    
    for patron in patrones_con_etiqueta:
        match = re.search(patron, texto_upper)
        if match:
            nombre = match.group(1).strip()
            nombre = re.sub(r'[^A-ZÁÉÍÓÚÑ\s]', '', nombre).strip()
            if len(nombre) > 8 and not re.search(r'\d', nombre):
                print(f"✓ Nombre encontrado (estrategia 1): {nombre}")
                return nombre.title()
    
    # Estrategia 2: Buscar antes de CURP
    patron_antes_curp = r'([A-ZÁÉÍÓÚÑ]{3,}\s+[A-ZÁÉÍÓÚÑ]{3,}(?:\s+[A-ZÁÉÍÓÚÑ]{3,})?)\s*(?:CURP|C\.U\.R\.P|RFC)'
    match = re.search(patron_antes_curp, texto_upper)
    if match:
        nombre = match.group(1).strip()
        nombre = re.sub(r'[^A-ZÁÉÍÓÚÑ\s]', '', nombre).strip()
        palabras_excluir = ['IDENTIFICACION', 'CREDENCIAL', 'ELECTOR', 'MEXICO', 'DOMICILIO', 'VIGENCIA']
        if len(nombre) > 8 and not any(excluir in nombre for excluir in palabras_excluir):
            print(f"✓ Nombre encontrado (antes de CURP): {nombre}")
            return nombre.title()
    
    # Estrategia 3: Buscar líneas con 2-4 palabras en mayúsculas (nombre típico)
    for i, linea in enumerate(lineas):
        linea_limpia = linea.strip()
        if len(linea_limpia) < 10:
            continue
        
        # Extraer solo palabras alfabéticas
        palabras = re.findall(r'[A-ZÁÉÍÓÚÑ]{3,}', linea_limpia.upper())
        
        if 2 <= len(palabras) <= 4:
            nombre_candidato = ' '.join(palabras)
            palabras_excluir = ['IDENTIFICACION', 'CREDENCIAL', 'PARA', 'VOTAR', 'ELECTOR', 
                              'INE', 'IFE', 'MEXICO', 'ESTADOS', 'UNIDOS', 'MEXICANOS',
                              'CURP', 'RFC', 'DOMICILIO', 'VIGENCIA', 'FECHA', 'NACIMIENTO',
                              'CLAVE', 'ELECTORAL', 'SEXO', 'EDAD', 'ANIO', 'REGISTRO']
            
            # Verificar que no contenga palabras excluidas y no tenga números
            if (not any(excluir in nombre_candidato for excluir in palabras_excluir) and 
                not re.search(r'\d', nombre_candidato) and 
                len(nombre_candidato) > 10):
                print(f"✓ Nombre encontrado (línea completa): {nombre_candidato}")
                return nombre_candidato.title()
    
    print("✗ No se pudo extraer nombre")
    return None

def extraer_direccion(texto):
    """Intenta extraer la dirección del documento"""
    # Buscar patrones cerca de palabras clave de dirección
    patron = r'(?:CALLE|CALE|AV\.|AVENIDA|DOMICILIO|DIRECCION)[:\s]+([A-Z0-9\s,\.#º]{10,100})'
    match = re.search(patron, texto.upper())
    if match:
        return match.group(1).strip().title()
    return None

def detectar_tipo_documento(texto):
    """Detecta el tipo de documento basándose en palabras clave"""
    texto_upper = texto.upper()
    
    if 'MANIFIESTO' in texto_upper or 'MANIFEST' in texto_upper:
        return 'Manifiesto'
    elif 'TITULO' in texto_upper or 'TITLE' in texto_upper or 'VEHICULAR' in texto_upper:
        return 'Título Vehicular'
    elif 'IDENTIFICACION' in texto_upper or 'CREDENCIAL' in texto_upper or 'INE' in texto_upper or 'IFE' in texto_upper:
        return 'Identificación'
    else:
        return 'Otro'

def extraer_curp(texto):
    """Extrae CURP - 18 caracteres alfanuméricos con limpieza de errores OCR"""
    texto_upper = texto.upper()
    
    # Limpiar espacios y caracteres especiales que OCR puede insertar
    texto_limpio = re.sub(r'[\s\-\._]', '', texto_upper)
    
    # Estrategia 1: Buscar cerca de la palabra CURP (con espacios permitidos)
    patron_con_label = r'(?:CURP|C\.U\.R\.P)[\s:\.\-]*([A-Z0-9\s\-]{18,25})'
    match = re.search(patron_con_label, texto_upper)
    if match:
        curp_candidato = match.group(1).strip()
        # Limpiar espacios del candidato
        curp_candidato = re.sub(r'[\s\-\._]', '', curp_candidato)
        # Validar formato básico (18 caracteres exactos)
        if len(curp_candidato) == 18 and re.match(r'^[A-Z]{4}\d{6}[HM][A-Z]{5}[A-Z0-9]{2}$', curp_candidato):
            print(f"✓ CURP encontrado (con etiqueta): {curp_candidato}")
            return curp_candidato
    
    # Estrategia 2: Buscar patrón exacto de CURP en texto limpio
    patron_curp = r'[A-Z]{4}\d{6}[HM][A-Z]{5}[A-Z0-9]{2}'
    match = re.search(patron_curp, texto_limpio)
    if match:
        print(f"✓ CURP encontrado (patrón exacto): {match.group(0)}")
        return match.group(0)
    
    # Estrategia 3: Buscar líneas que contengan 18 caracteres alfanuméricos consecutivos
    lineas = texto_upper.split('\n')
    for linea in lineas:
        linea_limpia = re.sub(r'[\s\-\._]', '', linea)
        # Buscar 18 caracteres alfanuméricos que empiecen con 4 letras
        patron_tolerante = r'[A-Z]{4}\d{6}[HM][A-Z]{5}[A-Z0-9]{2}'
        match = re.search(patron_tolerante, linea_limpia)
        if match:
            print(f"✓ CURP encontrado (por línea): {match.group(0)}")
            return match.group(0)
    
    # Estrategia 4: Búsqueda más permisiva (cualquier secuencia de 18 caracteres alfanuméricos)
    patron_muy_tolerante = r'[A-Z]{4}[A-Z0-9]{14}'
    matches = re.findall(patron_muy_tolerante, texto_limpio)
    for candidato in matches:
        # Verificar que tenga dígitos en las posiciones correctas (fecha)
        if re.match(r'^[A-Z]{4}\d{6}', candidato):
            print(f"✓ CURP encontrado (tolerante): {candidato}")
            return candidato
    
    print("✗ No se pudo extraer CURP")
    return None

def extraer_rfc(texto):
    """Extrae RFC - 13 caracteres alfanuméricos"""
    patron_rfc = r'\b[A-ZÑ&]{3,4}\d{6}[A-Z0-9]{3}\b'
    match = re.search(patron_rfc, texto.upper())
    return match.group(0) if match else None

def extraer_folio(texto):
    """Extrae número de folio del documento"""
    patrones = [
        r'(?:FOLIO|NUMERO)[:\s]+([A-Z0-9\-]{5,20})',
        r'\bFOL[:\s]+([A-Z0-9\-]{5,20})',
    ]
    for patron in patrones:
        match = re.search(patron, texto.upper())
        if match:
            return match.group(1).strip()
    return None

def extraer_placa(texto):
    """Extrae placa vehicular"""
    patrones = [
        r'(?:PLACA|PLACAS)[:\s]+([A-Z0-9\-]{5,10})',
        r'\b([A-Z]{3}\-\d{3,4})\b',
        r'\b([A-Z]{3}\d{4})\b'
    ]
    for patron in patrones:
        match = re.search(patron, texto.upper())
        if match:
            return match.group(1).strip()
    return None

def extraer_modelo_vehiculo(texto):
    """Extrae modelo del vehículo"""
    patron = r'(?:MODELO|MODEL)[:\s]+([A-Z0-9\s]{3,30})'
    match = re.search(patron, texto.upper())
    return match.group(1).strip() if match else None

def extraer_marca_vehiculo(texto):
    """Extrae marca del vehículo"""
    marcas_comunes = ['TOYOTA', 'HONDA', 'NISSAN', 'FORD', 'CHEVROLET', 'GM', 'VOLKSWAGEN', 
                      'MAZDA', 'HYUNDAI', 'KIA', 'BMW', 'MERCEDES', 'AUDI', 'SEAT', 'DODGE']
    texto_upper = texto.upper()
    for marca in marcas_comunes:
        if marca in texto_upper:
            return marca
    patron = r'(?:MARCA|BRAND)[:\s]+([A-Z\s]{3,20})'
    match = re.search(patron, texto_upper)
    return match.group(1).strip() if match else None

def extraer_color_vehiculo(texto):
    """Extrae color del vehículo"""
    colores = ['BLANCO', 'NEGRO', 'GRIS', 'PLATA', 'ROJO', 'AZUL', 'VERDE', 'AMARILLO', 
               'NARANJA', 'CAFE', 'BEIGE', 'DORADO', 'WHITE', 'BLACK', 'GRAY', 'SILVER', 
               'RED', 'BLUE', 'GREEN', 'YELLOW']
    texto_upper = texto.upper()
    for color in colores:
        if color in texto_upper:
            return color
    patron = r'(?:COLOR)[:\s]+([A-Z\s]{3,20})'
    match = re.search(patron, texto_upper)
    return match.group(1).strip() if match else None

def extraer_anio_vehiculo(texto):
    """Extrae año del vehículo"""
    patron = r'(?:AÑO|ANO|YEAR|MODELO)[:\s]+(19\d{2}|20\d{2})'
    match = re.search(patron, texto.upper())
    return match.group(1) if match else None

def extraer_numero_motor(texto):
    """Extrae número de motor"""
    patron = r'(?:MOTOR|ENGINE)[:\s#]+([A-Z0-9\-]{5,25})'
    match = re.search(patron, texto.upper())
    return match.group(1).strip() if match else None

def extraer_licencia(texto):
    """Extrae número de licencia"""
    patron = r'(?:LICENCIA|LICENSE|LIC)[:\s#]+([A-Z0-9\-]{5,20})'
    match = re.search(patron, texto.upper())
    return match.group(1).strip() if match else None

def extraer_vigencia(texto):
    """Extrae fecha de vigencia"""
    patron = r'(?:VIGENCIA|VENCE|EXPIRA)[:\s]+(\d{1,2}[-\/]\d{1,2}[-\/]\d{2,4})'
    match = re.search(patron, texto.upper())
    return match.group(1) if match else None

def extraer_fecha_expedicion(texto):
    """Extrae fecha de expedición"""
    patron = r'(?:EXPEDICION|EMISION|ISSUED)[:\s]+(\d{1,2}[-\/]\d{1,2}[-\/]\d{2,4})'
    match = re.search(patron, texto.upper())
    return match.group(1) if match else None

def extraer_nacionalidad(texto):
    """Extrae nacionalidad"""
    if 'MEXICANA' in texto.upper() or 'MEXICAN' in texto.upper():
        return 'MEXICANA'
    patron = r'(?:NACIONALIDAD|NATIONALITY)[:\s]+([A-Z\s]{5,20})'
    match = re.search(patron, texto.upper())
    return match.group(1).strip() if match else None

def extraer_lugar_nacimiento(texto):
    """Extrae lugar de nacimiento"""
    patron = r'(?:LUGAR DE NACIMIENTO|NACIMIENTO|BIRTHPLACE)[:\s]+([A-ZÁÉÍÓÚÑ\s,]{5,50})'
    match = re.search(patron, texto.upper())
    return match.group(1).strip().title() if match else None

def extraer_estatura(texto):
    """Extrae estatura"""
    patron = r'(?:ESTATURA|HEIGHT)[:\s]+(\d{1,3})\s*(?:CM|M|MTS)?'
    match = re.search(patron, texto.upper())
    return match.group(1) + ' CM' if match else None

def extraer_peso(texto):
    """Extrae peso"""
    patron = r'(?:PESO|WEIGHT)[:\s]+(\d{2,3})\s*(?:KG|K)?'
    match = re.search(patron, texto.upper())
    return match.group(1) + ' KG' if match else None

def extraer_tipo_sangre(texto):
    """Extrae tipo de sangre"""
    patron = r'\b([ABO][\+\-]|AB[\+\-])\b'
    match = re.search(patron, texto.upper())
    return match.group(1) if match else None

def extraer_ocupacion(texto):
    """Extrae ocupación"""
    patron = r'(?:OCUPACION|PROFESSION)[:\s]+([A-ZÁÉÍÓÚÑ\s]{5,30})'
    match = re.search(patron, texto.upper())
    return match.group(1).strip().title() if match else None

def extraer_componentes_direccion(texto):
    """Extrae componentes detallados de la dirección"""
    texto_upper = texto.upper()
    componentes = {
        'calle': None,
        'numero_exterior': None,
        'numero_interior': None,
        'colonia': None,
        'municipio': None
    }
    
    patron_calle = r'(?:CALLE|CALE)[:\s]+([A-Z0-9\s]{3,40})'
    match = re.search(patron_calle, texto_upper)
    if match:
        componentes['calle'] = match.group(1).strip().title()
    
    patron_num_ext = r'(?:NUM\.|NUMERO|NO\.|#)[:\s]*EXT[:\s]*([0-9A-Z\-]+)'
    match = re.search(patron_num_ext, texto_upper)
    if match:
        componentes['numero_exterior'] = match.group(1).strip()
    else:
        patron_num = r'(?:NUM\.|NUMERO|NO\.|#)[:\s]*([0-9A-Z\-]+)'
        match = re.search(patron_num, texto_upper)
        if match:
            componentes['numero_exterior'] = match.group(1).strip()
    
    patron_num_int = r'(?:NUM\.|NUMERO|NO\.)[:\s]*INT[:\s]*([0-9A-Z\-]+)'
    match = re.search(patron_num_int, texto_upper)
    if match:
        componentes['numero_interior'] = match.group(1).strip()
    
    patron_colonia = r'(?:COLONIA|COL\.)[:\s]+([A-ZÁÉÍÓÚÑ\s]{3,40})'
    match = re.search(patron_colonia, texto_upper)
    if match:
        componentes['colonia'] = match.group(1).strip().title()
    
    patron_municipio = r'(?:MUNICIPIO|DELEGACION)[:\s]+([A-ZÁÉÍÓÚÑ\s]{3,40})'
    match = re.search(patron_municipio, texto_upper)
    if match:
        componentes['municipio'] = match.group(1).strip().title()
    
    return componentes

def procesar_ocr(imagen_path):
    """Procesa la imagen con OCR y extrae todos los campos relevantes"""
    try:
        # Leer imagen
        img = cv2.imread(imagen_path)
        
        # Preprocesamiento de imagen para mejorar OCR - Estrategia múltiple
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        
        # Crear múltiples versiones preprocesadas
        # Versión 1: Con ecualización de histograma y denoising
        gray_v1 = gray.copy()
        gray_v1 = cv2.equalizeHist(gray_v1)
        gray_v1 = cv2.fastNlMeansDenoising(gray_v1, None, 10, 7, 21)
        gray_v1 = cv2.threshold(gray_v1, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)[1]
        
        # Versión 2: Binarización adaptativa (mejor para iluminación irregular)
        gray_v2 = gray.copy()
        gray_v2 = cv2.GaussianBlur(gray_v2, (5, 5), 0)
        gray_v2 = cv2.adaptiveThreshold(gray_v2, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, 
                                        cv2.THRESH_BINARY, 11, 2)
        
        # Versión 3: Con aumento de contraste CLAHE
        gray_v3 = gray.copy()
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8,8))
        gray_v3 = clahe.apply(gray_v3)
        gray_v3 = cv2.threshold(gray_v3, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)[1]
        
        # Redimensionar todas las versiones
        height, width = gray.shape
        scale_factor = 2
        new_size = (width * scale_factor, height * scale_factor)
        
        gray_v1 = cv2.resize(gray_v1, new_size, interpolation=cv2.INTER_CUBIC)
        gray_v2 = cv2.resize(gray_v2, new_size, interpolation=cv2.INTER_CUBIC)
        gray_v3 = cv2.resize(gray_v3, new_size, interpolation=cv2.INTER_CUBIC)
        
        # Intentar OCR con cada versión y combinar resultados
        textos = []
        configs = [
            r'--oem 3 --psm 6',  # Asume bloque de texto uniforme
            r'--oem 3 --psm 4',  # Columna de texto
            r'--oem 3 --psm 3',  # Automático
        ]
        
        for gray_version in [gray_v1, gray_v2, gray_v3]:
            pil_img = Image.fromarray(gray_version)
            for config in configs:
                try:
                    texto = pytesseract.image_to_string(pil_img, lang='spa+eng', config=config)
                    if texto.strip():
                        textos.append(texto)
                except:
                    continue
        
        # Usar la versión con mejor resultado (más texto reconocido)
        texto_completo = max(textos, key=len) if textos else ""
        
        # También combinar todos los textos para mayor cobertura
        texto_combinado = '\n'.join(textos)
        
        # Log para debugging
        print(f"\n=== DEBUG OCR ===")
        print(f"Total versiones procesadas: {len(textos)}")
        print(f"Texto más largo tiene {len(texto_completo)} caracteres")
        print(f"Texto combinado tiene {len(texto_combinado)} caracteres")
        print(f"\n=== PREVIEW TEXTO OCR ===")
        print(texto_completo[:500] if len(texto_completo) > 500 else texto_completo)
        print(f"\n===================\n")
        
        # Usar la mejor versión para análisis de datos
        pil_img_final = Image.fromarray(gray_v1)
        data = pytesseract.image_to_data(pil_img_final, lang='spa+eng', output_type=pytesseract.Output.DICT)
        
        # Calcular confianza promedio (solo valores > 0)
        confidences = [int(conf) for conf in data['conf'] if int(conf) > 0]
        confidence_promedio = sum(confidences) / len(confidences) if confidences else 0
        
        # Usar texto combinado para mejor extracción (más cobertura)
        texto_para_extraccion = texto_combinado if len(texto_combinado) > len(texto_completo) else texto_completo
        
        # Extraer componentes de dirección detallados
        componentes_dir = extraer_componentes_direccion(texto_para_extraccion)
        
        # Extraer TODOS los campos disponibles usando el texto combinado
        campos = {
            'nombre': extraer_nombre(texto_para_extraccion),
            'fecha_nacimiento': extraer_fecha_nacimiento(texto_para_extraccion),
            'direccion': extraer_direccion(texto_para_extraccion),
            'estado': extraer_estado(texto_para_extraccion),
            'codigo_postal': extraer_codigo_postal(texto_para_extraccion),
            'serie_vehiculo': extraer_vin(texto_para_extraccion),
            'estado_titulo': extraer_estado(texto_para_extraccion),
            'sexo': extraer_sexo(texto_para_extraccion),
            'tipo_documento': detectar_tipo_documento(texto_para_extraccion),
            'ocr_texto': texto_completo,
            'confidence_promedio': round(confidence_promedio, 2),
            'notas': '',
            'curp': extraer_curp(texto_para_extraccion),
            'rfc': extraer_rfc(texto_para_extraccion),
            'folio': extraer_folio(texto_para_extraccion),
            'placa': extraer_placa(texto_para_extraccion),
            'modelo_vehiculo': extraer_modelo_vehiculo(texto_para_extraccion),
            'marca_vehiculo': extraer_marca_vehiculo(texto_para_extraccion),
            'color_vehiculo': extraer_color_vehiculo(texto_para_extraccion),
            'anio_vehiculo': extraer_anio_vehiculo(texto_para_extraccion),
            'numero_motor': extraer_numero_motor(texto_para_extraccion),
            'numero_licencia': extraer_licencia(texto_para_extraccion),
            'vigencia': extraer_vigencia(texto_para_extraccion),
            'fecha_expedicion': extraer_fecha_expedicion(texto_para_extraccion),
            'nacionalidad': extraer_nacionalidad(texto_para_extraccion),
            'lugar_nacimiento': extraer_lugar_nacimiento(texto_para_extraccion),
            'estatura': extraer_estatura(texto_para_extraccion),
            'peso': extraer_peso(texto_para_extraccion),
            'tipo_sangre': extraer_tipo_sangre(texto_para_extraccion),
            'ocupacion': extraer_ocupacion(texto_para_extraccion),
            'calle': componentes_dir['calle'],
            'numero_exterior': componentes_dir['numero_exterior'],
            'numero_interior': componentes_dir['numero_interior'],
            'colonia': componentes_dir['colonia'],
            'municipio': componentes_dir['municipio'],
            'entidad_federativa': extraer_estado(texto_para_extraccion),
            'observaciones': ''
        }
        
        # Calcular edad si hay fecha de nacimiento
        campos['edad'] = calcular_edad(campos['fecha_nacimiento'])
        
        # Agregar notas si la confianza es baja
        if confidence_promedio < 60:
            campos['notas'] = 'Confianza baja - Revisar datos manualmente'
        
        return campos, None
        
    except Exception as e:
        return None, f"Error en OCR: {str(e)}"

@app.route('/')
def index():
    """Página principal - muestra formulario y registros"""
    # Obtener últimos registros de la base de datos
    conn = sqlite3.connect('registro_vehicular.db')
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM documentos ORDER BY id DESC LIMIT 10')
    registros = cursor.fetchall()
    conn.close()
    
    return render_template('index.html', registros=registros)

@app.route('/upload', methods=['POST'])
def upload_file():
    """Procesa la carga de archivo y extrae datos con OCR"""
    if 'file' not in request.files:
        return jsonify({'error': 'No se encontró archivo'}), 400
    
    file = request.files['file']
    
    if file.filename == '':
        return jsonify({'error': 'No se seleccionó archivo'}), 400
    
    if file and allowed_file(file.filename):
        # Generar nombre único con timestamp
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = secure_filename(file.filename)
        nombre_unico = f"{timestamp}_{filename}"
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], nombre_unico)
        
        # Guardar archivo
        file.save(filepath)
        
        # Procesar OCR
        campos, error = procesar_ocr(filepath)
        
        if error:
            return jsonify({'error': error}), 500
        
        # Agregar información de archivo y fecha
        campos['nombre_archivo'] = nombre_unico
        campos['fecha_procesamiento'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        
        # Guardar en base de datos
        conn = sqlite3.connect('registro_vehicular.db')
        cursor = conn.cursor()
        
        cursor.execute('''
            INSERT INTO documentos 
            (nombre, fecha_nacimiento, direccion, estado, codigo_postal, 
             serie_vehiculo, estado_titulo, sexo, edad, tipo_documento, 
             fecha_procesamiento, nombre_archivo, ocr_texto, confidence_promedio, notas,
             curp, rfc, folio, placa, modelo_vehiculo, marca_vehiculo, color_vehiculo,
             anio_vehiculo, numero_motor, numero_licencia, vigencia, fecha_expedicion,
             nacionalidad, lugar_nacimiento, estatura, peso, tipo_sangre, ocupacion,
             calle, numero_exterior, numero_interior, colonia, municipio, entidad_federativa, observaciones)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            campos['nombre'], campos['fecha_nacimiento'], campos['direccion'],
            campos['estado'], campos['codigo_postal'], campos['serie_vehiculo'],
            campos['estado_titulo'], campos['sexo'], campos['edad'],
            campos['tipo_documento'], campos['fecha_procesamiento'],
            campos['nombre_archivo'], campos['ocr_texto'],
            campos['confidence_promedio'], campos['notas'],
            campos['curp'], campos['rfc'], campos['folio'], campos['placa'],
            campos['modelo_vehiculo'], campos['marca_vehiculo'], campos['color_vehiculo'],
            campos['anio_vehiculo'], campos['numero_motor'], campos['numero_licencia'],
            campos['vigencia'], campos['fecha_expedicion'], campos['nacionalidad'],
            campos['lugar_nacimiento'], campos['estatura'], campos['peso'],
            campos['tipo_sangre'], campos['ocupacion'], campos['calle'],
            campos['numero_exterior'], campos['numero_interior'], campos['colonia'],
            campos['municipio'], campos['entidad_federativa'], campos['observaciones']
        ))
        
        registro_id = cursor.lastrowid
        conn.commit()
        conn.close()
        
        # Retornar datos extraídos con el ID del registro
        campos['id'] = registro_id
        return jsonify(campos)
    
    return jsonify({'error': 'Tipo de archivo no permitido'}), 400

@app.route('/update/<int:id>', methods=['POST'])
def update_record(id):
    """Actualiza un registro existente"""
    data = request.json
    
    conn = sqlite3.connect('registro_vehicular.db')
    cursor = conn.cursor()
    
    cursor.execute('''
        UPDATE documentos SET
            nombre=?, fecha_nacimiento=?, direccion=?, estado=?, codigo_postal=?,
            serie_vehiculo=?, estado_titulo=?, sexo=?, edad=?, tipo_documento=?,
            notas=?, curp=?, rfc=?, folio=?, placa=?, modelo_vehiculo=?,
            marca_vehiculo=?, color_vehiculo=?, anio_vehiculo=?, numero_motor=?,
            numero_licencia=?, vigencia=?, fecha_expedicion=?, nacionalidad=?,
            lugar_nacimiento=?, estatura=?, peso=?, tipo_sangre=?, ocupacion=?,
            calle=?, numero_exterior=?, numero_interior=?, colonia=?, municipio=?,
            entidad_federativa=?, observaciones=?
        WHERE id=?
    ''', (
        data.get('nombre'), data.get('fecha_nacimiento'), data.get('direccion'),
        data.get('estado'), data.get('codigo_postal'), data.get('serie_vehiculo'),
        data.get('estado_titulo'), data.get('sexo'), data.get('edad'),
        data.get('tipo_documento'), data.get('notas'),
        data.get('curp'), data.get('rfc'), data.get('folio'), data.get('placa'),
        data.get('modelo_vehiculo'), data.get('marca_vehiculo'), data.get('color_vehiculo'),
        data.get('anio_vehiculo'), data.get('numero_motor'), data.get('numero_licencia'),
        data.get('vigencia'), data.get('fecha_expedicion'), data.get('nacionalidad'),
        data.get('lugar_nacimiento'), data.get('estatura'), data.get('peso'),
        data.get('tipo_sangre'), data.get('ocupacion'), data.get('calle'),
        data.get('numero_exterior'), data.get('numero_interior'), data.get('colonia'),
        data.get('municipio'), data.get('entidad_federativa'), data.get('observaciones'), id
    ))
    
    conn.commit()
    conn.close()
    
    return jsonify({'success': True})

@app.route('/delete/<int:id>', methods=['POST'])
def delete_record(id):
    """Elimina un registro de la base de datos"""
    conn = sqlite3.connect('registro_vehicular.db')
    cursor = conn.cursor()
    
    # Obtener nombre de archivo antes de eliminar
    cursor.execute('SELECT nombre_archivo FROM documentos WHERE id=?', (id,))
    result = cursor.fetchone()
    
    if result:
        # Eliminar archivos físicos si existen
        nombre_archivo = result[0]
        try:
            archivo_upload = os.path.join(app.config['UPLOAD_FOLDER'], nombre_archivo)
            if os.path.exists(archivo_upload):
                os.remove(archivo_upload)
        except:
            pass
    
    # Eliminar de la base de datos
    cursor.execute('DELETE FROM documentos WHERE id=?', (id,))
    conn.commit()
    conn.close()
    
    return jsonify({'success': True})

@app.route('/download/txt/<int:id>')
def download_txt(id):
    """Descarga registro en formato TXT"""
    conn = sqlite3.connect('registro_vehicular.db')
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM documentos WHERE id=?', (id,))
    registro = cursor.fetchone()
    conn.close()
    
    if not registro:
        return "Registro no encontrado", 404
    
    # Generar contenido TXT con TODOS los campos
    contenido = f"""
=== REGISTRO OCR VEHICULAR COMPLETO ===

=== INFORMACIÓN DEL DOCUMENTO ===
ID: {registro[0]}
Tipo de Documento: {registro[10] or 'N/A'}
Folio: {registro[18] or 'N/A'}
Fecha de Expedición: {registro[27] or 'N/A'}
Vigencia: {registro[26] or 'N/A'}
Fecha de Procesamiento: {registro[11]}
Archivo: {registro[12]}
Confianza Promedio OCR: {registro[14]}%

=== DATOS PERSONALES ===
Nombre Completo: {registro[1] or 'N/A'}
CURP: {registro[16] or 'N/A'}
RFC: {registro[17] or 'N/A'}
Fecha de Nacimiento: {registro[2] or 'N/A'}
Edad: {registro[9] or 'N/A'} años
Sexo: {registro[8] or 'N/A'}
Nacionalidad: {registro[28] or 'N/A'}
Lugar de Nacimiento: {registro[29] or 'N/A'}
Estatura: {registro[30] or 'N/A'}
Peso: {registro[31] or 'N/A'}
Tipo de Sangre: {registro[32] or 'N/A'}
Ocupación: {registro[33] or 'N/A'}
Número de Licencia: {registro[25] or 'N/A'}

=== DIRECCIÓN COMPLETA ===
Calle: {registro[34] or 'N/A'}
Número Exterior: {registro[35] or 'N/A'}
Número Interior: {registro[36] or 'N/A'}
Colonia: {registro[37] or 'N/A'}
Código Postal: {registro[5] or 'N/A'}
Municipio/Delegación: {registro[38] or 'N/A'}
Estado: {registro[4] or 'N/A'}
Entidad Federativa: {registro[39] or 'N/A'}
Dirección Completa: {registro[3] or 'N/A'}

=== INFORMACIÓN VEHICULAR ===
Placa: {registro[19] or 'N/A'}
Serie/VIN: {registro[6] or 'N/A'}
Marca: {registro[21] or 'N/A'}
Modelo: {registro[20] or 'N/A'}
Año: {registro[23] or 'N/A'}
Color: {registro[22] or 'N/A'}
Número de Motor: {registro[24] or 'N/A'}
Estado del Título: {registro[7] or 'N/A'}

=== NOTAS Y OBSERVACIONES ===
Notas: {registro[15] or 'Ninguna'}
Observaciones: {registro[40] or 'Ninguna'}

=== TEXTO OCR COMPLETO ===
{registro[13]}
    """
    
    # Crear archivo en memoria
    buffer = io.BytesIO()
    buffer.write(contenido.encode('utf-8'))
    buffer.seek(0)
    
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    filename = f"registro_{id}_{timestamp}.txt"
    
    return send_file(
        buffer,
        as_attachment=True,
        download_name=filename,
        mimetype='text/plain'
    )

@app.route('/download/csv/<int:id>')
def download_csv(id):
    """Descarga registro en formato CSV"""
    conn = sqlite3.connect('registro_vehicular.db')
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM documentos WHERE id=?', (id,))
    registro = cursor.fetchone()
    conn.close()
    
    if not registro:
        return "Registro no encontrado", 404
    
    # Crear DataFrame con TODOS los datos
    columnas = [
        'ID', 'Nombre', 'Fecha_Nacimiento', 'Direccion', 'Estado', 
        'Codigo_Postal', 'Serie_Vehiculo', 'Estado_Titulo', 'Sexo', 
        'Edad', 'Tipo_Documento', 'Fecha_Procesamiento', 'Nombre_Archivo', 
        'OCR_Texto', 'Confidence_Promedio', 'Notas',
        'CURP', 'RFC', 'Folio', 'Placa', 'Modelo_Vehiculo', 'Marca_Vehiculo',
        'Color_Vehiculo', 'Anio_Vehiculo', 'Numero_Motor', 'Numero_Licencia',
        'Vigencia', 'Fecha_Expedicion', 'Nacionalidad', 'Lugar_Nacimiento',
        'Estatura', 'Peso', 'Tipo_Sangre', 'Ocupacion', 'Calle',
        'Numero_Exterior', 'Numero_Interior', 'Colonia', 'Municipio',
        'Entidad_Federativa', 'Observaciones'
    ]
    
    df = pd.DataFrame([registro], columns=columnas)
    
    # Crear archivo CSV en memoria
    buffer = io.StringIO()
    df.to_csv(buffer, index=False, encoding='utf-8-sig')
    buffer.seek(0)
    
    # Convertir a bytes
    output = io.BytesIO()
    output.write(buffer.getvalue().encode('utf-8-sig'))
    output.seek(0)
    
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    filename = f"registro_{id}_{timestamp}.csv"
    
    return send_file(
        output,
        as_attachment=True,
        download_name=filename,
        mimetype='text/csv'
    )

@app.route('/get_record/<int:id>')
def get_record(id):
    """Obtiene un registro específico en formato JSON"""
    conn = sqlite3.connect('registro_vehicular.db')
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM documentos WHERE id=?', (id,))
    registro = cursor.fetchone()
    conn.close()
    
    if not registro:
        return jsonify({'error': 'Registro no encontrado'}), 404
    
    # Convertir a diccionario con TODOS los campos
    campos = {
        'id': registro[0],
        'nombre': registro[1],
        'fecha_nacimiento': registro[2],
        'direccion': registro[3],
        'estado': registro[4],
        'codigo_postal': registro[5],
        'serie_vehiculo': registro[6],
        'estado_titulo': registro[7],
        'sexo': registro[8],
        'edad': registro[9],
        'tipo_documento': registro[10],
        'fecha_procesamiento': registro[11],
        'nombre_archivo': registro[12],
        'ocr_texto': registro[13],
        'confidence_promedio': registro[14],
        'notas': registro[15],
        'curp': registro[16],
        'rfc': registro[17],
        'folio': registro[18],
        'placa': registro[19],
        'modelo_vehiculo': registro[20],
        'marca_vehiculo': registro[21],
        'color_vehiculo': registro[22],
        'anio_vehiculo': registro[23],
        'numero_motor': registro[24],
        'numero_licencia': registro[25],
        'vigencia': registro[26],
        'fecha_expedicion': registro[27],
        'nacionalidad': registro[28],
        'lugar_nacimiento': registro[29],
        'estatura': registro[30],
        'peso': registro[31],
        'tipo_sangre': registro[32],
        'ocupacion': registro[33],
        'calle': registro[34],
        'numero_exterior': registro[35],
        'numero_interior': registro[36],
        'colonia': registro[37],
        'municipio': registro[38],
        'entidad_federativa': registro[39],
        'observaciones': registro[40]
    }
    
    return jsonify(campos)

if __name__ == '__main__':
    # Ejecutar Flask en modo debug en puerto 8080
    app.run(host='0.0.0.0', port=8080, debug=True)
