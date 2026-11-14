/*
 * Halaman Daftar Akun
 */
(() => {

    // Jika pengguna sudah login, arahkan ke halaman tujuan
    if (Auth.pengguna()) {
        return location.replace(Auth.tujuan());
    }


    // Mengambil elemen form dan pesan kesalahan
    const form = document.getElementById("formDaftar");
    const galat = document.getElementById("galat");


    // Mengatur tautan menuju halaman login
    document.getElementById("keLogin").href =
        "login.html" + location.search;


    // Menangani pengiriman form pendaftaran
    form.addEventListener("submit", async (e) => {

        e.preventDefault();

        try {

            // Memeriksa kesesuaian kata sandi dan konfirmasi
            if (form.password.value !== form.konfirmasi.value) {
                throw new Error("Konfirmasi kata sandi tidak sama.");
            }


            // Memproses pendaftaran akun
            await Auth.daftar({
                nama: form.nama.value,
                email: form.email.value,
                password: form.password.value
            });


            // Mengarahkan pengguna ke halaman tujuan
            location.href = Auth.tujuan();

        } catch (err) {

            // Menampilkan pesan kesalahan
            galat.textContent = err.message;
            galat.classList.remove("d-none");

        }

    });

})();