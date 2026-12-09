/**
 * API Client Module untuk Bursa Battery POS (dengan dukungan Auth Bearer Token).
 */

const API_BASE = '/api';
const TOKEN_STORAGE_KEY = 'bb_auth_token';

function getAuthToken() {
  return localStorage.getItem(TOKEN_STORAGE_KEY) || '';
}

function setAuthToken(token) {
  if (token) {
    localStorage.setItem(TOKEN_STORAGE_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
  }
}

async function authFetch(url, options = {}) {
  const headers = Object.assign({}, options.headers || {});
  const token = getAuthToken();
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }

  const res = await fetch(url, Object.assign({}, options, { headers }));
  if (res.status === 401 && typeof window.onAuthExpired === 'function') {
    window.onAuthExpired();
  }
  return res;
}

const api = {
  getToken: getAuthToken,
  setToken: setAuthToken,

  // --- AUTH ---
  async login(username, password) {
    const res = await fetch(`${API_BASE}/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username, password })
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Login gagal');
    setAuthToken(data.token);
    return data;
  },

  async logout() {
    try {
      await authFetch(`${API_BASE}/auth/logout`, { method: 'POST' });
    } catch (_) {
      // Abaikan error jaringan saat logout lokal
    } finally {
      setAuthToken('');
    }
  },

  async getMe() {
    const res = await authFetch(`${API_BASE}/auth/me`);
    if (!res.ok) return null;
    return await res.json();
  },

  // --- USERS (ADMIN ONLY) ---
  async getUsers() {
    const res = await authFetch(`${API_BASE}/users`);
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Gagal memuat daftar pengguna');
    return data;
  },

  async createUser(payload) {
    const res = await authFetch(`${API_BASE}/users`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Gagal membuat akun pengguna');
    return data;
  },

  async updateUser(id, payload) {
    const res = await authFetch(`${API_BASE}/users/${id}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Gagal memperbarui akun pengguna');
    return data;
  },

  async deleteUser(id) {
    const res = await authFetch(`${API_BASE}/users/${id}`, {
      method: 'DELETE'
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Gagal menghapus akun pengguna');
    return data;
  },

  // --- CATALOG & POS ---
  async getCategories() {
    const res = await authFetch(`${API_BASE}/categories`);
    if (!res.ok) throw new Error(`Gagal memuat kategori: ${res.statusText}`);
    return await res.json();
  },

  async getProducts(search = '', categoryId = null) {
    let url = `${API_BASE}/products`;
    const params = new URLSearchParams();
    if (search) params.append('search', search);
    if (categoryId) params.append('category_id', categoryId);
    if (params.toString()) url += `?${params.toString()}`;

    const res = await authFetch(url);
    if (!res.ok) throw new Error(`Gagal memuat produk: ${res.statusText}`);
    return await res.json();
  },

  async getProductBySku(sku) {
    const res = await authFetch(`${API_BASE}/products/${encodeURIComponent(sku)}`);
    if (res.status === 404) return null;
    if (!res.ok) throw new Error(`Error lookup SKU: ${res.statusText}`);
    return await res.json();
  },

  async checkout(payload) {
    const res = await authFetch(`${API_BASE}/checkout`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Checkout gagal diproses');
    return data;
  },

  async getTransaction(invoiceNumber) {
    const res = await authFetch(`${API_BASE}/transactions/${encodeURIComponent(invoiceNumber)}`);
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Nota transaksi tidak ditemukan');
    return data;
  },

  async submitReturn(payload) {
    const res = await authFetch(`${API_BASE}/returns`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Gagal memproses retur barang');
    return data;
  },

  async getPrinters() {
    const res = await authFetch(`${API_BASE}/printers`);
    if (!res.ok) throw new Error('Gagal memuat daftar printer');
    return await res.json();
  },

  async printReceipt(invoiceNumber, printerName = 'VIRTUAL_PREVIEW', paperWidth = 58, networkIp = '') {
    const res = await authFetch(`${API_BASE}/print/receipt`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        invoice_number: invoiceNumber,
        printer_name: printerName,
        network_ip: networkIp ? networkIp.trim() : null,
        paper_width_mm: parseInt(paperWidth),
        open_drawer: true
      })
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Gagal mencetak struk');
    return data;
  },

  async printTestPage(printerName = 'VIRTUAL_PREVIEW', paperWidth = 58, networkIp = '') {
    const params = new URLSearchParams({
      printer_name: printerName || 'VIRTUAL_PREVIEW',
      paper_width_mm: String(parseInt(paperWidth) || 58)
    });
    if (networkIp && networkIp.trim()) {
      params.append('network_ip', networkIp.trim());
    }
    const res = await authFetch(`${API_BASE}/print/test?${params.toString()}`, {
      method: 'POST'
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Gagal melakukan uji cetak printer');
    return data;
  },

  async getStats() {
    const res = await authFetch(`${API_BASE}/dashboard/stats`);
    if (!res.ok) return null;
    return await res.json();
  },

  // --- CMS INVENTORY METHODS (ADMIN ONLY) ---
  async createProduct(payload) {
    const res = await authFetch(`${API_BASE}/products`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Gagal menambahkan produk');
    return data;
  },

  async updateProduct(id, payload) {
    const res = await authFetch(`${API_BASE}/products/${id}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Gagal memperbarui produk');
    return data;
  },

  async restockProduct(id, payload) {
    const res = await authFetch(`${API_BASE}/products/${id}/restock`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Gagal menambah stok masuk');
    return data;
  },

  async deleteProduct(id) {
    const res = await authFetch(`${API_BASE}/products/${id}`, {
      method: 'DELETE'
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Gagal menghapus produk');
    return data;
  },

  async getProductMovements(id) {
    const res = await authFetch(`${API_BASE}/products/${id}/movements`);
    if (!res.ok) throw new Error('Gagal memuat kartu stok');
    return await res.json();
  },

  // --- RIWAYAT TRANSAKSI & LAPORAN LABA RUGI ---
  async getTransactions(filters = {}) {
    const params = new URLSearchParams();
    if (filters.start_date) params.append('start_date', filters.start_date);
    if (filters.end_date) params.append('end_date', filters.end_date);
    if (filters.search) params.append('search', filters.search);
    if (filters.payment_method) params.append('payment_method', filters.payment_method);
    if (filters.status) params.append('status', filters.status);
    if (filters.limit) params.append('limit', String(filters.limit));
    if (filters.offset) params.append('offset', String(filters.offset));

    const qs = params.toString();
    const res = await authFetch(`${API_BASE}/transactions${qs ? '?' + qs : ''}`);
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Gagal memuat riwayat transaksi');
    return data;
  },

  async getProfitLossReport(startDate = '', endDate = '') {
    const params = new URLSearchParams();
    if (startDate) params.append('start_date', startDate);
    if (endDate) params.append('end_date', endDate);

    const qs = params.toString();
    const res = await authFetch(`${API_BASE}/reports/profit-loss${qs ? '?' + qs : ''}`);
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Gagal memuat laporan laba rugi');
    return data;
  },

  getExportUrl(filters = {}) {
    const params = new URLSearchParams();
    if (filters.report_type) params.append('report_type', filters.report_type);
    if (filters.start_date) params.append('start_date', filters.start_date);
    if (filters.end_date) params.append('end_date', filters.end_date);
    if (filters.search) params.append('search', filters.search);
    if (filters.payment_method) params.append('payment_method', filters.payment_method);
    if (filters.status) params.append('status', filters.status);
    const token = getAuthToken();
    if (token) params.append('token', token);
    return `${API_BASE}/reports/export?${params.toString()}`;
  }
};

window.posApi = api;
