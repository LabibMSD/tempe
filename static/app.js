const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const state = { page: "dashboard", salesPage: 1, perPage: 12, pendingImport: [], selectedForecast: null };
const titles = { dashboard: "Dashboard", data: "Data penjualan", import: "Import data", forecast: "Peramalan", history: "Histori peramalan", evaluation: "Evaluasi akurasi", design: "Perancangan sistem" };
const number = value => new Intl.NumberFormat("id-ID").format(value);
const decimal = value => new Intl.NumberFormat("id-ID", { maximumFractionDigits: 2 }).format(value);
const percent = value => `${decimal((value || 0) * 100)}%`;
const displayDate = value => value ? new Date(`${value}T00:00:00`).toLocaleDateString("id-ID", { day: "2-digit", month: "short", year: "numeric" }) : "—";
const escapeHtml = value => String(value ?? "").replace(/[&<>"']/g, char => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]);

async function api(url, options = {}) {
  const response = await fetch(url, options);
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.error || "Permintaan gagal. Coba lagi.");
  return body;
}

function notify(message, type = "success") {
  const box = $("#notice");
  box.className = `notice ${type}`;
  box.textContent = message;
  box.hidden = false;
  window.scrollTo({ top: 0, behavior: "smooth" });
  window.setTimeout(() => { box.hidden = true; }, 5000);
}

function intro(title, subtitle, action = "") {
  return `<div class="page-intro"><div><h2>${title}</h2><p>${subtitle}</p></div>${action}</div>`;
}

function statCard(label, value, foot, icon) {
  return `<div class="stat-card"><span class="stat-icon">${icon}</span><div class="stat-label">${label}</div><div class="stat-value">${value}</div><div class="stat-foot">${foot}</div></div>`;
}

function chart(sales, predictions = []) {
  if (!sales.length) return `<div class="empty-state"><strong>Belum ada data penjualan</strong>Tambahkan atau impor data historis untuk melihat grafik.</div>`;
  const width = 720, height = 220, pad = { l: 38, r: 12, t: 12, b: 28 };
  const min = Math.min(...sales.map(x => x.jumlah_terjual), ...predictions.map(x => x.forecast)) - 2;
  const max = Math.max(...sales.map(x => x.jumlah_terjual), ...predictions.map(x => x.forecast)) + 2;
  const x = index => pad.l + (sales.length < 2 ? 0 : index * (width - pad.l - pad.r) / (sales.length - 1));
  const y = value => pad.t + (max === min ? 0.5 : (max - value) / (max - min)) * (height - pad.t - pad.b);
  const points = sales.map((item, index) => `${x(index)},${y(item.jumlah_terjual)}`).join(" ");
  const predictionPoints = predictions.map(row => {
    const index = sales.findIndex(item => item.tanggal === row.tanggal);
    return index < 0 ? null : `${x(index)},${y(row.forecast)}`;
  }).filter(Boolean).join(" ");
  const grid = [0, 1, 2, 3].map(step => {
    const value = min + (max - min) * step / 3;
    return `<line class="grid-line" x1="${pad.l}" x2="${width - pad.r}" y1="${y(value)}" y2="${y(value)}"/><text x="0" y="${y(value) + 3}">${Math.round(value)}</text>`;
  }).join("");
  return `<svg class="chart" viewBox="0 0 ${width} ${height}" role="img" aria-label="Grafik penjualan dan peramalan">${grid}<polyline class="actual" points="${points}"/>${predictionPoints ? `<polyline class="predicted" points="${predictionPoints}"/>` : ""}<text x="${pad.l}" y="${height - 5}">${displayDate(sales[0].tanggal)}</text><text x="${width - pad.r}" y="${height - 5}" text-anchor="end">${displayDate(sales.at(-1).tanggal)}</text></svg><div class="legend"><i></i>Penjualan aktual${predictionPoints ? "<i></i>Ramalan" : ""}</div>`;
}

function renderDashboard(data, history) {
  const latest = data.latest_forecast;
  const saleCount = data.jumlah_data;
  $("#page-dashboard").innerHTML = `${intro("Ringkasan usaha", "Pantau data penjualan dan performa peramalan tempe Anda.")}<div class="stat-grid">${statCard("Total data penjualan", number(saleCount), "Hari tercatat dalam database", "▤")}${statCard("Penjualan terakhir", data.data_terbaru ? `${number(data.data_terbaru.jumlah_terjual)} <small style="font-size:11px">bks</small>` : "—", data.data_terbaru ? displayDate(data.data_terbaru.tanggal) : "Belum ada data", "◷")}${statCard("MAPE data uji", latest ? percent(latest.mape_uji) : "—", latest?.kategori || "Jalankan peramalan pertama", "⌁")}${statCard("Ramalan berikutnya", latest ? `${number(latest.ramalan_berikutnya)} <small style="font-size:11px">bks</small>` : "—", latest ? displayDate(latest.tanggal_ramalan) : "Belum ada hasil peramalan", "↗")}</div><div class="dashboard-grid"><div class="card"><div class="card-heading"><div><h3>Tren penjualan</h3><p>Data harian terbaru${saleCount ? ` · ${Math.min(60, saleCount)} hari` : ""}</p></div></div>${chart(data.sales, latest?.predictions || [])}</div><div class="card"><div class="card-heading"><div><h3>Akses cepat</h3><p>Kelola data dan jalankan analisis</p></div></div><div class="quick-links"><a class="quick-link" href="#data"><span>Data penjualan<small>Tambah atau hapus catatan harian</small></span><b>›</b></a><a class="quick-link" href="#import"><span>Import data<small>Unggah file CSV atau Excel</small></span><b>›</b></a><a class="quick-link" href="#forecast"><span>Mulai peramalan<small>Proses data dengan FTS Cheng</small></span><b>›</b></a><a class="quick-link" href="#history"><span>Histori peramalan<small>${history.length} proses tersimpan</small></span><b>›</b></a></div></div></div>`;
}

async function renderData() {
  const result = await api(`/api/sales?page=${state.salesPage}&per_page=${state.perPage}`);
  const pages = Math.max(1, Math.ceil(result.total / state.perPage));
  const rows = result.items.map((row, index) => `<tr><td>${number((state.salesPage - 1) * state.perPage + index + 1)}</td><td>${displayDate(row.tanggal)}</td><td class="right">${number(row.jumlah_terjual)} bks</td><td class="right"><button class="btn danger" data-delete-sale="${row.id_data}">Hapus</button></td></tr>`).join("");
  $("#page-data").innerHTML = `${intro("Data historis penjualan", "Kelola catatan penjualan harian yang menjadi sumber peramalan.", '<a href="#import" class="btn secondary" style="display:inline-flex;align-items:center;text-decoration:none">Import data</a>')}<div class="card"><form id="sale-form" class="form-row"><label class="field">Tanggal<input name="tanggal" type="date" required></label><label class="field">Jumlah terjual (bungkus)<input name="jumlah_terjual" type="number" min="1" step="1" placeholder="contoh: 95" required></label><button class="btn">Tambah data</button></form></div><div class="card"><div class="toolbar"><p>${number(result.total)} catatan tersimpan dalam database</p></div><div class="table-wrap"><table><thead><tr><th>No.</th><th>Tanggal</th><th class="right">Jumlah terjual</th><th class="right">Aksi</th></tr></thead><tbody>${rows || '<tr><td colspan="4" class="empty-state">Belum ada catatan penjualan.</td></tr>'}</tbody></table></div><div class="pagination"><button data-sales-page="${Math.max(1, state.salesPage - 1)}" ${state.salesPage <= 1 ? "disabled" : ""}>‹ Sebelumnya</button><span>Halaman ${state.salesPage} dari ${pages}</span><button data-sales-page="${Math.min(pages, state.salesPage + 1)}" ${state.salesPage >= pages ? "disabled" : ""}>Berikutnya ›</button></div></div>`;
}

function renderImport() {
  $("#page-import").innerHTML = `${intro("Import data penjualan", "Unggah data historis dari Excel atau CSV dan periksa sebelum disimpan.")}<div class="card"><form id="import-form"><div class="file-drop"><div style="font-size:22px;color:#7592b0">⇧</div><strong>Pilih file penjualan</strong><input id="import-file" type="file" accept=".csv,.xlsx,.xlsm" required><p class="helper">Format kolom: tanggal, jumlah_terjual · Tanggal dapat memakai YYYY-MM-DD atau DD/MM/YYYY · Maksimal 20 MB</p><p class="helper">Workbook olah data dengan sheet FUZZIFIKASI akan mengambil kolom Tanggal dan Data Aktual.</p></div><div class="form-row" style="margin-top:14px"><label class="field">Jika tanggal sudah ada<select id="import-mode"><option value="append">Perbarui tanggal yang sama</option><option value="replace">Ganti seluruh data lama</option></select></label><button class="btn" type="submit">Pratinjau data</button></div></form></div><div id="import-preview"></div><div class="card"><h3>Contoh format CSV</h3><p class="helper">tanggal,jumlah_terjual<br>2026-11-01,95<br>2026-11-02,102</p></div>`;
}

function renderForecast() {
  $("#page-forecast").innerHTML = `${intro("Peramalan FTS Cheng", "Atur pembagian data latih dan data uji, lalu jalankan seluruh tahap perhitungan.")}<div class="card"><form id="forecast-form"><div class="form-row"><label class="field">Data uji (hari)<input name="jumlah_uji" type="number" min="1" value="1" required></label><label class="field">Mode D1 dan D2<select name="mode"><option value="statis">Statis (manual)</option><option value="dinamis">Dinamis (MAPE latih terkecil)</option></select></label><label class="field manual-param">D1<input name="d1" type="number" min="0" value="2"></label><label class="field manual-param">D2<input name="d2" type="number" min="0" value="1"></label><button class="btn" type="submit">Proses peramalan</button></div></form><p class="helper" style="margin-top:13px">Mode dinamis mencoba kombinasi D1 dan D2 dari 1 sampai 10. Hasil dan evaluasi tersimpan ke database.</p></div><div id="forecast-result"></div>`;
}

function resultStats(result) {
  return `<div class="result-grid"><div class="result-card"><span>MAPE data latih</span><strong>${percent(result.mape_latih)}</strong></div><div class="result-card"><span>MAPE data uji</span><strong>${percent(result.mape_uji)}</strong></div><div class="result-card"><span>Akurasi</span><strong style="font-size:14px">${escapeHtml(result.kategori)}</strong></div><div class="result-card"><span>Ramalan ${displayDate(result.tanggal_ramalan)}</span><strong>${number(result.ramalan_berikutnya)} bks</strong></div></div>`;
}

function renderForecastDetail(result, includeEvaluation = false) {
  const intervalRows = (result.bounds || []).map(item => `<tr><td>A${item.class}</td><td>${decimal(item.lower)}</td><td>${decimal(item.upper)}</td><td>${decimal(item.midpoint)}</td></tr>`).join("");
  const flrgRows = (result.transitions || []).map((row, index) => {
    const flrg = row.map((count, target) => count ? `A${target + 1} (${count})` : "").filter(Boolean).join(", ") || "—";
    return `<tr><td>A${index + 1}</td><td>${flrg}</td><td>${result.transition_totals[index]}</td><td>${decimal(result.weighted_forecasts[index])}</td><td>${result.rounded_forecasts[index]}</td></tr>`;
  }).join("");
  const matrix = (result.normalized || []).map((row, index) => `<tr><th>A${index + 1}</th>${row.map(value => `<td>${value ? value.toFixed(3) : "0.000"}</td>`).join("")}</tr>`).join("");
  const predictions = (result.predictions || []).slice(-15).map(row => `<tr><td>${displayDate(row.tanggal)}</td><td>${row.is_test ? '<span class="badge">Uji</span>' : '<span class="badge neutral">Latih</span>'}</td><td>${number(row.actual)}</td><td>A${row.fuzzy_class}</td><td>${number(row.forecast)}</td><td>${number(row.actual - row.forecast)}</td><td>${percent(row.ape)}</td></tr>`).join("");
  const evaluationTable = includeEvaluation ? `<h3 class="section-title">Percobaan D1 × D2 — MAPE data latih</h3><div class="table-wrap"><table class="matrix"><thead><tr><th>D1 \\ D2</th>${Array.from({ length: 10 }, (_, i) => `<th>${i + 1}</th>`).join("")}</tr></thead><tbody>${result.parameter_matrix.map((row, index) => `<tr><th>${index + 1}</th>${row.map(value => `<td>${value === null ? "—" : percent(value)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>` : "";
  return `<div class="card">${resultStats(result)}<div class="section-title">Informasi model</div><p class="helper">Semesta [${decimal(result.lower)} ; ${decimal(result.upper)}] · ${result.k} kelas · panjang kelas ${decimal(result.panjang_kelas)} · data latih : uji ${result.train_size} : ${result.jumlah_uji} · D1 ${result.d1} · D2 ${result.d2}</p><h3 class="section-title">Kelas interval</h3><div class="table-wrap"><table><thead><tr><th>Kelas</th><th>Batas bawah</th><th>Batas atas</th><th>Nilai tengah</th></tr></thead><tbody>${intervalRows}</tbody></table></div><h3 class="section-title">FLRG dan peramalan</h3><div class="table-wrap"><table><thead><tr><th>Current state</th><th>FLRG (jumlah relasi)</th><th>Total</th><th>F</th><th>Dibulatkan</th></tr></thead><tbody>${flrgRows}</tbody></table></div><h3 class="section-title">Matriks terstandarisasi W*</h3><div class="table-wrap"><table class="matrix"><thead><tr><th>CS \\ NS</th>${result.bounds.map(item => `<th>A${item.class}</th>`).join("")}</tr></thead><tbody>${matrix}</tbody></table></div><h3 class="section-title">Aktual vs ramalan (15 data terakhir)</h3><div class="table-wrap"><table><thead><tr><th>Tanggal</th><th>Status</th><th>Aktual</th><th>Fuzzy (t−1)</th><th>Ramalan</th><th>Galat</th><th>APE</th></tr></thead><tbody>${predictions}</tbody></table></div>${evaluationTable}</div>`;
}

async function renderHistory() {
  const rows = await api("/api/forecasts");
  $("#page-history").innerHTML = `${intro("Histori peramalan", "Semua proses yang pernah dijalankan tersimpan permanen di database.")}<div class="card"><div class="table-wrap"><table><thead><tr><th>#</th><th>Waktu</th><th>Latih : uji</th><th>Mode</th><th>D1</th><th>D2</th><th>k</th><th>MAPE latih</th><th>MAPE uji</th><th>Ramalan berikutnya</th><th>Aksi</th></tr></thead><tbody>${rows.map((row, index) => `<tr><td>${rows.length - index}</td><td>${new Date(`${row.dibuat_pada.replace(" ", "T")}Z`).toLocaleString("id-ID")}</td><td>${row.jumlah_data - row.jumlah_uji} : ${row.jumlah_uji}</td><td>${row.mode === "dinamis" ? "Dinamis" : "Statis"}</td><td>${row.d1}</td><td>${row.d2}</td><td>${row.k}</td><td>${percent(row.mape_latih)}</td><td>${percent(row.mape_uji)}</td><td>${number(row.ramalan_berikutnya)} bks</td><td><button class="btn small" data-view-evaluation="${row.id_parameter}">Detail</button> <button class="btn danger" data-delete-forecast="${row.id_parameter}">Hapus</button></td></tr>`).join("") || '<tr><td colspan="11" class="empty-state">Belum ada histori peramalan.</td></tr>'}</tbody></table></div></div>`;
}

async function renderEvaluation(id = state.selectedForecast) {
  const rows = await api("/api/forecasts");
  if (!rows.length) {
    $("#page-evaluation").innerHTML = `${intro("Evaluasi akurasi", "Bandingkan MAPE data latih dan uji.")}<div class="card empty-state"><strong>Belum ada hasil evaluasi</strong>Jalankan proses peramalan terlebih dahulu.</div>`;
    return;
  }
  const selected = rows.some(row => row.id_parameter === Number(id)) ? Number(id) : rows[0].id_parameter;
  state.selectedForecast = selected;
  const result = await api(`/api/evaluations/${selected}`);
  $("#page-evaluation").innerHTML = `${intro("Evaluasi akurasi", "Analisis performa model dan bandingkan kombinasi parameter.")}<label class="field" style="max-width:420px;margin-bottom:14px">Pilih proses<select id="evaluation-select">${rows.map(row => `<option value="${row.id_parameter}" ${row.id_parameter === selected ? "selected" : ""}>#${row.id_parameter} · D1=${row.d1}, D2=${row.d2} · ${new Date(`${row.dibuat_pada.replace(" ", "T")}Z`).toLocaleString("id-ID")}</option>`).join("")}</select></label>${renderForecastDetail(result, true)}`;
}

function renderDesign() {
  const tables = [
    { name: "data_penjualan", role: "Data aktual harian", fields: [["id_data", "INTEGER", "PK"], ["tanggal", "DATE · unik", ""], ["jumlah_terjual", "INTEGER", ""]] },
    { name: "parameter_sistem", role: "Satu baris per proses", fields: [["id_parameter", "INTEGER", "PK"], ["d1, d2, jumlah_uji", "INTEGER", ""], ["jumlah_data, k", "INTEGER", ""], ["panjang_kelas", "REAL", ""], ["mode", "TEXT", ""], ["snapshot_json", "JSON · snapshot data", ""], ["ramalan_berikutnya", "INTEGER", ""], ["tanggal_ramalan", "DATE", ""], ["dibuat_pada", "DATETIME", ""]] },
    { name: "hasil_peramalan", role: "Prediksi setiap tanggal", fields: [["id_hasil", "INTEGER", "PK"], ["id_data", "INTEGER · nullable", "FK"], ["id_parameter", "INTEGER", "FK"], ["tanggal", "DATE", ""], ["aktual, ramalan", "INTEGER", ""], ["ape", "REAL", ""]] },
    { name: "evaluasi_akurasi", role: "Ringkasan akurasi proses", fields: [["id_evaluasi", "INTEGER", "PK"], ["id_parameter", "INTEGER · unik", "FK"], ["mape_latih", "REAL", ""], ["mape_uji", "REAL", ""], ["kategori", "TEXT", ""]] }
  ];
  $("#page-design").innerHTML = `${intro("Perancangan sistem", "Struktur aplikasi dan relasi database SQLite untuk peramalan penjualan tempe.")}<div class="card"><h3>Diagram konteks</h3><div class="context-flow"><div class="context-node">Pemilik toko<small>Data penjualan · D1/D2</small></div><span>→</span><div class="context-node primary">Sistem FTS Cheng<small>Peramalan & evaluasi akurasi</small></div><span>→</span><div class="context-node">Hasil analisis<small>Ramalan · MAPE · kategori</small></div></div></div><div class="card"><h3>Alur proses</h3><div class="process-flow">${["1. Semesta & interval", "2. Fuzzifikasi", "3. FLR / FLRG", "4. Pembobotan W*", "5. Defuzzifikasi", "6. Peramalan", "7. Evaluasi MAPE"].map((item, index) => `<div class="process-step"><span>${item}</span>${index < 6 ? "<b>→</b>" : ""}</div>`).join("")}</div></div><div class="card"><h3>ERD · tabel database</h3><div class="erd-relations"><span>data_penjualan <b>1</b> ─── <b>0..N</b> hasil_peramalan</span><span>parameter_sistem <b>1</b> ─── <b>N</b> hasil_peramalan</span><span>parameter_sistem <b>1</b> ─── <b>1</b> evaluasi_akurasi</span></div><div class="erd-grid">${tables.map(table => `<div class="entity"><div class="entity-head">${table.name}<small>${table.role}</small></div>${table.fields.map(([name, type, key]) => `<div class="entity-field"><span>${key ? `<b class="key-label">${key}</b>` : ""}${name}</span><small>${type}</small></div>`).join("")}</div>`).join("")}</div><p class="helper">Snapshot data pada setiap proses menjaga histori dan evaluasi tetap dapat ditinjau meskipun data penjualan sumber diubah atau dihapus.</p></div>`;
}

async function renderPage() {
  const page = (location.hash || "#dashboard").slice(1);
  state.page = titles[page] ? page : "dashboard";
  $$(".page").forEach(section => { section.hidden = section.id !== `page-${state.page}`; });
  $$("#navigation a").forEach(link => link.classList.toggle("active", link.dataset.page === state.page));
  $("#page-title").textContent = titles[state.page];
  if (state.page === "dashboard") {
    const [data, history] = await Promise.all([api("/api/dashboard"), api("/api/forecasts")]);
    renderDashboard(data, history);
  } else if (state.page === "data") await renderData();
  else if (state.page === "import") renderImport();
  else if (state.page === "forecast") renderForecast();
  else if (state.page === "history") await renderHistory();
  else if (state.page === "evaluation") await renderEvaluation();
  else if (state.page === "design") renderDesign();
}

document.addEventListener("click", async event => {
  const saleButton = event.target.closest("[data-delete-sale]");
  const forecastButton = event.target.closest("[data-delete-forecast]");
  const viewButton = event.target.closest("[data-view-evaluation]");
  const pageButton = event.target.closest("[data-sales-page]");
  try {
    if (saleButton && confirm("Hapus catatan penjualan ini?")) {
      await api(`/api/sales/${saleButton.dataset.deleteSale}`, { method: "DELETE" });
      notify("Data penjualan berhasil dihapus.");
      await renderPage();
    } else if (forecastButton && confirm("Hapus riwayat peramalan ini?")) {
      await api(`/api/forecasts/${forecastButton.dataset.deleteForecast}`, { method: "DELETE" });
      notify("Riwayat peramalan berhasil dihapus.");
      await renderHistory();
    } else if (viewButton) {
      state.selectedForecast = Number(viewButton.dataset.viewEvaluation);
      location.hash = "#evaluation";
    } else if (pageButton) {
      state.salesPage = Number(pageButton.dataset.salesPage);
      await renderData();
    }
  } catch (error) { notify(error.message, "error"); }
});

document.addEventListener("change", async event => {
  if (event.target.name === "mode" && state.page === "forecast") {
    $$(".manual-param").forEach(element => { element.hidden = event.target.value === "dinamis"; });
  }
  if (event.target.id === "evaluation-select") {
    try { await renderEvaluation(Number(event.target.value)); }
    catch (error) { notify(error.message, "error"); }
  }
});

document.addEventListener("submit", async event => {
  if (event.target.id === "sale-form") {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(event.target));
    try {
      await api("/api/sales", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
      notify("Data penjualan berhasil ditambahkan.");
      state.salesPage = 1;
      await renderData();
    } catch (error) { notify(error.message, "error"); }
  }
  if (event.target.id === "import-form") {
    event.preventDefault();
    const file = $("#import-file").files[0];
    if (!file) return;
    const form = new FormData();
    form.append("file", file);
    try {
      const result = await api("/api/import/preview", { method: "POST", body: form });
      state.pendingImport = result.items;
      $("#import-preview").innerHTML = `<div class="card"><div class="card-heading"><div><h3>Pratinjau data</h3><p>${number(result.total)} baris valid · periksa data sebelum menyimpan</p></div><button id="confirm-import" class="btn">Simpan ${number(result.total)} data</button></div><div class="table-wrap"><table><thead><tr><th>Tanggal</th><th>Jumlah terjual</th></tr></thead><tbody>${result.preview.map(row => `<tr><td>${displayDate(row.tanggal)}</td><td>${number(row.jumlah_terjual)} bks</td></tr>`).join("")}</tbody></table></div>${result.total > 10 ? `<p class="helper">Menampilkan 10 baris pertama dari ${number(result.total)}.</p>` : ""}</div>`;
    } catch (error) { notify(error.message, "error"); }
  }
  if (event.target.id === "forecast-form") {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(event.target));
    try {
      const result = await api("/api/forecasts", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
      state.selectedForecast = result.id_parameter;
      $("#forecast-result").innerHTML = renderForecastDetail(result);
      notify("Peramalan berhasil diproses dan disimpan.");
    } catch (error) { notify(error.message, "error"); }
  }
});

document.addEventListener("click", async event => {
  if (event.target.id !== "confirm-import") return;
  const mode = $("#import-mode").value;
  if (mode === "replace" && !confirm("Ganti seluruh data penjualan yang ada dengan data ini?")) return;
  try {
    const result = await api("/api/import", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ items: state.pendingImport, mode }) });
    state.pendingImport = [];
    notify(result.message);
    location.hash = "#data";
  } catch (error) { notify(error.message, "error"); }
});

window.addEventListener("hashchange", () => renderPage().catch(error => notify(error.message, "error")));
renderPage().catch(error => notify(error.message, "error"));
