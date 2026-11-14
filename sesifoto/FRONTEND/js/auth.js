/*
 * Auth: login, daftar, dan penjaga halaman.
 *
 * CATATAN:
 * Data disimpan di localStorage browser (mode demo tanpa server).
 * Untuk keamanan sungguhan, ganti isi fungsi daftar/masuk/keluar
 * dengan panggilan API backend.
 */

const Auth = {

    // Nama key untuk penyimpanan localStorage
    KUNCI_PENGGUNA: "sesifoto_pengguna",
    KUNCI_SESI: "sesifoto_sesi",


    // Mengambil daftar pengguna dari localStorage
    _daftarPengguna() {

        try {
            return JSON.parse(
                localStorage.getItem(this.KUNCI_PENGGUNA)
            ) || [];

        } catch {
            return [];
        }

    },


    // Mengubah teks menjadi hash SHA-256
    async _hash(teks) {

        if (window.crypto && crypto.subtle) {

            const buf = await crypto.subtle.digest(
                "SHA-256",
                new TextEncoder().encode(teks)
            );

            return [...new Uint8Array(buf)]
                .map((b) => b.toString(16).padStart(2, "0"))
                .join("");

        }

        // Cadangan bila crypto.subtle tidak tersedia
        return btoa(
            unescape(
                encodeURIComponent(teks)
            )
        );

    },


    // Mendaftarkan pengguna baru
    async daftar({ nama, email, password }) {

        nama = nama.trim();
        email = email.trim().toLowerCase();


        // Validasi nama
        if (nama.length < 2) {
            throw new Error("Nama minimal 2 karakter.");
        }


        // Validasi format email
        if (!/^\S+@\S+\.\S+$/.test(email)) {
            throw new Error("Format email tidak valid.");
        }


        // Validasi kata sandi
        if (password.length < 6) {
            throw new Error("Kata sandi minimal 6 karakter.");
        }


        // Mengambil seluruh data pengguna
        const semua = this._daftarPengguna();


        // Memeriksa apakah email sudah terdaftar
        if (semua.some((u) => u.email === email)) {
            throw new Error(
                "Email sudah terdaftar. Silakan masuk."
            );
        }


        // Menyimpan pengguna baru
        semua.push({
            nama,
            email,
            hash: await this._hash(email + password)
        });


        // Menyimpan data pengguna dan sesi login
        localStorage.setItem(
            this.KUNCI_PENGGUNA,
            JSON.stringify(semua)
        );

        localStorage.setItem(
            this.KUNCI_SESI,
            email
        );

    },


    // Memproses login pengguna
    async masuk(email, password) {

        email = email.trim().toLowerCase();

        const hash = await this._hash(email + password);


        // Mencari pengguna berdasarkan email dan hash password
        const ada = this._daftarPengguna().find(
            (u) => u.email === email && u.hash === hash
        );


        // Menampilkan error jika data tidak cocok
        if (!ada) {
            throw new Error("Email atau kata sandi salah.");
        }


        // Menyimpan sesi login
        localStorage.setItem(
            this.KUNCI_SESI,
            email
        );

    },


    // Keluar dari akun
    keluar() {

        localStorage.removeItem(this.KUNCI_SESI);

        location.href = "index.html";

    },


    /**
     * Mengambil informasi pengguna yang sedang login.
     * Mengembalikan null jika belum login.
     */
    pengguna() {

        const email = localStorage.getItem(this.KUNCI_SESI);

        const u = email && this._daftarPengguna().find(
            (x) => x.email === email
        );

        return u
            ? { nama: u.nama, email: u.email }
            : null;

    },


    /**
     * Mengalihkan pengguna ke halaman login
     * bila belum memiliki sesi login.
     */
    wajibLogin() {

        if (this.pengguna()) return;


        // Mencegah halaman sempat terlihat
        document.documentElement.style.display = "none";


        // Mengambil nama halaman saat ini
        const halaman = location.pathname.split("/").pop() || "index.html";


        // Mengalihkan ke halaman login
        location.replace(
            "login.html?next=" + encodeURIComponent(halaman)
        );

    },


    /**
     * Menentukan halaman tujuan setelah login.
     * Hanya menerima file .html lokal untuk mencegah open redirect.
     */
    tujuan() {

        const next = new URLSearchParams(location.search).get("next");

        return next && /^[a-z0-9-]+\.html$/i.test(next)
            ? next
            : "index.html";

    },

};


// Menjalankan penjaga halaman jika atribut data-wajib-login tersedia
if (document.documentElement.hasAttribute("data-wajib-login")) {
    Auth.wajibLogin();
}