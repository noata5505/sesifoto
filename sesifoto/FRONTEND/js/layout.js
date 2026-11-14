/*
 * Navbar dan Footer:
 * Digunakan bersama oleh semua halaman SesiFoto.
 */

(() => {

    // ---------- Menu Navigasi ----------

    const MENU = [
        ["index.html", "Beranda"],
        ["buat-pas-foto.html", "Buat Pas Foto"],
        ["ukuran-pas-foto.html", "Ukuran Pas Foto"],
        ["panduan.html", "Panduan"],
        ["faq.html", "FAQ"],
        ["tentang-kami.html", "Tentang Kami"],
        ["kontak.html", "Kontak"]
    ];


    // Mengambil nama halaman yang sedang dibuka
    const sekarang = location.pathname.split("/").pop() || "index.html";


    // Mengamankan teks agar tidak menghasilkan HTML berbahaya
    const esc = (t) => t.replace(/[&<>"']/g, (c) => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;"
    }[c]));


    // Membuat elemen link navigasi
    const link = ([href, nama]) => `
        <li class="nav-item">
            <a
                class="nav-link ${href === sekarang ? "active" : ""}"
                href="${href}"
            >
                ${nama}
            </a>
        </li>
    `;


    // ---------- Informasi Akun Pengguna ----------

    const user = Auth.pengguna();

    const akun = user

        // Tampilan ketika pengguna sudah login
        ? `
            <div class="dropdown ms-lg-3">

                <button
                    class="btn btn-soft btn-sm dropdown-toggle"
                    data-bs-toggle="dropdown"
                >
                    <i class="bi bi-person-circle"></i>
                    ${esc(user.nama)}
                </button>

                <ul class="dropdown-menu dropdown-menu-end dropdown-menu-dark">

                    <li>
                        <span class="dropdown-item-text small muted">
                            ${esc(user.email)}
                        </span>
                    </li>

                    <li>
                        <button class="dropdown-item" id="btnKeluar">
                            <i class="bi bi-box-arrow-right"></i>
                            Keluar
                        </button>
                    </li>

                </ul>

            </div>
        `

        // Tampilan ketika pengguna belum login
        : `
            <a
                href="login.html"
                class="btn btn-accent btn-sm ms-lg-3"
            >
                Masuk
            </a>
        `;


    // ---------- Membuat Navbar ----------

    document.getElementById("navbar").innerHTML = `

        <nav class="navbar navbar-expand-lg navbar-sesi">

            <div class="container">

                <!-- Logo dan nama website -->
                <a class="navbar-brand" href="index.html">

                    <span class="brand-mark">
                        <i class="bi bi-camera-fill"></i>
                    </span>

                    Sesi<span class="brand-accent">Foto</span>

                </a>


                <!-- Tombol menu untuk perangkat mobile -->
                <button
                    class="navbar-toggler border-0"
                    data-bs-toggle="collapse"
                    data-bs-target="#menu"
                    aria-label="Menu"
                >
                    <i class="bi bi-list text-white fs-2"></i>
                </button>


                <!-- Daftar navigasi -->
                <div class="collapse navbar-collapse" id="menu">

                    <ul class="navbar-nav ms-auto align-items-lg-center">
                        ${MENU.map(link).join("")}
                    </ul>

                    ${akun}

                </div>

            </div>

        </nav>

    `;


    // ---------- Event Logout ----------

    const keluar = document.getElementById("btnKeluar");

    if (keluar) {
        keluar.addEventListener("click", () => Auth.keluar());
    }


    // ---------- Membuat Footer ----------

    document.getElementById("footer").innerHTML = `

        <div class="container">

            <div class="row g-4">

                <!-- Deskripsi website -->
                <div class="col-md-5">

                    <h3>SesiFoto</h3>

                    <p class="muted small">
                        Alat gratis untuk membuat pas foto dengan berbagai
                        ukuran, mode ijazah, hapus background, dan susunan
                        cetak A4. Semua diproses di browser kamu.
                    </p>

                </div>


                <!-- Navigasi footer -->
                <div class="col-6 col-md-2">

                    <h3>Navigasi</h3>

                    <a href="index.html">Beranda</a>
                    <a href="buat-pas-foto.html">Buat Pas Foto</a>
                    <a href="panduan.html">Panduan</a>
                    <a href="faq.html">FAQ</a>

                </div>


                <!-- Informasi footer -->
                <div class="col-6 col-md-2">

                    <h3>Informasi</h3>

                    <a href="tentang-kami.html">Tentang Kami</a>
                    <a href="kontak.html">Kontak</a>
                    <a href="ukuran-pas-foto.html">Ukuran Pas Foto</a>

                </div>

            </div>


            <!-- Copyright -->
            <p
                class="muted small text-center border-top pt-3 mt-4 mb-0"
                style="border-color:var(--line)!important"
            >
                &copy; 2026 SesiFoto. Hak cipta dilindungi.
            </p>

        </div>

    `;

})();