import os
import re
from datetime import datetime, timedelta, timezone
from functools import wraps

import jwt
from dotenv import load_dotenv
from flask import Flask, jsonify, request
from flask_bcrypt import Bcrypt
from flask_cors import CORS
from sqlalchemy import update

from models import User, db

load_dotenv()

app = Flask(__name__)

app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv("DATABASE_URL")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
JWT_SECRET = os.getenv("JWT_SECRET_KEY", "fallback-secret-dev")

CORS(app, resources={r"/api/*": {"origins": ["http://127.0.0.1:5500", "http://localhost:5500"]}})

db.init_app(app)
bcrypt = Bcrypt(app)

with app.app_context():
    db.create_all()

PAKET_KREDIT = [
    {"id": "hemat", "nama": "Paket Hemat", "kuota": 5, "harga": 5000},
    {"id": "standar", "nama": "Paket Pelajar", "kuota": 15, "harga": 12000},
    {"id": "pro", "nama": "Paket Studio", "kuota": 50, "harga": 30000},
]

# ======= JWT ======= #
def buat_token(user_id):
    payload = {
        "sub": str(user_id),
        "iat": datetime.now(timezone.utc),
        "exp": datetime.now(timezone.utc) + timedelta(hours=24)
    }
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")

def wajib_login(f):
    @wraps(f)
    def pembungkus(*args, **kwargs):
        auth_header = request.headers.get("Authorization", "")
        
        if not auth_header.startswith("Bearer "):
            return jsonify({
                "status": False,
                "message": "Token autentikasi tidak ditemukan."
            }), 401
            
        token = auth_header.split(" ")[1]
        
        try:
            payload = jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
            user = db.session.get(User, int(payload["sub"]))
            
            if not user:
                return jsonify({
                    "status": False,
                    "message": "Pengguna tidak ditemukan!"
                }), 401
                
        except jwt.ExpiredSignatureError:
            return jsonify({
                "status": False,
                "message": "Sesi telah berakhir!"
            }), 401
        except jwt.InvalidTokenError:
            return jsonify({
                "status": False,
                "message": "Token tidak valid."
            }), 401
            
        return f(user, *args, **kwargs)
    return pembungkus

# ======= PUBLIK ======= #


@app.route("/api/status", methods=["GET"])
def cekstatus():
    return jsonify({
        "status": "online",
        "aplikasi": "SESIFOTO API",
        "versi": "1.0"
    }), 200
    
@app.route("/api/paket-kredit", methods=["GET"])
def ambil_paket():
    return jsonify({
        "status": True,
        "data": PAKET_KREDIT
    }), 200
    
@app.route("/api/daftar", methods=["POST"])
def daftar():
    data = request.get_json(silent=True) or {}
    nama = str(data.get("nama", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))
    
    if len(nama) < 2:
        return jsonify({
            "status": False,
            "message": "Nama minimal 2 karakter.",
        }), 400
    if not re.match(r"^\S+@\S+\.\S+$", email):
        return jsonify({
            "status": False,
            "message": "Format email tidak valid."
        }), 400
    if len(password) < 8:
        return jsonify({
            "status": False,
            "message": "Password minimal 8 karakter."
        }), 400
        
    if User.query.filter_by(email=email).first():
        return jsonify({
            "status": False,
            "message": "Email sudah terdaftar."
        }), 409
        
    hashed = bcrypt.generate_password_hash(password).decode("utf-8")
    
    user_baru = User(nama=nama, email=email, password_hash=hashed, kredit=3)
    db.session.add(user_baru)
    db.session.commit()
    token = buat_token(user_baru.id)
    
    return jsonify({
        "status": True,
        "message": "Pendaftaran berhasil! Kamu dapet 3 kredit gratis.",
        "token": token,
        "user": user_baru.to_dict()
    }), 201
    
@app.route("/api/masuk", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))
    
    user = User.query.filter_by(email=email).first()
    if not user or not bcrypt.check_password_hash(user.password_hash, password):
        return jsonify({
            "status": False,
            "message": "Email atau password salah!."
        }), 401
    
    token = buat_token(user.id)

    return jsonify({
        "status": True,
        "token": token,
        "user": user.to_dict()
    }), 200
    
# ======= WAJIB LOGIN ======= #
@app.route("/api/profil", methods={"GET"})
@wajib_login
def profil(user):
    return jsonify({
        "status": True,
        "user": user.to_dict()
    }), 200
    
@app.route("/api/pakai-kredit", methods=["POST"])
@wajib_login
def pakai_kredit(user):
    statement = (
        update(User)
        .where(User.id == user.id, User.kredit >= 1)
        .values(kredit=User.kredit - 1)
    )
    hasil = db.session.execute(statement)
    db.session.commit()
    
    if hasil.rowcount == 0:
        return jsonify({
            "status": False,
            "message": "Kredit habis. Silahkan isi ulang kredit."
        }), 402
    
    db.session.refresh(user)
    
    return jsonify({
        "status": True,
        "message": "1 Kredit digunakan.",
        "sisa_kredit": user.kredit
    }), 200

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)