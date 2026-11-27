import csv
import io
import json
import math
import os
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

from flask import Flask, jsonify, render_template, request
from openpyxl import load_workbook
from openpyxl.utils.datetime import from_excel


ROOT = Path(__file__).resolve().parent
DATABASE = Path(os.environ.get("DATABASE_PATH", ROOT / "data" / "tempe.db"))
app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024


def connect_db():
    DATABASE.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DATABASE)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


@contextmanager
def database():
    db = connect_db()
    try:
        with db:
            yield db
    finally:
        db.close()


def initialize_db():
    with database() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS data_penjualan (
                id_data INTEGER PRIMARY KEY AUTOINCREMENT,
                tanggal TEXT NOT NULL UNIQUE,
                jumlah_terjual INTEGER NOT NULL CHECK (jumlah_terjual > 0)
            );
            CREATE TABLE IF NOT EXISTS parameter_sistem (
                id_parameter INTEGER PRIMARY KEY AUTOINCREMENT,
                d1 INTEGER NOT NULL,
                d2 INTEGER NOT NULL,
                jumlah_uji INTEGER NOT NULL,
                jumlah_data INTEGER NOT NULL,
                k INTEGER NOT NULL,
                panjang_kelas REAL NOT NULL,
                mode TEXT NOT NULL,
                snapshot_json TEXT NOT NULL,
                ramalan_berikutnya INTEGER NOT NULL,
                tanggal_ramalan TEXT NOT NULL,
                dibuat_pada TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS hasil_peramalan (
                id_hasil INTEGER PRIMARY KEY AUTOINCREMENT,
                id_data INTEGER REFERENCES data_penjualan(id_data) ON DELETE SET NULL,
                id_parameter INTEGER NOT NULL REFERENCES parameter_sistem(id_parameter) ON DELETE CASCADE,
                tanggal TEXT NOT NULL,
                aktual INTEGER NOT NULL,
                ramalan INTEGER NOT NULL,
                ape REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_hasil_parameter
                ON hasil_peramalan(id_parameter);
            CREATE TABLE IF NOT EXISTS evaluasi_akurasi (
                id_evaluasi INTEGER PRIMARY KEY AUTOINCREMENT,
                id_parameter INTEGER NOT NULL UNIQUE
                    REFERENCES parameter_sistem(id_parameter) ON DELETE CASCADE,
                mape_latih REAL NOT NULL,
                mape_uji REAL NOT NULL,
                kategori TEXT NOT NULL
            );
            """
        )


def error(message, status=400):
    return jsonify({"error": message}), status


def parse_integer(value, label, minimum, maximum=None):
    if isinstance(value, bool):
        raise ValueError(f"{label} harus berupa bilangan bulat.")
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{label} harus berupa bilangan bulat.") from None
    if not math.isfinite(numeric) or not numeric.is_integer():
        raise ValueError(f"{label} harus berupa bilangan bulat.")
    integer = int(numeric)
    if integer < minimum or (maximum is not None and integer > maximum):
        if maximum is None:
            raise ValueError(f"{label} minimal {minimum}.")
        raise ValueError(f"{label} harus antara {minimum} dan {maximum}.")
    return integer


def parse_date(value):
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value or "").strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError(f"Tanggal tidak valid: {text or '(kosong)'}")


def parse_sales_rows(rows):
    parsed = []
    for line_number, row in enumerate(rows, start=1):
        if not row or all(value in (None, "") for value in row):
            continue
        first = str(row[0] or "").strip().lower()
        if first in ("tanggal", "date"):
            continue
        try:
            day = parse_date(row[0])
            raw_amount = str(row[1] or "").strip().replace(",", ".")
            amount_float = float(raw_amount)
            if not math.isfinite(amount_float) or amount_float <= 0 or not amount_float.is_integer():
                raise ValueError("jumlah terjual harus berupa bilangan bulat lebih dari 0")
            parsed.append({"tanggal": day, "jumlah_terjual": int(amount_float)})
        except (IndexError, TypeError, ValueError) as exc:
            raise ValueError(f"Baris {line_number}: {exc}") from exc
    if not parsed:
        raise ValueError("Tidak ada baris data valid untuk diimpor.")
    dates = [row["tanggal"] for row in parsed]
    if len(set(dates)) != len(dates):
        raise ValueError("Tanggal yang sama muncul lebih dari sekali dalam file.")
    return sorted(parsed, key=lambda row: row["tanggal"])


def read_upload(file):
    filename = (file.filename or "").lower()
    content = file.read()
    if not content:
        raise ValueError("File yang dipilih kosong.")
    if filename.endswith((".xlsx", ".xlsm")):
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        if "FUZZIFIKASI" in workbook.sheetnames:
            worksheet = workbook["FUZZIFIKASI"]
            rows = [
                (row[1], row[2])
                for row in worksheet.iter_rows(min_row=6, values_only=True)
                if len(row) >= 3
            ]
        else:
            worksheet = workbook.active
            rows = list(worksheet.iter_rows(values_only=True))
        rows = [
            (from_excel(row[0], workbook.epoch), *row[1:])
            if row and isinstance(row[0], (int, float)) and not isinstance(row[0], bool)
            else row
            for row in rows
        ]
        workbook.close()
        return parse_sales_rows(rows)
    if filename.endswith(".csv") or not filename:
        text = content.decode("utf-8-sig")
        try:
            dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        return parse_sales_rows(csv.reader(io.StringIO(text), dialect))
    raise ValueError("Format file tidak didukung. Gunakan CSV atau Excel .xlsx.")


def mape_category(value):
    if value < 0.1:
        return "Sangat akurat"
    if value < 0.2:
        return "Akurat"
    if value < 0.5:
        return "Cukup akurat"
    return "Tidak akurat"


def calculate_forecast(values, test_size, d1, d2):
    count = len(values)
    if count < 3:
        raise ValueError("Tambahkan minimal 3 hari data sebelum menjalankan peramalan.")
    if not 1 <= test_size <= count - 2:
        raise ValueError("Jumlah data uji harus antara 1 dan jumlah data dikurangi 2.")

    train_size = count - test_size
    train = values[:train_size]
    lower = min(train) - d1
    upper = max(train) + d2
    classes = max(1, math.ceil(1 + 3.322 * math.log10(train_size)))
    width = (upper - lower) / classes
    midpoints = [lower + (index + 0.5) * width for index in range(classes)]

    def fuzzy_index(value):
        index = int((value - lower) / width)
        return min(classes - 1, max(0, index))

    fuzzy = [fuzzy_index(value) for value in values]
    transitions = [[0] * classes for _ in range(classes)]
    for index in range(1, train_size):
        transitions[fuzzy[index - 1]][fuzzy[index]] += 1

    totals = [sum(row) for row in transitions]
    weighted_forecasts = []
    rounded_forecasts = []
    for index, row in enumerate(transitions):
        total = totals[index]
        forecast = (
            sum(amount * midpoints[target] for target, amount in enumerate(row)) / total
            if total
            else midpoints[index]
        )
        weighted_forecasts.append(forecast)
        rounded_forecasts.append(math.floor(forecast + 0.5))

    normalized = [
        [amount / totals[index] if totals[index] else 0 for amount in row]
        for index, row in enumerate(transitions)
    ]
    predictions = []
    train_ape = []
    test_ape = []
    for index in range(1, count):
        actual = values[index]
        forecast = rounded_forecasts[fuzzy[index - 1]]
        ape = abs(actual - forecast) / actual
        is_test = index >= train_size
        predictions.append(
            {
                "index": index,
                "actual": actual,
                "fuzzy_class": fuzzy[index - 1] + 1,
                "forecast": forecast,
                "error": actual - forecast,
                "ape": ape,
                "is_test": is_test,
            }
        )
        (test_ape if is_test else train_ape).append(ape)

    last_class = fuzzy[-1]
    return {
        "train_size": train_size,
        "test_size": test_size,
        "d1": d1,
        "d2": d2,
        "lower": lower,
        "upper": upper,
        "classes": classes,
        "class_width": width,
        "bounds": [
            {"class": index + 1, "lower": lower + index * width,
             "upper": lower + (index + 1) * width, "midpoint": midpoints[index]}
            for index in range(classes)
        ],
        "transitions": transitions,
        "transition_totals": totals,
        "normalized": normalized,
        "weighted_forecasts": weighted_forecasts,
        "rounded_forecasts": rounded_forecasts,
        "predictions": predictions,
        "mape_train": sum(train_ape) / len(train_ape) if train_ape else 0,
        "mape_test": sum(test_ape) / len(test_ape) if test_ape else 0,
        "next_forecast": rounded_forecasts[last_class],
        "last_class": last_class + 1,
    }


def read_sales(db):
    return db.execute(
        "SELECT id_data, tanggal, jumlah_terjual FROM data_penjualan ORDER BY tanggal"
    ).fetchall()


def forecast_summary(row):
    return {
        "id_parameter": row["id_parameter"],
        "d1": row["d1"],
        "d2": row["d2"],
        "jumlah_uji": row["jumlah_uji"],
        "jumlah_data": row["jumlah_data"],
        "k": row["k"],
        "panjang_kelas": row["panjang_kelas"],
        "mode": row["mode"],
        "dibuat_pada": row["dibuat_pada"],
        "mape_latih": row["mape_latih"],
        "mape_uji": row["mape_uji"],
        "kategori": row["kategori"],
        "ramalan_berikutnya": row["ramalan_berikutnya"],
        "tanggal_ramalan": row["tanggal_ramalan"],
    }


@app.get("/")
def home():
    return render_template("index.html")


@app.get("/api/dashboard")
def dashboard():
    with database() as db:
        sales = read_sales(db)
        latest = db.execute(
            """
            SELECT p.*, e.mape_latih, e.mape_uji, e.kategori
            FROM parameter_sistem p
            JOIN evaluasi_akurasi e USING (id_parameter)
            ORDER BY p.id_parameter DESC LIMIT 1
            """
        ).fetchone()
    return jsonify(
        {
            "jumlah_data": len(sales),
            "data_terbaru": dict(sales[-1]) if sales else None,
            "sales": [dict(row) for row in sales[-60:]],
            "latest_forecast": forecast_detail(latest["id_parameter"]) if latest else None,
        }
    )


@app.get("/api/sales")
def list_sales():
    page = max(1, request.args.get("page", 1, type=int))
    per_page = min(100, max(1, request.args.get("per_page", 12, type=int)))
    with database() as db:
        total = db.execute("SELECT COUNT(*) FROM data_penjualan").fetchone()[0]
        rows = db.execute(
            "SELECT id_data, tanggal, jumlah_terjual FROM data_penjualan "
            "ORDER BY tanggal DESC LIMIT ? OFFSET ?",
            (per_page, (page - 1) * per_page),
        ).fetchall()
    return jsonify({"items": [dict(row) for row in rows], "total": total, "page": page, "per_page": per_page})


@app.post("/api/sales")
def add_sale():
    body = request.get_json(silent=True) or {}
    try:
        day = parse_date(body.get("tanggal"))
        amount = parse_integer(body.get("jumlah_terjual"), "Jumlah terjual", 1)
        with database() as db:
            db.execute(
                "INSERT INTO data_penjualan (tanggal, jumlah_terjual) VALUES (?, ?)",
                (day, amount),
            )
    except sqlite3.IntegrityError:
        return error("Data untuk tanggal tersebut sudah ada.", 409)
    except (TypeError, ValueError) as exc:
        return error(str(exc) or "Masukkan tanggal dan jumlah terjual yang valid.")
    return jsonify({"message": "Data penjualan berhasil ditambahkan."}), 201


@app.delete("/api/sales/<int:sale_id>")
def delete_sale(sale_id):
    with database() as db:
        cursor = db.execute("DELETE FROM data_penjualan WHERE id_data = ?", (sale_id,))
    if cursor.rowcount == 0:
        return error("Data penjualan tidak ditemukan.", 404)
    return jsonify({"message": "Data penjualan berhasil dihapus."})


@app.post("/api/import/preview")
def import_preview():
    file = request.files.get("file")
    if not file:
        return error("Pilih file CSV atau Excel terlebih dahulu.")
    try:
        rows = read_upload(file)
    except (UnicodeDecodeError, ValueError, OSError) as exc:
        return error(str(exc))
    return jsonify({"items": rows, "total": len(rows), "preview": rows[:10]})


@app.post("/api/import")
def import_sales():
    body = request.get_json(silent=True) or {}
    rows = body.get("items")
    mode = body.get("mode", "append")
    if mode not in ("append", "replace") or not isinstance(rows, list) or not rows:
        return error("Data impor atau mode impor tidak valid.")
    try:
        parsed = parse_sales_rows(
            [[row.get("tanggal"), row.get("jumlah_terjual")] for row in rows]
        )
    except (AttributeError, TypeError, ValueError) as exc:
        return error(str(exc))
    try:
        with database() as db:
            if mode == "replace":
                db.execute("DELETE FROM data_penjualan")
            db.executemany(
                """
                INSERT INTO data_penjualan (tanggal, jumlah_terjual) VALUES (?, ?)
                ON CONFLICT(tanggal) DO UPDATE SET jumlah_terjual = excluded.jumlah_terjual
                """,
                [(row["tanggal"], row["jumlah_terjual"]) for row in parsed],
            )
    except sqlite3.Error:
        app.logger.exception("Gagal menyimpan data impor")
        return error("Data gagal disimpan ke database.", 500)
    return jsonify({"message": f"{len(parsed)} baris berhasil disimpan.", "total": len(parsed)})


@app.post("/api/forecasts")
def create_forecast():
    body = request.get_json(silent=True) or {}
    try:
        test_size = parse_integer(body.get("jumlah_uji", 1), "Jumlah data uji", 1, 365)
        mode = body.get("mode", "statis")
        with database() as db:
            sales = read_sales(db)
            if len(sales) < 3:
                raise ValueError("Tambahkan minimal 3 hari data sebelum menjalankan peramalan.")
            values = [row["jumlah_terjual"] for row in sales]
            if mode == "dinamis":
                candidates = [
                    (calculate_forecast(values, test_size, d1, d2), d1, d2)
                    for d1 in range(1, 11)
                    for d2 in range(1, 11)
                ]
                result, d1, d2 = min(candidates, key=lambda item: item[0]["mape_train"])
            elif mode == "statis":
                d1 = parse_integer(body.get("d1", 2), "D1", 0, 100000)
                d2 = parse_integer(body.get("d2", 1), "D2", 0, 100000)
                result = calculate_forecast(values, test_size, d1, d2)
            else:
                raise ValueError("Mode peramalan tidak dikenal.")

            cursor = db.execute(
                """
                INSERT INTO parameter_sistem
                    (d1, d2, jumlah_uji, jumlah_data, k, panjang_kelas, mode,
                     snapshot_json, ramalan_berikutnya, tanggal_ramalan)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    d1,
                    d2,
                    test_size,
                    len(sales),
                    result["classes"],
                    result["class_width"],
                    mode,
                    json.dumps(
                        [
                            {"tanggal": row["tanggal"], "jumlah_terjual": row["jumlah_terjual"]}
                            for row in sales
                        ]
                    ),
                    result["next_forecast"],
                    (date.fromisoformat(sales[-1]["tanggal"]) + timedelta(days=1)).isoformat(),
                ),
            )
            parameter_id = cursor.lastrowid
            for prediction in result["predictions"]:
                target = sales[prediction["index"]]
                db.execute(
                    """
                    INSERT INTO hasil_peramalan
                        (id_data, id_parameter, tanggal, aktual, ramalan, ape)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        target["id_data"],
                        parameter_id,
                        target["tanggal"],
                        prediction["actual"],
                        prediction["forecast"],
                        prediction["ape"],
                    ),
                )
            db.execute(
                """
                INSERT INTO evaluasi_akurasi
                    (id_parameter, mape_latih, mape_uji, kategori)
                VALUES (?, ?, ?, ?)
                """,
                (
                    parameter_id,
                    result["mape_train"],
                    result["mape_test"],
                    mape_category(result["mape_test"]),
                ),
            )
        return jsonify(forecast_detail(parameter_id)), 201
    except (TypeError, ValueError) as exc:
        return error(str(exc))


def forecast_detail(parameter_id):
    with database() as db:
        run = db.execute(
            """
            SELECT p.*, e.mape_latih, e.mape_uji, e.kategori
            FROM parameter_sistem p
            JOIN evaluasi_akurasi e USING (id_parameter)
            WHERE p.id_parameter = ?
            """,
            (parameter_id,),
        ).fetchone()
        if not run:
            return None
        records = db.execute(
            """
            SELECT h.tanggal, h.aktual, h.ramalan, h.ape
            FROM hasil_peramalan h
            WHERE h.id_parameter = ? ORDER BY h.tanggal
            """,
            (parameter_id,),
        ).fetchall()
    snapshot = json.loads(run["snapshot_json"])
    try:
        result = calculate_forecast(
            [row["jumlah_terjual"] for row in snapshot],
            run["jumlah_uji"],
            run["d1"],
            run["d2"],
        )
    except ValueError:
        result = None
    record_by_date = {row["tanggal"]: row for row in records}
    predictions = []
    if result:
        for prediction in result["predictions"]:
            day = snapshot[prediction["index"]]["tanggal"]
            stored = record_by_date.get(day)
            if stored:
                predictions.append(
                    {
                        **prediction,
                        "tanggal": day,
                        "actual": stored["aktual"],
                        "forecast": stored["ramalan"],
                        "ape": stored["ape"],
                    }
                )
    return {
        **forecast_summary(run),
        **(
            {
                key: result[key]
                for key in (
                    "lower", "upper", "bounds", "transitions", "transition_totals",
                    "normalized", "weighted_forecasts", "rounded_forecasts", "last_class",
                )
            }
            if result
            else {}
        ),
        "predictions": predictions,
        "train_size": run["jumlah_data"] - run["jumlah_uji"],
    }


@app.get("/api/forecasts")
def list_forecasts():
    with database() as db:
        rows = db.execute(
            """
            SELECT p.*, e.mape_latih, e.mape_uji, e.kategori,
                   p.ramalan_berikutnya AS ramalan_berikutnya
            FROM parameter_sistem p
            JOIN evaluasi_akurasi e USING (id_parameter)
            ORDER BY p.id_parameter DESC
            """
        ).fetchall()
    result = []
    for row in rows:
        result.append(forecast_summary(row))
    return jsonify(result)


@app.get("/api/forecasts/<int:parameter_id>")
def get_forecast(parameter_id):
    result = forecast_detail(parameter_id)
    if not result:
        return error("Riwayat peramalan tidak ditemukan.", 404)
    return jsonify(result)


@app.delete("/api/forecasts/<int:parameter_id>")
def delete_forecast(parameter_id):
    with database() as db:
        cursor = db.execute("DELETE FROM parameter_sistem WHERE id_parameter = ?", (parameter_id,))
    if cursor.rowcount == 0:
        return error("Riwayat peramalan tidak ditemukan.", 404)
    return jsonify({"message": "Riwayat peramalan berhasil dihapus."})


@app.get("/api/evaluations/<int:parameter_id>")
def get_evaluation(parameter_id):
    result = forecast_detail(parameter_id)
    if not result:
        return error("Hasil evaluasi tidak ditemukan.", 404)
    with database() as db:
        run = db.execute(
            "SELECT snapshot_json FROM parameter_sistem WHERE id_parameter = ?",
            (parameter_id,),
        ).fetchone()
    values = [row["jumlah_terjual"] for row in json.loads(run["snapshot_json"])]
    matrix = []
    for d1 in range(1, 11):
        row = []
        for d2 in range(1, 11):
            try:
                row.append(calculate_forecast(values, result["jumlah_uji"], d1, d2)["mape_train"])
            except ValueError:
                row.append(None)
        matrix.append(row)
    result["parameter_matrix"] = matrix
    return jsonify(result)


@app.errorhandler(413)
def file_too_large(_exc):
    return error("Ukuran file maksimal 20 MB.", 413)


initialize_db()


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1", host="127.0.0.1", port=5000)
