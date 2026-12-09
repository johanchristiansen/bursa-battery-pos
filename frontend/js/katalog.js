/**
 * Logika Website Katalog Publik Bursa Battery (/katalog).
 * Mengambil data real-time dari /api/public/catalog (tanpa data internal/modal).
 */

const catalogState = {
  store: {
    name: 'BURSA BATTERY',
    tagline: 'Pusat Aki Mobil & Motor Terlengkap',
    address: '',
    phone: '',
    whatsapp_number: ''
  },
  categories: [],
  brands: [],
  products: [],
  selectedCategoryId: null,
  searchQuery: ''
};

function escapeHtml(val) {
  if (val === null || val === undefined) return '';
  return String(val)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function formatRupiah(amount) {
  return `Rp ${Math.round(Number(amount) || 0).toLocaleString('id-ID')}`;
}

function buildWhatsAppUrl(message) {
  const num = catalogState.store.whatsapp_number || '';
  const encoded = encodeURIComponent(message);
  if (!num) return `https://wa.me/?text=${encoded}`;
  return `https://wa.me/${num}?text=${encoded}`;
}

function formatCategoryIcon(name) {
  const lower = (name || '').toLowerCase();
  if (lower.includes('motor')) return '🏍️';
  if (lower.includes('mobil')) return '🚗';
  if (lower.includes('niaga') || lower.includes('truk')) return '🚚';
  if (lower.includes('baterai') || lower.includes('kering')) return '🔋';
  return '⚡';
}

document.addEventListener('DOMContentLoaded', () => {
  document.getElementById('copyrightYear').textContent = new Date().getFullYear();

  const searchInput = document.getElementById('catalogSearchInput');
  const clearBtn = document.getElementById('clearSearchBtn');
  searchInput.addEventListener('input', (e) => {
    catalogState.searchQuery = e.target.value.trim();
    clearBtn.style.display = catalogState.searchQuery ? 'flex' : 'none';
    applyFilters();
  });

  window.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') closeProductDetail();
  });

  loadPublicCatalog();
});

async function loadPublicCatalog() {
  const grid = document.getElementById('publicProductGrid');
  grid.innerHTML = '<div class="empty-state">Memuat katalog aki terbaru...</div>';

  try {
    const res = await fetch('/api/public/catalog');
    if (!res.ok) throw new Error('Gagal memuat data katalog toko');
    const data = await res.json();

    catalogState.store = data.store;
    catalogState.categories = data.categories || [];
    catalogState.brands = data.brands || [];
    catalogState.products = data.products || [];

    renderStoreInfo();
    renderCategoryPills();
    renderBrandFilter();
    applyFilters();
  } catch (err) {
    grid.innerHTML = `<div class="empty-state" style="color: var(--rose);">Gagal memuat katalog: ${escapeHtml(err.message)}</div>`;
  }
}

function renderStoreInfo() {
  const s = catalogState.store;
  document.title = `Katalog Produk — ${s.name}`;
  document.getElementById('headerStoreName').textContent = s.name;
  document.getElementById('headerStoreTagline').textContent = s.tagline;
  document.getElementById('footerAddress').textContent = s.address;
  document.getElementById('footerPhone').textContent = s.phone;
  document.getElementById('copyrightStoreName').textContent = s.name;

  const generalWa = buildWhatsAppUrl(`Halo ${s.name}, saya ingin konsultasi & menanyakan ketersediaan aki untuk kendaraan saya.`);
  document.getElementById('headerWaBtn').href = generalWa;
  document.getElementById('contactWaBtn').href = generalWa;
  document.getElementById('floatingWaBtn').href = generalWa;
}

function renderCategoryPills() {
  const container = document.getElementById('publicCategoryTabs');
  const allBtn = `
    <button class="cat-pill ${catalogState.selectedCategoryId === null ? 'active' : ''}" onclick="selectPublicCategory(null)">
      ⚡ Semua Produk
    </button>
  `;
  const catBtns = catalogState.categories.map(c => `
    <button class="cat-pill ${catalogState.selectedCategoryId === c.id ? 'active' : ''}" onclick="selectPublicCategory(${c.id})">
      ${formatCategoryIcon(c.name)} ${escapeHtml(c.name)}
    </button>
  `).join('');

  container.innerHTML = allBtn + catBtns;
}

window.selectPublicCategory = function(catId) {
  catalogState.selectedCategoryId = catId;
  renderCategoryPills();
  applyFilters();
};

function renderBrandFilter() {
  const select = document.getElementById('brandFilter');
  select.innerHTML = '<option value="">Semua Merk</option>' +
    catalogState.brands.map(b => `<option value="${escapeHtml(b)}">${escapeHtml(b)}</option>`).join('');
}

window.clearSearch = function() {
  document.getElementById('catalogSearchInput').value = '';
  document.getElementById('clearSearchBtn').style.display = 'none';
  catalogState.searchQuery = '';
  applyFilters();
};

function getStockBadgeMeta(status) {
  if (status === 'OUT_OF_STOCK') return { cls: 'out', text: '● Stok Habis' };
  if (status === 'LOW') return { cls: 'low', text: '● Stok Terbatas' };
  return { cls: 'available', text: '● Tersedia' };
}

function buildProductWaLink(p) {
  const spec = `${p.voltage || 12}V${p.capacity_ah ? ' ' + p.capacity_ah + 'Ah' : ''}${p.battery_type ? ' (' + p.battery_type + ')' : ''}`;
  const action = p.in_stock ? 'memesan / menanyakan' : 'menanyakan ketersediaan stok';
  const msg = `Halo ${catalogState.store.name}, saya ingin ${action} produk:\n• ${p.name}\n• Spesifikasi: ${spec}\n• Harga: ${formatRupiah(p.sell_price)}\n• SKU: ${p.sku}\nApakah unit tersedia hari ini?`;
  return buildWhatsAppUrl(msg);
}

window.applyFilters = function() {
  const brand = document.getElementById('brandFilter').value;
  const sortBy = document.getElementById('sortFilter').value;
  const inStockOnly = document.getElementById('inStockOnlyCheckbox').checked;
  const q = catalogState.searchQuery.toLowerCase();

  let list = catalogState.products.slice();

  if (catalogState.selectedCategoryId !== null) {
    list = list.filter(p => p.category_id === catalogState.selectedCategoryId);
  }
  if (brand) {
    list = list.filter(p => (p.brand || '').toLowerCase() === brand.toLowerCase());
  }
  if (inStockOnly) {
    list = list.filter(p => p.in_stock);
  }
  if (q) {
    list = list.filter(p =>
      (p.name || '').toLowerCase().includes(q) ||
      (p.brand || '').toLowerCase().includes(q) ||
      (p.sku || '').toLowerCase().includes(q) ||
      (p.battery_type || '').toLowerCase().includes(q) ||
      (p.category_name || '').toLowerCase().includes(q)
    );
  }

  if (sortBy === 'price_asc') {
    list.sort((a, b) => a.sell_price - b.sell_price);
  } else if (sortBy === 'price_desc') {
    list.sort((a, b) => b.sell_price - a.sell_price);
  } else if (sortBy === 'warranty_desc') {
    list.sort((a, b) => b.warranty_months - a.warranty_months);
  } else {
    // Default: produk tersedia tampil di atas, lalu urutan ID
    list.sort((a, b) => Number(b.in_stock) - Number(a.in_stock) || a.id - b.id);
  }

  renderProductGrid(list);
};

function renderProductGrid(products) {
  const grid = document.getElementById('publicProductGrid');
  const countEl = document.getElementById('catalogResultCount');

  countEl.textContent = `Menampilkan ${products.length} dari ${catalogState.products.length} produk`;

  if (products.length === 0) {
    grid.innerHTML = `
      <div class="empty-state">
        <div style="font-size: 2rem; margin-bottom: 8px;">🔍</div>
        <strong style="color: var(--ink-primary); display: block; margin-bottom: 4px;">Produk tidak ditemukan</strong>
        <span>Coba kata kunci lain atau klik tombol WhatsApp di bawah untuk konsultasi tipe aki.</span>
      </div>
    `;
    return;
  }

  grid.innerHTML = products.map(p => {
    const stockMeta = getStockBadgeMeta(p.stock_status);
    const waUrl = buildProductWaLink(p);
    const waLabel = p.in_stock ? '💬 Pesan WA' : '💬 Tanya Stok';

    return `
      <article class="catalog-card ${p.in_stock ? '' : 'out-of-stock'}">
        <div>
          <div class="card-head">
            <span class="brand-pill">${escapeHtml(p.brand)}</span>
            <span class="stock-badge ${stockMeta.cls}">${stockMeta.text}</span>
          </div>

          <h3 class="card-title" onclick="openProductDetail(${p.id})">${escapeHtml(p.name)}</h3>
          <div class="card-cat">${escapeHtml(p.category_name || 'Aki & Baterai')}</div>

          <div class="spec-chips">
            ${p.voltage ? `<span class="spec-chip">${p.voltage}V</span>` : ''}
            ${p.capacity_ah ? `<span class="spec-chip">${p.capacity_ah} Ah</span>` : ''}
            ${p.battery_type ? `<span class="spec-chip">${escapeHtml(p.battery_type)}</span>` : ''}
            ${p.warranty_months > 0 ? `<span class="spec-chip warranty">🛡️ Garansi ${p.warranty_months} Bln</span>` : ''}
          </div>
        </div>

        <div>
          <div class="card-price-row">
            <span class="card-price-label">Harga Retail</span>
            <span class="card-price">${formatRupiah(p.sell_price)}</span>
          </div>

          <div class="card-actions" style="margin-top: 12px;">
            <button type="button" class="btn-detail" onclick="openProductDetail(${p.id})">Detail</button>
            <a href="${waUrl}" target="_blank" rel="noopener" class="btn-wa-card ${p.in_stock ? '' : 'secondary'}">
              ${waLabel}
            </a>
          </div>
        </div>
      </article>
    `;
  }).join('');
}

window.openProductDetail = function(productId) {
  const p = catalogState.products.find(it => it.id === productId);
  if (!p) return;

  const stockMeta = getStockBadgeMeta(p.stock_status);
  document.getElementById('detailBrandBadge').textContent = p.brand;
  const stockEl = document.getElementById('detailStockBadge');
  stockEl.className = `stock-badge ${stockMeta.cls}`;
  stockEl.textContent = stockMeta.text;

  document.getElementById('detailProductName').textContent = p.name;
  document.getElementById('detailCategoryName').textContent = p.category_name || '-';
  document.getElementById('detailProductPrice').textContent = formatRupiah(p.sell_price);
  document.getElementById('detailSku').textContent = p.sku;
  document.getElementById('detailBatteryType').textContent = p.battery_type || '-';
  document.getElementById('detailVoltage').textContent = p.voltage ? `${p.voltage} Volt` : '-';
  document.getElementById('detailCapacity').textContent = p.capacity_ah ? `${p.capacity_ah} Ah` : '-';
  document.getElementById('detailWarranty').textContent = p.warranty_months > 0 ? `${p.warranty_months} Bulan (Garansi Resmi)` : 'Non-Garansi';

  const waBtn = document.getElementById('detailWaBtn');
  waBtn.href = buildProductWaLink(p);
  waBtn.textContent = p.in_stock ? '💬 Pesan / Tanya via WhatsApp' : '💬 Tanya Ketersediaan via WA';

  document.getElementById('productDetailModal').classList.add('active');
};

window.closeProductDetail = function() {
  document.getElementById('productDetailModal').classList.remove('active');
};

