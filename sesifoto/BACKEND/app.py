import base64
import hashlib
import hmac
import logging
import math
import os
import re
import smtplib
import uuid
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from functools import wraps

import click
import jwt
import requests
from dotenv import load_dotenv
from flask import Flask, current_app, jsonify, request, send_from_directory
from flask_bcrypt import Bcrypt
from flask_cors import CORS
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_migrate import Migrate
from sqlalchemy import case, func, inspect, or_, text, update

from cloudinary_helper import (
    hapus_dari_cloudinary,
    init_cloudinary,
    upload_ke_cloudinary,
    validasi_file_gambar,
)
from models import Jasa, Pesanan, UploadedFile, User, db

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("sesifoto")

bcrypt = Bcrypt()
migrate = Migrate()
limiter = Limiter(
    key_func=get_remote_address,
    default_limits=["200 per hour"],
    storage_uri="memory://"
)

PUBLIC_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_/\-.]+$")

# Harga per foto (IDR) berdasarkan slug jasa dan prefix gaya dari frontend
HARGA_GAYA_MAP = {
    "id": {
        "id photo": 5000,
        "linkedin & cv": 7000,
    },
    "wedding": {
        "color & light": 15000,
        "skin retouch": 20000,
        "full edit": 25000,
    },
    "product": {
        "white background": 15000,
        "lifestyle background": 20000,
        "color & detail fix": 10000,
    },
    "restore": {
        "fade & color fix": 20000,
        "scratch removal": 25000,
        "colorize black & white": 25000,
    },
}

ADDON_PRICES = {
    "outfit": {"nama": "Change outfit", "harga": 5000},
    "hair": {"nama": "Fix hair", "harga": 3000},
    "makeup": {"nama": "Add makeup", "harga": 5000},
    "wclean": {"nama": "Remove distractions", "harga": 5000},
    "wcloth": {"nama": "Smooth clothing", "harga": 3000},
    "wbw": {"nama": "Black & white copy", "harga": 2000},
    "pshadow": {"nama": "Shadow or reflection", "harga": 3000},
    "pclean": {"nama": "Clean up product", "harga": 3000},
    "pcolor": {"nama": "Match real color", "harga": 3000},
    "rtorn": {"nama": "Rebuild missing parts", "harga": 5000},
    "rup": {"nama": "Sharpen for print", "harga": 5000},
    "rcrop": {"nama": "Straighten & crop", "harga": 2000},
}

SERVICE_ADDONS = {
    "id": {"outfit", "hair", "makeup"},
    "wedding": {"wclean", "wcloth", "wbw"},
    "product": {"pshadow", "pclean", "pcolor"},
    "restore": {"rtorn", "rup", "rcrop"},
}


def _hitung_harga_satuan(slug_jasa, gaya, default_harga):
    if not gaya:
        return default_harga
    gaya_norm = gaya.strip().lower()
    mapping = HARGA_GAYA_MAP.get(slug_jasa, {})
    for prefix, harga in mapping.items():
        if gaya_norm.startswith(prefix):
            return harga
    return default_harga


def _pastikan_skema_db():
    """Sinkronkan perubahan skema kolom secara idempoten saat startup."""
    try:
        if db.engine.dialect.name == "postgresql":
            insp = inspect(db.engine)
            if "pesanan" in insp.get_table_names():
                cols = {c["name"]: c for c in insp.get_columns("pesanan")}
                gaya_col = cols.get("gaya")
                length = getattr(gaya_col["type"], "length", None) if gaya_col else None
                if length is not None and length < 255:
                    db.session.execute(
                        text("ALTER TABLE pesanan ALTER COLUMN gaya TYPE VARCHAR(255)")
                    )
                    db.session.commit()
    except Exception as exc:
        db.session.rollback()
        logger.warning("Gagal menyinkronkan skema kolom pesanan.gaya: %s", exc)


def isi_jasa_awal():
    daftar_jasa = [
        Jasa(
            slug="id",
            nama="ID & Professional Photos",
            deskripsi="Pas foto resmi (3:4, 1:1) dan foto profil profesional LinkedIn & CV.",
            harga=5000,
            estimasi_hari=1
        ),
        Jasa(
            slug="wedding",
            nama="Wedding Photos",
            deskripsi="Penyesuaian warna & cahaya, skin retouch natural, atau full edit untuk momen spesial.",
            harga=15000,
            estimasi_hari=2
        ),
        Jasa(
            slug="product",
            nama="Product Photos",
            deskripsi="Background putih bersih untuk marketplace, background lifestyle, atau perbaikan warna & detail.",
            harga=10000,
            estimasi_hari=2
        ),
        Jasa(
            slug="restore",
            nama="Photo Restoration",
            deskripsi="Perbaikan foto lama, goresan, noda, pemulihan warna, dan pewarnaan foto hitam putih.",
            harga=20000,
            estimasi_hari=2
        ),
    ]
    old_defaults = {"wedding": 20000, "product": 15000, "restore": 25000}
    diubah = False
    for item in daftar_jasa:
        existing = Jasa.query.filter_by(slug=item.slug).first()
        if not existing:
            db.session.add(item)
            diubah = True
        elif existing.harga == old_defaults.get(item.slug):
            existing.harga = item.harga
            diubah = True
    if diubah:
        db.session.commit()


def create_app(test_config=None):
    app = Flask(__name__)

    if test_config is None:
        load_dotenv(override=True)
        database_url = os.getenv("DATABASE_URL")
        jwt_secret = os.getenv("JWT_SECRET_KEY")
        midtrans_server_key = os.getenv("MIDTRANS_SERVER_KEY", "").strip()
        midtrans_signature_key = os.getenv(
            "MIDTRANS_SIGNATURE_KEY", midtrans_server_key
        ).strip()

        if not database_url or not jwt_secret or not midtrans_server_key:
            raise RuntimeError(
                "FATAL: DATABASE_URL, JWT_SECRET_KEY, dan MIDTRANS_SERVER_KEY wajib diisi di file .env!"
            )

        database_url = database_url.strip()
        if database_url.startswith("postgres://"):
            database_url = database_url.replace("postgres://", "postgresql://", 1)

        init_cloudinary()

        is_prod = os.getenv("MIDTRANS_IS_PRODUCTION", "false").lower() == "true"
        cors_raw = os.getenv("CORS_ORIGINS", "*")
        cors_origins = [o.strip() for o in cors_raw.split(",") if o.strip()]
        if not cors_origins or "*" in cors_origins:
            cors_origins = "*"

        engine_options = {"pool_pre_ping": True, "pool_recycle": 300} if not database_url.startswith("sqlite") else {}

        app.config.update(
            SQLALCHEMY_DATABASE_URI=database_url,
            SQLALCHEMY_TRACK_MODIFICATIONS=False,
            SQLALCHEMY_ENGINE_OPTIONS=engine_options,
            MAX_CONTENT_LENGTH=55 * 1024 * 1024,
            JWT_SECRET_KEY=jwt_secret,
            MIDTRANS_SERVER_KEY=midtrans_server_key,
            MIDTRANS_SIGNATURE_KEY=midtrans_signature_key,
            MIDTRANS_IS_PRODUCTION=is_prod,
            CORS_ORIGINS=cors_origins,
            RATELIMIT_ENABLED=os.getenv("RATELIMIT_ENABLED", "true").lower() == "true",
            DEBUG=os.getenv("FLASK_DEBUG", "false").lower() == "true",
        )
    else:
        app.config.update(
            SQLALCHEMY_TRACK_MODIFICATIONS=False,
            MAX_CONTENT_LENGTH=55 * 1024 * 1024,
            CORS_ORIGINS=["http://127.0.0.1:5500", "http://localhost:5500", "http://127.0.0.1:5000", "http://localhost:5000"],
            RATELIMIT_ENABLED=False,
            MIDTRANS_IS_PRODUCTION=False,
        )
        app.config.update(test_config)

    is_prod = app.config.get("MIDTRANS_IS_PRODUCTION", False)
    app.config["MIDTRANS_SNAP_URL"] = (
        "https://app.midtrans.com/snap/v1/transactions"
        if is_prod
        else "https://app.sandbox.midtrans.com/snap/v1/transactions"
    )
    app.config["MIDTRANS_API_URL"] = (
        "https://api.midtrans.com/v2"
        if is_prod
        else "https://api.sandbox.midtrans.com/v2"
    )
    app.config["MIDTRANS_CORE_URL"] = (
        "https://api.midtrans.com/v2/charge"
        if is_prod
        else "https://api.sandbox.midtrans.com/v2/charge"
    )

    CORS(
        app,
        resources={
            r"/api/*": {
                "origins": app.config["CORS_ORIGINS"],
                "methods": ["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
                "allow_headers": ["Content-Type", "Authorization"]
            }
        }
    )

    db.init_app(app)
    bcrypt.init_app(app)
    migrate.init_app(app, db)
    limiter.init_app(app)

    if app.config.get("AUTO_CREATE_DB", test_config is None):
        with app.app_context():
            db.create_all()
            _pastikan_skema_db()
            isi_jasa_awal()

    _register_error_handlers(app)
    _register_routes(app)
    _register_cli(app)

    return app


# ======= HELPER AUTH, VALIDASI, MIDTRANS, PAGINASI ======= #

def _buat_token(user_id, purpose="auth", hours=24):
    payload = {
        "sub": str(user_id),
        "purpose": purpose,
        "iat": datetime.now(timezone.utc),
        "exp": datetime.now(timezone.utc) + timedelta(hours=hours)
    }
    return jwt.encode(payload, current_app.config["JWT_SECRET_KEY"], algorithm="HS256")


def _validasi_public_id_aman(public_id, prefix_sah):
    if not public_id or not public_id.startswith(prefix_sah):
        return False
    if ".." in public_id or "\\" in public_id:
        return False
    return bool(PUBLIC_ID_PATTERN.match(public_id))


def _kirim_email_reset(email_tujuan, reset_token):
    smtp_host = os.getenv("SMTP_HOST", "").strip()
    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    smtp_user = os.getenv("SMTP_USER", "").strip()
    smtp_pass = os.getenv("SMTP_PASSWORD", "").strip()
    smtp_from = os.getenv("SMTP_FROM", smtp_user).strip()

    if not smtp_host or not smtp_user or not smtp_pass:
        logger.info("SMTP tidak dikonfigurasi. Token reset untuk %s: %s", email_tujuan, reset_token)
        return False

    msg = EmailMessage()
    msg["Subject"] = "Reset Password Akun SESIFOTO"
    msg["From"] = smtp_from
    msg["To"] = email_tujuan
    msg.set_content(
        f"Gunakan token berikut untuk mereset password Anda (berlaku 15 menit):\n\n{reset_token}"
    )

    try:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as server:
            server.starttls()
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)
        return True
    except Exception:
        logger.exception("Gagal mengirim email reset password ke %s", email_tujuan)
        return False


def _midtrans_auth_header():
    server_key = current_app.config["MIDTRANS_SERVER_KEY"]
    auth_b64 = base64.b64encode(f"{server_key}:".encode("utf-8")).decode("utf-8")
    return f"Basic {auth_b64}"


def _terapkan_status_midtrans(pesanan, status_transaksi, fraud_status):
    lunas = (
        status_transaksi == "settlement"
        or (status_transaksi == "capture" and fraud_status == "accept")
    )

    if lunas:
        stmt = (
            update(Pesanan)
            .where(Pesanan.id == pesanan.id, Pesanan.status_pembayaran != "lunas")
            .values(status_pembayaran="lunas", status_pengerjaan="antrean")
        )
        db.session.execute(stmt)
        db.session.commit()
        db.session.refresh(pesanan)
    elif status_transaksi in ("deny", "cancel", "expire"):
        if pesanan.status_pembayaran == "belum_bayar":
            pesanan.status_pembayaran = (
                "gagal" if status_transaksi in ("deny", "cancel") else "kedaluwarsa"
            )
            pesanan.status_pengerjaan = "dibatalkan"
            db.session.commit()

    return lunas


def _paginasi_query(query):
    try:
        page = max(1, int(request.args.get("page", 1)))
    except ValueError:
        page = 1
    try:
        per_page = min(100, max(1, int(request.args.get("per_page", 10))))
    except ValueError:
        per_page = 10

    pag = query.paginate(page=page, per_page=per_page, error_out=False)
    meta = {
        "page": pag.page,
        "per_page": pag.per_page,
        "total": pag.total,
        "total_pages": pag.pages,
        "has_next": pag.has_next,
        "has_prev": pag.has_prev,
    }
    return pag.items, meta


def _proses_upload_batch(files, user_id, folder=None, tipe="bahan", pesanan_id=None):
    if not files or all(f.filename == "" for f in files):
        return None, ("Tidak ada file foto yang dikirim.", 400)

    if len(files) > 20:
        return None, (
            "Maksimal 20 file per upload. Untuk puluhan foto mentah, silakan gunakan opsi link Google Drive.",
            400
        )

    for file_item in files:
        valid, pesan = validasi_file_gambar(file_item)
        if not valid:
            return None, (pesan, 400)

    hasil_upload = []
    try:
        for file_item in files:
            info_foto = upload_ke_cloudinary(file_item, user_id=user_id, folder=folder)
            hasil_upload.append(info_foto)
    except Exception:
        logger.exception("Gagal mengunggah batch foto ke Cloudinary untuk user_id=%s", user_id)
        for item in hasil_upload:
            hapus_dari_cloudinary(item["public_id"])
        return None, (
            "Gagal mengunggah foto ke server penyimpanan. Silakan coba lagi.",
            502
        )

    for item in hasil_upload:
        db.session.add(
            UploadedFile(
                public_id=item["public_id"],
                secure_url=item["secure_url"],
                user_id=user_id,
                pesanan_id=pesanan_id,
                tipe=tipe
            )
        )
    db.session.commit()

    return hasil_upload, None


def wajib_login(f):
    @wraps(f)
    def pembungkus(*args, **kwargs):
        auth_header = request.headers.get("Authorization", "")

        if not auth_header.startswith("Bearer "):
            return jsonify({
                "status": False,
                "message": "Token autentikasi tidak ditemukan."
            }), 401

        token = auth_header.split(" ", 1)[1].strip()

        try:
            payload = jwt.decode(
                token,
                current_app.config["JWT_SECRET_KEY"],
                algorithms=["HS256"]
            )
            if payload.get("purpose", "auth") != "auth":
                return jsonify({"status": False, "message": "Token tidak valid."}), 401

            user = db.session.get(User, int(payload["sub"]))
            if not user:
                return jsonify({"status": False, "message": "Pengguna tidak ditemukan!"}), 401

        except jwt.ExpiredSignatureError:
            return jsonify({"status": False, "message": "Sesi telah berakhir!"}), 401
        except (jwt.InvalidTokenError, ValueError):
            return jsonify({"status": False, "message": "Token tidak valid."}), 401

        return f(user, *args, **kwargs)
    return pembungkus


def wajib_staff(f):
    @wraps(f)
    @wajib_login
    def pembungkus(user, *args, **kwargs):
        if user.role not in ("admin", "editor"):
            return jsonify({
                "status": False,
                "message": "Akses ditolak! Hanya admin atau editor yang diizinkan."
            }), 403
        return f(user, *args, **kwargs)
    return pembungkus


def wajib_admin(f):
    @wraps(f)
    @wajib_login
    def pembungkus(user, *args, **kwargs):
        if user.role != "admin":
            return jsonify({
                "status": False,
                "message": "Akses ditolak! Hanya admin yang diizinkan."
            }), 403
        return f(user, *args, **kwargs)
    return pembungkus


# ======= ERROR HANDLER GLOBAL ======= #

def _register_error_handlers(app):
    @app.errorhandler(404)
    def tidak_ditemukan(e):
        return jsonify({"status": False, "message": "Endpoint tidak ditemukan."}), 404

    @app.errorhandler(405)
    def metode_salah(e):
        return jsonify({"status": False, "message": "Metode HTTP tidak diizinkan."}), 405

    @app.errorhandler(413)
    def file_terlalu_besar(e):
        return jsonify({
            "status": False,
            "message": "Total ukuran upload melebihi batas maksimal 55 MB dalam satu kali kirim."
        }), 413

    @app.errorhandler(429)
    def terlalu_banyak_request(e):
        return jsonify({
            "status": False,
            "message": "Terlalu banyak permintaan. Silakan coba lagi beberapa saat."
        }), 429


# ======= ROUTES ======= #

def _register_routes(app):
    # --- PUBLIK --- #

    @app.route("/", methods=["GET"])
    def beranda():
        possible_dirs = [
            os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "FRONTEND")),
            os.path.abspath(os.path.join(os.path.dirname(__file__), "static")),
            os.path.abspath(os.path.dirname(__file__)),
        ]
        for fdir in possible_dirs:
            if os.path.isfile(os.path.join(fdir, "index.html")):
                return send_from_directory(fdir, "index.html")
        return jsonify({
            "status": "online",
            "aplikasi": "SESIFOTO API",
            "versi": "1.2"
        }), 200

    @app.route("/api/status", methods=["GET"])
    def cekstatus():
        return jsonify({
            "status": "online",
            "aplikasi": "SESIFOTO API",
            "versi": "1.2"
        }), 200

    @app.route("/api/jasa", methods=["GET"])
    def ambil_jasa():
        semua_jasa = Jasa.query.filter_by(aktif=True).order_by(Jasa.id.asc()).all()
        return jsonify({
            "status": True,
            "data": [j.to_dict() for j in semua_jasa]
        }), 200

    @app.route("/api/daftar", methods=["POST"])
    @limiter.limit("5 per minute")
    def daftar():
        data = request.get_json(silent=True) or {}
        nama = str(data.get("nama", "")).strip()
        email = str(data.get("email", "")).strip().lower()
        password = str(data.get("password", ""))
        no_wa = str(data.get("no_wa", "")).strip() or None

        if len(nama) < 2:
            return jsonify({"status": False, "message": "Nama minimal 2 karakter."}), 400
        if not re.match(r"^\S+@\S+\.\S+$", email):
            return jsonify({"status": False, "message": "Format email tidak valid."}), 400
        if len(password) < 8:
            return jsonify({"status": False, "message": "Password minimal 8 karakter."}), 400
        if no_wa and not re.match(r"^[0-9+\-\s]{8,20}$", no_wa):
            return jsonify({"status": False, "message": "Format nomor WhatsApp tidak valid."}), 400

        if User.query.filter_by(email=email).first():
            return jsonify({"status": False, "message": "Email sudah terdaftar."}), 409

        hashed = bcrypt.generate_password_hash(password).decode("utf-8")
        user_baru = User(
            nama=nama,
            email=email,
            password_hash=hashed,
            role="customer",
            no_wa=no_wa
        )
        db.session.add(user_baru)
        db.session.commit()
        token = _buat_token(user_baru.id)

        return jsonify({
            "status": True,
            "message": "Pendaftaran berhasil!",
            "token": token,
            "user": user_baru.to_dict()
        }), 201

    @app.route("/api/masuk", methods=["POST"])
    @limiter.limit("10 per minute")
    def login():
        data = request.get_json(silent=True) or {}
        email = str(data.get("email", "")).strip().lower()
        password = str(data.get("password", ""))

        user = User.query.filter_by(email=email).first()
        if not user or not bcrypt.check_password_hash(user.password_hash, password):
            return jsonify({"status": False, "message": "Email atau password salah!"}), 401

        token = _buat_token(user.id)
        return jsonify({
            "status": True,
            "token": token,
            "user": user.to_dict()
        }), 200

    @app.route("/api/lupa-password", methods=["POST"])
    @limiter.limit("5 per minute")
    def lupa_password():
        data = request.get_json(silent=True) or {}
        email = str(data.get("email", "")).strip().lower()

        if not re.match(r"^\S+@\S+\.\S+$", email):
            return jsonify({"status": False, "message": "Format email tidak valid."}), 400

        user = User.query.filter_by(email=email).first()
        resp = {
            "status": True,
            "message": "Jika email terdaftar, instruksi reset password telah dikirim."
        }
        if user:
            reset_token = _buat_token(user.id, purpose="reset_password", hours=0.25)
            _kirim_email_reset(user.email, reset_token)
            if current_app.config.get("TESTING") or current_app.config.get("DEBUG"):
                resp["reset_token"] = reset_token

        return jsonify(resp), 200

    @app.route("/api/reset-password", methods=["POST"])
    @limiter.limit("10 per minute")
    def reset_password():
        data = request.get_json(silent=True) or {}
        token = str(data.get("token", "")).strip()
        password_baru = str(data.get("password_baru", ""))

        if not token:
            return jsonify({"status": False, "message": "Token reset wajib diisi."}), 400
        if len(password_baru) < 8:
            return jsonify({"status": False, "message": "Password baru minimal 8 karakter."}), 400

        try:
            payload = jwt.decode(
                token,
                current_app.config["JWT_SECRET_KEY"],
                algorithms=["HS256"]
            )
            if payload.get("purpose") != "reset_password":
                return jsonify({"status": False, "message": "Token reset tidak valid."}), 400
            user = db.session.get(User, int(payload["sub"]))
            if not user:
                return jsonify({"status": False, "message": "Pengguna tidak ditemukan."}), 404
        except jwt.ExpiredSignatureError:
            return jsonify({"status": False, "message": "Token reset sudah kedaluwarsa."}), 400
        except (jwt.InvalidTokenError, ValueError):
            return jsonify({"status": False, "message": "Token reset tidak valid."}), 400

        user.password_hash = bcrypt.generate_password_hash(password_baru).decode("utf-8")
        db.session.commit()

        return jsonify({"status": True, "message": "Password berhasil direset."}), 200

    @app.route("/api/midtrans/webhook", methods=["POST"])
    def midtrans_webhook():
        data = request.get_json(silent=True) or {}

        order_id = str(data.get("order_id", ""))
        status_code = str(data.get("status_code", ""))
        total_harga = str(data.get("gross_amount", ""))
        signature_client = str(data.get("signature_key", ""))
        status_transaksi = str(data.get("transaction_status", ""))
        fraud_status = str(data.get("fraud_status", ""))

        sig_key = current_app.config["MIDTRANS_SIGNATURE_KEY"]
        bahan_hash = f"{order_id}{status_code}{total_harga}{sig_key}".encode("utf-8")
        signature_asli = hashlib.sha512(bahan_hash).hexdigest()

        if not hmac.compare_digest(signature_asli, signature_client):
            logger.warning("Signature webhook Midtrans tidak valid untuk order_id=%s", order_id)
            return jsonify({"status": False, "message": "Signature tidak valid!"}), 403

        pesanan = Pesanan.query.filter_by(order_id=order_id).first()
        if not pesanan:
            return jsonify({"status": False, "message": "Pesanan tidak ditemukan."}), 404

        try:
            nominal = float(total_harga)
            if not math.isfinite(nominal) or int(nominal) != pesanan.total_harga:
                return jsonify({"status": False, "message": "Format tidak valid!"}), 400
        except (ValueError, OverflowError, TypeError):
            return jsonify({"status": False, "message": "Format tidak valid!"}), 400

        _terapkan_status_midtrans(pesanan, status_transaksi, fraud_status)

        return jsonify({"status": True, "message": "Notifikasi webhook diproses."}), 200

    # --- PROFIL & AKUN --- #

    @app.route("/api/profil", methods=["GET"])
    @wajib_login
    def profil(user):
        return jsonify({"status": True, "user": user.to_dict()}), 200

    @app.route("/api/profil", methods=["PATCH"])
    @wajib_login
    def update_profil(user):
        data = request.get_json(silent=True) or {}

        if "nama" in data:
            nama = str(data.get("nama", "")).strip()
            if len(nama) < 2:
                return jsonify({"status": False, "message": "Nama minimal 2 karakter."}), 400
            user.nama = nama

        if "email" in data:
            email_baru = str(data.get("email", "")).strip().lower()
            if not re.match(r"^[^\s@]+@[^\s@]+\.[^\s@]+$", email_baru):
                return jsonify({"status": False, "message": "Format email tidak valid."}), 400
            if email_baru != user.email:
                ada = User.query.filter_by(email=email_baru).first()
                if ada and ada.id != user.id:
                    return jsonify({"status": False, "message": "Email sudah digunakan akun lain."}), 409
                user.email = email_baru

        if "no_wa" in data:
            no_wa = str(data.get("no_wa") or "").strip() or None
            if no_wa and not re.match(r"^[0-9+\-\s]{8,20}$", no_wa):
                return jsonify({"status": False, "message": "Format nomor WhatsApp tidak valid."}), 400
            user.no_wa = no_wa

        db.session.commit()
        return jsonify({
            "status": True,
            "message": "Profil berhasil diperbarui.",
            "user": user.to_dict()
        }), 200

    @app.route("/api/profil", methods=["DELETE"])
    @wajib_login
    def hapus_akun(user):
        pesanan_ids = [p.id for p in Pesanan.query.filter_by(user_id=user.id).all()]
        if pesanan_ids:
            kondisi_file = or_(
                UploadedFile.user_id == user.id,
                UploadedFile.pesanan_id.in_(pesanan_ids)
            )
        else:
            kondisi_file = UploadedFile.user_id == user.id

        file_user = UploadedFile.query.filter(kondisi_file).all()
        for f in file_user:
            hapus_dari_cloudinary(f.public_id)

        UploadedFile.query.filter(kondisi_file).delete(synchronize_session=False)
        Pesanan.query.filter_by(user_id=user.id).delete(synchronize_session=False)
        db.session.delete(user)
        db.session.commit()

        return jsonify({"status": True, "message": "Akun dan seluruh riwayat pesanan berhasil dihapus."}), 200

    @app.route("/api/password", methods=["PATCH"])
    @wajib_login
    def ganti_password(user):
        data = request.get_json(silent=True) or {}
        password_lama = str(data.get("password_lama", ""))
        password_baru = str(data.get("password_baru", ""))

        if not bcrypt.check_password_hash(user.password_hash, password_lama):
            return jsonify({"status": False, "message": "Password lama tidak sesuai."}), 400
        if len(password_baru) < 8:
            return jsonify({"status": False, "message": "Password baru minimal 8 karakter."}), 400

        user.password_hash = bcrypt.generate_password_hash(password_baru).decode("utf-8")
        db.session.commit()

        return jsonify({"status": True, "message": "Password berhasil diubah."}), 200

    # --- UPLOAD & HAPUS FOTO (CLOUDINARY) --- #

    @app.route("/api/upload", methods=["POST"])
    @limiter.limit("20 per minute")
    @wajib_login
    def upload_foto(user):
        files = request.files.getlist("files") or request.files.getlist("photos")
        hasil_upload, err = _proses_upload_batch(files, user_id=user.id, tipe="bahan")
        if err:
            return jsonify({"status": False, "message": err[0]}), err[1]

        return jsonify({
            "status": True,
            "message": f"{len(hasil_upload)} foto berhasil diunggah.",
            "data": hasil_upload
        }), 201

    @app.route("/api/upload", methods=["DELETE"])
    @wajib_login
    def hapus_foto(user):
        data = request.get_json(silent=True) or {}
        public_id = str(data.get("public_id", "")).strip()

        if not public_id:
            return jsonify({"status": False, "message": "Parameter public_id wajib diisi."}), 400

        prefix_sah = f"sesifoto/bahan/user_{user.id}/"
        if not _validasi_public_id_aman(public_id, prefix_sah):
            return jsonify({
                "status": False,
                "message": "Kamu tidak memiliki izin untuk menghapus file ini."
            }), 403

        berhasil = hapus_dari_cloudinary(public_id)
        if not berhasil:
            return jsonify({
                "status": False,
                "message": "File tidak ditemukan di penyimpanan atau sudah dihapus."
            }), 404

        UploadedFile.query.filter_by(public_id=public_id).delete()
        db.session.commit()

        return jsonify({"status": True, "message": "Foto berhasil dihapus."}), 200

    # --- PESANAN PELANGGAN --- #

    @app.route("/api/pesanan", methods=["POST"])
    @wajib_login
    def buat_pesanan(user):
        data = request.get_json(silent=True) or {}
        slug_jasa = str(data.get("slug_jasa", "")).strip()
        gaya = str(data.get("gaya", "")).strip() or None
        addons_raw = data.get("addons")
        catatan = str(data.get("catatan", "")).strip()
        photos = data.get("photos") or []
        drive_link = str(data.get("drive_link", "")).strip() or None

        jasa = Jasa.query.filter_by(slug=slug_jasa, aktif=True).first()
        if not jasa:
            return jsonify({"status": False, "message": "Jasa tidak ditemukan atau tidak tersedia."}), 404

        if gaya and len(gaya) > 255:
            return jsonify({"status": False, "message": "Gaya pesanan maksimal 255 karakter."}), 400
        if not gaya and not isinstance(photos, list):
            return jsonify({"status": False, "message": "Format daftar foto tidak valid."}), 400
        if not isinstance(photos, list):
            return jsonify({"status": False, "message": "Format daftar foto tidak valid."}), 400

        addons_unik = []
        if addons_raw is not None:
            if not isinstance(addons_raw, list):
                return jsonify({"status": False, "message": "Format add-ons tidak valid."}), 400
            allowed_addons = SERVICE_ADDONS.get(jasa.slug, set())
            for item in addons_raw:
                k = str(item).strip().lower()
                if k not in ADDON_PRICES:
                    return jsonify({"status": False, "message": f"Add-on '{k}' tidak valid."}), 400
                if k not in allowed_addons:
                    return jsonify({"status": False, "message": f"Add-on '{k}' tidak tersedia untuk layanan ini."}), 400
                if k not in addons_unik:
                    addons_unik.append(k)

        if len(catatan) > 1000:
            return jsonify({"status": False, "message": "Catatan detail pesanan maksimal 1000 karakter."}), 400
        if not gaya and len(photos) == 0 and len(catatan) < 5:
            return jsonify({"status": False, "message": "Catatan detail pesanan minimal 5 karakter."}), 400

        prefix_sah = f"sesifoto/bahan/user_{user.id}/"
        photos_bersih = []
        public_ids = []
        for item in photos:
            if not isinstance(item, dict):
                return jsonify({"status": False, "message": "Item foto tidak valid."}), 400
            s_url = str(item.get("secure_url", "")).strip()
            p_id = str(item.get("public_id", "")).strip()
            if not s_url.startswith("https://res.cloudinary.com/") or not _validasi_public_id_aman(p_id, prefix_sah):
                return jsonify({"status": False, "message": "Metadata foto Cloudinary tidak valid."}), 400
            photos_bersih.append({"secure_url": s_url, "public_id": p_id})
            public_ids.append(p_id)

        if drive_link and not drive_link.startswith(("http://", "https://")):
            return jsonify({"status": False, "message": "Link Google Drive harus berupa URL valid (http/https)."}), 400

        if len(photos_bersih) == 0 and not drive_link:
            return jsonify({
                "status": False,
                "message": "Wajib mengunggah minimal 1 foto atau menyertakan link Google Drive."
            }), 400

        try:
            jumlah_foto = int(data.get("jumlah_foto") or len(photos_bersih) or 1)
        except (TypeError, ValueError):
            return jsonify({"status": False, "message": "Jumlah foto tidak valid."}), 400
        if jumlah_foto < 1 or jumlah_foto > 100:
            return jsonify({"status": False, "message": "Jumlah foto minimal 1 dan maksimal 100."}), 400
        if len(photos_bersih) > 0:
            jumlah_foto = len(photos_bersih)

        harga_satuan = _hitung_harga_satuan(jasa.slug, gaya, jasa.harga)
        harga_addons = sum(ADDON_PRICES[k]["harga"] for k in addons_unik)
        total_harga = (harga_satuan + harga_addons) * jumlah_foto

        kode_acak = uuid.uuid4().hex[:4].upper()
        order_id = f"SESI-{user.id}-{int(datetime.now(timezone.utc).timestamp())}-{kode_acak}"

        pesanan_baru = Pesanan(
            order_id=order_id,
            user_id=user.id,
            jasa_id=jasa.id,
            gaya=gaya,
            jumlah_foto=jumlah_foto,
            catatan=catatan or "-",
            photos=photos_bersih,
            drive_link=drive_link,
            total_harga=total_harga
        )
        db.session.add(pesanan_baru)
        db.session.flush()

        if public_ids:
            UploadedFile.query.filter(
                UploadedFile.public_id.in_(public_ids),
                UploadedFile.user_id == user.id
            ).update({"pesanan_id": pesanan_baru.id}, synchronize_session=False)

        db.session.commit()

        return jsonify({
            "status": True,
            "message": "Pesanan jasa berhasil dibuat.",
            "data": pesanan_baru.to_dict()
        }), 201

    @app.route("/api/pesanan", methods=["GET"])
    @wajib_login
    def riwayat_pesanan(user):
        query = Pesanan.query.filter_by(user_id=user.id)

        status_bayar = request.args.get("status_pembayaran")
        status_kerja = request.args.get("status_pengerjaan")
        q = (request.args.get("q") or "").strip()

        if status_bayar:
            query = query.filter(Pesanan.status_pembayaran == status_bayar)
        if status_kerja:
            query = query.filter(Pesanan.status_pengerjaan == status_kerja)
        if q:
            like_q = f"%{q}%"
            query = query.filter(
                or_(Pesanan.order_id.ilike(like_q), Pesanan.catatan.ilike(like_q))
            )

        query = query.order_by(Pesanan.waktu.desc())
        items, meta = _paginasi_query(query)

        return jsonify({
            "status": True,
            "data": [p.to_dict() for p in items],
            "pagination": meta
        }), 200

    @app.route("/api/pesanan/<order_id>", methods=["GET"])
    @wajib_login
    def detail_pesanan(user, order_id):
        query = Pesanan.query.filter_by(order_id=order_id)
        if user.role not in ("admin", "editor"):
            query = query.filter_by(user_id=user.id)
        pesanan = query.first()

        if not pesanan:
            return jsonify({"status": False, "message": "Pesanan tidak ditemukan."}), 404

        return jsonify({"status": True, "data": pesanan.to_dict()}), 200

    @app.route("/api/pesanan/<order_id>/batal", methods=["POST"])
    @wajib_login
    def batal_pesanan(user, order_id):
        pesanan = Pesanan.query.filter_by(order_id=order_id, user_id=user.id).first()
        if not pesanan:
            return jsonify({"status": False, "message": "Pesanan tidak ditemukan."}), 404

        if pesanan.status_pembayaran != "belum_bayar" or pesanan.status_pengerjaan != "menunggu_pembayaran":
            return jsonify({
                "status": False,
                "message": "Pesanan yang sudah dibayar, diproses, atau dibatalkan tidak dapat dibatalkan."
            }), 400

        if pesanan.snap_token:
            try:
                url_batal = f"{current_app.config['MIDTRANS_API_URL']}/{order_id}/cancel"
                requests.post(
                    url_batal,
                    headers={
                        "Accept": "application/json",
                        "Content-Type": "application/json",
                        "Authorization": _midtrans_auth_header()
                    },
                    timeout=10
                )
            except Exception:
                logger.warning("Gagal mengirim pembatalan ke Midtrans untuk order_id=%s", order_id)

        pesanan.status_pembayaran = "gagal"
        pesanan.status_pengerjaan = "dibatalkan"
        db.session.commit()

        return jsonify({
            "status": True,
            "message": "Pesanan berhasil dibatalkan.",
            "data": pesanan.to_dict()
        }), 200

    # --- PAYMENT GATEWAY (MIDTRANS) --- #

    @app.route("/api/pesanan/<order_id>/bayar", methods=["POST"])
    @wajib_login
    def bayar(user, order_id):
        pesanan = (
            Pesanan.query.filter_by(order_id=order_id, user_id=user.id)
            .with_for_update()
            .first()
        )
        if not pesanan:
            return jsonify({"status": False, "message": "Pesanan tidak ditemukan."}), 404

        if pesanan.status_pembayaran == "lunas":
            return jsonify({"status": False, "message": "Pesanan sudah lunas."}), 400

        if pesanan.status_pembayaran in ("gagal", "kedaluwarsa") or pesanan.status_pengerjaan == "dibatalkan":
            return jsonify({
                "status": False,
                "message": "Pesanan sudah dibatalkan atau kedaluwarsa. Silakan buat pesanan baru."
            }), 400

        body = request.get_json(silent=True) or {}
        metode = str(body.get("metode", "snap")).strip().lower()

        if metode == "qris":
            if pesanan.snap_token == "qris" and pesanan.redirect_url:
                return jsonify({
                    "status": True,
                    "order_id": pesanan.order_id,
                    "metode": "qris",
                    "qr_url": pesanan.redirect_url
                }), 200

            payload_qris = {
                "payment_type": "qris",
                "transaction_details": {
                    "order_id": pesanan.order_id,
                    "gross_amount": pesanan.total_harga
                },
                "item_details": [
                    {
                        "id": pesanan.jasa.slug,
                        "price": pesanan.total_harga,
                        "quantity": 1,
                        "name": pesanan.jasa.nama[:50]
                    }
                ],
                "customer_details": {
                    "first_name": user.nama,
                    "email": user.email
                }
            }

            try:
                res = requests.post(
                    current_app.config["MIDTRANS_CORE_URL"],
                    json=payload_qris,
                    headers={
                        "Accept": "application/json",
                        "Content-Type": "application/json",
                        "Authorization": _midtrans_auth_header()
                    },
                    timeout=15
                )
                hasil = res.json()

                if res.status_code not in (200, 201) or str(hasil.get("status_code", "")) not in ("200", "201", ""):
                    logger.error("Midtrans Core QRIS error (%s) untuk %s: %s", res.status_code, order_id, hasil)
                    return jsonify({
                        "status": False,
                        "message": hasil.get("status_message") or "Gagal membuat tagihan QRIS.",
                        "detail": hasil.get("error_messages", [])
                    }), 502

            except requests.RequestException:
                logger.exception("Koneksi ke Midtrans Core API gagal untuk order_id=%s", order_id)
                return jsonify({"status": False, "message": "Koneksi terputus. Silakan coba lagi."}), 504
            except ValueError:
                logger.exception("Respons JSON Midtrans Core API tidak valid untuk order_id=%s", order_id)
                return jsonify({"status": False, "message": "Respons pembayaran tidak valid."}), 502

            actions = hasil.get("actions") or []
            qr_url = next((a.get("url") for a in actions if a.get("name") == "generate-qr-code"), None)
            if not qr_url:
                logger.error("Midtrans Core QRIS tidak mengembalikan generate-qr-code untuk %s: %s", order_id, hasil)
                return jsonify({"status": False, "message": "QR Code QRIS tidak tersedia dari Midtrans."}), 502

            pesanan.snap_token = "qris"
            pesanan.redirect_url = qr_url
            db.session.commit()

            return jsonify({
                "status": True,
                "order_id": pesanan.order_id,
                "metode": "qris",
                "qr_url": qr_url,
                "expiry_time": hasil.get("expiry_time")
            }), 201

        if pesanan.snap_token and pesanan.snap_token != "qris" and pesanan.redirect_url:
            return jsonify({
                "status": True,
                "order_id": pesanan.order_id,
                "snap_token": pesanan.snap_token,
                "redirect_url": pesanan.redirect_url
            }), 200

        payload_midtrans = {
            "transaction_details": {
                "order_id": pesanan.order_id,
                "gross_amount": pesanan.total_harga
            },
            "item_details": [
                {
                    "id": pesanan.jasa.slug,
                    "price": pesanan.total_harga,
                    "quantity": 1,
                    "name": pesanan.jasa.nama[:50]
                }
            ],
            "customer_details": {
                "first_name": user.nama,
                "email": user.email
            }
        }

        try:
            res = requests.post(
                current_app.config["MIDTRANS_SNAP_URL"],
                json=payload_midtrans,
                headers={
                    "Accept": "application/json",
                    "Content-Type": "application/json",
                    "Authorization": _midtrans_auth_header()
                },
                timeout=15
            )
            hasil = res.json()

            if res.status_code not in (200, 201):
                logger.error("Midtrans Snap error (%s) untuk %s: %s", res.status_code, order_id, hasil)
                return jsonify({
                    "status": False,
                    "message": "Gagal membuat tagihan pembayaran.",
                    "detail": hasil.get("error_messages", [])
                }), 502

        except requests.RequestException:
            logger.exception("Koneksi ke Midtrans gagal saat membuat snap token order_id=%s", order_id)
            return jsonify({"status": False, "message": "Koneksi terputus. Silakan coba lagi."}), 504
        except ValueError:
            logger.exception("Respons JSON Midtrans tidak valid untuk order_id=%s", order_id)
            return jsonify({"status": False, "message": "Respons pembayaran tidak valid."}), 502

        pesanan.snap_token = hasil["token"]
        pesanan.redirect_url = hasil["redirect_url"]
        db.session.commit()

        return jsonify({
            "status": True,
            "order_id": pesanan.order_id,
            "snap_token": pesanan.snap_token,
            "redirect_url": pesanan.redirect_url
        }), 201

    @app.route("/api/pesanan/<order_id>/cek-status", methods=["GET"])
    @wajib_login
    def cek_status_pembayaran(user, order_id):
        query = Pesanan.query.filter_by(order_id=order_id)
        if user.role not in ("admin", "editor"):
            query = query.filter_by(user_id=user.id)
        pesanan = query.first()

        if not pesanan:
            return jsonify({"status": False, "message": "Pesanan tidak ditemukan."}), 404

        if pesanan.status_pembayaran == "lunas":
            return jsonify({
                "status": True,
                "message": "Pesanan sudah lunas.",
                "data": pesanan.to_dict()
            }), 200

        url_status = f"{current_app.config['MIDTRANS_API_URL']}/{order_id}/status"
        try:
            res = requests.get(
                url_status,
                headers={
                    "Accept": "application/json",
                    "Authorization": _midtrans_auth_header()
                },
                timeout=15
            )
            hasil = res.json()
        except requests.RequestException:
            logger.exception("Gagal cek status Midtrans untuk order_id=%s", order_id)
            return jsonify({"status": False, "message": "Gagal menghubungi gateway pembayaran."}), 504
        except ValueError:
            return jsonify({"status": False, "message": "Respons gateway pembayaran tidak valid."}), 502

        if res.status_code == 404 or hasil.get("status_code") == "404":
            return jsonify({
                "status": True,
                "message": "Transaksi belum dibuat di Midtrans.",
                "data": pesanan.to_dict()
            }), 200

        if res.status_code not in (200, 201):
            return jsonify({
                "status": False,
                "message": "Gagal memeriksa status pembayaran.",
                "detail": hasil.get("status_message")
            }), 502

        status_transaksi = str(hasil.get("transaction_status", ""))
        fraud_status = str(hasil.get("fraud_status", ""))
        _terapkan_status_midtrans(pesanan, status_transaksi, fraud_status)

        return jsonify({
            "status": True,
            "message": "Status pembayaran berhasil disinkronkan.",
            "data": pesanan.to_dict()
        }), 200

    # --- PANEL ADMIN / EDITOR --- #

    @app.route("/api/admin/pesanan", methods=["GET"])
    @wajib_staff
    def semua_pesanan_admin(user):
        query = Pesanan.query.join(User, Pesanan.user_id == User.id).join(Jasa, Pesanan.jasa_id == Jasa.id)

        status_bayar = request.args.get("status_pembayaran")
        status_kerja = request.args.get("status_pengerjaan")
        slug_jasa = request.args.get("slug_jasa")
        email_filter = (request.args.get("email") or "").strip().lower()
        q = (request.args.get("q") or "").strip()

        if status_bayar:
            query = query.filter(Pesanan.status_pembayaran == status_bayar)
        if status_kerja:
            query = query.filter(Pesanan.status_pengerjaan == status_kerja)
        if slug_jasa:
            query = query.filter(Jasa.slug == slug_jasa)
        if email_filter:
            query = query.filter(func.lower(User.email) == email_filter)
        if q:
            like_q = f"%{q}%"
            query = query.filter(
                or_(
                    Pesanan.order_id.ilike(like_q),
                    User.nama.ilike(like_q),
                    User.email.ilike(like_q)
                )
            )

        query = query.order_by(Pesanan.waktu.desc())
        items, meta = _paginasi_query(query)

        return jsonify({
            "status": True,
            "data": [p.to_dict() for p in items],
            "pagination": meta
        }), 200

    @app.route("/api/admin/pesanan/<order_id>", methods=["PATCH"])
    @wajib_staff
    def update_status_pesanan(user, order_id):
        pesanan = Pesanan.query.filter_by(order_id=order_id).first()
        if not pesanan:
            return jsonify({"status": False, "message": "Pesanan tidak ditemukan."}), 404

        data = request.get_json(silent=True) or {}
        status_baru = data.get("status_pengerjaan")
        result_url = data.get("result_url")
        result_drive_link = data.get("result_drive_link")

        status_valid = ["menunggu_pembayaran", "antrean", "diproses", "selesai", "dibatalkan"]
        if status_baru:
            if status_baru not in status_valid:
                return jsonify({"status": False, "message": "Status pengerjaan tidak valid."}), 400
            if status_baru in ("antrean", "diproses", "selesai") and pesanan.status_pembayaran != "lunas":
                return jsonify({
                    "status": False,
                    "message": "Pesanan belum lunas, tidak bisa diproses atau diselesaikan."
                }), 400
            pesanan.status_pengerjaan = status_baru

        if result_url is not None:
            result_url = str(result_url).strip()
            if result_url and not result_url.startswith(("http://", "https://")):
                return jsonify({"status": False, "message": "result_url harus diawali http:// atau https://."}), 400
            pesanan.result_url = result_url or None

        if result_drive_link is not None:
            result_drive_link = str(result_drive_link).strip()
            if result_drive_link and not result_drive_link.startswith(("http://", "https://")):
                return jsonify({"status": False, "message": "result_drive_link harus diawali http:// atau https://."}), 400
            pesanan.result_drive_link = result_drive_link or None

        if pesanan.status_pengerjaan == "selesai" and not (pesanan.result_url or pesanan.result_drive_link):
            return jsonify({
                "status": False,
                "message": "Wajib menyertakan result_url atau result_drive_link sebelum menandai pesanan selesai."
            }), 400

        db.session.commit()

        return jsonify({
            "status": True,
            "message": "Pesanan berhasil diperbarui.",
            "data": pesanan.to_dict()
        }), 200

    @app.route("/api/admin/upload-hasil/<order_id>", methods=["POST"])
    @wajib_staff
    def upload_hasil_pesanan(user, order_id):
        pesanan = Pesanan.query.filter_by(order_id=order_id).first()
        if not pesanan:
            return jsonify({"status": False, "message": "Pesanan tidak ditemukan."}), 404

        files = request.files.getlist("files") or request.files.getlist("photos")
        hasil_upload, err = _proses_upload_batch(
            files,
            user_id=user.id,
            folder=f"sesifoto/hasil/{pesanan.order_id}",
            tipe="hasil",
            pesanan_id=pesanan.id
        )
        if err:
            return jsonify({"status": False, "message": err[0]}), err[1]

        if not pesanan.result_url and hasil_upload:
            pesanan.result_url = hasil_upload[0]["secure_url"]
            db.session.commit()

        db.session.refresh(pesanan)

        return jsonify({
            "status": True,
            "message": f"{len(hasil_upload)} file hasil berhasil diunggah.",
            "data": hasil_upload,
            "pesanan": pesanan.to_dict()
        }), 201

    @app.route("/api/admin/upload-hasil/<order_id>", methods=["DELETE"])
    @wajib_staff
    def hapus_hasil_pesanan(user, order_id):
        pesanan = Pesanan.query.filter_by(order_id=order_id).first()
        if not pesanan:
            return jsonify({"status": False, "message": "Pesanan tidak ditemukan."}), 404

        data = request.get_json(silent=True) or {}
        public_id = str(data.get("public_id", "")).strip()
        if not public_id:
            return jsonify({"status": False, "message": "Parameter public_id wajib diisi."}), 400

        file_row = UploadedFile.query.filter_by(
            pesanan_id=pesanan.id,
            public_id=public_id,
            tipe="hasil"
        ).first()
        if not file_row:
            return jsonify({"status": False, "message": "File hasil tidak ditemukan pada pesanan ini."}), 404

        hapus_dari_cloudinary(public_id)
        db.session.delete(file_row)
        db.session.flush()

        sisa = (
            UploadedFile.query.filter_by(pesanan_id=pesanan.id, tipe="hasil")
            .order_by(UploadedFile.id.asc())
            .all()
        )
        pesanan.result_url = sisa[0].secure_url if sisa else None
        if pesanan.status_pengerjaan == "selesai" and not (pesanan.result_url or pesanan.result_drive_link):
            pesanan.status_pengerjaan = "diproses"

        db.session.commit()
        db.session.refresh(pesanan)

        return jsonify({
            "status": True,
            "message": "File hasil berhasil dihapus.",
            "pesanan": pesanan.to_dict()
        }), 200

    @app.route("/api/admin/akun", methods=["GET"])
    @wajib_staff
    def semua_akun_admin(user):
        q = (request.args.get("q") or "").strip()
        query = User.query.filter_by(role="customer")
        if q:
            like_q = f"%{q}%"
            query = query.filter(or_(User.nama.ilike(like_q), User.email.ilike(like_q)))

        customers = query.order_by(User.created_at.desc()).all()
        customer_ids = [c.id for c in customers]
        stats_map = {}
        if customer_ids:
            rows = (
                db.session.query(
                    Pesanan.user_id,
                    func.count(Pesanan.id),
                    func.coalesce(
                        func.sum(
                            case(
                                (Pesanan.status_pembayaran == "lunas", Pesanan.total_harga),
                                else_=0
                            )
                        ),
                        0
                    )
                )
                .filter(Pesanan.user_id.in_(customer_ids))
                .group_by(Pesanan.user_id)
                .all()
            )
            stats_map = {
                uid: {"total_orders": int(cnt or 0), "total_spent": int(spent or 0)}
                for uid, cnt, spent in rows
            }

        hasil = []
        for c in customers:
            info = c.to_dict()
            stat = stats_map.get(c.id, {"total_orders": 0, "total_spent": 0})
            info["total_orders"] = stat["total_orders"]
            info["total_spent"] = stat["total_spent"]
            hasil.append(info)

        return jsonify({"status": True, "data": hasil}), 200

    # --- MANAJEMEN JASA & STAFF (KHUSUS ADMIN) --- #

    @app.route("/api/admin/jasa", methods=["GET"])
    @wajib_admin
    def semua_jasa_admin(user):
        daftar = Jasa.query.order_by(Jasa.id.asc()).all()
        return jsonify({"status": True, "data": [j.to_dict() for j in daftar]}), 200

    @app.route("/api/admin/jasa", methods=["POST"])
    @wajib_admin
    def tambah_jasa(user):
        data = request.get_json(silent=True) or {}
        slug = str(data.get("slug", "")).strip().lower()
        nama = str(data.get("nama", "")).strip()
        deskripsi = str(data.get("deskripsi", "")).strip()
        harga = data.get("harga")
        estimasi_hari = data.get("estimasi_hari", 1)
        aktif = bool(data.get("aktif", True))

        if not re.match(r"^[a-z0-9-]+$", slug):
            return jsonify({"status": False, "message": "Slug hanya boleh huruf kecil, angka, dan tanda hubung."}), 400
        if len(nama) < 3 or len(deskripsi) < 5:
            return jsonify({"status": False, "message": "Nama (min 3) dan deskripsi (min 5) wajib diisi."}), 400
        if not isinstance(harga, int) or harga <= 0:
            return jsonify({"status": False, "message": "Harga harus berupa bilangan bulat positif."}), 400
        if not isinstance(estimasi_hari, int) or estimasi_hari <= 0:
            return jsonify({"status": False, "message": "Estimasi hari harus bilangan bulat positif."}), 400
        if Jasa.query.filter_by(slug=slug).first():
            return jsonify({"status": False, "message": "Slug jasa sudah digunakan."}), 409

        jasa_baru = Jasa(
            slug=slug,
            nama=nama,
            deskripsi=deskripsi,
            harga=harga,
            estimasi_hari=estimasi_hari,
            aktif=aktif
        )
        db.session.add(jasa_baru)
        db.session.commit()

        return jsonify({
            "status": True,
            "message": "Jasa berhasil ditambahkan.",
            "data": jasa_baru.to_dict()
        }), 201

    @app.route("/api/admin/jasa/<int:jasa_id>", methods=["PATCH"])
    @wajib_admin
    def ubah_jasa(user, jasa_id):
        jasa = db.session.get(Jasa, jasa_id)
        if not jasa:
            return jsonify({"status": False, "message": "Jasa tidak ditemukan."}), 404

        data = request.get_json(silent=True) or {}
        if "nama" in data:
            nama = str(data["nama"]).strip()
            if len(nama) < 3:
                return jsonify({"status": False, "message": "Nama jasa minimal 3 karakter."}), 400
            jasa.nama = nama
        if "deskripsi" in data:
            deskripsi = str(data["deskripsi"]).strip()
            if len(deskripsi) < 5:
                return jsonify({"status": False, "message": "Deskripsi minimal 5 karakter."}), 400
            jasa.deskripsi = deskripsi
        if "harga" in data:
            if not isinstance(data["harga"], int) or data["harga"] <= 0:
                return jsonify({"status": False, "message": "Harga harus bilangan bulat positif."}), 400
            jasa.harga = data["harga"]
        if "estimasi_hari" in data:
            if not isinstance(data["estimasi_hari"], int) or data["estimasi_hari"] <= 0:
                return jsonify({"status": False, "message": "Estimasi hari harus bilangan bulat positif."}), 400
            jasa.estimasi_hari = data["estimasi_hari"]
        if "aktif" in data:
            jasa.aktif = bool(data["aktif"])

        db.session.commit()
        return jsonify({
            "status": True,
            "message": "Jasa berhasil diperbarui.",
            "data": jasa.to_dict()
        }), 200

    @app.route("/api/admin/jasa/<int:jasa_id>", methods=["DELETE"])
    @wajib_admin
    def hapus_jasa(user, jasa_id):
        jasa = db.session.get(Jasa, jasa_id)
        if not jasa:
            return jsonify({"status": False, "message": "Jasa tidak ditemukan."}), 404

        if Pesanan.query.filter_by(jasa_id=jasa.id).first():
            jasa.aktif = False
            db.session.commit()
            return jsonify({
                "status": True,
                "message": "Jasa sudah memiliki riwayat pesanan sehingga dinonaktifkan (soft delete).",
                "data": jasa.to_dict()
            }), 200

        db.session.delete(jasa)
        db.session.commit()
        return jsonify({"status": True, "message": "Jasa berhasil dihapus permanen."}), 200

    @app.route("/api/admin/staff", methods=["POST"])
    @wajib_admin
    def buat_atau_angkat_staff(user):
        data = request.get_json(silent=True) or {}
        email = str(data.get("email", "")).strip().lower()
        role = str(data.get("role", "")).strip()
        nama = str(data.get("nama", "")).strip()
        password = str(data.get("password", ""))

        if role not in ("admin", "editor"):
            return jsonify({"status": False, "message": "Role harus 'admin' atau 'editor'."}), 400
        if not re.match(r"^\S+@\S+\.\S+$", email):
            return jsonify({"status": False, "message": "Format email tidak valid."}), 400

        existing = User.query.filter_by(email=email).first()
        if existing:
            existing.role = role
            db.session.commit()
            return jsonify({
                "status": True,
                "message": f"Role pengguna {email} diperbarui menjadi {role}.",
                "user": existing.to_dict()
            }), 200

        if len(nama) < 2 or len(password) < 8:
            return jsonify({
                "status": False,
                "message": "Untuk akun baru, nama minimal 2 karakter dan password minimal 8 karakter."
            }), 400

        staff_baru = User(
            nama=nama,
            email=email,
            password_hash=bcrypt.generate_password_hash(password).decode("utf-8"),
            role=role
        )
        db.session.add(staff_baru)
        db.session.commit()

        return jsonify({
            "status": True,
            "message": f"Akun {role} berhasil dibuat.",
            "user": staff_baru.to_dict()
        }), 201

    @app.route("/api/admin/cleanup-uploads", methods=["POST"])
    @wajib_admin
    def cleanup_orphan_uploads(user):
        data = request.get_json(silent=True) or {}
        try:
            jam = max(0, int(data.get("jam", 24)))
        except (ValueError, TypeError):
            return jsonify({"status": False, "message": "Parameter jam tidak valid."}), 400

        batas_waktu = datetime.now(timezone.utc) - timedelta(hours=jam)
        orphans = UploadedFile.query.filter(
            UploadedFile.pesanan_id.is_(None),
            UploadedFile.created_at <= batas_waktu
        ).all()

        terhapus = 0
        for item in orphans:
            if hapus_dari_cloudinary(item.public_id):
                db.session.delete(item)
                terhapus += 1

        db.session.commit()
        return jsonify({
            "status": True,
            "message": f"{terhapus} file orphan berhasil dibersihkan.",
            "deleted_count": terhapus
        }), 200


# ======= CLI COMMANDS ======= #

def _register_cli(app):
    @app.cli.command("buat-staff")
    @click.argument("nama")
    @click.argument("email")
    @click.argument("password")
    @click.option("--role", type=click.Choice(["admin", "editor"]), default="admin")
    def cli_buat_staff(nama, email, password, role):
        """Membuat atau mempromosikan akun admin/editor."""
        email = email.strip().lower()
        user = User.query.filter_by(email=email).first()
        if user:
            user.role = role
            db.session.commit()
            click.echo(f"User {email} diperbarui menjadi {role}.")
            return
        staff = User(
            nama=nama.strip(),
            email=email,
            password_hash=bcrypt.generate_password_hash(password).decode("utf-8"),
            role=role
        )
        db.session.add(staff)
        db.session.commit()
        click.echo(f"Akun {role} untuk {email} berhasil dibuat.")

    @app.cli.command("cleanup-orphan-uploads")
    @click.option("--jam", default=24, help="Usia minimal file orphan dalam jam.")
    def cli_cleanup_orphans(jam):
        """Menghapus file upload yang tidak pernah dikaitkan ke pesanan."""
        batas_waktu = datetime.now(timezone.utc) - timedelta(hours=jam)
        orphans = UploadedFile.query.filter(
            UploadedFile.pesanan_id.is_(None),
            UploadedFile.created_at <= batas_waktu
        ).all()
        terhapus = 0
        for item in orphans:
            if hapus_dari_cloudinary(item.public_id):
                db.session.delete(item)
                terhapus += 1
        db.session.commit()
        click.echo(f"{terhapus} file orphan berhasil dihapus.")


if os.getenv("SESIFOTO_SKIP_DEFAULT_APP") != "1":
    app = create_app()

if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=int(os.getenv("PORT", "5000")),
        debug=app.config.get("DEBUG", False)
    )
