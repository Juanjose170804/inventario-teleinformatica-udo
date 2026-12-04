from flask import Flask, render_template, request, redirect, url_for, flash, send_file, session
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
from datetime import datetime
from fpdf import FPDF
import io
import os

app = Flask(__name__)
app.config['SECRET_KEY'] = 'clave_secreta_teleinformatica_udo'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///inventario.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)

# --- MODELOS DE BASE DE DATOS ---

class Usuario(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    nombre = db.Column(db.String(100), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    fecha_creacion = db.Column(db.DateTime, default=datetime.now)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

class Equipo(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    codigo_bien = db.Column(db.String(50), unique=True, nullable=False)
    serial = db.Column(db.String(100), unique=True, nullable=False)
    tipo = db.Column(db.String(50), nullable=False)
    marca = db.Column(db.String(50), nullable=False)
    modelo = db.Column(db.String(50), nullable=False)
    especificaciones = db.Column(db.Text)
    estado = db.Column(db.String(30), default='Operativo')
    ubicacion_actual = db.Column(db.String(100), default='Deposito Teleinformatica')
    fecha_registro = db.Column(db.DateTime, default=datetime.now)

    movimientos = db.relationship('Movimiento', backref='equipo', lazy=True)

class Movimiento(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    equipo_id = db.Column(db.Integer, db.ForeignKey('equipo.id'), nullable=False)
    tipo_movimiento = db.Column(db.String(20), nullable=False)
    origen_destino = db.Column(db.String(100), nullable=False)
    responsable_entrega = db.Column(db.String(100), nullable=False)
    responsable_recibe = db.Column(db.String(100), nullable=False)
    motivo = db.Column(db.Text, nullable=False)
    fecha_movimiento = db.Column(db.DateTime, default=datetime.now)

# --- DECORADOR PARA PROTEGER RUTAS ---

def login_requerido(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'usuario_id' not in session:
            flash('Debe iniciar sesion para acceder al sistema.', 'warning')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

# --- AUXILIARES PARA REPORTE PDF INSTITUCIONAL ---

def _limpiar_texto_pdf(valor):
    texto = '' if valor is None else str(valor).strip()
    return texto.encode('latin-1', 'replace').decode('latin-1')

class ReporteInstitucionalPDF(FPDF):
    def __init__(self, titulo_reporte, subtitulo_reporte):
        super().__init__(orientation='L', unit='mm', format='A4')
        self.titulo_reporte = titulo_reporte
        self.subtitulo_reporte = subtitulo_reporte
        self.columnas_actuales = []
        self.set_margins(left=15, top=12, right=15)
        self.set_auto_page_break(auto=True, margin=22)

    def header(self):
        logo_path = os.path.join(app.root_path, 'static', 'logo_udo.png')
        if os.path.exists(logo_path):
            try:
                self.image(logo_path, x=15, y=10, w=16)
            except Exception:
                pass

        self.set_y(11)
        self.set_font('Helvetica', 'B', 13)
        self.cell(0, 6, _limpiar_texto_pdf('UNIVERSIDAD DE ORIENTE - NUCLEO DE MONAGAS'), ln=True, align='C')

        self.set_font('Helvetica', 'B', 10)
        self.cell(0, 5, _limpiar_texto_pdf('DELEGACION DE TELEINFORMATICA | MATURIN, ESTADO MONAGAS'), ln=True, align='C')

        self.set_font('Helvetica', 'B', 11)
        self.cell(0, 6, _limpiar_texto_pdf(self.titulo_reporte), ln=True, align='C')

        self.set_font('Helvetica', '', 9)
        self.cell(0, 5, _limpiar_texto_pdf(self.subtitulo_reporte), ln=True, align='C')

        self.ln(2)
        self.set_draw_color(13, 110, 253)
        self.set_line_width(0.5)
        self.line(15, self.get_y(), 282, self.get_y())
        self.set_line_width(0.2)
        self.set_draw_color(0, 0, 0)
        self.ln(4)

    def footer(self):
        self.set_y(-18)
        self.set_font('Helvetica', 'I', 8)
        self.set_text_color(80, 80, 80)
        self.cell(0, 4, _limpiar_texto_pdf('Atentamente, Delegacion de Teleinformatica - Universidad de Oriente, Nucleo de Monagas.'), ln=True, align='C')
        self.cell(0, 4, _limpiar_texto_pdf(f'Pagina {self.page_no()}/{{nb}}'), ln=True, align='C')
        self.set_text_color(0, 0, 0)

def _dibujar_cabecera_tabla(pdf, headers):
    pdf.set_fill_color(13, 110, 253)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font('Helvetica', 'B', 8.5)
    for title, width in headers:
        pdf.cell(width, 8, _limpiar_texto_pdf(title), border=1, align='C', fill=True)
    pdf.ln()
    pdf.set_text_color(0, 0, 0)
    pdf.set_font('Helvetica', '', 8)

def _dibujar_fila_ajustada(pdf, celdas, line_h=4.8, min_h=7):
    preparadas = []
    max_lineas = 1

    for texto, width, align in celdas:
        limpio = _limpiar_texto_pdf(texto)
        ancho_util = max(width - 2.4, 4)
        lineas = pdf.multi_cell(ancho_util, line_h, limpio, dry_run=True, output='LINES')
        if not lineas:
            lineas = ['']
        if len(lineas) > max_lineas:
            max_lineas = len(lineas)
        preparadas.append((limpio, width, align))

    altura_fila = max(min_h, max_lineas * line_h + 2.2)

    if pdf.get_y() + altura_fila > pdf.page_break_trigger:
        pdf.add_page()
        if pdf.columnas_actuales:
            _dibujar_cabecera_tabla(pdf, pdf.columnas_actuales)

    x_inicio = pdf.get_x()
    y_inicio = pdf.get_y()

    for limpio, width, align in preparadas:
        pdf.rect(x_inicio, y_inicio, width, altura_fila)
        pdf.set_xy(x_inicio + 1.2, y_inicio + 1.1)
        pdf.multi_cell(width - 2.4, line_h, limpio, border=0, align=align)
        x_inicio += width

    pdf.set_xy(15, y_inicio + altura_fila)

# --- RUTAS DE AUTENTICACION ---

@app.route('/login', methods=['GET', 'POST'])
def login():
    if 'usuario_id' in session:
        return redirect(url_for('index'))

    if request.method == 'POST':
        username = request.form['username'].strip()
        password = request.form['password']

        usuario = Usuario.query.filter_by(username=username).first()
        if usuario and usuario.check_password(password):
            session['usuario_id'] = usuario.id
            session['usuario_nombre'] = usuario.nombre
            session['usuario_username'] = usuario.username
            flash(f'Bienvenido, {usuario.nombre}.', 'success')
            return redirect(url_for('index'))
        else:
            flash('Usuario o contrasena incorrectos.', 'danger')

    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    flash('Sesion cerrada correctamente.', 'info')
    return redirect(url_for('login'))

@app.route('/cambiar-password', methods=['GET', 'POST'])
@login_requerido
def cambiar_password():
    if request.method == 'POST':
        password_actual = request.form['password_actual']
        password_nueva = request.form['password_nueva']
        password_confirmar = request.form['password_confirmar']

        usuario = Usuario.query.get(session['usuario_id'])

        if not usuario or not usuario.check_password(password_actual):
            flash('La contrasena actual es incorrecta.', 'danger')
            return redirect(url_for('cambiar_password'))

        if len(password_nueva) < 6:
            flash('La nueva contrasena debe tener al menos 6 caracteres.', 'warning')
            return redirect(url_for('cambiar_password'))

        if password_nueva != password_confirmar:
            flash('La nueva contrasena y su confirmacion no coinciden.', 'danger')
            return redirect(url_for('cambiar_password'))

        usuario.set_password(password_nueva)
        db.session.commit()
        flash('Contrasena actualizada correctamente.', 'success')
        return redirect(url_for('index'))

    return render_template('cambiar_password.html')

# --- RUTAS DEL SISTEMA ---

@app.route('/')
@login_requerido
def index():
    equipos = Equipo.query.order_by(Equipo.fecha_registro.desc()).all()
    total = len(equipos)
    operativos = sum(1 for e in equipos if e.estado == 'Operativo')
    reparacion = sum(1 for e in equipos if e.estado == 'En Reparacion')
    return render_template(
        'index.html',
        equipos=equipos,
        total=total,
        operativos=operativos,
        reparacion=reparacion
    )

@app.route('/equipo/nuevo', methods=['GET', 'POST'])
@login_requerido
def registrar_equipo():
    if request.method == 'POST':
        nuevo = Equipo(
            codigo_bien=request.form['codigo_bien'].strip(),
            serial=request.form['serial'].strip(),
            tipo=request.form['tipo'],
            marca=request.form['marca'].strip(),
            modelo=request.form['modelo'].strip(),
            especificaciones=request.form['especificaciones'].strip(),
            estado=request.form['estado'],
            ubicacion_actual=request.form['ubicacion_actual'].strip()
        )
        try:
            db.session.add(nuevo)
            db.session.commit()
            flash('Activo informatico registrado correctamente.', 'success')
            return redirect(url_for('index'))
        except Exception as e:
            db.session.rollback()
            flash(f'Error: El codigo de bien o serial ya existe. ({e})', 'danger')

    return render_template('registrar_equipo.html')

@app.route('/movimientos', methods=['GET', 'POST'])
@login_requerido
def movimientos():
    if request.method == 'POST':
        equipo_id = request.form['equipo_id']
        tipo_mov = request.form['tipo_movimiento']
        origen_destino = request.form['origen_destino'].strip()

        nuevo_mov = Movimiento(
            equipo_id=equipo_id,
            tipo_movimiento=tipo_mov,
            origen_destino=origen_destino,
            responsable_entrega=request.form['responsable_entrega'].strip(),
            responsable_recibe=request.form['responsable_recibe'].strip(),
            motivo=request.form['motivo'].strip()
        )

        equipo = Equipo.query.get(equipo_id)
        if tipo_mov == 'SALIDA':
            equipo.ubicacion_actual = origen_destino
        else:
            equipo.ubicacion_actual = 'Delegacion de Teleinformatica'

        db.session.add(nuevo_mov)
        db.session.commit()
        flash(f'Movimiento de {tipo_mov} registrado y ubicacion actualizada.', 'success')
        return redirect(url_for('movimientos'))

    equipos = Equipo.query.all()
    historial = Movimiento.query.order_by(Movimiento.fecha_movimiento.desc()).all()
    return render_template('movimientos.html', equipos=equipos, historial=historial)

@app.route('/inventario/pdf')
@login_requerido
def descargar_inventario_pdf():
    equipos = Equipo.query.order_by(Equipo.fecha_registro.desc()).all()

    total_equipos = len(equipos)
    operativos = 0
    en_reparacion = 0
    danados = 0
    otros_estados = 0

    for eq in equipos:
        estado_txt = (eq.estado or '').strip().lower()
        if estado_txt == 'operativo':
            operativos += 1
        elif 'reparacion' in estado_txt or 'revision' in estado_txt:
            en_reparacion += 1
        elif 'dana' in estado_txt or 'daña' in estado_txt:
            danados += 1
        else:
            otros_estados += 1

    fecha_actual = datetime.now().strftime('%d/%m/%Y %H:%M')
    subtitulo = f"Reporte de Inventario General de Activos | Emision: {fecha_actual}"
    pdf = ReporteInstitucionalPDF('REPORTE GENERAL DE INVENTARIO INFORMATICO', subtitulo)
    pdf.alias_nb_pages()
    pdf.add_page()

    # Resumen de totales y estados (total ancho util: 267 mm)
    pdf.set_fill_color(238, 243, 250)
    pdf.set_font('Helvetica', 'B', 8.5)
    resumen = [
        (f"TOTAL ACTIVOS: {total_equipos}", 53),
        (f"OPERATIVOS: {operativos}", 53),
        (f"EN REPARACION: {en_reparacion}", 54),
        (f"ELEMENTOS DANADOS: {danados}", 54),
        (f"OTROS: {otros_estados}", 53),
    ]
    for texto, w in resumen:
        pdf.cell(w, 7, _limpiar_texto_pdf(texto), border=1, align='C', fill=True)
    pdf.ln(9)

    headers = [
        ('Cod. Bien', 32),
        ('Serial', 42),
        ('Tipo', 28),
        ('Marca / Modelo', 54),
        ('Ubicacion Actual', 67),
        ('Estado', 34),
        ('Registro', 34),
    ]
    pdf.columnas_actuales = headers
    _dibujar_cabecera_tabla(pdf, headers)

    for eq in equipos:
        marca_modelo = f"{eq.marca or ''} {eq.modelo or ''}".strip()
        fecha_reg = eq.fecha_registro.strftime('%d/%m/%Y') if eq.fecha_registro else '-'
        fila = [
            (eq.codigo_bien, 32, 'L'),
            (eq.serial, 42, 'L'),
            (eq.tipo, 28, 'L'),
            (marca_modelo, 54, 'L'),
            (eq.ubicacion_actual, 67, 'L'),
            (eq.estado, 34, 'C'),
            (fecha_reg, 34, 'C'),
        ]
        _dibujar_fila_ajustada(pdf, fila)

    if not equipos:
        _dibujar_fila_ajustada(pdf, [('No hay activos informaticos registrados.', 267, 'C')])

    pdf.ln(6)
    pdf.set_font('Helvetica', '', 8.5)
    pdf.cell(133.5, 6, _limpiar_texto_pdf('Elaborado por: _______________________________'), align='C')
    pdf.cell(133.5, 6, _limpiar_texto_pdf('Conformado por: ______________________________'), ln=True, align='C')

    buffer = io.BytesIO()
    pdf_bytes = pdf.output()
    buffer.write(pdf_bytes)
    buffer.seek(0)

    nombre_archivo = f"inventario_udo_{datetime.now().strftime('%Y%m%d_%H%M')}.pdf"
    return send_file(buffer, as_attachment=True, download_name=nombre_archivo, mimetype='application/pdf')

@app.route('/movimientos/pdf')
@login_requerido
def descargar_movimientos_pdf():
    historial = Movimiento.query.order_by(Movimiento.fecha_movimiento.desc()).all()

    total_movs = len(historial)
    entradas = 0
    salidas = 0
    for mov in historial:
        tipo_txt = (mov.tipo_movimiento or '').strip().upper()
        if tipo_txt == 'ENTRADA':
            entradas += 1
        elif tipo_txt == 'SALIDA':
            salidas += 1

    fecha_actual = datetime.now().strftime('%d/%m/%Y %H:%M')
    subtitulo = f"Control de Entradas y Salidas de Equipos | Emision: {fecha_actual}"
    pdf = ReporteInstitucionalPDF('REPORTE DE MOVIMIENTOS DE INVENTARIO', subtitulo)
    pdf.alias_nb_pages()
    pdf.add_page()

    # Resumen de movimientos (total ancho util: 267 mm)
    pdf.set_fill_color(238, 243, 250)
    pdf.set_font('Helvetica', 'B', 8.5)
    pdf.cell(89, 7, _limpiar_texto_pdf(f"TOTAL MOVIMIENTOS: {total_movs}"), border=1, align='C', fill=True)
    pdf.cell(89, 7, _limpiar_texto_pdf(f"ENTRADAS: {entradas}"), border=1, align='C', fill=True)
    pdf.cell(89, 7, _limpiar_texto_pdf(f"SALIDAS: {salidas}"), border=1, align='C', fill=True)
    pdf.ln(9)

    headers = [
        ('Fecha / Hora', 30),
        ('Tipo', 20),
        ('Cod. Bien', 28),
        ('Equipo', 42),
        ('Origen / Destino', 45),
        ('Entrega / Recibe', 52),
        ('Motivo', 50),
    ]
    pdf.columnas_actuales = headers
    _dibujar_cabecera_tabla(pdf, headers)

    for mov in historial:
        fecha_str = mov.fecha_movimiento.strftime('%d/%m/%Y %H:%M') if mov.fecha_movimiento else '-'
        cod_bien = mov.equipo.codigo_bien if mov.equipo else 'N/A'
        if mov.equipo:
            equipo_str = f"{mov.equipo.tipo} {mov.equipo.marca} {mov.equipo.modelo}".strip()
        else:
            equipo_str = 'N/A'
        responsables = f"E: {mov.responsable_entrega} | R: {mov.responsable_recibe}"

        fila = [
            (fecha_str, 30, 'C'),
            (mov.tipo_movimiento, 20, 'C'),
            (cod_bien, 28, 'L'),
            (equipo_str, 42, 'L'),
            (mov.origen_destino, 45, 'L'),
            (responsables, 52, 'L'),
            (mov.motivo, 50, 'L'),
        ]
        _dibujar_fila_ajustada(pdf, fila)

    if not historial:
        _dibujar_fila_ajustada(pdf, [('No hay movimientos registrados.', 267, 'C')])

    pdf.ln(6)
    pdf.set_font('Helvetica', '', 8.5)
    pdf.cell(133.5, 6, _limpiar_texto_pdf('Responsable de Entrega: ________________________'), align='C')
    pdf.cell(133.5, 6, _limpiar_texto_pdf('Responsable de Recepcion: ______________________'), ln=True, align='C')

    buffer = io.BytesIO()
    pdf_bytes = pdf.output()
    buffer.write(pdf_bytes)
    buffer.seek(0)

    nombre_archivo = f"entradas_salidas_udo_{datetime.now().strftime('%Y%m%d_%H%M')}.pdf"
    return send_file(buffer, as_attachment=True, download_name=nombre_archivo, mimetype='application/pdf')

def inicializar_bd():
    db.create_all()
    if not Usuario.query.filter_by(username='admin').first():
        admin = Usuario(
            username='admin',
            nombre='Administrador Teleinformatica'
        )
        admin.set_password('udo2026')
        db.session.add(admin)
        db.session.commit()

if __name__ == '__main__':
    with app.app_context():
        inicializar_bd()
    app.run(debug=True, host='0.0.0.0', port=5000)