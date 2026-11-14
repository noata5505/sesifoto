/*
 * Halaman Masuk
 */

(() => {

    // Jika pengguna sudah login, arahkan ke halaman tujuan
    if (Auth.pengguna()) {
        return location.replace(Auth.tujuan());
    }


    // Mengambil elemen form dan pesan kesalahan
    const form = document.getElementById("formLogin");
    const galat = document.getElementById("galat");


    // Mengatur tautan menuju halaman pendaftaran
    document.getElementById("keDaftar").href =
        "daftar.html" + location.search;


    // Menangani pengiriman form login
    form.addEventListener("submit", async (e) => {

        e.preventDefault();

        try {

            // Memproses autentikasi pengguna
            await Auth.masuk(
                form.email.value,
                form.password.value
            );


            // Mengarahkan pengguna setelah berhasil login
            location.href = Auth.tujuan();

        } catch (err) {

            // Menampilkan pesan kesalahan jika login gagal
            galat.textContent = err.message;
            galat.classList.remove("d-none");

        }

    });

})();