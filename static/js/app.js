
    // Product data is served from products.json through the Flask catalog API.
    let PRODUCTS = Object.create(null);
    const FEATURED_PRODUCT_KEYS = ['mustang', 'watch', 'astrolabe'];
    const SKIP_SCHEMA_INPUTS = new Set(['age_years']);
    let AUCTION_SCHEMA = null;

    function normalizePriceDigits(value) {
      return String(value ?? '').replace(/[۰-۹٠-٩]/g, (digit) =>
        String(digit.charCodeAt(0) - (digit >= '۰' ? 0x06F0 : 0x0660)));
    }

    function formatPriceInputValue(value) {
      return normalizePriceDigits(value).replace(/\D/g, '').replace(/\B(?=(\d{3})+(?!\d))/g, ',');
    }

    function parsePriceInput(value) {
      return Number(normalizePriceDigits(value).replace(/[,٬\s]/g, ''));
    }

    // Delegate events so dynamically rendered valuation prices work as well.
    document.addEventListener('input', (event) => {
      const input = event.target;
      if (!input.matches('[data-price-input]') || event.isComposing) return;
      const digitsBeforeCaret = normalizePriceDigits(input.value.slice(0, input.selectionStart)).replace(/\D/g, '').length;
      input.value = formatPriceInputValue(input.value);
      let caret = 0;
      let digits = 0;
      while (caret < input.value.length && digits < digitsBeforeCaret) {
        if (/\d/.test(input.value[caret])) digits++;
        caret++;
      }
      input.setSelectionRange(caret, caret);
    });

    document.addEventListener('beforeinput', (event) => {
      const input = event.target;
      if (!input.matches('[data-price-input]') || input.selectionStart !== input.selectionEnd) return;
      const caret = input.selectionStart;
      // Skip separators when deleting so Backspace/Delete always removes a digit.
      if (event.inputType === 'deleteContentBackward' && input.value[caret - 1] === ',') {
        input.setSelectionRange(caret - 1, caret - 1);
      } else if (event.inputType === 'deleteContentForward' && input.value[caret] === ',') {
        input.setSelectionRange(caret + 1, caret + 1);
      }
    });

    function renderCategoryFilters(categories) {
      const container = document.getElementById('catalogCategorySelect');
      if (!container) return;
      container.innerHTML = '<option id="allCatalogFilter" value="all">همه آثار</option>' + categories.map(({ id, label }) =>
        `<option value="${escapeHtml(id)}">${escapeHtml(label)}</option>`
      ).join('');
    }

    function renderValuationAdvancedFields(schema) {
      if (!schema) return;
      AUCTION_SCHEMA = schema;
      const category = document.getElementById('itemCategory').value;
      const categorySpecFields = document.getElementById('categorySpecFields');
      const categoryData = schema.categories.find((item) => item.id === category);
      if (categorySpecFields) {
        categorySpecFields.innerHTML = (categoryData?.specs || []).map((label, index) => `
          <label class="text-xs text-neutral-300 block">${escapeHtml(label)}
            <input data-category-spec="${index}" placeholder="اختیاری؛ اطلاعات را مستند و دقیق وارد کنید" maxlength="300" class="mt-1 w-full bg-neutral-surface border border-neutral-border rounded-xl p-3 text-sm text-white">
          </label>`).join('');
      }
      const container = document.getElementById('advancedValuationFields');
      if (!container) return;
      const fields = schema.fields.filter((field) => !SKIP_SCHEMA_INPUTS.has(field.key));
      const groups = [
        ['item', 'وضعیت، اصالت و ویژگی‌های کالا'], ['market', 'معاملات مشابه و مرجع بازار'],
        ['demand', 'تقاضای معتبر مزایده'], ['auction', 'شرایط فروش و مزایده']
      ];
      container.innerHTML = groups.map(([group, title]) => {
        const groupFields = fields.filter((field) => field.group === group);
        if (!groupFields.length) return '';
        return `<details class="assessment-details">
          <summary class="cursor-pointer text-xs font-bold text-gold">${title}</summary>
          <div class="grid grid-cols-1 md:grid-cols-2 gap-3 mt-3">${groupFields.map((field) => {
            const id = `valuation-${field.key}`;
            if (field.type === 'select') return `<label class="text-[11px] text-neutral-300">${escapeHtml(field.label)}<select id="${id}" class="mt-1 w-full bg-neutral-surface border border-neutral-border rounded-lg p-2.5 text-xs text-white">${Object.entries(field.options).map(([value, label]) => `<option value="${escapeHtml(value)}" ${value === field.default ? 'selected' : ''}>${escapeHtml(label)}</option>`).join('')}</select></label>`;
            if (field.label.includes('تومان')) return `<label class="text-[11px] text-neutral-300">${escapeHtml(field.label)}<input id="${id}" type="text" inputmode="numeric" data-price-input dir="ltr" style="text-align: right" value="${formatPriceInputValue(field.default)}" class="mt-1 w-full bg-neutral-surface border border-neutral-border rounded-lg p-2.5 text-xs text-white"></label>`;
            return `<label class="text-[11px] text-neutral-300">${escapeHtml(field.label)}<input id="${id}" type="number" min="${field.min}" max="${field.max}" step="${field.step}" value="${field.default}" class="mt-1 w-full bg-neutral-surface border border-neutral-border rounded-lg p-2.5 text-xs text-white"></label>`;
          }).join('')}</div></details>`;
      }).join('') + `<details class="rounded-xl border border-gold/20 p-3"><summary class="cursor-pointer text-xs font-bold text-gold">نام، مدل، مواد، آسیب و مستندات</summary><div class="grid grid-cols-1 md:grid-cols-2 gap-3 mt-3">${schema.text_fields.map((field) => `<label class="text-[11px] text-neutral-300">${escapeHtml(field.label)}<input id="valuation-${field.key}" maxlength="1000" class="mt-1 w-full bg-neutral-surface border border-neutral-border rounded-lg p-2.5 text-xs text-white"></label>`).join('')}</div></details>`;
      const categorySelect = document.getElementById('itemCategory');
      if (categorySelect && !categorySelect.dataset.specListener) {
        categorySelect.dataset.specListener = 'true';
        categorySelect.addEventListener('change', () => renderValuationAdvancedFields(AUCTION_SCHEMA));
      }
    }

    async function importValuationFile(input) {
      const status = document.getElementById('valuationImportStatus');
      const file = input.files[0];
      if (!file) return;
      input.disabled = true;
      try {
        if (file.size > 256 * 1024) throw new Error('فایل اطلاعات باید کمتر از ۲۵۶ کیلوبایت باشد.');
        let data;
        try { data = JSON.parse((await file.text()).replace(/^\uFEFF/, '')); }
        catch { throw new Error('فایل JSON معتبر انتخاب کنید؛ می‌توانید از فایل نمونه استفاده کنید.'); }
        await PRODUCTS_READY;
        if (!AUCTION_SCHEMA) throw new Error('اطلاعات فرم دریافت نشد؛ صفحه را تازه کنید.');
        if (!data || Array.isArray(data) || typeof data !== 'object') throw new Error('ساختار فایل باید مانند فایل نمونه باشد.');
        for (const key of ['item_name', 'description']) {
          if (data[key] !== undefined && (typeof data[key] !== 'string' || data[key].length > 4000)) throw new Error('عنوان و توضیحات باید متن کوتاه باشند.');
        }
        if (data.category_specs !== undefined && (!Array.isArray(data.category_specs) || data.category_specs.length > 20 ||
            data.category_specs.some((spec) => !spec || typeof spec.label !== 'string' || typeof spec.value !== 'string' || spec.value.length > 300))) {
          throw new Error('مشخصات تخصصی فایل معتبر نیست.');
        }
        status.textContent = 'در حال بررسی فایل…';
        const response = await fetch('/api/predict-price', {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data)
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.error || 'اطلاعات فایل معتبر نیست.');
        validateValuationResponse(result);
        const row = result.inputs_used;
        if (!row) throw new Error('سرور نیاز به راه‌اندازی مجدد دارد.');
        document.getElementById('itemCategory').value = row.category;
        renderValuationAdvancedFields(AUCTION_SCHEMA);
        document.getElementById('itemName').value = data.item_name || '';
        document.getElementById('itemDesc').value = data.description || '';
        document.getElementById('itemPrice').value = formatPriceInputValue(row.starting_price);
        document.getElementById('itemAge').value = row.age_years;
        for (const field of [...AUCTION_SCHEMA.fields, ...AUCTION_SCHEMA.text_fields]) {
          const element = document.getElementById(`valuation-${field.key}`);
          if (element) element.value = element.matches('[data-price-input]') ? formatPriceInputValue(row[field.key]) : row[field.key];
        }
        const specs = AUCTION_SCHEMA.categories.find((category) => category.id === row.category).specs;
        document.querySelectorAll('[data-category-spec]').forEach((element, index) => {
          element.value = (data.category_specs || []).find((spec) => spec.label === specs[index])?.value || '';
        });
        document.getElementById('aiResultBox').classList.add('hidden');
        document.getElementById('aiPriceSuggestion').replaceChildren();
        document.getElementById('aiFraudWarning').replaceChildren();
        document.getElementById('visualResults').replaceChildren();
        status.textContent = `اطلاعات «${file.name}» بارگذاری شد. مقادیر فعلی فرم جایگزین شدند؛ عکس‌ها را جداگانه انتخاب و بررسی را اجرا کنید.`;
      } catch (error) {
        status.textContent = error.message;
      } finally {
        input.value = '';
        input.disabled = false;
      }
    }

    function collectValuationInput() {
      const value = {
        category: document.getElementById('itemCategory')?.value || 'cars',
        starting_price: parsePriceInput(document.getElementById('itemPrice')?.value || 0),
        age_years: document.getElementById('itemAge')?.value === '' ? 25 : Number(document.getElementById('itemAge')?.value ?? 25),
      };
      for (const field of AUCTION_SCHEMA?.fields || []) {
        if (SKIP_SCHEMA_INPUTS.has(field.key)) continue;
        const element = document.getElementById(`valuation-${field.key}`);
        if (element) value[field.key] = field.type === 'number' ? parsePriceInput(element.value || 0) : element.value;
      }
      value.category_specs = [...document.querySelectorAll('[data-category-spec]')]
        .map((input, index) => ({ label: AUCTION_SCHEMA?.categories.find((item) => item.id === value.category)?.specs[index], value: input.value.trim() }))
        .filter((spec) => spec.value);
      for (const field of AUCTION_SCHEMA?.text_fields || []) {
        value[field.key] = document.getElementById(`valuation-${field.key}`)?.value.trim() || '';
      }
      return value;
    }

    function escapeHtml(value) {
      return String(value ?? '').replace(/[&<>"']/g, (character) => ({
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#39;'
      })[character]);
    }

    function formatProductPrice(value) {
      const amount = Number(value);
      return Number.isFinite(amount) ? amount.toLocaleString('en-US') : '—';
    }

    const BID_INCREMENT = 100000000;
    const AUCTION_DEADLINES_KEY = 'mirass-auction-deadlines-v1';
    let auctionDeadlines = Object.create(null);
    let auctionCountdownTimer = null;

    function parseRemainingTime(value) {
      const match = normalizePriceDigits(value).match(/(\d+)\s*:\s*(\d+)\s*:\s*(\d+)/);
      if (!match) return 0;
      const [, hours, minutes, seconds] = match.map(Number);
      return hours * 3600 + minutes * 60 + seconds;
    }

    function formatRemainingTime(totalSeconds) {
      const seconds = Math.max(0, Math.floor(totalSeconds));
      const hours = Math.floor(seconds / 3600);
      const minutes = Math.floor((seconds % 3600) / 60);
      const remainder = seconds % 60;
      return [hours, minutes, remainder]
        .map((value) => value.toLocaleString('fa-IR', { minimumIntegerDigits: 2, useGrouping: false }))
        .join(':');
    }

    function initializeAuctionCountdowns() {
      let stored = {};
      try {
        stored = JSON.parse(sessionStorage.getItem(AUCTION_DEADLINES_KEY) || '{}');
      } catch (error) {
        stored = {};
      }

      const now = Date.now();
      for (const [key, product] of Object.entries(PRODUCTS)) {
        const seconds = parseRemainingTime(product.listing?.remainingTime);
        if (!seconds) continue;
        const savedDeadline = Number(stored[key]);
        auctionDeadlines[key] = Number.isFinite(savedDeadline) && savedDeadline > 0
          ? savedDeadline : now + seconds * 1000;
        stored[key] = auctionDeadlines[key];
      }

      try {
        sessionStorage.setItem(AUCTION_DEADLINES_KEY, JSON.stringify(stored));
      } catch (error) {
        // Countdown still works for the current page when storage is unavailable.
      }

      updateAuctionCountdowns();
      clearInterval(auctionCountdownTimer);
      auctionCountdownTimer = setInterval(updateAuctionCountdowns, 1000);
    }

    function getRemainingSeconds(key) {
      const deadline = auctionDeadlines[key];
      return deadline ? Math.max(0, Math.ceil((deadline - Date.now()) / 1000)) : null;
    }

    function updateAuctionCountdowns() {
      document.querySelectorAll('[data-auction-countdown]').forEach((element) => {
        const remaining = getRemainingSeconds(element.dataset.auctionCountdown);
        if (remaining === null) return;
        element.textContent = remaining ? `${formatRemainingTime(remaining)} باقی‌مانده` : 'پایان مزایده';
        element.classList.toggle('text-ruby', remaining === 0);
      });

      const biddingCountdown = document.getElementById('auctionCountdown');
      if (biddingCountdown) {
        const remaining = getRemainingSeconds(activeBiddingKey);
        biddingCountdown.textContent = remaining === null
          ? 'زمان نامشخص'
          : remaining ? `${formatRemainingTime(remaining)} باقی‌مانده` : 'پایان مزایده';
        biddingCountdown.classList.toggle('text-ruby', remaining === 0);
      }

      const submitButton = document.getElementById('submitBidButton');
      const activeRemaining = getRemainingSeconds(activeBiddingKey);
      if (submitButton && activeRemaining !== null) {
        submitButton.disabled = activeRemaining === 0;
        submitButton.classList.toggle('opacity-50', activeRemaining === 0);
      }
    }

    function renderFeaturedProducts() {
      const container = document.getElementById('featuredProductsGrid');
      if (!container) return;

      const featuredProducts = FEATURED_PRODUCT_KEYS
        .map((key) => [key, PRODUCTS[key]])
        .filter(([, product]) => product && product.listing?.featured);

      container.innerHTML = featuredProducts.map(([key, product]) => {
        const featured = product.listing.featured;
        const currentPrice = Number(product.currentBid) || Number(product.basePrice) || 0;
        const hasBids = Array.isArray(product.bids) && product.bids.length > 0;
        return `
          <article data-featured-product="${escapeHtml(key)}" class="featured-auction-card group cursor-pointer">
            <div class="featured-auction-image">
              <img src="${escapeHtml(product.primaryImg)}" alt="${escapeHtml(product.title)}" loading="lazy">
              <span class="featured-auction-tag">${escapeHtml(featured.tag)}</span>
              <span class="featured-auction-price">${hasBids ? 'آخرین پیشنهاد' : 'قیمت پایه'} <strong>${formatProductPrice(currentPrice)} تومان</strong></span>
              <span class="featured-auction-view"><i class="fa-solid fa-arrow-left"></i></span>
            </div>
            <div class="featured-auction-body">
              <div class="featured-auction-kicker"><span>LOT ${escapeHtml(product.lotNumber || '')}</span><span>${hasBids ? 'دارای پیشنهاد' : 'آماده رقابت'}</span></div>
              <h4>${escapeHtml(product.title)}</h4>
              <p>${escapeHtml(featured.summary)}</p>
              <div class="featured-auction-footer">
                <span>${escapeHtml(featured.footer)}</span>
                <span>مشاهده اثر <i class="fa-solid fa-chevron-left"></i></span>
              </div>
            </div>
          </article>`;
      }).join('');

      container.querySelectorAll('[data-featured-product]').forEach((card) => {
        card.addEventListener('click', () => showProduct(card.dataset.featuredProduct));
      });
    }

    function renderHomeCategories(categories) {
      const container = document.getElementById('homeCategoryGrid');
      if (!container) return;
      const categoryIcons = ['fa-palette', 'fa-clock', 'fa-coins', 'fa-landmark', 'fa-gem', 'fa-compass', 'fa-cube', 'fa-book-open'];
      const safeCategories = Array.isArray(categories) ? categories : [];
      container.innerHTML = safeCategories.map((category, index) => {
        const id = String(category.id ?? '');
        const label = String(category.label ?? '');
        return `
          <button type="button" class="home-category-card" data-home-category="${escapeHtml(id)}">
            <span class="home-category-icon"><i class="fa-solid ${categoryIcons[index % categoryIcons.length]}"></i></span>
            <span class="home-category-label">${escapeHtml(label)}</span>
            <span class="home-category-action">مشاهده آثار <i class="fa-solid fa-arrow-left"></i></span>
            <span class="home-category-index">${String(index + 1).padStart(2, '0')}</span>
          </button>`;
      }).join('') || '<p class="home-category-loading">در حال حاضر دسته‌بندی‌ای برای نمایش وجود ندارد.</p>';

      container.querySelectorAll('[data-home-category]').forEach((button) => {
        button.addEventListener('click', () => {
          showPage('auctions');
          filterCatalog(button.dataset.homeCategory);
        });
      });
    }

    function renderHomeStats(categories) {
      const products = Object.values(PRODUCTS);
      const productCount = products.length;
      const bidCount = products.reduce((total, product) => total + (Array.isArray(product.bids) ? product.bids.length : 0), 0);
      const categoryCount = Array.isArray(categories) ? categories.length : 0;
      const productCountNode = document.getElementById('productCountSummary');
      const bidCountNode = document.getElementById('homeBidCount');
      const categoryCountNode = document.getElementById('homeCategoryCount');
      if (productCountNode) productCountNode.textContent = productCount.toLocaleString('fa-IR');
      if (bidCountNode) bidCountNode.textContent = bidCount.toLocaleString('fa-IR');
      if (categoryCountNode) categoryCountNode.textContent = categoryCount.toLocaleString('fa-IR');
    }

    function renderCatalogProducts() {
      const container = document.getElementById('catalogGrid');
      if (!container) return;

      const products = Object.entries(PRODUCTS).sort(compareCatalogProducts);
      container.innerHTML = products.map(([key, product]) => {
        const listing = product.listing || {};
        const categories = Array.isArray(listing.categories)
          ? listing.categories.map((category) => `category-${category}`).join(' ')
          : '';
        const currentPrice = Number(product.currentBid) || Number(product.basePrice) || 0;
        const hasBids = Array.isArray(product.bids) && product.bids.length > 0;
        return `
          <article class="catalog-item mirass-auction-card tilt-card ${categories} group relative" data-catalog-card="${escapeHtml(key)}">
            <div data-product-details="${escapeHtml(key)}" class="mirass-auction-image cursor-pointer" title="مشاهده شناسنامه و تصاویر کالا">
              <div class="laser-scan-beam"></div>
              <img src="${escapeHtml(product.primaryImg)}" loading="lazy" alt="${escapeHtml(product.title)}">
              ${product.imagePlaceholder ? '<span class="auction-placeholder-badge">جایگاه عکس نمونه</span>' : ''}
              <span class="auction-lot-badge">${escapeHtml(listing.tag || product.lotNumber)}</span>
              <span data-auction-countdown="${escapeHtml(key)}" class="auction-countdown-badge"><i class="fa-regular fa-clock"></i> ${escapeHtml(listing.remainingTime || 'در انتظار زمان‌بندی')}</span>
            </div>
            <div class="mirass-auction-body">
              <div class="mirass-auction-meta"><span>شناسه لات</span><strong>${escapeHtml(product.lotNumber || '—')}</strong></div>
              <h3 data-product-details="${escapeHtml(key)}" class="mirass-auction-title cursor-pointer">${escapeHtml(product.title)}</h3>
              <p class="mirass-auction-summary">${escapeHtml(listing.summary || product.expertNote || '')}</p>
              <div class="mirass-auction-price">
                <span>${hasBids ? 'آخرین پیشنهاد ثبت‌شده' : 'قیمت پایه'}</span>
                <strong>${formatProductPrice(currentPrice)} <small>تومان</small></strong>
              </div>
              <div class="mirass-auction-actions">
                <button data-product-details="${escapeHtml(key)}" class="mirass-button-outline">شناسنامه اثر</button>
                <button data-product-bid="${escapeHtml(key)}" class="mirass-button-primary"><i class="fa-solid fa-gavel"></i> پیشنهاد قیمت</button>
              </div>
            </div>
          </article>`;
      }).join('');

      const allFilter = document.getElementById('allCatalogFilter');
      if (allFilter) allFilter.textContent = `همه آثار (${products.length.toLocaleString('fa-IR')})`;
      filterCatalog(document.getElementById('catalogCategorySelect')?.value || 'all');
      const productCountSummary = document.getElementById('productCountSummary');
      if (productCountSummary) productCountSummary.textContent = `${products.length.toLocaleString('fa-IR')}`;

      container.querySelectorAll('[data-product-details]').forEach((element) => {
        element.addEventListener('click', (event) => {
          event.stopPropagation();
          showProduct(element.dataset.productDetails);
        });
      });
      container.querySelectorAll('[data-product-bid]').forEach((button) => {
        button.addEventListener('click', (event) => {
          event.stopPropagation();
          openBiddingRoom(button.dataset.productBid);
        });
      });
      init3DTiltCards();
    }

    const PRODUCTS_READY = Promise.all([fetch('/api/products'), fetch('/api/auction-schema')])
      .then(async ([productsResponse, schemaResponse]) => {
        if (!productsResponse.ok || !schemaResponse.ok) throw new Error('Catalog or valuation schema request failed.');
        return Promise.all([productsResponse.json(), schemaResponse.json()]);
      })
      .then(([payload, valuationSchema]) => {
        if (!payload || !payload.products || typeof payload.products !== 'object' || Array.isArray(payload.products)) {
          throw new Error('Catalog response has an invalid format.');
        }
        PRODUCTS = payload.products;
        initializeAuctionCountdowns();
        renderCategoryFilters(valuationSchema.categories);
        renderHomeCategories(valuationSchema.categories);
        renderHomeStats(valuationSchema.categories);
        renderValuationAdvancedFields(valuationSchema);
        renderFeaturedProducts();
        renderCatalogProducts();
      })
      .catch((error) => {
        console.error('Could not load the product catalog.', error);
        for (const id of ['featuredProductsGrid', 'catalogGrid']) {
          const container = document.getElementById(id);
          if (container) container.innerHTML = '<p class="col-span-full text-center text-neutral-400">بارگذاری کاتالوگ ناموفق بود. صفحه را دوباره بارگذاری کنید.</p>';
        }
      });

    // Active bidding context
    let activeBiddingKey = "mustang";

    // Navigation with Browser History Back/Forward Support
    function showPage(pageId, isBack = false) {
      if (pageId === 'profile' && !currentProfile) pageId = 'login';
      if (pageId === 'login' && currentProfile) pageId = 'profile';
      if (pageId === 'visualExpert') pageId = 'seller';
      document.querySelectorAll('.page-view').forEach(p => p.classList.remove('active'));
      const target = document.getElementById(pageId);
      if (target) {
        target.classList.add('active');
      }

      // Update Nav highlighting
      document.querySelectorAll('.nav-btn').forEach(btn => {
        if (btn.dataset.target === pageId) {
          btn.classList.add('text-gold', 'bg-white/5');
          btn.classList.remove('text-neutral-300');
        } else {
          btn.classList.remove('text-gold', 'bg-white/5');
          btn.classList.add('text-neutral-300');
        }
      });

      // Close mobile drawer if open
      const sideMenu = document.getElementById('sideMenu');
      const overlay = document.getElementById('overlay');
      if (sideMenu) sideMenu.classList.remove('active');
      if (overlay) overlay.classList.add('hidden');

      window.scrollTo({ top: 0, behavior: 'smooth' });

      // Support hardware/browser Back and Forward buttons safely inside iframe previews
      if (!isBack) {
        try {
          history.pushState({ page: pageId }, '', '#' + pageId);
        } catch (err) {
          window.location.hash = pageId;
        }
      }
    }

    // Handle browser back and forward button clicks
    window.addEventListener('popstate', (e) => {
      try {
        if (e.state && e.state.page) {
          showPage(e.state.page, true);
        } else {
          const hash = window.location.hash.replace('#', '');
          showPage(hash || 'home', true);
        }
      } catch (err) {
        showPage('home', true);
      }
    });

    window.addEventListener('hashchange', () => {
      const hash = window.location.hash.replace('#', '');
      if (hash && document.getElementById(hash)) {
        showPage(hash, true);
      }
    });

    function toggleMenu() {
      const sideMenu = document.getElementById('sideMenu');
      const overlay = document.getElementById('overlay');
      sideMenu.classList.toggle('active');
      overlay.classList.toggle('hidden');
    }

    // Catalog Category Filter
    let catalogSortMode = 'default';

    function compareCatalogProducts([keyA, productA], [keyB, productB]) {
      if (catalogSortMode === 'price-asc') return Number(productA.currentBid || 0) - Number(productB.currentBid || 0);
      if (catalogSortMode === 'price-desc') return Number(productB.currentBid || 0) - Number(productA.currentBid || 0);
      if (catalogSortMode === 'title') return String(productA.title).localeCompare(String(productB.title), 'fa');
      return 0;
    }

    function sortCatalog(mode) {
      catalogSortMode = ['default', 'price-asc', 'price-desc', 'title'].includes(mode) ? mode : 'default';
      renderCatalogProducts();
    }

    function filterCatalog(category) {
      const select = document.getElementById('catalogCategorySelect');
      if (select) select.value = category;
      let visible = 0;
      const items = document.querySelectorAll('.catalog-item');
      items.forEach(item => {
        if (category === 'all' || item.classList.contains(`category-${category}`)) {
          item.style.display = 'block';
          visible++;
        } else {
          item.style.display = 'none';
        }
      });
      const status = document.getElementById('catalogFilterStatus');
      if (status) status.textContent = visible ? `${visible.toLocaleString('fa-IR')} اثر` : 'در این دسته‌بندی فعلاً اثری موجود نیست.';
    }

    // Show Product Detail View
    let activeDetailKey = "mustang";

    async function showProduct(key) {
      await PRODUCTS_READY;
      activeDetailKey = key;
      const product = PRODUCTS[key];
      if (!product) return;

      document.getElementById('detailLotNumber').innerText = product.lotNumber;

      let thumbsHtml = product.thumbnails.map((img, idx) => `
        <button type="button" data-gallery-image="${escapeHtml(img)}" class="h-28 rounded-xl overflow-hidden border border-white/10 hover:border-gold cursor-pointer transition relative group">
          <img src="${escapeHtml(img)}" class="w-full h-full object-cover group-hover:scale-105 transition-transform" alt="Thumbnail ${idx + 1}">
          <div class="absolute inset-0 bg-gold/10 opacity-0 group-hover:opacity-100 transition-opacity flex items-center justify-center">
            <i class="fa-solid fa-expand text-xs text-gold"></i>
          </div>
        </button>
      `).join('');

      let specsHtml = product.specs.map(s => `
        <div class="bg-black/50 p-4 rounded-xl border border-white/5 flex justify-between items-center text-xs">
          <span class="text-gold font-bold">${escapeHtml(s.label)}:</span>
          <span class="text-neutral-200">${escapeHtml(s.value)}</span>
        </div>
      `).join('');

      const html = `
        <div class="grid grid-cols-1 lg:grid-cols-12 gap-10">
          
          <!-- Image Gallery Column -->
          <div class="lg:col-span-6 space-y-4">
            <div id="mainImageContainer" class="relative rounded-2xl overflow-hidden border border-gold/30 shadow-2xl h-[420px] bg-black group select-none cursor-pointer">
              <div class="laser-scan-beam"></div>
              <img id="mainProductImg" src="${escapeHtml(product.primaryImg)}" class="w-full h-full object-cover transition-transform group-hover:scale-103 duration-500" alt="${escapeHtml(product.title)}">
              
              <!-- Badge: Open in 80% Screen -->
              <div class="absolute bottom-4 left-4 bg-black/80 hover:bg-gold hover:text-black border border-gold/40 text-gold text-xs px-4 py-2 rounded-xl font-bold transition flex items-center gap-2 shadow-xl z-20">
                <i class="fa-solid fa-expand text-xs"></i>
                <span></span>
              </div>

              <span class="absolute top-4 right-4 bg-black/80 backdrop-blur-md border border-gold/30 text-gold text-xs px-3 py-1 rounded-full font-bold">
                تصویر اصلی کارشناسی
              </span>
            </div>

            <!-- Gallery Thumbnails (Click to swap or explore) -->
            <div class="grid grid-cols-3 gap-3">
              <button type="button" data-gallery-image="${escapeHtml(product.primaryImg)}" class="h-28 rounded-xl overflow-hidden border-2 border-gold cursor-pointer relative group">
                <img src="${escapeHtml(product.primaryImg)}" class="w-full h-full object-cover group-hover:scale-105 transition" alt="Main view">
              </button>
              ${thumbsHtml}
            </div>
          </div>

          <!-- Product Details and Dossier -->
          <div class="lg:col-span-6 space-y-6">
            <div>
              <span class="text-xs text-gold/80 block mb-1 font-latin">${escapeHtml(product.lotNumber)}</span>
              <h2 class="text-3xl font-black text-white leading-snug">${escapeHtml(product.title)}</h2>
            </div>

            <div class="space-y-2">
              <h4 class="text-xs font-bold text-neutral-400 uppercase tracking-wider">مشخصات فنی و شناسنامه اصالت:</h4>
              <div class="grid grid-cols-1 sm:grid-cols-2 gap-2">
                ${specsHtml}
              </div>
            </div>

            <div class="p-5 bg-black/70 rounded-2xl border-r-4 border-gold">
              <p class="text-xs text-neutral-300 leading-relaxed italic">
                <i class="fa-solid fa-quote-right text-gold/60 ml-2"></i>
                ${escapeHtml(product.expertNote)}
              </p>
            </div>

            <div class="bg-gold/10 p-6 rounded-2xl border border-gold/30 flex flex-col sm:flex-row items-center justify-between gap-4">
              <div>
                <span class="text-xs text-neutral-400 block mb-1">${product.bids?.length ? 'آخرین پیشنهاد رقابتی ثبت شده:' : 'قیمت پایه:'}</span>
                <span class="text-2xl font-black text-emerald font-mono">${formatProductPrice(product.currentBid)} تومان</span>
              </div>
              <button id="openProductBidding" class="bg-gold hover:bg-gold-light text-black shadow-xl px-8 py-3.5 rounded-xl font-headline font-bold text-sm transition-all w-full sm:w-auto">
                <i class="fa-solid fa-gavel ml-2"></i> ورود به تالار پیشنهاد
              </button>
            </div>
          </div>

        </div>
      `;

      document.getElementById('productContent').innerHTML = html;
      document.getElementById('mainImageContainer').addEventListener('click', () => openLightbox());
      document.querySelectorAll('#productContent [data-gallery-image]').forEach((button) => {
        button.addEventListener('click', () => swapMainImage(button.dataset.galleryImage));
      });
      document.getElementById('openProductBidding').addEventListener('click', () => openBiddingRoom(key));
      showPage('productDetail');
    }

    function swapMainImage(src) {
      const main = document.getElementById('mainProductImg');
      if (main) main.src = src;
    }

    // Live Bidding Room Engine
    function openBiddingRoom(key) {
      activeBiddingKey = key;
      const product = PRODUCTS[key];
      if (!product) return;

      document.getElementById('biddingItemTitle').innerText = product.title;
      document.getElementById('bidSuccess')?.classList.add('hidden');
      document.getElementById('bidError')?.classList.add('hidden');
      renderBids();
      updateAuctionCountdowns();
      showPage('biddingPage');
    }

    function renderBids() {
      const product = PRODUCTS[activeBiddingKey];
      if (!product) return;

      const historyDiv = document.getElementById('bidHistory');
      const maxDisplay = document.getElementById('currentMaxBidDisplay');
      
      const maxVal = Math.max(product.basePrice, ...product.bids.map(b => b.amount));
      product.currentBid = maxVal;
      maxDisplay.innerText = formatProductPrice(maxVal) + " تومان";
      const minimumBid = maxVal + BID_INCREMENT;
      const minimumDisplay = document.getElementById('minimumBidDisplay');
      if (minimumDisplay) minimumDisplay.innerText = formatProductPrice(minimumBid) + ' تومان';

      historyDiv.innerHTML = product.bids.length === 0
        ? '<p class="text-xs text-neutral-400">هنوز پیشنهادی ثبت نشده است. مبلغ نمایش‌داده‌شده قیمت پایه است.</p>'
        : product.bids.map((bid, idx) => `
        <div class="flex justify-between items-center bg-white/5 p-3.5 rounded-xl border-l-2 ${idx === 0 ? 'border-emerald bg-emerald/5' : 'border-gold/30'}">
          <div>
            <p class="text-xs font-bold text-white flex items-center gap-1.5">
              ${idx === 0 ? '<span class="w-1.5 h-1.5 rounded-full bg-emerald"></span>' : ''}
              ${escapeHtml(bid.name)}
            </p>
            <p class="text-[10px] text-neutral-500 mt-0.5">${escapeHtml(bid.time)}</p>
          </div>
          <div class="text-xs font-bold font-mono ${idx === 0 ? 'text-emerald' : 'text-neutral-300'}">
            ${formatProductPrice(bid.amount)} تومان
          </div>
        </div>
      `).join('');
    }

    function addQuickBid(increment) {
      const product = PRODUCTS[activeBiddingKey];
      if (!product) return;
      const current = product.currentBid;
      const input = document.getElementById('userBidInput');
      input.value = formatPriceInputValue(current + increment);
    }

    function submitNewBid() {
      const input = document.getElementById('userBidInput');
      const err = document.getElementById('bidError');
      const errMessage = err.querySelector('span');
      const success = document.getElementById('bidSuccess');
      const val = parsePriceInput(input.value);
      const product = PRODUCTS[activeBiddingKey];
      const remaining = getRemainingSeconds(activeBiddingKey);
      success.classList.add('hidden');

      if (remaining === 0) {
        errMessage.textContent = 'زمان این مزایده به پایان رسیده است.';
        err.classList.remove('hidden');
        input.classList.add('border-ruby');
        return;
      }

      if (!product || isNaN(val) || val < product.currentBid + BID_INCREMENT) {
        errMessage.textContent = `مبلغ باید حداقل ${formatProductPrice((product?.currentBid || 0) + BID_INCREMENT)} تومان باشد.`;
        err.classList.remove('hidden');
        input.classList.add('border-ruby');
      } else {
        err.classList.add('hidden');
        input.classList.remove('border-ruby');

        product.bids.unshift({
          name: "شما (پیشنهاد دهنده برتر)",
          amount: val,
          time: "هم‌اکنون"
        });

        product.currentBid = val;
        success.textContent = `پیشنهاد ${formatProductPrice(val)} تومان با موفقیت ثبت شد و اکنون بالاترین پیشنهاد است.`;
        success.classList.remove('hidden');
        input.value = "";
        renderBids();
      }
    }

    function validateValuationResponse(data) {
      const prices = ['estimated_item_value', 'predicted_final_price', 'suggested_starting_price'];
      if (!data || !prices.every((key) => Number.isFinite(data[key])) ||
          !Array.isArray(data.scenario_range) || data.scenario_range.length !== 2 ||
          !data.scenario_range.every(Number.isFinite) || !Array.isArray(data.warnings)) {
        throw new Error('پاسخ سرور با نسخهٔ فعلی سایت سازگار نیست. سرور را دوباره اجرا و صفحه را تازه کنید.');
      }
      return data;
    }

    // AI valuation and fraud assessment using the server models.
    async function analyzeWithAI() {
      const payload = collectValuationInput();
      if (!payload.starting_price) {
        alert("لطفاً ابتدا مبلغ قیمت پایه پیشنهادی را وارد بفرمایید.");
        return;
      }

      const resBox = document.getElementById("aiResultBox");
      const suggestionEl = document.getElementById("aiPriceSuggestion");
      const warningEl = document.getElementById("aiFraudWarning");

      resBox.classList.remove("hidden");
      suggestionEl.innerHTML = `<i class="fa-solid fa-spinner fa-spin ml-2"></i> در حال بررسی اطلاعات کالا…`;
      warningEl.innerHTML = "";

      try {
        const res = await fetch("/api/predict-price", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload)
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || 'درخواست ارزش‌گذاری ناموفق بود.');
        validateValuationResponse(data);
        suggestionEl.innerHTML = `
          <strong>ارزش تخمینی خود کالا:</strong> ${formatProductPrice(data.estimated_item_value)} تومان<br>
          <strong>${data.phase === 'live' ? 'قیمت نهایی تخمینی حین مزایده:' : 'قیمت نهایی سناریویی پیش از مزایده:'}</strong> ${formatProductPrice(data.predicted_final_price)} تومان<br>
          <strong>قیمت شروع پیشنهادی:</strong> <span class="text-emerald font-bold">${formatProductPrice(data.suggested_starting_price)} تومان</span><br>
          <strong>بازه سناریویی، نه فاصله اطمینان:</strong> ${data.scenario_range.map(formatProductPrice).join(' تا ')} تومان<br>
          <strong>مبنای ارزش:</strong> ${escapeHtml(data.basis)}<br>
          <span class="text-[10px] text-neutral-400">${escapeHtml(data.feature_notes)}</span>
        `;
        warningEl.innerHTML = data.warnings.map((warning) => `<p class="text-amber-300">⚠ ${escapeHtml(warning)}</p>`).join('');
        const fraud = await fetch('/api/check-fraud', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ ...payload, base_price: payload.starting_price,
            final_price: payload.current_bid || data.predicted_final_price })
        });
        if (fraud.ok) {
          const assessment = await fraud.json();
          warningEl.innerHTML += `<p class="text-neutral-300">ریسک معاملاتی: ${(assessment.fraud_probability * 100).toFixed(1)}٪ — ${assessment.is_suspicious ? 'نیازمند بررسی کارشناس' : 'الگوی قیمتی غیرعادی شناسایی نشد'} (معیار قطعی تقلب نیست)</p>`;
          warningEl.innerHTML += (assessment.risk_flags || []).map((flag) => `<p class="text-amber-300">⚠ ${escapeHtml(flag)}</p>`).join('');
        }
      } catch (e) {
        suggestionEl.textContent = e.message || 'ارتباط با مدل ارزش‌گذاری ناموفق بود.';
        warningEl.textContent = 'برای جلوگیری از نمایش تخمین ساختگی، نتیجهٔ جایگزین حدسی نشان داده نمی‌شود.';
      }
    }

    async function analyzeAssessment() {
      const button = document.getElementById('assessmentButton');
      if (button.disabled) return;
      const hasPrice = collectValuationInput().starting_price > 0;
      const hasImages = window.visualReview?.hasImages();
      if (!hasPrice && !hasImages) {
        document.getElementById('valuationImportStatus').textContent = 'قیمت پایه یا حداقل یک عکس وارد کنید.';
        return;
      }
      button.disabled = true;
      document.getElementById('valuationFile').disabled = true;
      document.getElementById('aiResultBox').classList.remove('hidden');
      document.getElementById('visualResults').replaceChildren();
      document.getElementById('aiFraudWarning').replaceChildren();
      document.getElementById('aiPriceSuggestion').textContent = hasPrice ? 'در حال ارزش‌گذاری…' : 'برای تخمین قیمت، قیمت پایهٔ کالا را هم وارد کنید.';
      try {
        await Promise.all([hasPrice ? analyzeWithAI() : Promise.resolve(), hasImages ? window.visualReview.analyze() : Promise.resolve()]);
      } finally {
        button.disabled = false;
        document.getElementById('valuationFile').disabled = false;
      }
    }
    
    function submitSellerItem() {
      alert("درخواست کارشناسی شما به همراه مستندات با کد رهگیری ثبت گردید. کارشناسان ما ظرف ۲۴ ساعت آینده جهت اعزام تیم ارزیابی تماس خواهند گرفت.");
      showPage('home');
    }

    function simulateTracking() {
      const res = document.getElementById('trackRes');
      if (res) res.classList.remove('hidden');
    }

    // Authentication Handlers
    let csrfToken = '';
    let authReady;
    let authBusy = false;
    let registering = false;

    async function accountRequest(path, method = 'GET', body) {
      const multipart = body instanceof FormData;
      const response = await fetch('/api/auth/' + path, {
        method, credentials: 'same-origin',
        headers: multipart ? { 'X-CSRF-Token': csrfToken } : { 'Content-Type': 'application/json', 'X-CSRF-Token': csrfToken },
        body: body === undefined ? undefined : multipart ? body : JSON.stringify(body)
      });
      const data = await response.json().catch(() => { throw new Error('پاسخ حساب‌ها معتبر نیست؛ سرور را بررسی کنید.'); });
      if (!response.ok) {
        if (response.status === 401 && path === 'profile') {
          applyAccount(null);
          cancelProfileEdit();
          showPage('login');
        }
        throw new Error(data.error || 'درخواست انجام نشد.');
      }
      if (data.csrf_token) csrfToken = data.csrf_token;
      return data;
    }

    function applyAccount(user) {
      currentProfile = user;
      const fields = { displayProfName: 'name', displayProfTitle: 'title', displayProfBio: 'bio',
        displayProfPhone: 'phone', displayProfAddress: 'address', displayProfSpecialty: 'specialty' };
      for (const [id, key] of Object.entries(fields)) {
        document.getElementById(id).textContent = user?.[key] || '—';
      }
      const role = { user: 'کاربر', expert: 'کارشناس', admin: 'مدیر' }[user?.role] || 'مهمان';
      document.getElementById('profileRoleDetail').textContent = 'نوع حساب: ' + role;
      document.getElementById('displayProfCode').textContent = user ? `MIR-${user.id}` : '—';
      const usernameDisplay = document.getElementById('displayProfUsername');
      if (usernameDisplay) usernameDisplay.textContent = user?.username || '—';
      const avatar = document.getElementById('profileAvatar');
      const avatarBox = document.querySelector('.profile-avatar');
      avatarBox?.classList.toggle('has-avatar', !!user?.avatar_url);
      avatar.classList.toggle('hidden', !user?.avatar_url);
      if (user?.avatar_url) avatar.src = user.avatar_url;
      else avatar.removeAttribute('src');
      document.getElementById('avatarPlaceholder').classList.toggle('hidden', !!user?.avatar_url);
      document.getElementById('removeAvatar').classList.toggle('hidden', !user?.avatar_url || !avatarBox?.classList.contains('is-editing'));
      document.getElementById('displayProfPhone').textContent = user?.phone || '—';
      const status = document.getElementById('userStatusText');
      if (status) status.textContent = user ? 'پروفایل ' + user.name : 'ورود به حساب کاربری';
      const accountButton = document.getElementById('accountButton');
      if (accountButton) {
        accountButton.setAttribute('aria-label', user ? 'پروفایل ' + user.name : 'ورود به حساب کاربری');
        accountButton.title = user ? 'پروفایل ' + user.name : 'ورود به حساب کاربری';
      }
    }

    let usernameCheckTimer = null;
    let usernameCheckSequence = 0;
    let usernameAvailability = null;

    function renderUsernameAvailability(message, status) {
      const feedback = document.getElementById('usernameAvailabilityFeedback');
      if (!feedback) return;
      feedback.textContent = message || '';
      feedback.className = 'text-[11px] mt-1.5' +
        (status === 'available' ? ' text-emerald-400' :
         status === 'taken' || status === 'error' ? ' text-red-400' : ' text-neutral-400') +
        (message ? '' : ' hidden');
      if (status === 'taken') document.getElementById('username')?.setAttribute('aria-invalid', 'true');
    }

    async function checkUsernameAvailability() {
      const input = document.getElementById('username');
      const username = input?.value.trim() || '';
      if (!/^[A-Za-z0-9_]{3,32}$/.test(username)) {
        usernameAvailability = null;
        return { valid: false, available: false };
      }
      const response = await fetch('/api/auth/username/check?username=' + encodeURIComponent(username), {
        credentials: 'same-origin'
      });
      const result = await response.json().catch(() => ({}));
      if (input.value.trim() !== username) return { valid: false, available: false };
      if (!response.ok || !result.valid) {
        usernameAvailability = null;
        renderUsernameAvailability(result.message || 'بررسی نام کاربری انجام نشد؛ دوباره تلاش کنید.', 'error');
        return { valid: false, available: false };
      }
      usernameAvailability = result.available;
      renderUsernameAvailability(
        result.available ? 'این نام کاربری قابل استفاده است.' : 'این نام کاربری قبلاً ثبت شده است؛ نام دیگری انتخاب کنید.',
        result.available ? 'available' : 'taken'
      );
      return result;
    }

    document.getElementById('username')?.addEventListener('input', () => {
      clearTimeout(usernameCheckTimer);
      const sequence = ++usernameCheckSequence;
      usernameAvailability = null;
      const feedback = document.getElementById('usernameAvailabilityFeedback');
      if (feedback) { feedback.textContent = ''; feedback.className = 'hidden text-[11px] mt-1.5'; }
      if (!registering) return;
      const username = document.getElementById('username').value.trim();
      if (!/^[A-Za-z0-9_]{3,32}$/.test(username)) return;
      renderUsernameAvailability('در حال بررسی نام کاربری...', 'pending');
      usernameCheckTimer = setTimeout(async () => {
        try {
          const result = await checkUsernameAvailability();
          if (sequence !== usernameCheckSequence) return;
        } catch (_) {
          if (sequence === usernameCheckSequence) renderUsernameAvailability('ارتباط با سرور برقرار نشد؛ دوباره تلاش کنید.', 'error');
        }
      }, 400);
    });

    function setAuthMode(register) {
      if (authBusy) return;
      registering = register;
      clearTimeout(usernameCheckTimer);
      usernameCheckSequence++;
      usernameAvailability = null;
      renderUsernameAvailability('', '');
      document.getElementById('registerNameField').classList.toggle('hidden', !registering);
      document.getElementById('registerConfirmField').classList.toggle('hidden', !registering);
      document.getElementById('forgotPassword').classList.toggle('hidden', registering);
      document.getElementById('authSubmit').textContent = registering ? 'ثبت نام' : 'ورود';
      document.getElementById('loginTab').classList.toggle('selected', !registering);
      document.getElementById('registerTab').classList.toggle('selected', registering);
      document.getElementById('loginTab').setAttribute('aria-pressed', String(!registering));
      document.getElementById('registerTab').setAttribute('aria-pressed', String(registering));
      document.getElementById('password').autocomplete = registering ? 'new-password' : 'current-password';
      document.getElementById('loginError').classList.add('hidden');
      document.getElementById('loginError').classList.remove('is-success');
      document.getElementById('loginNoticeIcon').className = 'fa-solid fa-triangle-exclamation';
      if (typeof updateRegistrationPasswordFeedback === 'function') updateRegistrationPasswordFeedback();
    }

    async function handleLogin() {
      if (authBusy) return;
      authBusy = true;
      const button = document.getElementById('authSubmit');
      const error = document.getElementById('loginError');
      button.disabled = true;
      error.classList.add('hidden');
      error.classList.remove('is-success');
      document.getElementById('loginNoticeIcon').className = 'fa-solid fa-triangle-exclamation';
      try {
        await authReady;
        if (!csrfToken) await refreshAccount();
        if (registering && typeof updateRegistrationPasswordFeedback === 'function') {
          updateRegistrationPasswordFeedback();
          const allowed = /^[A-Za-z0-9!@#$%^&*()_+\-=.?]*$/;
          if (!allowed.test(document.getElementById('password').value) ||
              !allowed.test(document.getElementById('registerConfirm').value)) {
            throw new Error('رمز عبور فقط می‌تواند شامل حروف انگلیسی، اعداد و نمادهای انگلیسی باشد.');
          }
        }
        if (registering) {
          const availability = await checkUsernameAvailability();
          if (!availability.valid) throw new Error('نام کاربری باید ۳ تا ۳۲ حرف انگلیسی، عدد یا زیرخط باشد.');
          if (!availability.available) throw new Error('این نام کاربری قبلاً ثبت شده است؛ نام دیگری انتخاب کنید.');
        }
        if (registering && document.getElementById('password').value !== document.getElementById('registerConfirm').value) {
          throw new Error('رمز عبور و تکرار آن یکسان نیستند.');
        }
        const data = await accountRequest(registering ? 'register' : 'login', 'POST', {
          username: document.getElementById('username').value.trim(),
          password: document.getElementById('password').value,
          name: document.getElementById('registerName').value.trim(),
          phone: document.getElementById('registerPhone').value,
          confirmation: document.getElementById('registerConfirm').value
        });
        if (data.challenge_id) {
          showOtpChallenge(data);
          document.getElementById('password').value = '';
          document.getElementById('registerConfirm').value = '';
          return;
        }
        applyAccount(data.user);
        document.getElementById('password').value = '';
        cancelProfileEdit();
        showPage('profile');
      } catch (failure) {
        document.getElementById('loginErrorMessage').textContent = failure.message || 'ورود یا ثبت‌نام انجام نشد؛ دوباره تلاش کنید.';
        error.classList.remove('is-success');
        document.getElementById('loginNoticeIcon').className = 'fa-solid fa-triangle-exclamation';
        error.classList.remove('hidden');
      } finally {
        authBusy = false;
        button.disabled = false;
      }
    }

    async function refreshAccount() {
      const data = await accountRequest('session');
      applyAccount(data.user);
    }

    async function logoutAccount() {
      try {
        await accountRequest('logout', 'POST');
        applyAccount(null);
        cancelProfileEdit();
        document.getElementById('profileSavedAlert').classList.add('hidden');
        showPage('login');
      } catch (failure) { alert(failure.message); }
    }

    // Feedback Form Validation (Character-only name, digit-only phone, specific error feedback)
    function submitFeedbackForm() {
      const nameInput = document.getElementById('fbName');
      const phoneInput = document.getElementById('fbPhone');
      const emailInput = document.getElementById('fbEmail');
      const msgInput = document.getElementById('fbMessage');

      const nameErr = document.getElementById('fbNameErr');
      const phoneErr = document.getElementById('fbPhoneErr');
      const emailErr = document.getElementById('fbEmailErr');
      const msgErr = document.getElementById('fbMsgErr');
      const successBanner = document.getElementById('fbSuccessBanner');

      // Reset error states
      [nameErr, phoneErr, emailErr, msgErr].forEach(el => el && el.classList.add('hidden'));
      [nameInput, phoneInput, emailInput, msgInput].forEach(el => el && el.classList.remove('border-ruby'));
      if (successBanner) successBanner.classList.add('hidden');

      let hasError = false;

      // 1. Name validation: letters and spaces only (Persian + English)
      const nameVal = nameInput ? nameInput.value.trim() : '';
      const nameRegex = /^[a-zA-Z\u0600-\u06FF\s]+$/;
      if (!nameVal || !nameRegex.test(nameVal)) {
        if (nameErr) nameErr.classList.remove('hidden');
        if (nameInput) nameInput.classList.add('border-ruby');
        hasError = true;
      }

      // 2. Phone validation: exactly 11 digits, starting with 09
      const phoneVal = phoneInput ? phoneInput.value.trim() : '';
      if (!/^09\d{9}$/.test(phoneVal)) {
        if (phoneErr) phoneErr.classList.remove('hidden');
        if (phoneInput) phoneInput.classList.add('border-ruby');
        hasError = true;
      }

      // 3. Email validation: English-only address with a basic valid structure
      const emailVal = emailInput ? emailInput.value.trim() : '';
      const emailRegex = /^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)+$/;
      if (!emailVal || !emailRegex.test(emailVal)) {
        if (emailErr) {
          emailErr.innerHTML = '<i class="fa-solid fa-circle-exclamation text-[10px]"></i> ' +
            (/[^\u0000-\u007F]/.test(emailVal)
              ? 'ایمیل باید فقط با حروف و اعداد انگلیسی وارد شود؛ حروف فارسی مجاز نیست.'
              : 'فرمت ایمیل صحیح نیست؛ نمونه: name@example.com');
          emailErr.classList.remove('hidden');
        }
        if (emailInput) emailInput.classList.add('border-ruby');
        hasError = true;
      }

      // 4. Message content validation
      const msgVal = msgInput ? msgInput.value.trim() : '';
      if (!msgVal) {
        if (msgErr) msgErr.classList.remove('hidden');
        if (msgInput) msgInput.classList.add('border-ruby');
        hasError = true;
      }

      if (hasError) {
        return;
      }

      // Success Feedback
      if (successBanner) {
        successBanner.classList.remove('hidden');
      }
      alert('پیام شما با موفقیت به دبیرخانه ارسال شد.');
      if (nameInput) nameInput.value = '';
      if (phoneInput) phoneInput.value = '';
      if (emailInput) emailInput.value = '';
      if (msgInput) msgInput.value = '';
    }

    // Strict Real-Time Input Limitations & Instant Error Feedback
    function setupStrictInputValidation() {
      const nameInput = document.getElementById('fbName');
      const phoneInput = document.getElementById('fbPhone');
      const emailInput = document.getElementById('fbEmail');
      const nameErr = document.getElementById('fbNameErr');
      const phoneErr = document.getElementById('fbPhoneErr');
      const emailErr = document.getElementById('fbEmailErr');

      let nameTimer = null;
      let phoneTimer = null;

      // 1. Name Input: Strictly forbid numeric characters (0-9, Persian & Arabic digits)
      if (nameInput) {
        nameInput.addEventListener('beforeinput', (e) => {
          if (e.data && /[\d\u06F0-\u06F9\u0660-\u0669]/.test(e.data)) {
            e.preventDefault();
            triggerNameError();
          }
        });

        nameInput.addEventListener('input', () => {
          if (/[\d\u06F0-\u06F9\u0660-\u0669]/.test(nameInput.value)) {
            nameInput.value = nameInput.value.replace(/[\d\u06F0-\u06F9\u0660-\u0669]/g, '');
            triggerNameError();
          }
        });
      }

      function triggerNameError() {
        if (!nameErr || !nameInput) return;
        nameErr.innerHTML = '<i class="fa-solid fa-circle-exclamation text-[10px]"></i> فقط کاراکتر و حروف مجاز است؛ ورود هرگونه رقم یا عدد مجاز نمی‌باشد.';
        nameErr.classList.remove('hidden');
        nameInput.classList.add('border-ruby', 'shake-anim');
        clearTimeout(nameTimer);
        nameTimer = setTimeout(() => {
          nameErr.classList.add('hidden');
          nameInput.classList.remove('border-ruby', 'shake-anim');
        }, 3200);
      }

      // 3. Email Input: allow ASCII email characters only and show live format feedback
      if (emailInput && !emailInput.dataset.feedbackBound) {
        emailInput.dataset.feedbackBound = 'true';
        emailInput.addEventListener('input', () => {
          const rawValue = emailInput.value;
          const containsNonEnglish = /[^\x00-\x7F]/.test(rawValue);
          const sanitized = rawValue.replace(/[^\x00-\x7F]/g, '').slice(0, 254);
          if (emailInput.value !== sanitized) emailInput.value = sanitized;

          const value = sanitized.trim();
          const validFormat = /^[A-Za-z0-9.!#$%&'*+/=?^`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)+$/.test(value);
          const showError = containsNonEnglish || (!!value && !validFormat);
          if (emailErr) {
            const feedback = containsNonEnglish
              ? 'فقط حروف انگلیسی، اعداد و نمادهای مجاز ایمیل قابل استفاده‌اند؛ حروف فارسی حذف می‌شوند.'
              : 'فرمت ایمیل کامل یا صحیح نیست؛ نمونه: name@example.com';
            emailErr.innerHTML = '<i class="fa-solid fa-circle-exclamation text-[10px]"></i> ' + feedback;
            emailErr.classList.toggle('hidden', !showError);
          }
          emailInput.classList.toggle('border-ruby', showError);
          emailInput.setAttribute('aria-invalid', String(showError));
        });
      }

      // 2. Phone Input: digits only, maximum 11 digits, Iranian mobile prefix 09
      if (phoneInput) {
        phoneInput.addEventListener('input', () => {
          const rawValue = phoneInput.value;
          const containsInvalidCharacters = /[^\d۰-۹٠-٩]/.test(rawValue);
          const normalized = rawValue
            .replace(/[۰-۹]/g, digit => String(digit.charCodeAt(0) - 1776))
            .replace(/[٠-٩]/g, digit => String(digit.charCodeAt(0) - 1632))
            .replace(/\D/g, '')
            .slice(0, 11);
          if (phoneInput.value !== normalized) phoneInput.value = normalized;

          const invalidPrefix = normalized.length > 0 && normalized[0] !== '0'
            || normalized.length >= 2 && !normalized.startsWith('09');
          if (phoneErr) {
            const feedback = containsInvalidCharacters
              ? 'فقط وارد کردن اعداد مجاز است؛ حروف و کاراکترهای دیگر پذیرفته نمی‌شوند.'
              : 'شماره موبایل باید با 09 شروع شود و دقیقاً ۱۱ رقم باشد.';
            phoneErr.innerHTML = '<i class="fa-solid fa-circle-exclamation text-[10px]"></i> ' + feedback;
            phoneErr.classList.toggle('hidden', !(containsInvalidCharacters || invalidPrefix));
          }
          phoneInput.classList.toggle('border-ruby', containsInvalidCharacters || invalidPrefix);
        });
      }
    }

    // Global Enter-key Listeners on all forms and data fields
    function setupEnterKeyListeners() {
      // 1. Login credentials
      const usernameEl = document.getElementById('username');
      const passwordEl = document.getElementById('password');
      if (usernameEl) {
        usernameEl.addEventListener('keydown', (e) => {
          if (e.key === 'Enter') {
            e.preventDefault();
            handleLogin();
          }
        });
      }
      if (passwordEl) {
        passwordEl.addEventListener('keydown', (e) => {
          if (e.key === 'Enter') {
            e.preventDefault();
            handleLogin();
          }
        });
      }

      // 2. Bidding field
      const bidInputEl = document.getElementById('userBidInput');
      if (bidInputEl) {
        bidInputEl.addEventListener('keydown', (e) => {
          if (e.key === 'Enter') {
            e.preventDefault();
            submitNewBid();
          }
        });
      }

      // 3. Shipping Tracking field
      const trackIdEl = document.getElementById('trackId');
      if (trackIdEl) {
        trackIdEl.addEventListener('keydown', (e) => {
          if (e.key === 'Enter') {
            e.preventDefault();
            simulateTracking();
          }
        });
      }

      // 4. Seller appraisal price input
      const itemPriceEl = document.getElementById('itemPrice');
      if (itemPriceEl) {
        itemPriceEl.addEventListener('keydown', (e) => {
          if (e.key === 'Enter') {
            e.preventDefault();
            analyzeWithAI();
          }
        });
      }

      // 5. Feedback fields
      ['fbName', 'fbPhone', 'fbEmail'].forEach(id => {
        const el = document.getElementById(id);
        if (el) {
          el.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
              e.preventDefault();
              submitFeedbackForm();
            }
          });
        }
      });
    }

    // AI Concierge Chatbot Widget
    const aiBtn = document.getElementById("aiBtn");
    const aiBox = document.getElementById("aiBox");
    const closeAI = document.getElementById("closeAI");
    const askAIBtn = document.getElementById("askAI");
    const aiPrompt = document.getElementById("aiPrompt");
    const aiChat = document.getElementById("aiChat");
    const aiHistory = [];

    if (aiBtn) {
      aiBtn.onclick = () => {
        aiBox.classList.toggle('hidden');
        aiBox.classList.toggle('flex');
      };
    }

    if (closeAI) {
      closeAI.onclick = () => {
        aiBox.classList.add('hidden');
        aiBox.classList.remove('flex');
      };
    }

    if (askAIBtn) askAIBtn.onclick = sendAIMessage;
    if (aiPrompt) {
      aiPrompt.addEventListener("keydown", (e) => {
        if (e.key === "Enter" && !e.shiftKey) {
          e.preventDefault();
          sendAIMessage();
        }
      });
    }

    function appendAIMessage(role, text) {
      const message = document.createElement("div");
      message.className = role === "user"
        ? "bg-gold/15 border border-gold/30 p-2.5 rounded-xl text-neutral-100 text-left"
        : "bg-neutral-card border border-white/10 p-2.5 rounded-xl text-neutral-300";

      const label = document.createElement("span");
      label.className = role === "user"
        ? "text-[10px] text-gold font-bold block mb-1"
        : "text-[10px] text-emerald font-bold block mb-1";
      label.textContent = role === "user" ? "شما:" : "دستیار هوشمند میراث:";

      const content = document.createElement("div");
      content.className = "whitespace-pre-wrap";
      content.textContent = text;
      message.append(label, content);
      aiChat.appendChild(message);
      aiChat.scrollTop = aiChat.scrollHeight;
      return message;
    }

    async function sendAIMessage() {
      const text = aiPrompt.value.trim();
      if (!text || askAIBtn.disabled) return;

      appendAIMessage("user", text);
      aiPrompt.value = "";
      askAIBtn.disabled = true;
      const loading = appendAIMessage("assistant", "در حال دریافت پاسخ...");

      try {
        const response = await fetch("/chat", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ message: text, history: aiHistory.slice(-12) })
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || "ارسال پیام ناموفق بود.");

        loading.remove();
        appendAIMessage("assistant", data.answer);
        aiHistory.push(
          { role: "user", content: text },
          { role: "assistant", content: data.answer }
        );
        if (aiHistory.length > 12) aiHistory.splice(0, aiHistory.length - 12);
      } catch (error) {
        loading.remove();
        appendAIMessage("assistant", error.message || "ارتباط با دستیار برقرار نشد.");
      } finally {
        askAIBtn.disabled = false;
        aiPrompt.focus();
      }
    }

    function setupPasswordToggles() {
      document.querySelectorAll('[data-password-toggle]').forEach((toggle) => {
        toggle.addEventListener('click', () => {
          const input = document.getElementById(toggle.dataset.target);
          const icon = toggle.querySelector('i');
          if (!input) return;
          const visible = input.type === 'text';
          input.type = visible ? 'password' : 'text';
          toggle.setAttribute('aria-pressed', String(!visible));
          toggle.setAttribute('aria-label', visible ? 'نمایش رمز عبور' : 'مخفی کردن رمز عبور');
          if (icon) icon.className = visible ? 'fa-regular fa-eye' : 'fa-regular fa-eye-slash';
        });
      });
    }

    // Expert & VIP Profile Management (Interactive Editing & Persistence)
    let currentProfile = null;

    function toggleProfileEditMode() {
      if (!currentProfile) { showPage('login'); return; }
      const viewDetails = document.getElementById('profileViewDetails');
      const editForm = document.getElementById('profileEditForm');
      const editBtnLabel = document.getElementById('editBtnLabel');

      if (!editForm || !viewDetails) return;

      const isEditing = !editForm.classList.contains('hidden');
      if (isEditing) {
        cancelProfileEdit();
      } else {
        // Populate inputs with current profile data
        const usernameEl = document.getElementById('editProfUsername');
        const nameEl = document.getElementById('editProfName');
        const titleEl = document.getElementById('editProfTitle');
        const phoneEl = document.getElementById('editProfPhone');
        const specialtyEl = document.getElementById('editProfSpecialty');
        const addressEl = document.getElementById('editProfAddress');
        const bioEl = document.getElementById('editProfBio');

        if (usernameEl) {
          usernameEl.value = currentProfile.username || '';
          usernameEl.dataset.originalUsername = currentProfile.username || '';
          const usernameFeedback = document.getElementById('profileUsernameFeedback');
          if (usernameFeedback) { usernameFeedback.textContent = ''; usernameFeedback.className = 'text-[11px] mt-1.5 min-h-4'; }
          usernameEl.classList.remove('border-red-500', 'border-gold');
        }
        if (nameEl) nameEl.value = currentProfile.name || '';
        if (titleEl) titleEl.value = currentProfile.title || '';
        if (phoneEl) phoneEl.textContent = currentProfile.phone || '—';
        if (specialtyEl) specialtyEl.value = currentProfile.specialty || '';
        if (addressEl) addressEl.value = currentProfile.address || '';
        if (bioEl) bioEl.value = currentProfile.bio || '';

        viewDetails.classList.add('hidden');
        editForm.classList.remove('hidden');
        document.querySelector('.profile-avatar')?.classList.add('is-editing');
        const avatarUpload = document.getElementById('avatarUpload');
        if (avatarUpload) avatarUpload.disabled = false;
        document.getElementById('removeAvatar')?.classList.toggle('hidden', !currentProfile?.avatar_url);
        if (editBtnLabel) editBtnLabel.innerText = "بستن ویرایش";
      }
    }

    function cancelProfileEdit() {
      const viewDetails = document.getElementById('profileViewDetails');
      const editForm = document.getElementById('profileEditForm');
      const editBtnLabel = document.getElementById('editBtnLabel');

      if (viewDetails) viewDetails.classList.remove('hidden');
      if (editForm) editForm.classList.add('hidden');
      document.querySelector('.profile-avatar')?.classList.remove('is-editing');
      const avatarUpload = document.getElementById('avatarUpload');
      if (avatarUpload) avatarUpload.disabled = true;
      document.getElementById('removeAvatar')?.classList.add('hidden');
      const usernameFeedback = document.getElementById('profileUsernameFeedback');
      if (usernameFeedback) { usernameFeedback.textContent = ''; usernameFeedback.className = 'text-[11px] mt-1.5 min-h-4'; }
      document.getElementById('editProfUsername')?.classList.remove('border-red-500', 'border-gold');
      if (editBtnLabel) editBtnLabel.innerText = "ویرایش مشخصات";
    }

    let profileUsernameCheckTimer = null;
    let profileUsernameCheckSequence = 0;
    async function checkProfileUsernameAvailability(input) {
      const feedback = document.getElementById('profileUsernameFeedback');
      const value = input.value.trim();
      const originalValue = input.dataset.originalUsername || currentProfile?.username || '';
      const sequence = ++profileUsernameCheckSequence;
      window.clearTimeout(profileUsernameCheckTimer);
      input.classList.remove('border-red-500', 'border-gold');
      feedback.textContent = '';
      feedback.className = 'text-[11px] mt-1.5 min-h-4';

      if (value.toLowerCase() === originalValue.toLowerCase()) return true;
      if (!value) {
        feedback.textContent = 'نام کاربری را وارد کنید.';
        feedback.classList.add('text-red-400');
        input.classList.add('border-red-500');
        return false;
      }
      if (!/^[A-Za-z0-9_]{3,32}$/.test(value)) {
        feedback.textContent = 'فقط ۳ تا ۳۲ حرف انگلیسی، عدد و زیرخط مجاز است.';
        feedback.classList.add('text-red-400');
        input.classList.add('border-red-500');
        return false;
      }

      feedback.textContent = 'در حال بررسی نام کاربری…';
      feedback.classList.add('text-neutral-400');
      return new Promise(resolve => {
        profileUsernameCheckTimer = window.setTimeout(async () => {
          try {
            const result = await accountRequest('username-availability?username=' + encodeURIComponent(value.toLowerCase()));
            if (sequence !== profileUsernameCheckSequence || input.value.trim() !== value) return resolve(false);
            if (result.available) {
              feedback.textContent = '✓ این نام کاربری قابل استفاده است.';
              feedback.classList.remove('text-neutral-400');
              feedback.classList.add('text-gold');
              input.classList.add('border-gold');
              resolve(true);
            } else {
              feedback.textContent = 'این نام کاربری قبلاً انتخاب شده است.';
              feedback.classList.remove('text-neutral-400');
              feedback.classList.add('text-red-400');
              input.classList.add('border-red-500');
              resolve(false);
            }
          } catch (error) {
            if (sequence === profileUsernameCheckSequence) {
              feedback.textContent = 'بررسی نام کاربری انجام نشد؛ اتصال را بررسی کنید.';
              feedback.classList.remove('text-neutral-400');
              feedback.classList.add('text-red-400');
              input.classList.add('border-red-500');
            }
            resolve(false);
          }
        }, 350);
      });
    }

    async function saveProfileChanges() {
      const username = document.getElementById('editProfUsername').value.trim();
      const nameVal = document.getElementById('editProfName').value.trim();
      const usernameInput = document.getElementById('editProfUsername');
      const usernameChanged = username.toLowerCase() !== (usernameInput.dataset.originalUsername || currentProfile?.username || '').toLowerCase();
      const usernameIsAvailable = usernameChanged ? await checkProfileUsernameAvailability(usernameInput) : true;
      if (!usernameIsAvailable) {
        usernameInput.focus();
        return;
      }
      if (!nameVal) {
        alert('لطفاً نام و نام خانوادگی را وارد بفرمایید.');
        document.getElementById('editProfName').focus();
        return;
      }

      const button = document.getElementById('saveProfileButton');
      if (button.disabled) return;
      button.disabled = true;
      button.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> در حال ذخیره…';
      document.getElementById('profileSavedAlert').classList.add('hidden');
      try {
        const data = await accountRequest('profile', 'PATCH', {
          username,
          name: nameVal,
          title: document.getElementById('editProfTitle').value.trim(),
          specialty: document.getElementById('editProfSpecialty').value.trim(),
          address: document.getElementById('editProfAddress').value.trim(),
          bio: document.getElementById('editProfBio').value.trim()
        });
        applyAccount(data.user);
        cancelProfileEdit();
        const alertEl = document.getElementById('profileSavedAlert');
        alertEl.classList.remove('hidden');
        alertEl.querySelector('span').textContent = 'تغییرات پروفایل با موفقیت ذخیره شد.';
        window.setTimeout(() => alertEl.classList.add('hidden'), 3000);
      } catch (failure) {
        alert(failure.message || 'ذخیره تغییرات انجام نشد.');
      } finally {
        button.disabled = false;
        button.innerHTML = '<i class="fa-solid fa-check"></i> ذخیره تغییرات مشخصات';
      }
    }

    // Smooth Opening & Replayable Splash Transition
    let splashAutoTimer = null;
    let splashPostIntroStarted = false;

    function startPostIntroWork() {
      if (splashPostIntroStarted) return;
      splashPostIntroStarted = true;
      initGoldDustParticles();
      window.dispatchEvent(new Event('mirass:intro-finished'));
    }

    function dismissSplash() {
      const splash = document.getElementById('splashIntro');
      if (splash && !splash.classList.contains('splash-fade-out')) {
        splash.classList.add('splash-fade-out');
        // Wait for the overlay fade to finish before starting expensive visuals.
        window.setTimeout(startPostIntroWork, 900);
      }
    }

    function replaySplashIntro() {
      const splash = document.getElementById('splashIntro');
      if (!splash) return;

      // Scroll smoothly to top for the full theatrical effect
      window.scrollTo({ top: 0, behavior: 'smooth' });

      // Remove fade-out class to make visible immediately
      splash.classList.remove('splash-fade-out');

      // Re-trigger SVG stroke keyframes by cloning and replacing node
      const clone = splash.cloneNode(true);
      splash.parentNode.replaceChild(clone, splash);

      // Re-bind skip button on the fresh DOM node
      const skipBtn = clone.querySelector('button');
      if (skipBtn) {
        skipBtn.onclick = () => dismissSplash();
      }

      // Clear any pending timer and set a fresh 3.8s auto-dismiss
      if (splashAutoTimer) clearTimeout(splashAutoTimer);
      splashAutoTimer = setTimeout(() => {
        dismissSplash();
      }, 3800);
    }

    // =========================================================================
    // 1. 80% DISPLAY GALLERY LIGHTBOX (WITH DARK SHADOW BACKGROUND)
    // =========================================================================
    let currentGalleryImages = [];
    let currentGalleryIndex = 0;

    function openLightbox(initialIndex) {
      const product = PRODUCTS[activeDetailKey || 'mustang'];
      if (!product) return;

      // Extract unique list of product pictures
      currentGalleryImages = [product.primaryImg, ...product.thumbnails.filter(img => img !== product.primaryImg)];
      const selectedImage = document.getElementById('mainProductImg')?.getAttribute('src');
      const selectedIndex = initialIndex ?? currentGalleryImages.indexOf(selectedImage);
      currentGalleryIndex = Number.isInteger(selectedIndex) && selectedIndex >= 0 && selectedIndex < currentGalleryImages.length
        ? selectedIndex : 0;

      const modal = document.getElementById('imageLightboxModal');
      const title = document.getElementById('lightboxTitle');
      const tag = document.getElementById('lightboxLotTag');

      if (title) title.innerText = product.title;
      if (tag) tag.innerText = product.lotNumber;

      renderLightboxImage();
      renderLightboxThumbnails();

      if (modal) {
        modal.classList.remove('hidden');
        modal.classList.add('flex');
        document.body.style.overflow = 'hidden'; // prevent background scrolling while modal is open
      }
    }

    function closeLightbox() {
      const modal = document.getElementById('imageLightboxModal');
      if (modal) {
        modal.classList.add('hidden');
        modal.classList.remove('flex');
        document.body.style.overflow = '';
      }
    }

    function handleLightboxBackdropClick(e) {
      // Close when clicking the dark shadow background outside the 80% card
      const card = document.getElementById('lightboxCard');
      if (card && !card.contains(e.target)) {
        closeLightbox();
      }
    }

    function navigateLightbox(direction) {
      if (!currentGalleryImages.length) return;
      currentGalleryIndex = (currentGalleryIndex + direction + currentGalleryImages.length) % currentGalleryImages.length;
      renderLightboxImage();
      renderLightboxThumbnails();
    }

    function selectLightboxImage(index) {
      currentGalleryIndex = index;
      renderLightboxImage();
      renderLightboxThumbnails();
    }

    function renderLightboxImage() {
      const img = document.getElementById('lightboxMainImg');
      const counter = document.getElementById('lightboxCounter');
      if (img && currentGalleryImages[currentGalleryIndex]) {
        img.src = currentGalleryImages[currentGalleryIndex];
      }
      if (counter) {
        counter.innerText = `${currentGalleryIndex + 1} از ${currentGalleryImages.length}`;
      }
    }

    function renderLightboxThumbnails() {
      const container = document.getElementById('lightboxThumbs');
      if (!container) return;
      container.innerHTML = currentGalleryImages.map((src, idx) => `
        <div onclick="selectLightboxImage(${idx})" class="w-16 h-12 md:w-20 md:h-14 rounded-xl overflow-hidden cursor-pointer border-2 transition ${idx === currentGalleryIndex ? 'border-gold scale-105 shadow-[0_0_15px_rgba(212,175,55,0.6)]' : 'border-white/20 opacity-60 hover:opacity-100'}">
          <img src="${src}" class="w-full h-full object-cover" alt="Image ${idx + 1}">
        </div>
      `).join('');
    }

    // Keyboard navigation (Esc to close, Left/Right arrows to explore)
    window.addEventListener('keydown', (e) => {
      const modal = document.getElementById('imageLightboxModal');
      if (modal && !modal.classList.contains('hidden')) {
        if (e.key === 'Escape') closeLightbox();
        if (e.key === 'ArrowRight') navigateLightbox(-1);
        if (e.key === 'ArrowLeft') navigateLightbox(1);
      }
    });

    // =========================================================================
    // 2. HOLOGRAPHIC 3D TILT CARDS WITH CURSOR-TRACKING PERSPECTIVE
    // =========================================================================
    function init3DTiltCards() {
      const cards = document.querySelectorAll('.tilt-card');
      cards.forEach(card => {
        if (card.dataset.tiltInitialized === 'true') return;
        card.dataset.tiltInitialized = 'true';

        card.addEventListener('mousemove', (e) => {
          const rect = card.getBoundingClientRect();
          const cardX = e.clientX - rect.left;
          const cardY = e.clientY - rect.top;
          const centerX = rect.width / 2;
          const centerY = rect.height / 2;

          // Subtle elegant tilt (max 8 degrees)
          const rotateX = ((centerY - cardY) / centerY) * 7;
          const rotateY = ((cardX - centerX) / centerX) * 7;

          card.style.transform = `perspective(1000px) rotateX(${rotateX.toFixed(2)}deg) rotateY(${rotateY.toFixed(2)}deg) translateY(-4px)`;
          card.style.boxShadow = `0 20px 35px -10px rgba(0, 0, 0, 0.7), 0 0 25px rgba(212, 175, 55, 0.25)`;
        });

        card.addEventListener('mouseleave', () => {
          card.style.transform = `perspective(1000px) rotateX(0deg) rotateY(0deg) translateY(0px)`;
          card.style.boxShadow = ``;
        });
      });
    }

    // =========================================================================
    // 3. AMBIENT DYNAMIC GOLD DUST PARTICLE FIELD CANVAS
    // =========================================================================
    function initGoldDustParticles() {
      const canvas = document.getElementById('goldDustCanvas');
      if (!canvas) return;
      const ctx = canvas.getContext('2d');
      if (!ctx) return;

      let width = canvas.width = window.innerWidth;
      let height = canvas.height = window.innerHeight;

      window.addEventListener('resize', () => {
        width = canvas.width = window.innerWidth;
        height = canvas.height = window.innerHeight;
      });

      const particleCount = 48;
      const particles = [];
      let mouse = { x: width / 2, y: height / 2, radius: 120 };

      window.addEventListener('mousemove', (e) => {
        mouse.x = e.clientX;
        mouse.y = e.clientY;
      });

      for (let i = 0; i < particleCount; i++) {
        particles.push({
          x: Math.random() * width,
          y: Math.random() * height,
          size: Math.random() * 2.2 + 0.6,
          speedY: -(Math.random() * 0.45 + 0.15),
          speedX: (Math.random() - 0.5) * 0.3,
          alpha: Math.random() * 0.65 + 0.2,
          pulseSpeed: Math.random() * 0.02 + 0.01,
          color: Math.random() > 0.3 ? '#D4AF37' : '#FFF0B8'
        });
      }

      function animateParticles() {
        const splash = document.getElementById('splashIntro');
        if (splash && !splash.classList.contains('splash-fade-out')) {
          ctx.clearRect(0, 0, width, height);
          requestAnimationFrame(animateParticles);
          return;
        }
        ctx.clearRect(0, 0, width, height);

        for (let i = 0; i < particles.length; i++) {
          const p = particles[i];

          // Upward gentle drift
          p.y += p.speedY;
          p.x += p.speedX;

          // Pulse opacity
          p.alpha += Math.sin(Date.now() * 0.002 + i) * 0.005;
          if (p.alpha > 0.85) p.alpha = 0.85;
          if (p.alpha < 0.15) p.alpha = 0.15;

          // Mouse gentle repulsion
          const dx = mouse.x - p.x;
          const dy = mouse.y - p.y;
          const dist = Math.sqrt(dx * dx + dy * dy);
          if (dist < mouse.radius) {
            const angle = Math.atan2(dy, dx);
            const force = (mouse.radius - dist) / mouse.radius;
            p.x -= Math.cos(angle) * force * 1.2;
            p.y -= Math.sin(angle) * force * 1.2;
          }

          // Screen wrapping
          if (p.y < -10) p.y = height + 10;
          if (p.x < -10) p.x = width + 10;
          if (p.x > width + 10) p.x = -10;

          // Draw golden ember mote
          ctx.beginPath();
          ctx.arc(p.x, p.y, p.size, 0, Math.PI * 2);
          ctx.fillStyle = p.color;
          ctx.globalAlpha = p.alpha;
          ctx.shadowBlur = p.size * 5;
          ctx.shadowColor = '#D4AF37';
          ctx.fill();
        }

        ctx.globalAlpha = 1;
        ctx.shadowBlur = 0;
        requestAnimationFrame(animateParticles);
      }

      animateParticles();
    }

    // Auto-dismiss within exactly 3.4 seconds for an effortless premium welcome
    window.addEventListener('DOMContentLoaded', () => {
      authReady = refreshAccount().then(() => {
        if (['#profile', '#login'].includes(window.location.hash)) showPage(currentProfile ? 'profile' : 'login', true);
      }).catch(() => {
        const error = document.getElementById('loginError');
        document.getElementById('loginErrorMessage').textContent = 'اتصال به حساب‌ها برقرار نشد؛ سرور را بررسی و دوباره تلاش کنید.';
        error.classList.remove('is-success');
        document.getElementById('loginNoticeIcon').className = 'fa-solid fa-triangle-exclamation';
        error.classList.remove('hidden');
      });
      setupStrictInputValidation();
      setupEnterKeyListeners();
      setupPasswordToggles();
      init3DTiltCards();

      // Initialize with existing route or home
      const currentHash = window.location.hash.replace('#', '');
      if (currentHash && document.getElementById(currentHash)) {
        showPage(currentHash, true);
      }
      splashAutoTimer = setTimeout(() => {
        dismissSplash();
      }, 3400);
    });
