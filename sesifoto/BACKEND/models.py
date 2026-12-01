from datetime import datetime, timezone
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    nama = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="customer")
    no_wa = db.Column(db.String(25), nullable=True)
    created_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )

    def to_dict(self):
        return {
            "id": self.id,
            "nama": self.nama,
            "email": self.email,
            "role": self.role,
            "no_wa": self.no_wa,
            "created_at": self.created_at.isoformat() if self.created_at else None
        }


class Jasa(db.Model):
    __tablename__ = "jasa"

    id = db.Column(db.Integer, primary_key=True)
    slug = db.Column(db.String(50), unique=True, nullable=False)
    nama = db.Column(db.String(100), nullable=False)
    deskripsi = db.Column(db.Text, nullable=False)
    harga = db.Column(db.Integer, nullable=False)
    estimasi_hari = db.Column(db.Integer, nullable=False, default=1)
    aktif = db.Column(db.Boolean, nullable=False, default=True)

    def to_dict(self):
        return {
            "id": self.id,
            "slug": self.slug,
            "nama": self.nama,
            "deskripsi": self.deskripsi,
            "harga": self.harga,
            "estimasi_hari": self.estimasi_hari,
            "aktif": self.aktif
        }


class Pesanan(db.Model):
    __tablename__ = "pesanan"

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.String(64), unique=True, nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    jasa_id = db.Column(db.Integer, db.ForeignKey("jasa.id"), nullable=False)
    gaya = db.Column(db.String(120), nullable=True)
    jumlah_foto = db.Column(db.Integer, nullable=False, default=1)
    catatan = db.Column(db.Text, nullable=False)

    # Bahan foto dari klien (bisa upload langsung ke Cloudinary, link Drive, atau keduanya)
    photos = db.Column(db.JSON, nullable=False, default=list)
    drive_link = db.Column(db.Text, nullable=True)

    total_harga = db.Column(db.Integer, nullable=False)
    status_pembayaran = db.Column(
        db.String(30), nullable=False, default="belum_bayar")
    status_pengerjaan = db.Column(
        db.String(30), nullable=False, default="menunggu_pembayaran")

    snap_token = db.Column(db.String(255), nullable=True)
    redirect_url = db.Column(db.Text, nullable=True)

    # Hasil editan dari admin/editor
    result_url = db.Column(db.Text, nullable=True)
    result_drive_link = db.Column(db.Text, nullable=True)

    waktu = db.Column(db.DateTime(timezone=True),
                      default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc)
    )

    user = db.relationship("User", backref="pesanan")
    jasa = db.relationship("Jasa", backref="pesanan")
    uploaded_files = db.relationship(
        "UploadedFile",
        backref="pesanan",
        lazy="selectin",
        order_by="UploadedFile.id.asc()"
    )

    def to_dict(self):
        result_files = [
            {"public_id": f.public_id, "secure_url": f.secure_url}
            for f in (self.uploaded_files or [])
            if f.tipe == "hasil"
        ]
        return {
            "id": self.id,
            "order_id": self.order_id,
            "user_id": self.user_id,
            "pelanggan": {
                "nama": self.user.nama,
                "email": self.user.email,
                "no_wa": self.user.no_wa
            } if self.user else None,
            "jasa": self.jasa.to_dict() if self.jasa else None,
            "gaya": self.gaya,
            "jumlah_foto": self.jumlah_foto,
            "catatan": self.catatan,
            "photos": self.photos or [],
            "drive_link": self.drive_link,
            "total_harga": self.total_harga,
            "status_pembayaran": self.status_pembayaran,
            "status_pengerjaan": self.status_pengerjaan,
            "snap_token": self.snap_token,
            "redirect_url": self.redirect_url,
            "result_url": self.result_url,
            "result_files": result_files,
            "result_drive_link": self.result_drive_link,
            "waktu": self.waktu.isoformat() if self.waktu else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None
        }


class UploadedFile(db.Model):
    """Melacak file yang diunggah ke Cloudinary agar file yatim (orphan) bisa dibersihkan."""
    __tablename__ = "uploaded_files"

    id = db.Column(db.Integer, primary_key=True)
    public_id = db.Column(db.String(255), unique=True, nullable=False)
    secure_url = db.Column(db.Text, nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    pesanan_id = db.Column(db.Integer, db.ForeignKey("pesanan.id"), nullable=True)
    tipe = db.Column(db.String(20), nullable=False, default="bahan")
    created_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )
