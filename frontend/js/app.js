/**
 * Logika Utama Aplikasi Antarmuka Kasir Bursa Battery POS.
 */

// Helper untuk mencegah XSS & kerusakan atribut HTML
function escapeHtml(value) {
  if (value === null || value === undefined) return '';
  return String(value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function formatCategoryLabel(cat) {
  const lower = (cat.name || '').toLowerCase();
  if (lower.includes('motor')) return `🏍️ ${cat.name}`;
  if (lower.includes('mobil')) return `🚗 ${cat.name}`;
  if (lower.includes('niaga') || lower.includes('truk')) return `🚚 ${cat.name}`;
  if (lower.includes('baterai') || lower.includes('kering')) return `🔋 ${cat.name}`;
  return `📦 ${cat.name}`;
}

// State Aplikasi
const state = {
  currentUser: null,
  products: [],
  categories: [
    { id: null, name: '⚡ Semua' },
    { id: 1, name: '🏍️ Aki Motor' },
    { id: 2, name: '🚗 Aki Mobil' },
    { id: 3, name: '🚚 Aki Niaga & Truk' },
    { id: 4, name: '🔋 Baterai Kering & Khusus' }
  ],
  selectedCategory: null,
  searchQuery: '',
  cart: [],
  paymentMethod: 'CASH',
  cashPaid: 0,
  cashierName: 'Kasir 1',
  customerPhone: '',
  selectedPrinter: 'VIRTUAL_PREVIEW',
  networkIp: '',
  paperWidth: 58,
  lastTransaction: null,
  usersList: []
};

function isAdmin() {
  return state.currentUser && state.currentUser.role === 'ADMIN';
}

// --- INITIALIZATION & AUTH BOOTSTRAP ---
document.addEventListener('DOMContentLoaded', () => {
  initClock();
  initEventListeners();

  // Load preferensi printer lokal jika ada
  const savedPrinter = localStorage.getItem('bb_selected_printer');
  if (savedPrinter) state.selectedPrinter = savedPrinter;
  const savedWidth = localStorage.getItem('bb_paper_width');
  if (savedWidth) state.paperWidth = parseInt(savedWidth) || 58;
  const savedNetworkIp = localStorage.getItem('bb_printer_network_ip');
  if (savedNetworkIp) state.networkIp = savedNetworkIp;

  window.onAuthExpired = () => {
    if (state.currentUser) {
      state.currentUser = null;
      posApi.setToken('');
      showLoginOverlay('Sesi login telah berakhir. Silakan masuk kembali.');
    }
  };

  bootstrapAuth();
});

async function bootstrapAuth() {
  const token = posApi.getToken();
  if (!token) {
    showLoginOverlay();
    return;
  }

  try {
    const me = await posApi.getMe();
    if (!me) {
      posApi.setToken('');
      showLoginOverlay();
      return;
    }
    applyAuthenticatedUser(me);
  } catch (err) {
    posApi.setToken('');
    showLoginOverlay();
  }
}

function showLoginOverlay(errorMsg = '') {
  closeAllModals();
  const overlay = document.getElementById('loginOverlay');
  const errBox = document.getElementById('loginErrorBox');
  overlay.classList.remove('hidden');
  if (errorMsg) {
    errBox.textContent = errorMsg;
    errBox.classList.add('visible');
  } else {
    errBox.textContent = '';
    errBox.classList.remove('visible');
  }
  document.getElementById('loginPassword').value = '';
  setTimeout(() => document.getElementById('loginUsername').focus(), 50);
}

function applyAuthenticatedUser(user) {
  state.currentUser = user;
  state.cashierName = user.full_name;

  document.body.classList.toggle('role-kasir', user.role !== 'ADMIN');
  document.getElementById('userPillName').textContent = user.full_name;
  const roleBadge = document.getElementById('userPillRole');
  roleBadge.textContent = user.role;
  roleBadge.className = `role-badge ${user.role === 'ADMIN' ? 'admin' : 'kasir'}`;

  document.getElementById('loginOverlay').classList.add('hidden');
  document.getElementById('loginErrorBox').classList.remove('visible');

  loadCategories();
  loadProducts();
  refreshStats();
  setTimeout(() => document.getElementById('barcodeInput').focus(), 80);
}

window.quickFillLogin = function(username, password) {
  document.getElementById('loginUsername').value = username;
  document.getElementById('loginPassword').value = password;
  document.getElementById('loginPassword').focus();
};

window.handleLoginSubmit = async function(e) {
  e.preventDefault();
  const username = document.getElementById('loginUsername').value.trim();
  const password = document.getElementById('loginPassword').value;
  const errBox = document.getElementById('loginErrorBox');
  const btn = document.getElementById('btnLoginSubmit');

  errBox.classList.remove('visible');
  btn.disabled = true;
  btn.textContent = '⏳ Memverifikasi...';

  try {
    const data = await posApi.login(username, password);
    soundFx.playSuccessChime();
    applyAuthenticatedUser(data.user);
    showToast(`Selamat datang, ${data.user.full_name} (${data.user.role})`, 'success');
  } catch (err) {
    soundFx.playErrorSound();
    errBox.textContent = err.message;
    errBox.classList.add('visible');
  } finally {
    btn.disabled = false;
    btn.textContent = '🔐 MASUK KE SISTEM POS';
  }
};

window.handleLogout = async function() {
  if (state.cart.length > 0 && !confirm('Keranjang belanja masih berisi item. Yakin ingin keluar?')) {
    return;
  }
  await posApi.logout();
  state.currentUser = null;
  state.cart = [];
  state.cashPaid = 0;
  state.customerPhone = '';
  state.lastTransaction = null;
  state.usersList = [];
  state.searchQuery = '';
  state.selectedCategory = null;
  document.getElementById('cashPaidInput').value = '';
  document.getElementById('customerPhoneInput').value = '';
  document.getElementById('barcodeInput').value = '';
  setPaymentMethod('CASH');
  renderCart();
  showLoginOverlay();
  showToast('Anda telah keluar dari sistem.', 'info');
};

function initClock() {
  const clockEl = document.getElementById('clockDisplay');
  const update = () => {
    const now = new Date();
    const options = { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit' };
    clockEl.textContent = now.toLocaleDateString('id-ID', options);
  };
  update();
  setInterval(update, 1000);
}

// --- EVENT LISTENERS & SHORTCUTS ---
function initEventListeners() {
  const barcodeInput = document.getElementById('barcodeInput');

  // Input barcode scanner & real-time search
  barcodeInput.addEventListener('keydown', async (e) => {
    if (e.key === 'Enter') {
      const val = barcodeInput.value.trim();
      if (val) {
        await handleBarcodeOrSearch(val);
      }
    }
  });

  barcodeInput.addEventListener('input', (e) => {
    state.searchQuery = e.target.value.trim();
    renderProducts();
  });

  // Global Keyboard Shortcuts (F1 - F9, Esc)
  window.addEventListener('keydown', (e) => {
    if (!state.currentUser) return;
    const anyModalOpen = document.querySelector('.modal-overlay.active') !== null;

    if (e.key === 'F1') {
      e.preventDefault();
      if (anyModalOpen) closeAllModals();
      barcodeInput.focus();
      barcodeInput.select();
    } else if (e.key === 'F2') {
      e.preventDefault();
      if (!isAdmin()) { showToast('Fitur Retur khusus untuk akun ADMIN.', 'error'); return; }
      closeAllModals();
      openReturnModal();
    } else if (e.key === 'F3') {
      e.preventDefault();
      if (!isAdmin()) { showToast('Fitur Kelola Stok khusus untuk akun ADMIN.', 'error'); return; }
      closeAllModals();
      openCmsModal();
    } else if (e.key === 'F4') {
      e.preventDefault();
      closeAllModals();
      openHistoryModal();
    } else if (e.key === 'F6') {
      e.preventDefault();
      if (!isAdmin()) { showToast('Laporan Laba Rugi khusus untuk akun ADMIN.', 'error'); return; }
      closeAllModals();
      openReportModal();
    } else if (e.key === 'F7') {
      e.preventDefault();
      if (!isAdmin()) { showToast('Manajemen User khusus untuk akun ADMIN.', 'error'); return; }
      closeAllModals();
      openUsersModal();
    } else if (e.key === 'F8') {
      e.preventDefault();
      closeAllModals();
      openPrinterModal();
    } else if (e.key === 'F9') {
      e.preventDefault();
      if (anyModalOpen || state.cart.length === 0) return;
      const totalAmount = state.cart.reduce((sum, it) => sum + it.subtotal, 0);
      if (state.paymentMethod === 'CASH' && state.cashPaid < totalAmount) {
        const cashInput = document.getElementById('cashPaidInput');
        cashInput.focus();
        cashInput.select();
      } else {
        handleCheckout();
      }
    } else if (e.key === 'Escape') {
      handleEscapeKey();
    }
  });

  // Enter pada input nomor nota retur
  const returnInvInput = document.getElementById('returnInvoiceInput');
  returnInvInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      searchInvoiceForReturn();
    }
  });

  // Cash Paid Input listener
  const cashInput = document.getElementById('cashPaidInput');
  cashInput.addEventListener('input', (e) => {
    const val = parseFloat(e.target.value) || 0;
    state.cashPaid = val;
    updateChangeDisplay();
  });

  cashInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      handleCheckout();
    }
  });

  // Customer Phone input
  document.getElementById('customerPhoneInput').addEventListener('input', (e) => {
    state.customerPhone = e.target.value.trim();
  });
}

// --- CATALOG & PRODUCTS ---
async function loadCategories() {
  try {
    const dbCategories = await posApi.getCategories();
    if (Array.isArray(dbCategories) && dbCategories.length > 0) {
      state.categories = [
        { id: null, name: '⚡ Semua' },
        ...dbCategories.map(c => ({ id: c.id, name: formatCategoryLabel(c) }))
      ];
      syncCategoryDropdowns(dbCategories);
      renderCategoryTabs();
    }
  } catch (err) {
    console.warn('Gagal memuat kategori dari API, menggunakan daftar default:', err);
    renderCategoryTabs();
  }
}

function syncCategoryDropdowns(dbCategories) {
  const cmsFilter = document.getElementById('cmsCategoryFilter');
  const formSelect = document.getElementById('pFormCategory');
  if (cmsFilter) {
    const currentFilter = cmsFilter.value;
    cmsFilter.innerHTML = `<option value="">Semua Kategori</option>` +
      dbCategories.map(c => `<option value="${c.id}">${escapeHtml(formatCategoryLabel(c))}</option>`).join('');
    cmsFilter.value = currentFilter;
  }
  if (formSelect) {
    const currentVal = formSelect.value;
    formSelect.innerHTML = dbCategories
      .map(c => `<option value="${c.id}">${escapeHtml(formatCategoryLabel(c))}</option>`).join('');
    if (currentVal) formSelect.value = currentVal;
  }
}

async function loadProducts() {
  try {
    state.products = await posApi.getProducts();
    // Sinkronkan stok & harga terbaru untuk item yang sedang berada di keranjang
    let cartChanged = false;
    state.cart.forEach(item => {
      const fresh = state.products.find(p => p.id === item.product_id);
      if (fresh) {
        if (item.stock_quantity !== fresh.stock_quantity || item.price !== parseFloat(fresh.sell_price)) {
          item.stock_quantity = fresh.stock_quantity;
          item.price = parseFloat(fresh.sell_price);
          item.subtotal = item.quantity * item.price;
          cartChanged = true;
        }
      }
    });
    renderCategoryTabs();
    renderProducts();
    if (cartChanged) renderCart();
  } catch (err) {
    showToast(`Gagal memuat katalog: ${err.message}`, 'error');
  }
}

function renderCategoryTabs() {
  const container = document.getElementById('categoryTabs');
  container.innerHTML = state.categories.map(cat => `
    <button class="tab-btn ${state.selectedCategory === cat.id ? 'active' : ''}" 
            onclick="selectCategory(${cat.id})">
      ${escapeHtml(cat.name)}
    </button>
  `).join('');
}

window.selectCategory = function(catId) {
  state.selectedCategory = catId;
  renderCategoryTabs();
  renderProducts();
};

function renderProducts() {
  const container = document.getElementById('productGrid');
  let filtered = state.products;

  // Filter Kategori
  if (state.selectedCategory) {
    filtered = filtered.filter(p => p.category_id === state.selectedCategory);
  }

  // Filter Search
  if (state.searchQuery) {
    const q = state.searchQuery.toLowerCase();
    filtered = filtered.filter(p => 
      p.name.toLowerCase().includes(q) ||
      p.brand.toLowerCase().includes(q) ||
      p.sku.toLowerCase().includes(q)
    );
  }

  if (filtered.length === 0) {
    container.innerHTML = `
      <div style="grid-column: 1/-1; text-align: center; padding: 40px 0; color: var(--text-dim);">
        <p style="font-size: 1.1rem; font-weight: 600;">Tidak ada produk yang cocok</p>
        <p style="font-size: 0.8rem; margin-top: 4px;">Coba gunakan kata kunci lain atau pilih Semua Kategori</p>
      </div>
    `;
    return;
  }

  container.innerHTML = filtered.map(p => {
    const isLow = p.stock_quantity <= p.min_stock_alert;
    const spec = p.voltage && p.capacity_ah ? `${p.voltage}V ${p.capacity_ah}Ah` : (p.battery_type || '');
    return `
      <div class="product-card ${isLow ? 'low-stock' : ''}" onclick="addToCartById(${p.id})">
        <div class="card-top">
          <span class="brand-tag">${escapeHtml(p.brand)}</span>
          <span class="spec-tag">${escapeHtml(spec)}</span>
        </div>
        <div class="product-title">${escapeHtml(p.name)}</div>
        <div class="card-bottom">
          <div class="product-price">Rp ${Math.round(p.sell_price).toLocaleString('id-ID')}</div>
          <div class="stock-tag ${isLow ? 'warning' : ''}">
            ${isLow ? `⚠️ Sisa ${p.stock_quantity}` : `Stok: ${p.stock_quantity}`}
          </div>
        </div>
      </div>
    `;
  }).join('');
}

// --- SCANNER & SEARCH HANDLER ---
async function handleBarcodeOrSearch(code) {
  const barcodeInput = document.getElementById('barcodeInput');

  // 1. Cek apakah cocok persis dengan SKU yang ada di memori
  const matched = state.products.find(p => p.sku === code || p.sku.toLowerCase() === code.toLowerCase());
  if (matched) {
    addToCart(matched);
    barcodeInput.value = '';
    state.searchQuery = '';
    renderProducts();
    return;
  }

  // 2. Jika tidak ada di memori lokal, coba query ke backend
  try {
    const prod = await posApi.getProductBySku(code);
    if (prod) {
      addToCart(prod);
      barcodeInput.value = '';
      state.searchQuery = '';
      renderProducts();
    } else {
      soundFx.playErrorSound();
      showToast(`Produk dengan barcode '${code}' tidak ditemukan`, 'error');
    }
  } catch (err) {
    soundFx.playErrorSound();
    showToast(`Error mencari barcode: ${err.message}`, 'error');
  }
}

// --- CART STATE MANAGEMENT ---
window.addToCartById = function(productId) {
  const product = state.products.find(p => p.id === productId);
  if (product) addToCart(product);
};

function addToCart(product) {
  if (product.stock_quantity <= 0) {
    soundFx.playErrorSound();
    showToast(`Stok '${product.name}' sudah habis!`, 'error');
    return;
  }

  const existing = state.cart.find(it => it.product_id === product.id);
  if (existing) {
    if (existing.quantity + 1 > product.stock_quantity) {
      soundFx.playErrorSound();
      showToast(`Maksimal stok tercapai (${product.stock_quantity} unit)`, 'error');
      return;
    }
    existing.quantity += 1;
    existing.subtotal = existing.quantity * existing.price;
  } else {
    state.cart.push({
      product_id: product.id,
      sku: product.sku,
      name: product.name,
      price: parseFloat(product.sell_price),
      quantity: 1,
      subtotal: parseFloat(product.sell_price),
      stock_quantity: product.stock_quantity,
      warranty_months: product.warranty_months,
      serial_number: ''
    });
  }

  soundFx.playScanBeep();
  renderCart();
}

window.updateQty = function(productId, delta) {
  const item = state.cart.find(it => it.product_id === productId);
  if (!item) return;

  const newQty = item.quantity + delta;
  if (newQty <= 0) {
    removeFromCart(productId);
    return;
  }
  if (newQty > item.stock_quantity) {
    soundFx.playErrorSound();
    showToast(`Stok tidak mencukupi (Tersedia: ${item.stock_quantity})`, 'error');
    return;
  }

  item.quantity = newQty;
  item.subtotal = item.quantity * item.price;
  renderCart();
};

window.removeFromCart = function(productId) {
  state.cart = state.cart.filter(it => it.product_id !== productId);
  renderCart();
};

window.clearCart = function() {
  if (state.cart.length === 0) return;
  state.cart = [];
  renderCart();
};

window.updateSerialNumber = function(productId, sn) {
  const item = state.cart.find(it => it.product_id === productId);
  if (item) {
    item.serial_number = sn.trim();
  }
};

function renderCart() {
  const container = document.getElementById('cartItems');
  const countBadge = document.getElementById('cartCountBadge');
  const totalAmountEl = document.getElementById('totalAmountDisplay');
  const btnCheckout = document.getElementById('btnCheckout');

  const totalItems = state.cart.reduce((sum, it) => sum + it.quantity, 0);
  const totalAmount = state.cart.reduce((sum, it) => sum + it.subtotal, 0);

  countBadge.textContent = `${totalItems} item`;
  totalAmountEl.textContent = `Rp ${Math.round(totalAmount).toLocaleString('id-ID')}`;

  if (state.cart.length === 0) {
    container.innerHTML = `
      <div class="empty-cart-state">
        <div class="empty-cart-icon">🛒</div>
        <p style="font-weight: 600;">Keranjang Belanja Masih Kosong</p>
        <p style="font-size: 0.75rem; color: var(--text-dim);">
          Klik produk di katalog atau tembak barcode aki (F1)
        </p>
      </div>
    `;
    btnCheckout.disabled = true;
    updateChangeDisplay();
    return;
  }

  btnCheckout.disabled = false;

  container.innerHTML = state.cart.map(item => {
    const snPlaceholder = item.quantity > 1
      ? `No. Seri Fisik Aki (${item.quantity} unit, pisahkan dgn koma - Garansi ${item.warranty_months} Bln)`
      : `No. Seri Fisik Aki (Bukti Garansi ${item.warranty_months} Bln)`;
    return `
      <div class="cart-item-card">
        <div class="cart-item-top">
          <div class="cart-item-name">${escapeHtml(item.name)}</div>
          <button class="btn-remove-item" onclick="removeFromCart(${item.product_id})" title="Hapus">×</button>
        </div>
        <div class="cart-item-middle">
          <div class="qty-controls">
            <button class="btn-qty" onclick="updateQty(${item.product_id}, -1)">-</button>
            <span class="qty-val">${item.quantity}</span>
            <button class="btn-qty" onclick="updateQty(${item.product_id}, 1)">+</button>
          </div>
          <div class="cart-item-subtotal">Rp ${Math.round(item.subtotal).toLocaleString('id-ID')}</div>
        </div>
        <div class="cart-item-bottom">
          <input type="text" class="sn-input" 
                 placeholder="${escapeHtml(snPlaceholder)}" 
                 value="${escapeHtml(item.serial_number || '')}"
                 oninput="updateSerialNumber(${item.product_id}, this.value)">
        </div>
      </div>
    `;
  }).join('');

  updateChangeDisplay();
}

// --- PAYMENT & TENDER ---
window.setPaymentMethod = function(method) {
  state.paymentMethod = method;
  document.querySelectorAll('.method-btn').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.method === method);
  });

  const cashBox = document.getElementById('cashBox');
  if (method === 'CASH') {
    cashBox.style.display = 'flex';
  } else {
    // Non-cash: anggap uang pas
    cashBox.style.display = 'none';
    const totalAmount = state.cart.reduce((sum, it) => sum + it.subtotal, 0);
    state.cashPaid = totalAmount;
  }
  updateChangeDisplay();
};

window.setCashExact = function() {
  const total = state.cart.reduce((sum, it) => sum + it.subtotal, 0);
  document.getElementById('cashPaidInput').value = total;
  state.cashPaid = total;
  updateChangeDisplay();
};

window.addCashSuggestion = function(nominal) {
  document.getElementById('cashPaidInput').value = nominal;
  state.cashPaid = nominal;
  updateChangeDisplay();
};

function updateChangeDisplay() {
  const totalAmount = state.cart.reduce((sum, it) => sum + it.subtotal, 0);
  const changeEl = document.getElementById('changeDisplay');

  if (state.paymentMethod !== 'CASH') {
    changeEl.textContent = 'Kembalian: Rp 0';
    changeEl.className = 'change-display';
    return;
  }

  const change = state.cashPaid - totalAmount;
  if (change >= 0) {
    changeEl.textContent = `Kembalian: Rp ${Math.round(change).toLocaleString('id-ID')}`;
    changeEl.className = 'change-display';
  } else {
    changeEl.textContent = `Kurang: Rp ${Math.round(Math.abs(change)).toLocaleString('id-ID')}`;
    changeEl.className = 'change-display negative';
  }
}

// --- CHECKOUT SUBMISSION ---
window.handleCheckout = async function() {
  if (state.cart.length === 0) {
    showToast('Keranjang belanja kosong!', 'error');
    return;
  }

  const totalAmount = state.cart.reduce((sum, it) => sum + it.subtotal, 0);
  if (state.paymentMethod === 'CASH' && state.cashPaid < totalAmount) {
    soundFx.playErrorSound();
    showToast(`Uang tunai kurang Rp ${Math.round(totalAmount - state.cashPaid).toLocaleString('id-ID')}!`, 'error');
    document.getElementById('cashPaidInput').focus();
    return;
  }

  const payload = {
    items: state.cart.map(it => ({
      product_id: it.product_id,
      quantity: it.quantity,
      serial_number: it.serial_number ? it.serial_number.trim() : null
    })),
    payment_method: state.paymentMethod,
    cash_paid: state.paymentMethod === 'CASH' ? state.cashPaid : totalAmount,
    cashier_name: state.cashierName,
    customer_phone: state.customerPhone ? state.customerPhone.trim() : null,
    notes: 'POS Web Checkout'
  };

  const btnCheckout = document.getElementById('btnCheckout');
  btnCheckout.disabled = true;
  btnCheckout.textContent = '⏳ Memproses...';

  try {
    const result = await posApi.checkout(payload);
    soundFx.playSuccessChime();
    state.lastTransaction = result;

    // Bersihkan keranjang, state pelanggan, & reset metode bayar ke CASH untuk pelanggan berikutnya
    state.cart = [];
    state.cashPaid = 0;
    state.customerPhone = '';
    document.getElementById('cashPaidInput').value = '';
    document.getElementById('customerPhoneInput').value = '';
    setPaymentMethod('CASH');
    renderCart();

    // Reload stok & stats
    await loadProducts();
    await refreshStats();

    // Tampilkan modal struk & pemicu cetak
    openReceiptModal(result.invoice_number);
  } catch (err) {
    soundFx.playErrorSound();
    showToast(`Checkout Gagal: ${err.message}`, 'error');
  } finally {
    btnCheckout.disabled = state.cart.length === 0;
    btnCheckout.innerHTML = '⚡ [F9] BAYAR & CETAK STRUK';
  }
};

// --- MODALS (RECEIPT, RETURN, PRINTER) ---
window.openReceiptModal = async function(invoiceNumber) {
  const modal = document.getElementById('receiptModal');
  const previewEl = document.getElementById('receiptPreview');
  state.lastTransaction = { invoice_number: invoiceNumber };
  previewEl.textContent = 'Memuat pratinjau struk...';
  modal.classList.add('active');

  try {
    const printRes = await posApi.printReceipt(
      invoiceNumber,
      state.selectedPrinter,
      state.paperWidth,
      state.networkIp
    );
    previewEl.textContent = printRes.text_preview || 'Struk dicetak ke printer fisik.';
    document.getElementById('modalReceiptInv').textContent = invoiceNumber;
    showToast(
      printRes.status === 'warning' ? printRes.message : `Nota ${invoiceNumber} berhasil diproses!`,
      printRes.status === 'warning' ? 'info' : 'success'
    );
  } catch (err) {
    previewEl.textContent = `Error memuat struk: ${err.message}`;
  }
};

window.printReceiptViaBrowser = function() {
  window.print();
};

window.reprintCurrentReceipt = async function() {
  if (!state.lastTransaction) return;
  try {
    const res = await posApi.printReceipt(
      state.lastTransaction.invoice_number,
      state.selectedPrinter,
      state.paperWidth,
      state.networkIp
    );
    showToast(res.message || 'Struk dikirim ke printer', res.status === 'warning' ? 'error' : 'info');
  } catch (err) {
    showToast(`Gagal cetak: ${err.message}`, 'error');
  }
};

window.openReturnModal = function() {
  if (!isAdmin()) {
    showToast('Fitur Retur khusus untuk akun ADMIN.', 'error');
    return;
  }
  document.getElementById('returnModal').classList.add('active');
  const invInput = document.getElementById('returnInvoiceInput');
  invInput.value = '';
  document.getElementById('returnItemsContainer').innerHTML = `
    <p style="color: var(--text-dim); text-align: center; padding: 20px 0;">
      Masukkan nomor nota untuk melihat daftar aki yang dibeli
    </p>
  `;
  setTimeout(() => invInput.focus(), 50);
};

window.searchInvoiceForReturn = async function() {
  const inv = document.getElementById('returnInvoiceInput').value.trim();
  if (!inv) return;

  const container = document.getElementById('returnItemsContainer');
  container.innerHTML = '<p style="color: var(--text-dim); text-align: center;">Mencari nota...</p>';

  try {
    const data = await posApi.getTransaction(inv);
    const tx = data.transaction;
    const items = data.items;

    if (items.length === 0) {
      container.innerHTML = '<p style="color: var(--accent-rose); text-align: center;">Tidak ada item pada nota ini.</p>';
      return;
    }

    container.innerHTML = `
      <div style="background: rgba(0,0,0,0.2); padding: 10px; border-radius: 6px; margin-bottom: 12px; font-size: 0.8rem;">
        <div><strong>No. Nota:</strong> ${escapeHtml(tx.invoice_number)} | <strong>Status:</strong> ${escapeHtml(tx.status)}</div>
        <div><strong>Waktu:</strong> ${new Date(tx.created_at).toLocaleString('id-ID')} | <strong>Kasir:</strong> ${escapeHtml(tx.cashier_name)}</div>
      </div>
      <div style="display: flex; flex-direction: column; gap: 8px;">
        ${items.map(it => {
          const avail = it.available_for_return;
          return `
            <div style="background: var(--bg-card); padding: 10px; border-radius: 6px; border: 1px solid var(--border-color);">
              <div style="display: flex; justify-content: space-between; font-weight: 700; font-size: 0.85rem;">
                <span>${escapeHtml(it.product_name)}</span>
                <span>Rp ${Math.round(it.unit_price).toLocaleString('id-ID')}</span>
              </div>
              <div style="font-size: 0.75rem; color: var(--text-muted); margin: 4px 0;">
                Beli: ${it.quantity} | Sudah diretur: ${it.already_returned_qty} | <strong>Dapat diretur: ${avail}</strong>
              </div>
              ${avail > 0 ? `
                <div style="display: flex; gap: 8px; align-items: center; margin-top: 6px;">
                  <label style="font-size: 0.75rem;">Jml Retur:</label>
                  <input type="number" id="retQty_${it.transaction_item_id}" min="1" max="${avail}" value="1" 
                         style="width: 50px; background: var(--bg-primary); border: 1px solid var(--border-color); color: white; padding: 2px 6px; border-radius: 4px;">
                  <select id="retAction_${it.transaction_item_id}" style="background: var(--bg-primary); border: 1px solid var(--border-color); color: white; padding: 3px 6px; border-radius: 4px; font-size: 0.75rem;">
                    <option value="RESTOCK">Kembali ke Rak (RESTOCK)</option>
                    <option value="DEFECTIVE">Aki Rusak / Klaim Pabrik (DEFECTIVE)</option>
                  </select>
                  <button onclick="processSingleReturn('${escapeHtml(tx.invoice_number)}', ${it.transaction_item_id}, ${avail})" 
                          style="background: var(--accent-rose); border: none; color: white; padding: 4px 10px; border-radius: 4px; font-size: 0.75rem; font-weight: 700; cursor: pointer;">
                    Retur
                  </button>
                </div>
              ` : '<div style="color: var(--accent-green); font-size: 0.75rem;">Sudah diretur seluruhnya</div>'}
            </div>
          `;
        }).join('')}
      </div>
    `;
  } catch (err) {
    container.innerHTML = `<p style="color: var(--accent-rose); text-align: center;">${escapeHtml(err.message)}</p>`;
  }
};

window.processSingleReturn = async function(invoiceNumber, txItemId, maxAvail) {
  const qtyInput = document.getElementById(`retQty_${txItemId}`);
  const actionSelect = document.getElementById(`retAction_${txItemId}`);
  const qty = parseInt(qtyInput.value, 10);
  const action = actionSelect.value;

  if (Number.isNaN(qty) || qty < 1 || (maxAvail && qty > maxAvail)) {
    soundFx.playErrorSound();
    showToast(`Jumlah retur harus antara 1 sampai ${maxAvail || 1} unit.`, 'error');
    return;
  }

  const reason = prompt('Masukkan alasan retur (minimal 3 karakter, contoh: salah tipe aki / aki drop):', 'Salah beli tipe aki');
  if (!reason) return;
  if (reason.trim().length < 3) {
    soundFx.playErrorSound();
    showToast('Alasan retur minimal 3 karakter.', 'error');
    return;
  }

  try {
    const payload = {
      invoice_number: invoiceNumber,
      items: [{ transaction_item_id: txItemId, quantity: qty, action: action }],
      reason: reason.trim(),
      cashier_name: state.cashierName
    };
    const res = await posApi.submitReturn(payload);
    soundFx.playSuccessChime();
    showToast(`Retur ${res.return_number} berhasil! Refund Rp ${Math.round(res.total_refund_amount).toLocaleString('id-ID')}`, 'success');
    closeAllModals();
    await loadProducts();
    await refreshStats();
  } catch (err) {
    soundFx.playErrorSound();
    showToast(`Gagal retur: ${err.message}`, 'error');
  }
};

window.openPrinterModal = async function() {
  document.getElementById('printerModal').classList.add('active');
  const selectEl = document.getElementById('printerSelect');
  const ipInput = document.getElementById('printerNetworkIpInput');
  selectEl.innerHTML = '<option value="">Memuat daftar printer...</option>';
  if (ipInput) ipInput.value = state.networkIp || '';

  try {
    const res = await posApi.getPrinters();
    selectEl.innerHTML = res.printers.map(p => `
      <option value="${escapeHtml(p.name)}" ${p.name === state.selectedPrinter ? 'selected' : ''}>
        ${escapeHtml(p.name)} (${escapeHtml(p.type)}) ${p.is_default ? '★ Default' : ''}
      </option>
    `).join('');
    document.getElementById('paperWidthSelect').value = state.paperWidth;
  } catch (err) {
    selectEl.innerHTML = '<option value="VIRTUAL_PREVIEW">VIRTUAL_PREVIEW (Fallback)</option>';
  }
};

window.savePrinterSettings = function() {
  const printerName = document.getElementById('printerSelect').value || 'VIRTUAL_PREVIEW';
  const paperWidth = parseInt(document.getElementById('paperWidthSelect').value, 10) || 58;
  const ipInput = document.getElementById('printerNetworkIpInput');
  const networkIp = ipInput ? ipInput.value.trim() : '';

  state.selectedPrinter = printerName;
  state.paperWidth = paperWidth;
  state.networkIp = networkIp;
  localStorage.setItem('bb_selected_printer', printerName);
  localStorage.setItem('bb_paper_width', paperWidth);
  localStorage.setItem('bb_printer_network_ip', networkIp);
  showToast('Pengaturan printer berhasil disimpan.', 'success');
  closeAllModals();
};

window.triggerHardwareTest = async function() {
  const printerName = document.getElementById('printerSelect').value || 'VIRTUAL_PREVIEW';
  const paperWidth = parseInt(document.getElementById('paperWidthSelect').value, 10) || 58;
  const ipInput = document.getElementById('printerNetworkIpInput');
  const networkIp = ipInput ? ipInput.value.trim() : '';
  try {
    const res = await posApi.printTestPage(printerName, paperWidth, networkIp);
    showToast(`Uji cetak: ${res.message}`, res.status === 'warning' ? 'error' : 'info');
  } catch (err) {
    showToast(`Gagal uji cetak: ${err.message}`, 'error');
  }
};

const SUB_MODAL_IDS = ['productFormModal', 'restockModal', 'movementsModal', 'txDetailModal', 'userFormModal'];

function handleEscapeKey() {
  // Tutup sub-modal terlebih dahulu tanpa menutup CMS modal di belakangnya
  for (const id of SUB_MODAL_IDS) {
    const el = document.getElementById(id);
    if (el && el.classList.contains('active')) {
      el.classList.remove('active');
      return;
    }
  }
  closeAllModals();
}

window.closeAllModals = function() {
  document.querySelectorAll('.modal-overlay').forEach(m => m.classList.remove('active'));
  document.getElementById('barcodeInput').focus();
};

// --- STATS WIDGET ---
async function refreshStats() {
  try {
    const stats = await posApi.getStats();
    if (!stats) return;
    document.getElementById('statRevenue').textContent = `Rp ${Math.round(stats.today_revenue).toLocaleString('id-ID')}`;
    document.getElementById('statTxCount').textContent = stats.today_transactions_count;
  } catch (e) {
    console.warn("Gagal update stats:", e);
  }
}

// --- TOAST NOTIFICATIONS ---
function showToast(msg, type = 'info') {
  const container = document.getElementById('toastContainer');
  const toast = document.createElement('div');
  toast.className = `toast ${type}`;
  toast.innerHTML = `<span>${type === 'success' ? '✓' : type === 'error' ? '⚠' : 'ℹ'}</span> ${escapeHtml(msg)}`;
  container.appendChild(toast);

  setTimeout(() => {
    toast.style.opacity = '0';
    toast.style.transform = 'translateY(10px)';
    toast.style.transition = 'all 0.2s';
    setTimeout(() => toast.remove(), 200);
  }, 3500);
}

// --- CMS & INVENTORY MANAGEMENT CONTROLLER ---

window.openCmsModal = async function() {
  if (!isAdmin()) {
    showToast('Fitur Kelola Stok khusus untuk akun ADMIN.', 'error');
    return;
  }
  document.getElementById('cmsModal').classList.add('active');
  document.getElementById('cmsSearchInput').value = '';
  document.getElementById('cmsCategoryFilter').value = '';
  await loadCmsData();
};

async function loadCmsData() {
  try {
    state.products = await posApi.getProducts();
    filterCmsTable();
  } catch (err) {
    showToast(`Gagal memuat inventori: ${err.message}`, 'error');
  }
}

window.filterCmsTable = function() {
  const search = document.getElementById('cmsSearchInput').value.toLowerCase().trim();
  const categoryId = document.getElementById('cmsCategoryFilter').value;

  let filtered = state.products;

  if (categoryId) {
    filtered = filtered.filter(p => p.category_id === parseInt(categoryId));
  }

  if (search) {
    filtered = filtered.filter(p =>
      p.name.toLowerCase().includes(search) ||
      p.brand.toLowerCase().includes(search) ||
      p.sku.toLowerCase().includes(search)
    );
  }

  renderCmsTable(filtered);
};

function renderCmsTable(productsList) {
  const tbody = document.getElementById('cmsTableBody');
  const summaryEl = document.getElementById('cmsSummaryInfo');

  const totalTypes = productsList.length;
  const totalUnits = productsList.reduce((acc, p) => acc + p.stock_quantity, 0);
  summaryEl.textContent = `Menampilkan ${totalTypes} tipe baterai (Total stok fisik: ${totalUnits} unit)`;

  if (productsList.length === 0) {
    tbody.innerHTML = `
      <tr>
        <td colspan="8" style="text-align: center; padding: 30px; color: var(--text-dim);">
          Tidak ada produk yang cocok dengan pencarian.
        </td>
      </tr>
    `;
    return;
  }

  tbody.innerHTML = productsList.map(p => {
    let statusClass = 'safe';
    let statusText = `Aman (${p.stock_quantity})`;

    if (p.stock_quantity === 0) {
      statusClass = 'out';
      statusText = 'Habis (0)';
    } else if (p.stock_quantity <= p.min_stock_alert) {
      statusClass = 'low';
      statusText = `Menipis (${p.stock_quantity})`;
    }

    return `
      <tr>
        <td style="font-family: monospace; font-weight: 700; color: var(--accent-cyan);">${escapeHtml(p.sku)}</td>
        <td>
          <div style="font-weight: 700; color: var(--text-main);">${escapeHtml(p.name)}</div>
          <div style="font-size: 0.72rem; color: var(--text-dim);">${escapeHtml(p.brand)} • ${p.voltage || 12}V ${p.capacity_ah ? p.capacity_ah + 'Ah' : ''} • ${escapeHtml(p.battery_type || 'MF')}</div>
        </td>
        <td><span class="brand-tag">${escapeHtml(p.category_name || '-')}</span></td>
        <td style="color: var(--text-muted);">Rp ${Math.round(p.buy_price).toLocaleString('id-ID')}</td>
        <td style="font-weight: 700; color: var(--accent-cyan-hover);">Rp ${Math.round(p.sell_price).toLocaleString('id-ID')}</td>
        <td>
          <span class="status-badge ${statusClass}">${statusText}</span>
        </td>
        <td style="font-size: 0.75rem;">${p.warranty_months > 0 ? p.warranty_months + ' Bln' : '-'}</td>
        <td style="text-align: center;">
          <div style="display: flex; gap: 4px; justify-content: center;">
            <button class="btn-action-sm restock" onclick="openRestockModal(${p.id})" title="Tambah Stok Masuk">+ Restock</button>
            <button class="btn-action-sm" onclick="openEditProductForm(${p.id})" title="Edit Data Aki">✏️</button>
            <button class="btn-action-sm" onclick="openMovementsModal(${p.id})" title="Kartu Stok Mutasi">📋</button>
            <button class="btn-action-sm delete" onclick="handleDeleteProduct(${p.id})" title="Hapus Produk">🗑️</button>
          </div>
        </td>
      </tr>
    `;
  }).join('');
}

// --- FORM TAMBAH / EDIT PRODUK ---
window.openProductForm = function() {
  document.getElementById('productFormModal').classList.add('active');
  document.getElementById('productFormTitle').textContent = 'Tambah Aki / Baterai Baru';
  document.getElementById('pFormId').value = '';
  document.getElementById('pFormCategory').value = '1';
  document.getElementById('pFormSku').value = '';
  document.getElementById('pFormSku').readOnly = false;
  document.getElementById('pFormName').value = '';
  document.getElementById('pFormBrand').value = '';
  document.getElementById('pFormBatteryType').value = 'MF (Kering)';
  document.getElementById('pFormVoltage').value = '12';
  document.getElementById('pFormAh').value = '';
  document.getElementById('pFormBuyPrice').value = '';
  document.getElementById('pFormSellPrice').value = '';
  document.getElementById('pFormStockWrapper').style.display = 'block';
  document.getElementById('pFormStock').value = '0';
  document.getElementById('pFormMinStock').value = '3';
  document.getElementById('pFormWarranty').value = '6';
};

window.openEditProductForm = function(productId) {
  const p = state.products.find(it => it.id === productId);
  if (!p) return;

  document.getElementById('productFormModal').classList.add('active');
  document.getElementById('productFormTitle').textContent = `Edit Produk: ${p.name}`;
  document.getElementById('pFormId').value = p.id;
  document.getElementById('pFormCategory').value = p.category_id || '1';
  document.getElementById('pFormSku').value = p.sku;
  document.getElementById('pFormSku').readOnly = true; // SKU tidak diubah saat edit
  document.getElementById('pFormName').value = p.name;
  document.getElementById('pFormBrand').value = p.brand;

  const batteryTypeSelect = document.getElementById('pFormBatteryType');
  const bType = p.battery_type || 'MF (Kering)';
  if (!Array.from(batteryTypeSelect.options).some(opt => opt.value === bType)) {
    const customOpt = document.createElement('option');
    customOpt.value = bType;
    customOpt.textContent = bType;
    batteryTypeSelect.appendChild(customOpt);
  }
  batteryTypeSelect.value = bType;

  document.getElementById('pFormVoltage').value = p.voltage !== null && p.voltage !== undefined ? p.voltage : 12;
  document.getElementById('pFormAh').value = p.capacity_ah !== null && p.capacity_ah !== undefined ? p.capacity_ah : '';
  document.getElementById('pFormBuyPrice').value = p.buy_price;
  document.getElementById('pFormSellPrice').value = p.sell_price;
  document.getElementById('pFormStockWrapper').style.display = 'none'; // Stok diedit via Restock
  document.getElementById('pFormMinStock').value = p.min_stock_alert;
  document.getElementById('pFormWarranty').value = p.warranty_months;
};

window.generateRandomSku = function() {
  const randomNum = Math.floor(1000000000 + Math.random() * 9000000000);
  document.getElementById('pFormSku').value = `899${randomNum.toString().substring(0, 7)}`;
};

window.handleSaveProduct = async function(e) {
  e.preventDefault();
  const prodId = document.getElementById('pFormId').value;
  const isEdit = !!prodId;

  const voltageVal = parseFloat(document.getElementById('pFormVoltage').value);
  const ahRaw = document.getElementById('pFormAh').value.trim();
  const ahVal = ahRaw === '' ? null : parseFloat(ahRaw);
  const buyPriceVal = parseFloat(document.getElementById('pFormBuyPrice').value);
  const sellPriceVal = parseFloat(document.getElementById('pFormSellPrice').value);
  const minStockVal = parseInt(document.getElementById('pFormMinStock').value, 10);
  const warrantyVal = parseInt(document.getElementById('pFormWarranty').value, 10);

  const payload = {
    category_id: parseInt(document.getElementById('pFormCategory').value, 10),
    name: document.getElementById('pFormName').value.trim(),
    brand: document.getElementById('pFormBrand').value.trim(),
    battery_type: document.getElementById('pFormBatteryType').value,
    voltage: Number.isNaN(voltageVal) ? 12 : voltageVal,
    capacity_ah: ahVal !== null && !Number.isNaN(ahVal) ? ahVal : null,
    buy_price: Number.isNaN(buyPriceVal) ? 0 : buyPriceVal,
    sell_price: Number.isNaN(sellPriceVal) ? 0 : sellPriceVal,
    min_stock_alert: Number.isNaN(minStockVal) ? 3 : minStockVal,
    warranty_months: Number.isNaN(warrantyVal) ? 0 : warrantyVal
  };

  if (!isEdit) {
    payload.sku = document.getElementById('pFormSku').value.trim();
    const stockVal = parseInt(document.getElementById('pFormStock').value, 10);
    payload.stock_quantity = Number.isNaN(stockVal) ? 0 : stockVal;
  }

  try {
    if (isEdit) {
      await posApi.updateProduct(prodId, payload);
      showToast('Informasi produk berhasil diperbarui.', 'success');
    } else {
      await posApi.createProduct(payload);
      showToast('Produk aki baru berhasil didaftarkan!', 'success');
    }
    closeSubModal('productFormModal');
    await loadProducts();
    await loadCmsData();
  } catch (err) {
    soundFx.playErrorSound();
    showToast(`Gagal menyimpan: ${err.message}`, 'error');
  }
};

// --- RESTOCK (KULAKAN MASUK) ---
window.openRestockModal = function(productId) {
  const p = state.products.find(it => it.id === productId);
  if (!p) return;

  document.getElementById('restockModal').classList.add('active');
  document.getElementById('restockProdId').value = p.id;
  document.getElementById('restockProdName').textContent = `${p.brand} - ${p.name}`;
  document.getElementById('restockCurrentStock').textContent = p.stock_quantity;
  document.getElementById('restockQtyInput').value = '';
  document.getElementById('restockBuyPriceInput').value = '';
  document.getElementById('restockNotesInput').value = '';
  document.getElementById('restockQtyInput').focus();
};

window.handleSaveRestock = async function(e) {
  e.preventDefault();
  const prodId = document.getElementById('restockProdId').value;
  const qty = parseInt(document.getElementById('restockQtyInput').value);
  const buyPriceVal = document.getElementById('restockBuyPriceInput').value;
  const notes = document.getElementById('restockNotesInput').value.trim();

  if (!qty || qty <= 0) {
    showToast('Jumlah unit masuk harus lebih dari 0', 'error');
    return;
  }

  const payload = {
    quantity_added: qty,
    buy_price: buyPriceVal ? parseFloat(buyPriceVal) : null,
    supplier_notes: notes || null
  };

  try {
    const updated = await posApi.restockProduct(prodId, payload);
    soundFx.playSuccessChime();
    showToast(`Stok ${updated.name} berhasil ditambah +${qty} unit! (Total: ${updated.stock_quantity})`, 'success');
    closeSubModal('restockModal');
    await loadProducts();
    await loadCmsData();
    await refreshStats();
  } catch (err) {
    soundFx.playErrorSound();
    showToast(`Gagal restock: ${err.message}`, 'error');
  }
};

// --- RIWAYAT KARTU STOK ---
window.openMovementsModal = async function(productId) {
  const p = state.products.find(it => it.id === productId);
  if (!p) return;

  document.getElementById('movementsModal').classList.add('active');
  document.getElementById('movementsModalTitle').textContent = `Kartu Stok: ${p.name}`;
  const tbody = document.getElementById('movementsTableBody');
  tbody.innerHTML = '<tr><td colspan="5" style="text-align: center; padding: 20px;">Memuat riwayat...</td></tr>';

  try {
    const movements = await posApi.getProductMovements(productId);
    if (movements.length === 0) {
      tbody.innerHTML = '<tr><td colspan="5" style="text-align: center; padding: 20px; color: var(--text-dim);">Belum ada riwayat mutasi.</td></tr>';
      return;
    }

    tbody.innerHTML = movements.map(m => {
      const isPositive = m.quantity_change > 0;
      const changeClass = isPositive ? 'color: var(--accent-green);' : 'color: var(--accent-rose);';
      const changeSign = isPositive ? `+${m.quantity_change}` : `${m.quantity_change}`;
      const timeStr = new Date(m.created_at).toLocaleString('id-ID');

      return `
        <tr>
          <td style="color: var(--text-dim);">${escapeHtml(timeStr)}</td>
          <td><span class="brand-tag">${escapeHtml(m.movement_type)}</span></td>
          <td style="font-weight: 700; ${changeClass}">${changeSign}</td>
          <td style="font-weight: 700;">${m.stock_balance}</td>
          <td style="color: var(--text-muted); font-size: 0.75rem;">${escapeHtml(m.reference_id || '')} ${m.notes ? '• ' + escapeHtml(m.notes) : ''}</td>
        </tr>
      `;
    }).join('');
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="5" style="color: var(--accent-rose); text-align: center;">Error: ${escapeHtml(err.message)}</td></tr>`;
  }
};

// --- HAPUS PRODUK ---
window.handleDeleteProduct = async function(productId) {
  const prod = state.products.find(it => it.id === productId);
  const name = prod ? prod.name : `ID ${productId}`;
  if (!confirm(`Yakin ingin menghapus produk "${name}" dari sistem?\nPerhatian: Produk yang sudah ada riwayat transaksi penjualan tidak dapat dihapus.`)) {
    return;
  }

  try {
    const res = await posApi.deleteProduct(productId);
    showToast(res.message || 'Produk berhasil dihapus.', 'success');
    await loadProducts();
    await loadCmsData();
  } catch (err) {
    soundFx.playErrorSound();
    showToast(err.message, 'error');
  }
};

window.closeSubModal = function(modalId) {
  document.getElementById(modalId).classList.remove('active');
};

// --- HELPER FORMAT TANGGAL & RUPIAH ---
function toLocalIsoDate(d) {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}

function formatRupiah(amount) {
  const num = Math.round(Number(amount) || 0);
  const prefix = num < 0 ? '-Rp ' : 'Rp ';
  return `${prefix}${Math.abs(num).toLocaleString('id-ID')}`;
}

// --- RIWAYAT TRANSAKSI CONTROLLER (F4) ---
window.openHistoryModal = async function() {
  document.getElementById('historyModal').classList.add('active');
  document.getElementById('historySearchInput').value = '';
  document.getElementById('historyPaymentFilter').value = '';
  document.getElementById('historyStatusFilter').value = '';
  setHistoryPreset('month');
};

window.setHistoryPreset = function(preset) {
  const today = new Date();
  const startEl = document.getElementById('historyStartDate');
  const endEl = document.getElementById('historyEndDate');

  if (preset === 'today') {
    const t = toLocalIsoDate(today);
    startEl.value = t;
    endEl.value = t;
  } else if (preset === '7d') {
    const start = new Date(today);
    start.setDate(today.getDate() - 6);
    startEl.value = toLocalIsoDate(start);
    endEl.value = toLocalIsoDate(today);
  } else if (preset === 'month') {
    const start = new Date(today.getFullYear(), today.getMonth(), 1);
    startEl.value = toLocalIsoDate(start);
    endEl.value = toLocalIsoDate(today);
  } else {
    startEl.value = '';
    endEl.value = '';
  }

  loadHistoryTransactions();
};

function getHistoryFilters() {
  return {
    start_date: document.getElementById('historyStartDate').value || '',
    end_date: document.getElementById('historyEndDate').value || '',
    search: document.getElementById('historySearchInput').value.trim(),
    payment_method: document.getElementById('historyPaymentFilter').value || '',
    status: document.getElementById('historyStatusFilter').value || '',
    limit: 200
  };
}

window.loadHistoryTransactions = async function() {
  const tbody = document.getElementById('historyTableBody');
  const summaryEl = document.getElementById('historySummaryInfo');
  tbody.innerHTML = '<tr><td colspan="9" style="text-align: center; padding: 30px; color: var(--text-dim);">Memuat riwayat transaksi...</td></tr>';

  try {
    const res = await posApi.getTransactions(getHistoryFilters());
    const rows = res.items || [];

    const totalNet = rows.reduce((acc, r) => acc + r.net_amount, 0);
    const totalProfit = rows.reduce((acc, r) => acc + r.net_profit, 0);
    summaryEl.textContent = isAdmin()
      ? `Menampilkan ${rows.length} dari ${res.total_count} nota • Total Omzet Bersih: ${formatRupiah(totalNet)} • Estimasi Laba: ${formatRupiah(totalProfit)}`
      : `Menampilkan ${rows.length} dari ${res.total_count} nota • Total Omzet Bersih: ${formatRupiah(totalNet)}`;

    if (rows.length === 0) {
      tbody.innerHTML = `<tr><td colspan="${isAdmin() ? 9 : 8}" style="text-align: center; padding: 36px; color: var(--text-dim);">Belum ada transaksi pada filter/periode ini.</td></tr>`;
      return;
    }

    tbody.innerHTML = rows.map(tx => {
      const timeStr = new Date(tx.created_at).toLocaleString('id-ID');
      let statusCls = 'safe';
      let statusLabel = 'Selesai';
      if (tx.status === 'PARTIALLY_RETURNED') {
        statusCls = 'low';
        statusLabel = 'Retur Sebagian';
      } else if (tx.status === 'FULLY_RETURNED') {
        statusCls = 'out';
        statusLabel = 'Retur Penuh';
      }

      const snHtml = (tx.serial_numbers || [])
        .map(sn => `<span class="sn-pill">SN: ${escapeHtml(sn)}</span>`)
        .join('');

      const profitColor = tx.net_profit >= 0 ? 'var(--accent-green)' : 'var(--accent-rose)';
      const refundNote = tx.refunded_amount > 0
        ? `<div style="font-size: 0.7rem; color: var(--accent-rose);">Retur -${formatRupiah(tx.refunded_amount)}</div>`
        : '';

      return `
        <tr>
          <td style="font-size: 0.76rem; color: var(--text-muted); white-space: nowrap;">${escapeHtml(timeStr)}</td>
          <td style="font-family: monospace; font-weight: 700; color: var(--accent-cyan); white-space: nowrap;">${escapeHtml(tx.invoice_number)}</td>
          <td>
            <div style="font-size: 0.8rem; font-weight: 600;">${escapeHtml(tx.customer_phone || 'Walk-in')}</div>
            <div style="font-size: 0.7rem; color: var(--text-dim);">Kasir: ${escapeHtml(tx.cashier_name)}</div>
          </td>
          <td style="max-width: 280px;">
            <div style="font-size: 0.8rem; color: var(--text-main);">${escapeHtml(tx.product_summary)}</div>
            <div>${snHtml}</div>
          </td>
          <td><span class="brand-tag">${escapeHtml(tx.payment_method)}</span></td>
          <td style="white-space: nowrap;">
            <div style="font-weight: 700; color: var(--accent-cyan-hover);">${formatRupiah(tx.net_amount)}</div>
            ${refundNote}
          </td>
          <td class="admin-only" style="font-weight: 700; color: ${profitColor}; white-space: nowrap;">${formatRupiah(tx.net_profit)}</td>
          <td><span class="status-badge ${statusCls}">${statusLabel}</span></td>
          <td style="text-align: center; white-space: nowrap;">
            <div style="display: flex; gap: 4px; justify-content: center;">
              <button class="btn-action-sm" onclick="openTxDetailModal('${escapeHtml(tx.invoice_number)}')" title="Lihat Rincian Nota">👁️ Detail</button>
              <button class="btn-action-sm" onclick="reprintFromHistory('${escapeHtml(tx.invoice_number)}')" title="Cetak Ulang Struk">🖨️</button>
              ${isAdmin() && tx.status !== 'FULLY_RETURNED' ? `<button class="btn-action-sm delete" onclick="openReturnFromHistory('${escapeHtml(tx.invoice_number)}')" title="Proses Retur">↩</button>` : ''}
            </div>
          </td>
        </tr>
      `;
    }).join('');
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="9" style="text-align: center; padding: 24px; color: var(--accent-rose);">Error: ${escapeHtml(err.message)}</td></tr>`;
    summaryEl.textContent = 'Gagal memuat riwayat transaksi.';
  }
};

window.openTxDetailModal = async function(invoiceNumber) {
  const modal = document.getElementById('txDetailModal');
  const titleEl = document.getElementById('txDetailTitle');
  const bodyEl = document.getElementById('txDetailBody');
  const footerEl = document.getElementById('txDetailFooter');

  titleEl.textContent = `Detail Nota: ${invoiceNumber}`;
  bodyEl.innerHTML = '<p style="text-align: center; color: var(--text-dim); padding: 20px;">Memuat rincian transaksi...</p>';
  modal.classList.add('active');

  try {
    const data = await posApi.getTransaction(invoiceNumber);
    const tx = data.transaction;
    const items = data.items || [];
    const returns = data.returns || [];

    const itemsHtml = items.map(it => `
      <tr>
        <td>
          <div style="font-weight: 700;">${escapeHtml(it.product_name)}</div>
          <div style="font-size: 0.72rem; color: var(--text-dim);">
            SKU: ${escapeHtml(it.sku)} • Garansi: ${it.warranty_months > 0 ? it.warranty_months + ' Bln' : 'Non-Garansi'}
          </div>
          ${it.serial_number ? `<span class="sn-pill">SN: ${escapeHtml(it.serial_number)}</span>` : ''}
        </td>
        <td style="text-align: center;">${it.quantity}${it.already_returned_qty > 0 ? ` <span style="color:var(--accent-rose); font-size:0.72rem;">(-${it.already_returned_qty} retur)</span>` : ''}</td>
        <td style="text-align: right;">${formatRupiah(it.unit_price)}</td>
        <td style="text-align: right; font-weight: 700;">${formatRupiah(it.subtotal)}</td>
      </tr>
    `).join('');

    const returnsHtml = returns.length > 0 ? `
      <div style="margin-top: 14px; background: rgba(244, 63, 94, 0.08); border: 1px solid rgba(244, 63, 94, 0.3); border-radius: 8px; padding: 10px 12px;">
        <div style="font-weight: 700; font-size: 0.8rem; color: var(--accent-rose); margin-bottom: 6px;">↩ Riwayat Retur pada Nota Ini</div>
        ${returns.map(r => `
          <div style="font-size: 0.78rem; padding: 4px 0; border-top: 1px solid rgba(255,255,255,0.06);">
            <strong>${escapeHtml(r.return_number)}</strong> • ${new Date(r.created_at).toLocaleString('id-ID')} • Refund: <strong>${formatRupiah(r.total_refund_amount)}</strong><br>
            <span style="color: var(--text-muted);">Alasan: ${escapeHtml(r.reason)} (Kasir: ${escapeHtml(r.cashier_name)})</span>
          </div>
        `).join('')}
      </div>
    ` : '';

    bodyEl.innerHTML = `
      <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 10px; background: rgba(0,0,0,0.22); padding: 12px; border-radius: 8px; margin-bottom: 14px; font-size: 0.82rem;">
        <div><strong>No. Nota:</strong> <span style="font-family: monospace; color: var(--accent-cyan);">${escapeHtml(tx.invoice_number)}</span></div>
        <div><strong>Waktu:</strong> ${new Date(tx.created_at).toLocaleString('id-ID')}</div>
        <div><strong>Kasir:</strong> ${escapeHtml(tx.cashier_name)}</div>
        <div><strong>No. HP Pelanggan:</strong> ${escapeHtml(tx.customer_phone || '-')}</div>
        <div><strong>Metode Bayar:</strong> <span class="brand-tag">${escapeHtml(tx.payment_method)}</span></div>
        <div><strong>Status:</strong> ${escapeHtml(tx.status)}</div>
      </div>

      <table class="cms-table" style="font-size: 0.82rem;">
        <thead>
          <tr>
            <th>Produk & Garansi</th>
            <th style="text-align: center;">Qty</th>
            <th style="text-align: right;">Harga</th>
            <th style="text-align: right;">Subtotal</th>
          </tr>
        </thead>
        <tbody>${itemsHtml}</tbody>
      </table>

      <div style="margin-top: 12px; display: flex; flex-direction: column; align-items: flex-end; gap: 4px; font-size: 0.85rem;">
        <div>Total Belanja: <strong style="color: var(--accent-cyan-hover); font-size: 1rem;">${formatRupiah(tx.total_amount)}</strong></div>
        <div style="color: var(--text-muted);">Dibayar (${escapeHtml(tx.payment_method)}): ${formatRupiah(tx.cash_paid)} | Kembalian: ${formatRupiah(tx.change_due)}</div>
      </div>
      ${returnsHtml}
    `;

    footerEl.innerHTML = `
      <button class="btn-nav" onclick="reprintFromHistory('${escapeHtml(tx.invoice_number)}')" style="background: var(--accent-blue); color: white;">
        🖨️ Cetak Ulang Struk
      </button>
      ${isAdmin() && tx.status !== 'FULLY_RETURNED' ? `
        <button class="btn-nav" onclick="openReturnFromHistory('${escapeHtml(tx.invoice_number)}')" style="background: var(--accent-rose); color: white;">
          ↩ Proses Retur
        </button>
      ` : ''}
      <button class="btn-nav" onclick="closeSubModal('txDetailModal')">Tutup</button>
    `;
  } catch (err) {
    bodyEl.innerHTML = `<p style="color: var(--accent-rose); text-align: center; padding: 20px;">${escapeHtml(err.message)}</p>`;
  }
};

window.reprintFromHistory = function(invoiceNumber) {
  closeAllModals();
  openReceiptModal(invoiceNumber);
};

window.openReturnFromHistory = function(invoiceNumber) {
  closeAllModals();
  openReturnModal();
  document.getElementById('returnInvoiceInput').value = invoiceNumber;
  searchInvoiceForReturn();
};

window.exportHistoryCsv = function() {
  const filters = getHistoryFilters();
  filters.report_type = 'transactions';
  window.location.href = posApi.getExportUrl(filters);
};

// --- LAPORAN LABA RUGI CONTROLLER (F6) ---
window.openReportModal = async function() {
  if (!isAdmin()) {
    showToast('Laporan Laba Rugi khusus untuk akun ADMIN.', 'error');
    return;
  }
  document.getElementById('reportModal').classList.add('active');
  switchReportTab('daily');
  setReportPreset('month');
};

window.setReportPreset = function(preset) {
  const today = new Date();
  let start = new Date(today);
  if (preset === 'today') {
    start = new Date(today);
  } else if (preset === '7d') {
    start.setDate(today.getDate() - 6);
  } else if (preset === 'month') {
    start = new Date(today.getFullYear(), today.getMonth(), 1);
  } else if (preset === 'year') {
    start = new Date(today.getFullYear(), 0, 1);
  }

  document.getElementById('reportStartDate').value = toLocalIsoDate(start);
  document.getElementById('reportEndDate').value = toLocalIsoDate(today);

  document.querySelectorAll('[data-rpreset]').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.rpreset === preset);
  });

  loadProfitLossReport();
};

window.switchReportTab = function(tab) {
  document.querySelectorAll('[data-rtab]').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.rtab === tab);
  });
  document.getElementById('reportDailyPanel').style.display = tab === 'daily' ? 'block' : 'none';
  document.getElementById('reportProductsPanel').style.display = tab === 'products' ? 'block' : 'none';
};

window.loadProfitLossReport = async function() {
  const startDate = document.getElementById('reportStartDate').value;
  const endDate = document.getElementById('reportEndDate').value;
  const heroGrid = document.getElementById('reportHeroGrid');
  const statementBody = document.getElementById('reportStatementBody');
  const payBars = document.getElementById('reportPaymentBars');
  const unitHealth = document.getElementById('reportUnitHealth');
  const defectiveNote = document.getElementById('reportDefectiveNote');
  const dailyBody = document.getElementById('reportDailyBody');
  const dailyFoot = document.getElementById('reportDailyFoot');
  const prodBody = document.getElementById('reportProductsBody');
  const prodFoot = document.getElementById('reportProductsFoot');

  heroGrid.innerHTML = '<div style="grid-column: 1/-1; text-align: center; padding: 20px; color: var(--text-dim);">Menghitung laporan laba rugi...</div>';

  try {
    const report = await posApi.getProfitLossReport(startDate, endDate);
    const s = report.summary;

    document.getElementById('reportPeriodBadge').textContent = `${report.start_date} s/d ${report.end_date}`;

    const isProfit = s.gross_profit >= 0;
    const profitCardClass = isProfit ? 'highlight-profit' : 'highlight-loss';
    const profitValueClass = isProfit ? 'positive' : 'negative';
    const cogsRatio = s.net_revenue > 0 ? ((s.net_cogs / s.net_revenue) * 100).toFixed(1) : '0.0';
    const netUnits = s.total_units_sold - s.total_units_returned_restock - s.total_units_returned_defective;

    // 1. Hero 3 Kartu Utama
    heroGrid.innerHTML = `
      <div class="kpi-card">
        <div class="kpi-card-top">
          <div class="kpi-label">Pendapatan (Omzet) Bersih</div>
          <span class="kpi-pill">${s.transactions_count} Nota</span>
        </div>
        <div class="kpi-value cyan">${formatRupiah(s.net_revenue)}</div>
        <div class="kpi-sub">Omzet kotor ${formatRupiah(s.gross_revenue)}${s.total_refunds > 0 ? ` • Retur −${formatRupiah(s.total_refunds)}` : ''}</div>
      </div>

      <div class="kpi-card">
        <div class="kpi-card-top">
          <div class="kpi-label">Total HPP (Modal) Bersih</div>
          <span class="kpi-pill">${cogsRatio}% dr Omzet</span>
        </div>
        <div class="kpi-value amber">${formatRupiah(s.net_cogs)}</div>
        <div class="kpi-sub">${netUnits} unit netto terjual • HPP kotor ${formatRupiah(s.gross_cogs)}</div>
      </div>

      <div class="kpi-card ${profitCardClass}">
        <div class="kpi-card-top">
          <div class="kpi-label">${isProfit ? 'Laba Bersih Operasional' : 'Rugi Operasional'}</div>
          <span class="kpi-pill ${profitValueClass}">Margin ${s.profit_margin_pct.toFixed(1)}%</span>
        </div>
        <div class="kpi-value ${profitValueClass}">${formatRupiah(s.gross_profit)}</div>
        <div class="kpi-sub">Pendapatan Bersih dikurangi Total HPP Bersih</div>
      </div>
    `;

    // 2. Ikhtisar Laporan Laba Rugi (Formal Accounting Statement)
    statementBody.innerHTML = `
      <tr class="pl-group-header"><td colspan="2">I. Pendapatan Penjualan</td></tr>
      <tr class="pl-row">
        <td>Penjualan Kotor (${s.transactions_count} transaksi, ${s.total_units_sold} unit)</td>
        <td class="num">${formatRupiah(s.gross_revenue)}</td>
      </tr>
      <tr class="pl-row deduction">
        <td>(−) Retur / Pengembalian Dana Pelanggan</td>
        <td class="num">${s.total_refunds > 0 ? '−' + formatRupiah(s.total_refunds) : 'Rp 0'}</td>
      </tr>
      <tr class="pl-subtotal">
        <td>Pendapatan Bersih (Net Revenue)</td>
        <td class="num" style="color: var(--accent-cyan-hover);">${formatRupiah(s.net_revenue)}</td>
      </tr>

      <tr class="pl-group-header"><td colspan="2">II. Harga Pokok Penjualan (HPP / Modal)</td></tr>
      <tr class="pl-row">
        <td>HPP Barang Terjual (berdasarkan modal saat transaksi)</td>
        <td class="num">${formatRupiah(s.gross_cogs)}</td>
      </tr>
      <tr class="pl-row credit">
        <td>(−) Pengurangan HPP dari Retur Kembali ke Rak (RESTOCK)</td>
        <td class="num">${s.restocked_cogs > 0 ? '−' + formatRupiah(s.restocked_cogs) : 'Rp 0'}</td>
      </tr>
      ${s.defective_cost > 0 ? `
        <tr class="pl-row note-row">
          <td>*Termasuk beban modal barang rusak / klaim pabrik (DEFECTIVE): ${s.total_units_returned_defective} unit</td>
          <td class="num">${formatRupiah(s.defective_cost)}</td>
        </tr>
      ` : ''}
      <tr class="pl-subtotal">
        <td>Total HPP Bersih</td>
        <td class="num" style="color: var(--accent-amber);">${formatRupiah(s.net_cogs)}</td>
      </tr>

      <tr class="pl-group-header"><td colspan="2">III. Hasil Usaha (Laba / Rugi)</td></tr>
      <tr class="pl-final ${isProfit ? '' : 'is-loss'}">
        <td>${isProfit ? 'LABA BERSIH' : 'RUGI BERSIH'} <span style="font-size: 0.78rem; font-weight: 600; opacity: 0.85;">(Margin ${s.profit_margin_pct.toFixed(1)}%)</span></td>
        <td class="num">${formatRupiah(s.gross_profit)}</td>
      </tr>
    `;

    // 3. Rekap Metode Pembayaran (Kanan Atas)
    const payIcon = { CASH: '💵', QRIS: '📱', DEBIT: '💳', TRANSFER: '🏦' };
    const payments = report.by_payment_method || [];
    if (payments.length === 0) {
      payBars.innerHTML = '<div style="color: var(--text-dim); font-size: 0.8rem; text-align: center; padding: 14px 0;">Belum ada pembayaran pada periode ini.</div>';
    } else {
      const maxPay = Math.max(...payments.map(p => p.gross_revenue), 1);
      payBars.innerHTML = payments.map(p => {
        const pct = Math.round((p.gross_revenue / maxPay) * 100);
        const share = s.gross_revenue > 0 ? ((p.gross_revenue / s.gross_revenue) * 100).toFixed(1) : '0.0';
        const icon = payIcon[p.payment_method] || '💰';
        return `
          <div class="payment-bar-item">
            <div class="payment-bar-head">
              <strong>${icon} ${escapeHtml(p.payment_method)} <span style="color: var(--text-dim); font-weight: 500;">(${p.transactions_count} nota • ${share}%)</span></strong>
              <strong style="color: var(--accent-cyan-hover); font-variant-numeric: tabular-nums;">${formatRupiah(p.gross_revenue)}</strong>
            </div>
            <div class="payment-bar-track">
              <div class="payment-bar-fill" style="width: ${pct}%;"></div>
            </div>
          </div>
        `;
      }).join('');
    }

    // 4. Ringkasan Unit & Retur (Kanan Bawah)
    unitHealth.innerHTML = `
      <div class="unit-health-item">
        <div class="unit-health-val" style="color: var(--accent-cyan-hover);">${s.total_units_sold}</div>
        <div class="unit-health-lbl">Unit Terjual</div>
      </div>
      <div class="unit-health-item">
        <div class="unit-health-val" style="color: var(--accent-amber);">${s.total_units_returned_restock}</div>
        <div class="unit-health-lbl">Retur Restock</div>
      </div>
      <div class="unit-health-item">
        <div class="unit-health-val" style="color: ${s.total_units_returned_defective > 0 ? 'var(--accent-rose)' : 'var(--text-muted)'};">${s.total_units_returned_defective}</div>
        <div class="unit-health-lbl">Rusak / Klaim</div>
      </div>
    `;
    defectiveNote.innerHTML = s.defective_cost > 0
      ? `<span style="color: var(--accent-rose);">⚠️ Nilai modal aki rusak / klaim distributor: <strong>${formatRupiah(s.defective_cost)}</strong></span>`
      : `<span style="color: var(--accent-green);">✓ Tidak ada beban barang rusak (DEFECTIVE) pada periode ini.</span>`;

    // 5. Rincian Harian + Baris Total
    const daily = report.daily_breakdown || [];
    if (daily.length === 0) {
      dailyBody.innerHTML = '<tr><td colspan="7" style="text-align: center; padding: 26px; color: var(--text-dim);">Belum ada transaksi pada periode ini.</td></tr>';
      dailyFoot.innerHTML = '';
    } else {
      dailyBody.innerHTML = daily.map(d => {
        const pColor = d.profit >= 0 ? 'var(--accent-green)' : 'var(--accent-rose)';
        return `
          <tr>
            <td style="font-family: monospace; font-weight: 700;">${escapeHtml(d.date)}</td>
            <td class="num">${d.transactions_count}</td>
            <td class="num">${formatRupiah(d.gross_revenue)}</td>
            <td class="num" style="color: ${d.refunds > 0 ? 'var(--accent-rose)' : 'var(--text-dim)'};">${d.refunds > 0 ? '−' + formatRupiah(d.refunds) : 'Rp 0'}</td>
            <td class="num" style="font-weight: 700;">${formatRupiah(d.net_revenue)}</td>
            <td class="num" style="color: var(--text-muted);">${formatRupiah(d.net_cogs)}</td>
            <td class="num" style="font-weight: 800; color: ${pColor};">${formatRupiah(d.profit)}</td>
          </tr>
        `;
      }).join('');

      const footProfitColor = s.gross_profit >= 0 ? 'var(--accent-green)' : 'var(--accent-rose)';
      dailyFoot.innerHTML = `
        <tr>
          <td>TOTAL PERIODE</td>
          <td class="num">${s.transactions_count}</td>
          <td class="num">${formatRupiah(s.gross_revenue)}</td>
          <td class="num" style="color: ${s.total_refunds > 0 ? 'var(--accent-rose)' : 'var(--text-muted)'};">${s.total_refunds > 0 ? '−' + formatRupiah(s.total_refunds) : 'Rp 0'}</td>
          <td class="num" style="color: var(--accent-cyan-hover);">${formatRupiah(s.net_revenue)}</td>
          <td class="num" style="color: var(--accent-amber);">${formatRupiah(s.net_cogs)}</td>
          <td class="num" style="color: ${footProfitColor};">${formatRupiah(s.gross_profit)}</td>
        </tr>
      `;
    }

    // 6. Performa Produk Terlaris & Laba + Baris Total
    const products = report.top_products || [];
    if (products.length === 0) {
      prodBody.innerHTML = '<tr><td colspan="9" style="text-align: center; padding: 26px; color: var(--text-dim);">Belum ada produk terjual pada periode ini.</td></tr>';
      prodFoot.innerHTML = '';
    } else {
      prodBody.innerHTML = products.map(p => {
        const pColor = p.profit >= 0 ? 'var(--accent-green)' : 'var(--accent-rose)';
        const badgeCls = p.margin_pct >= 20 ? 'safe' : (p.margin_pct >= 10 ? 'low' : 'out');
        return `
          <tr>
            <td style="font-family: monospace; color: var(--accent-cyan);">${escapeHtml(p.sku)}</td>
            <td>
              <div style="font-weight: 700;">${escapeHtml(p.name)}</div>
              <div style="font-size: 0.72rem; color: var(--text-dim);">${escapeHtml(p.brand)}</div>
            </td>
            <td class="num">${p.units_sold}</td>
            <td class="num" style="color: ${p.units_returned > 0 ? 'var(--accent-rose)' : 'var(--text-dim)'};">${p.units_returned}</td>
            <td class="num" style="font-weight: 700;">${p.net_units}</td>
            <td class="num">${formatRupiah(p.net_revenue)}</td>
            <td class="num" style="color: var(--text-muted);">${formatRupiah(p.net_cogs)}</td>
            <td class="num" style="font-weight: 800; color: ${pColor};">${formatRupiah(p.profit)}</td>
            <td class="num"><span class="status-badge ${badgeCls}">${p.margin_pct.toFixed(1)}%</span></td>
          </tr>
        `;
      }).join('');

      const sumSold = products.reduce((a, p) => a + p.units_sold, 0);
      const sumRet = products.reduce((a, p) => a + p.units_returned, 0);
      const sumNetU = products.reduce((a, p) => a + p.net_units, 0);
      const sumNetRev = products.reduce((a, p) => a + p.net_revenue, 0);
      const sumNetCogs = products.reduce((a, p) => a + p.net_cogs, 0);
      const sumProf = products.reduce((a, p) => a + p.profit, 0);
      const avgMargin = sumNetRev > 0 ? ((sumProf / sumNetRev) * 100).toFixed(1) : '0.0';
      const sumProfColor = sumProf >= 0 ? 'var(--accent-green)' : 'var(--accent-rose)';

      prodFoot.innerHTML = `
        <tr>
          <td colspan="2">TOTAL (${products.length} TIPE PRODUK)</td>
          <td class="num">${sumSold}</td>
          <td class="num">${sumRet}</td>
          <td class="num">${sumNetU}</td>
          <td class="num" style="color: var(--accent-cyan-hover);">${formatRupiah(sumNetRev)}</td>
          <td class="num" style="color: var(--accent-amber);">${formatRupiah(sumNetCogs)}</td>
          <td class="num" style="color: ${sumProfColor};">${formatRupiah(sumProf)}</td>
          <td class="num" style="color: ${sumProfColor};">${avgMargin}%</td>
        </tr>
      `;
    }
  } catch (err) {
    heroGrid.innerHTML = `<div style="grid-column: 1/-1; text-align: center; padding: 20px; color: var(--accent-rose);">Error: ${escapeHtml(err.message)}</div>`;
  }
};

window.exportProfitLossCsv = function() {
  const startDate = document.getElementById('reportStartDate').value;
  const endDate = document.getElementById('reportEndDate').value;
  window.location.href = posApi.getExportUrl({
    report_type: 'summary',
    start_date: startDate,
    end_date: endDate
  });
};

// --- MANAJEMEN AKUN PENGGUNA & ROLE (F7 - KHUSUS ADMIN) ---
window.openUsersModal = async function() {
  if (!isAdmin()) {
    showToast('Akses ditolak: fitur khusus ADMIN.', 'error');
    return;
  }
  document.getElementById('usersModal').classList.add('active');
  await loadUsersTable();
};

async function loadUsersTable() {
  const tbody = document.getElementById('usersTableBody');
  tbody.innerHTML = '<tr><td colspan="5" style="text-align: center; padding: 24px; color: var(--text-dim);">Memuat daftar akun...</td></tr>';

  try {
    state.usersList = await posApi.getUsers();
    if (state.usersList.length === 0) {
      tbody.innerHTML = '<tr><td colspan="5" style="text-align: center; padding: 24px; color: var(--text-dim);">Belum ada akun pengguna.</td></tr>';
      return;
    }

    tbody.innerHTML = state.usersList.map(u => {
      const isSelf = state.currentUser && u.id === state.currentUser.id;
      const roleCls = u.role === 'ADMIN' ? 'admin' : 'kasir';
      const statusCls = u.is_active ? 'safe' : 'out';
      const statusTxt = u.is_active ? 'Aktif' : 'Nonaktif';

      return `
        <tr>
          <td style="font-family: monospace; font-weight: 700; color: var(--accent-cyan);">
            ${escapeHtml(u.username)} ${isSelf ? '<span style="font-size:0.68rem; color:var(--text-dim);">(Anda)</span>' : ''}
          </td>
          <td style="font-weight: 600;">${escapeHtml(u.full_name)}</td>
          <td><span class="role-badge ${roleCls}">${escapeHtml(u.role)}</span></td>
          <td><span class="status-badge ${statusCls}">${statusTxt}</span></td>
          <td style="text-align: center;">
            <div style="display: flex; gap: 4px; justify-content: center;">
              <button class="btn-action-sm" onclick="openEditUserForm(${u.id})" title="Edit / Reset Password">✏️ Edit</button>
              ${!isSelf ? `
                <button class="btn-action-sm ${u.is_active ? '' : 'restock'}" onclick="toggleUserActive(${u.id}, ${!u.is_active})">
                  ${u.is_active ? 'Nonaktifkan' : 'Aktifkan'}
                </button>
                <button class="btn-action-sm delete" onclick="handleDeleteUser(${u.id})" title="Hapus Akun">🗑️</button>
              ` : ''}
            </div>
          </td>
        </tr>
      `;
    }).join('');
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="5" style="text-align: center; color: var(--accent-rose); padding: 20px;">${escapeHtml(err.message)}</td></tr>`;
  }
}

window.openUserForm = function() {
  document.getElementById('userFormModal').classList.add('active');
  document.getElementById('userFormTitle').textContent = 'Tambah Akun Baru';
  document.getElementById('uFormId').value = '';
  document.getElementById('uFormUsername').value = '';
  document.getElementById('uFormUsername').readOnly = false;
  document.getElementById('uFormFullName').value = '';
  document.getElementById('uFormRole').value = 'KASIR';
  document.getElementById('uFormRole').disabled = false;
  document.getElementById('uFormPassword').value = '';
  document.getElementById('uFormPassword').required = true;
  document.getElementById('uFormPasswordLabel').textContent = 'Password * (min. 4 karakter)';
  setTimeout(() => document.getElementById('uFormUsername').focus(), 50);
};

window.openEditUserForm = function(userId) {
  const u = state.usersList.find(it => it.id === userId);
  if (!u) return;
  const isSelf = state.currentUser && u.id === state.currentUser.id;

  document.getElementById('userFormModal').classList.add('active');
  document.getElementById('userFormTitle').textContent = `Edit Akun: ${u.username}`;
  document.getElementById('uFormId').value = u.id;
  document.getElementById('uFormUsername').value = u.username;
  document.getElementById('uFormUsername').readOnly = true;
  document.getElementById('uFormFullName').value = u.full_name;
  document.getElementById('uFormRole').value = u.role;
  document.getElementById('uFormRole').disabled = isSelf;
  document.getElementById('uFormPassword').value = '';
  document.getElementById('uFormPassword').required = false;
  document.getElementById('uFormPasswordLabel').textContent = 'Password Baru (kosongkan jika tidak diubah)';
};

window.handleSaveUser = async function(e) {
  e.preventDefault();
  const userId = document.getElementById('uFormId').value;
  const isEdit = !!userId;
  const username = document.getElementById('uFormUsername').value.trim();
  const fullName = document.getElementById('uFormFullName').value.trim();
  const role = document.getElementById('uFormRole').value;
  const password = document.getElementById('uFormPassword').value;

  try {
    if (isEdit) {
      const payload = { full_name: fullName, role };
      if (password) payload.password = password;
      const updated = await posApi.updateUser(userId, payload);
      if (state.currentUser && updated.id === state.currentUser.id) {
        state.currentUser.full_name = updated.full_name;
        state.cashierName = updated.full_name;
        document.getElementById('userPillName').textContent = updated.full_name;
      }
      showToast(`Akun '${updated.username}' berhasil diperbarui.`, 'success');
    } else {
      await posApi.createUser({ username, full_name: fullName, role, password });
      showToast(`Akun '${username}' berhasil dibuat!`, 'success');
    }
    closeSubModal('userFormModal');
    await loadUsersTable();
  } catch (err) {
    soundFx.playErrorSound();
    showToast(err.message, 'error');
  }
};

window.toggleUserActive = async function(userId, nextState) {
  try {
    const updated = await posApi.updateUser(userId, { is_active: nextState });
    showToast(`Akun '${updated.username}' ${nextState ? 'diaktifkan' : 'dinonaktifkan'}.`, 'info');
    await loadUsersTable();
  } catch (err) {
    showToast(err.message, 'error');
  }
};

window.handleDeleteUser = async function(userId) {
  const u = state.usersList.find(it => it.id === userId);
  if (!confirm(`Yakin ingin menghapus akun "${u ? u.username : userId}"?`)) return;
  try {
    const res = await posApi.deleteUser(userId);
    showToast(res.message || 'Akun berhasil dihapus.', 'success');
    await loadUsersTable();
  } catch (err) {
    showToast(err.message, 'error');
  }
};

