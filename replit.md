# OCR Vehicular Avanzado

## Descripción General
Aplicación web avanzada para extracción automática de datos de documentos vehiculares e identificaciones usando OCR (Reconocimiento Óptico de Caracteres). Desarrollada con Flask, pytesseract y SQLite.

## Funcionalidades Principales

### ✅ Características Implementadas
1. **Carga de Imágenes**: Sube documentos en formato JPG/PNG (manifiestos, títulos vehiculares, identificaciones)
2. **Procesamiento OCR**: Extracción de texto bilingüe (español e inglés) usando Tesseract
3. **Extracción Automática de Campos**:
   - Nombre completo
   - Fecha de nacimiento (con conversión a formato YYYY-MM-DD)
   - Edad (calculada automáticamente)
   - Sexo (M/F)
   - Dirección completa
   - Estado (validación contra estados de México)
   - Código postal (5 dígitos)
   - VIN / Serie del vehículo (17 caracteres)
   - Estado del título vehicular
   - Tipo de documento (Manifiesto, Título, Identificación)
   
4. **Base de Datos SQLite**: Almacenamiento persistente de todos los registros procesados
5. **Interfaz Web Interactiva**:
   - Formulario de carga con validación
   - Tabla editable para modificar datos extraídos
   - Visualización del texto OCR completo
   - Indicador de confianza del OCR
   
6. **Gestión de Registros**:
   - Edición de datos extraídos
   - Eliminación de registros
   - Historial de últimos 10 documentos procesados
   
7. **Exportación de Datos**:
   - Descarga en formato TXT (texto plano formateado)
   - Descarga en formato CSV (compatible con Excel)
   
8. **Métricas de Calidad**: Confianza promedio del OCR con alertas automáticas

## Estructura del Proyecto

```
.
├── main.py                    # Aplicación Flask principal
├── templates/
│   └── index.html            # Interfaz web
├── static/
│   └── style.css             # Estilos CSS
├── uploads/                   # Imágenes subidas (auto-creado)
├── resultados/               # Archivos TXT/CSV (auto-creado)
├── registro_vehicular.db     # Base de datos SQLite (auto-creado)
├── pyproject.toml            # Dependencias Python
├── uv.lock                   # Lock file de dependencias
└── replit.md                 # Este archivo
```

## Stack Tecnológico

### Backend
- **Flask**: Framework web Python
- **pytesseract**: Motor OCR para extracción de texto
- **OpenCV (cv2)**: Preprocesamiento de imágenes
- **Pillow (PIL)**: Manipulación de imágenes
- **SQLite**: Base de datos embebida
- **pandas**: Generación de archivos CSV
- **python-dateutil**: Procesamiento de fechas

### Frontend
- **HTML5/CSS3**: Interfaz responsive
- **JavaScript (Vanilla)**: Interactividad sin frameworks
- **Fetch API**: Comunicación asíncrona con el backend

### Sistema
- **Tesseract OCR**: Motor de reconocimiento de texto con soporte para español e inglés

## Patrones de Extracción

### Expresiones Regulares Implementadas
- **Fecha de nacimiento**: `\b(0?[1-9]|[12]\d|3[01])[-\/ ](0?[1-9]|1[0-2])[-\/ ](19|20)\d{2}\b`
- **Código Postal**: `\b\d{5}\b`
- **VIN**: `\b[A-HJ-NPR-Z0-9]{17}\b`
- **Sexo**: Búsqueda de "M", "F", "Masculino", "Femenino"

### Heurísticas de Contexto
- Nombre: Búsqueda cerca de "Nombre", "Titular", "Propietario"
- Dirección: Búsqueda cerca de "Calle", "Av.", "Col.", "Domicilio"
- Estados: Validación contra lista completa de estados mexicanos

## Base de Datos

### Tabla: `documentos`
```sql
id                   INTEGER PRIMARY KEY AUTOINCREMENT
nombre               TEXT
fecha_nacimiento     TEXT (YYYY-MM-DD)
direccion            TEXT
estado               TEXT
codigo_postal        TEXT (5 dígitos)
serie_vehiculo       TEXT (VIN 17 chars)
estado_titulo        TEXT
sexo                 TEXT (M/F)
edad                 INTEGER (calculado)
tipo_documento       TEXT
fecha_procesamiento  TEXT (timestamp)
nombre_archivo       TEXT
ocr_texto            TEXT (completo)
confidence_promedio  REAL (0-100%)
notas                TEXT
```

## API Endpoints

### Rutas Principales
- `GET /` - Página principal con formulario y historial
- `POST /upload` - Procesa imagen y ejecuta OCR
- `POST /update/<id>` - Actualiza registro existente
- `POST /delete/<id>` - Elimina registro
- `GET /download/txt/<id>` - Descarga TXT
- `GET /download/csv/<id>` - Descarga CSV
- `GET /get_record/<id>` - Obtiene registro en JSON

## Uso de la Aplicación

1. **Subir Documento**:
   - Clic en "Seleccionar imagen"
   - Elegir archivo JPG/PNG
   - Clic en "Procesar OCR"

2. **Revisar Datos Extraídos**:
   - Los campos se llenan automáticamente
   - Editar manualmente si es necesario
   - Revisar texto OCR completo

3. **Guardar Cambios**:
   - Modificar campos según sea necesario
   - Clic en "Guardar Cambios"

4. **Descargar Resultados**:
   - TXT: Formato legible para humanos
   - CSV: Para análisis en Excel/Sheets

5. **Gestionar Historial**:
   - Ver últimos registros en tabla
   - Clic en "Editar" para cargar registro
   - Eliminar registros no deseados

## Características de Seguridad

- Validación de tipos de archivo (solo JPG/PNG)
- Límite de tamaño de archivo: 16MB
- Nombres de archivo sanitizados con `secure_filename`
- Secret key para sesiones Flask
- Campos de solo lectura en la interfaz

## Configuración

### Variables de Entorno
- `SESSION_SECRET`: Clave secreta para sesiones Flask (configurada en Replit)

### Puerto
- La aplicación se ejecuta en `0.0.0.0:5000`

## Rendimiento

- **Preprocesamiento de Imagen**: Conversión a escala de grises y binarización OTSU
- **OCR Bilingüe**: Soporte para español e inglés (`lang='spa+eng'`)
- **Cálculo de Confianza**: Promedio de valores de confianza por palabra
- **Alertas Automáticas**: Notas cuando la confianza es < 60%

## Mejoras Futuras (No Implementadas)

- [ ] Procesamiento por lotes de múltiples imágenes
- [ ] Sistema de autenticación de usuarios
- [ ] Mejora de preprocesamiento de imágenes (rotación, ajuste de contraste)
- [ ] API REST completa con endpoints JSON
- [ ] Visualización de confianza por campo
- [ ] Exportación a Excel (XLSX)
- [ ] Historial paginado (más de 10 registros)

## Desarrollo

### Ejecutar en Modo Debug
```bash
python main.py
```

### Estructura de Desarrollo
- Flask en modo debug para recarga automática
- Debugger PIN: Disponible en consola para debugging remoto

## Notas Técnicas

- Comentarios en español según especificación
- Código listo para ejecutar en Replit
- SQLite como base de datos persistente
- Sin necesidad de configuración adicional
- Carpetas creadas automáticamente al arrancar

## Fecha de Creación
Noviembre 1, 2025

## Estado del Proyecto
✅ MVP Completo y Funcional
