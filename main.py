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

# Inicializar base de datos SQLite
def init_db():
    """Inicializa la base de datos SQLite con la tabla de documentos"""
    conn = sqlite3.connect('registro_vehicular.db')
    cursor = conn.cursor()
    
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
    
    conn.commit()
    conn.close()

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
    """Intenta extraer el nombre completo del documento"""
    # Buscar patrones cerca de palabras clave
    patrones = [
        r'(?:NOMBRE|NAME|TITULAR|PROPIETARIO)[:\s]+([A-ZÁÉÍÓÚÑ\s]{5,50})',
        r'([A-ZÁÉÍÓÚÑ]+\s+[A-ZÁÉÍÓÚÑ]+\s+[A-ZÁÉÍÓÚÑ]+)'  # Tres palabras en mayúsculas
    ]
    
    for patron in patrones:
        match = re.search(patron, texto.upper())
        if match:
            nombre = match.group(1).strip()
            # Validar que no sea muy corto
            if len(nombre) > 5:
                return nombre.title()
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

def procesar_ocr(imagen_path):
    """Procesa la imagen con OCR y extrae todos los campos relevantes"""
    try:
        # Leer imagen
        img = cv2.imread(imagen_path)
        
        # Preprocesamiento de imagen para mejorar OCR
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        gray = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)[1]
        
        # Convertir a PIL Image
        pil_img = Image.fromarray(gray)
        
        # Extraer texto completo con pytesseract (español e inglés)
        texto_completo = pytesseract.image_to_string(pil_img, lang='spa+eng')
        
        # Extraer datos estructurados con información de confianza
        data = pytesseract.image_to_data(pil_img, lang='spa+eng', output_type=pytesseract.Output.DICT)
        
        # Calcular confianza promedio (solo valores > 0)
        confidences = [int(conf) for conf in data['conf'] if int(conf) > 0]
        confidence_promedio = sum(confidences) / len(confidences) if confidences else 0
        
        # Extraer campos específicos
        campos = {
            'nombre': extraer_nombre(texto_completo),
            'fecha_nacimiento': extraer_fecha_nacimiento(texto_completo),
            'direccion': extraer_direccion(texto_completo),
            'estado': extraer_estado(texto_completo),
            'codigo_postal': extraer_codigo_postal(texto_completo),
            'serie_vehiculo': extraer_vin(texto_completo),
            'estado_titulo': extraer_estado(texto_completo),
            'sexo': extraer_sexo(texto_completo),
            'tipo_documento': detectar_tipo_documento(texto_completo),
            'ocr_texto': texto_completo,
            'confidence_promedio': round(confidence_promedio, 2),
            'notas': ''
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
             fecha_procesamiento, nombre_archivo, ocr_texto, confidence_promedio, notas)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            campos['nombre'], campos['fecha_nacimiento'], campos['direccion'],
            campos['estado'], campos['codigo_postal'], campos['serie_vehiculo'],
            campos['estado_titulo'], campos['sexo'], campos['edad'],
            campos['tipo_documento'], campos['fecha_procesamiento'],
            campos['nombre_archivo'], campos['ocr_texto'],
            campos['confidence_promedio'], campos['notas']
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
            notas=?
        WHERE id=?
    ''', (
        data.get('nombre'), data.get('fecha_nacimiento'), data.get('direccion'),
        data.get('estado'), data.get('codigo_postal'), data.get('serie_vehiculo'),
        data.get('estado_titulo'), data.get('sexo'), data.get('edad'),
        data.get('tipo_documento'), data.get('notas'), id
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
    
    # Generar contenido TXT
    contenido = f"""
=== REGISTRO OCR VEHICULAR ===
ID: {registro[0]}
Nombre: {registro[1] or 'N/A'}
Fecha de Nacimiento: {registro[2] or 'N/A'}
Dirección: {registro[3] or 'N/A'}
Estado: {registro[4] or 'N/A'}
Código Postal: {registro[5] or 'N/A'}
Serie Vehículo (VIN): {registro[6] or 'N/A'}
Estado del Título: {registro[7] or 'N/A'}
Sexo: {registro[8] or 'N/A'}
Edad: {registro[9] or 'N/A'}
Tipo de Documento: {registro[10] or 'N/A'}
Fecha de Procesamiento: {registro[11]}
Archivo: {registro[12]}
Confianza Promedio: {registro[14]}%
Notas: {registro[15] or 'Ninguna'}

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
    
    # Crear DataFrame con los datos
    columnas = [
        'ID', 'Nombre', 'Fecha_Nacimiento', 'Direccion', 'Estado', 
        'Codigo_Postal', 'Serie_Vehiculo', 'Estado_Titulo', 'Sexo', 
        'Edad', 'Tipo_Documento', 'Fecha_Procesamiento', 'Nombre_Archivo', 
        'OCR_Texto', 'Confidence_Promedio', 'Notas'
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
    
    # Convertir a diccionario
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
        'notas': registro[15]
    }
    
    return jsonify(campos)

if __name__ == '__main__':
    # Ejecutar Flask en modo debug en puerto 5000
    app.run(host='0.0.0.0', port=5000, debug=True)
