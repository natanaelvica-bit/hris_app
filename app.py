from flask import Flask, render_template, request, redirect, session, send_file
import mysql.connector
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
import io
from datetime import timedelta

app = Flask(__name__)
app.secret_key = "secret123"

# ================= DATABASE =================
def get_db():
    return mysql.connector.connect(
        host="localhost",
        user="root",
        password="",
        database="absensi_gaji_karyawan"
    )

POTONGAN_TERLAMBAT = 50000

# ================= LOGIN =================
@app.route("/", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        db = get_db()
        cursor = db.cursor(dictionary=True, buffered=True)

        cursor.execute(
            "SELECT * FROM users WHERE username=%s AND password=%s",
            (request.form["username"], request.form["password"])
        )
        user = cursor.fetchone()

        cursor.close()
        db.close()

        if user:
            session["username"] = user["username"]
            session["role"] = user["role"]
            return redirect("/dashboard")

        return render_template("login.html", error="Username atau password salah")

    return render_template("login.html")

# ================= DASHBOARD =================
@app.route("/dashboard")
def dashboard():
    if "role" not in session:
        return redirect("/")

    data = {}
    if session.get("role") == "karyawan":
        db = get_db()
        cursor = db.cursor(dictionary=True, buffered=True)

        cursor.execute("""
            SELECT
                SUM(type='masuk') AS total_masuk,
                SUM(type='pulang') AS total_pulang
            FROM attendance
            WHERE username=%s
        """, (session["username"],))
        data = cursor.fetchone() or {}

        cursor.execute("""
            SELECT TIME(waktu) AS jam_masuk
            FROM attendance
            WHERE username=%s AND type='masuk' AND DATE(waktu)=CURDATE()
            LIMIT 1
        """, (session["username"],))

        today = cursor.fetchone()
        status = "Belum Absen"

        if today and today["jam_masuk"] > timedelta(hours=8):
            status = "Terlambat"
        elif today:
            status = "Tepat Waktu"

        data["status_hari_ini"] = status

        cursor.close()
        db.close()

    return render_template("dashboard.html", data=data)

# ================= ABSEN =================
@app.route("/absen_masuk")
def absen_masuk():
    if session.get("role") != "karyawan":
        return redirect("/dashboard")

    db = get_db()
    cursor = db.cursor(buffered=True)

    cursor.execute("""
        SELECT 1 FROM attendance
        WHERE username=%s AND type='masuk' AND DATE(waktu)=CURDATE()
    """, (session["username"],))

    if cursor.fetchone():
        cursor.close()
        db.close()
        return render_template("absen_result.html",
            status="warning",
            title="Sudah Absen Masuk",
            message="Anda sudah melakukan absen masuk hari ini.",
            icon="bi-info-circle"
        )

    cursor.execute(
        "INSERT INTO attendance (username, type) VALUES (%s, 'masuk')",
        (session["username"],)
    )
    db.commit()

    cursor.close()
    db.close()
    return render_template("absen_result.html",
        status="success",
        title="Absen Masuk Berhasil",
        message="Absensi masuk berhasil dicatat.",
        icon="bi-check-circle"
    )

@app.route("/absen_pulang")
def absen_pulang():
    if session.get("role") != "karyawan":
        return redirect("/dashboard")

    db = get_db()
    cursor = db.cursor(buffered=True)

    cursor.execute("""
        SELECT 1 FROM attendance
        WHERE username=%s AND type='pulang' AND DATE(waktu)=CURDATE()
    """, (session["username"],))

    if cursor.fetchone():
        cursor.close()
        db.close()
        return render_template("absen_result.html",
            status="warning",
            title="Sudah Absen Pulang",
            message="Anda sudah melakukan absen pulang hari ini.",
            icon="bi-info-circle"
        )

    cursor.execute(
        "INSERT INTO attendance (username, type) VALUES (%s, 'pulang')",
        (session["username"],)
    )
    db.commit()

    cursor.close()
    db.close()
    return render_template("absen_result.html",
        status="success",
        title="Absen Pulang Berhasil",
        message="Absensi pulang berhasil dicatat.",
        icon="bi-check-circle"
    )

# ================= RIWAYAT ABSENSI =================
@app.route("/riwayat_absensi")
def riwayat_absensi():
    if session.get("role") != "karyawan":
        return redirect("/dashboard")

    db = get_db()
    cursor = db.cursor(dictionary=True, buffered=True)

    cursor.execute("""
        SELECT DATE(waktu) AS tanggal, type, TIME(waktu) AS jam
        FROM attendance
        WHERE username=%s
        ORDER BY waktu DESC
    """, (session["username"],))

    data = cursor.fetchall()

    cursor.close()
    db.close()

    return render_template("riwayat_absensi.html", data=data)

# ================= HITUNG TERLAMBAT =================
def hitung_terlambat(username):
    db = get_db()
    cursor = db.cursor(dictionary=True, buffered=True)

    cursor.execute("""
        SELECT TIME(waktu) AS jam_masuk
        FROM attendance
        WHERE username=%s AND type='masuk'
          AND MONTH(waktu)=MONTH(CURDATE())
          AND YEAR(waktu)=YEAR(CURDATE())
    """, (username,))

    terlambat = sum(
        1 for r in cursor.fetchall()
        if r["jam_masuk"] > timedelta(hours=8)
    )

    cursor.close()
    db.close()
    return terlambat

# ================= SLIP GAJI =================
@app.route("/gaji")
def gaji():
    if session.get("role") != "karyawan":
        return redirect("/dashboard")

    username = session["username"]
    terlambat = hitung_terlambat(username)
    potongan = terlambat * POTONGAN_TERLAMBAT

    db = get_db()
    cursor = db.cursor(dictionary=True, buffered=True)

    cursor.execute("""
        SELECT e.nama, s.gaji_pokok, s.tunjangan
        FROM employees e
        JOIN users u ON u.username=%s
        JOIN salaries s ON e.position_id=s.position_id
        LIMIT 1
    """, (username,))
    g = cursor.fetchone()

    cursor.close()
    db.close()

    total = g["gaji_pokok"] + g["tunjangan"] - potongan

    return render_template("gaji.html", data={
        "nama": g["nama"],
        "gaji_pokok": g["gaji_pokok"],
        "tunjangan": g["tunjangan"],
        "terlambat": terlambat,
        "potongan": potongan,
        "total": total
    })

# ================= SLIP GAJI PDF =================
@app.route("/gaji/pdf")
def gaji_pdf():
    if session.get("role") != "karyawan":
        return redirect("/dashboard")

    username = session["username"]
    terlambat = hitung_terlambat(username)
    potongan = terlambat * POTONGAN_TERLAMBAT

    db = get_db()
    cursor = db.cursor(dictionary=True, buffered=True)

    cursor.execute("""
        SELECT e.nama, s.gaji_pokok, s.tunjangan
        FROM employees e
        JOIN users u ON u.username=%s
        JOIN salaries s ON e.position_id=s.position_id
        LIMIT 1
    """, (username,))
    g = cursor.fetchone()

    cursor.close()
    db.close()

    total = g["gaji_pokok"] + g["tunjangan"] - potongan

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)

    pdf.setFont("Helvetica-Bold", 16)
    pdf.drawString(180, 800, "SLIP GAJI BULANAN")

    pdf.setFont("Helvetica", 12)
    pdf.drawString(100, 740, f"Nama        : {g['nama']}")
    pdf.drawString(100, 710, f"Gaji Pokok  : Rp {g['gaji_pokok']:,}")
    pdf.drawString(100, 680, f"Tunjangan   : Rp {g['tunjangan']:,}")
    pdf.drawString(100, 650, f"Terlambat   : {terlambat} hari")
    pdf.drawString(100, 620, f"Potongan   : Rp {potongan:,}")
    pdf.drawString(100, 590, f"Total Gaji : Rp {total:,}")

    pdf.showPage()
    pdf.save()
    buffer.seek(0)

    return send_file(
        buffer,
        as_attachment=True,
        download_name="slip_gaji.pdf",
        mimetype="application/pdf"
    )

# ================= ADMIN PAYROLL =================
@app.route("/admin/payroll")
def admin_payroll():
    if session.get("role") != "admin":
        return redirect("/dashboard")

    db = get_db()
    cursor = db.cursor(dictionary=True, buffered=True)

    cursor.execute("""
        SELECT 
            e.nama,
            p.nama_jabatan,
            s.gaji_pokok,
            s.tunjangan
        FROM employees e
        JOIN positions p ON e.position_id = p.position_id
        JOIN salaries s ON p.position_id = s.position_id
        ORDER BY e.nama
    """)

    rows = cursor.fetchall()
    data = []

    for r in rows:
        total = r["gaji_pokok"] + r["tunjangan"]
        data.append({
            "nama": r["nama"],
            "nama_jabatan": r["nama_jabatan"],
            "gaji_pokok": r["gaji_pokok"],
            "tunjangan": r["tunjangan"],
            "potongan": 0,
            "terlambat": 0,
            "total": total
        })

    cursor.close()
    db.close()

    return render_template("admin_payroll.html", data=data)

# ================= LOGOUT =================
@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")

# ================= RUN =================
if __name__ == "__main__":
    app.run(debug=True)