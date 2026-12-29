import React, { useCallback, useEffect, useRef, useState } from 'react';

const SESSION_ID = localStorage.getItem('voicecart-user-session-id') || 'default';
const PAGE_SIZE = 24;
const formatOrderDateTime = (createdAt) => {
  const date = new Date(createdAt);
  return Number.isNaN(date.getTime()) ? createdAt : date.toLocaleString();
};
const CATEGORIES = [
  'All',
  'Smartphones',
  'Laptops',
  'Headphones & Earbuds',
  'Smart TVs',
  'Smartwatches',
  'Tablets',
  'Accessories',
  'Cameras & Gaming',
];

export default function App() {
  const [view, setView] = useState('home'); // home | detail | cart | checkout | confirmation | orders
  const [products, setProducts] = useState([]);
  const [totalCount, setTotalCount] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [featured, setFeatured] = useState([]);
  const [bestsellers, setBestsellers] = useState([]);
  const [brands, setBrands] = useState([]);

  const [category, setCategory] = useState('All');
  const [searchQuery, setSearchQuery] = useState('');
  const [brandFilter, setBrandFilter] = useState('All');
  const [maxPrice, setMaxPrice] = useState('');
  const [sortBy, setSortBy] = useState('popularity');
  const [quickQuantities, setQuickQuantities] = useState({});
  const [cartQtyDrafts, setCartQtyDrafts] = useState({});
  const [pendingCartActions, setPendingCartActions] = useState({});
  const cartActionLocks = useRef(new Set());
  const paymentSelectionLock = useRef(false);
  const [isSelectingPayment, setIsSelectingPayment] = useState(false);
  const placeOrderLock = useRef(false);
  const [isPlacingOrder, setIsPlacingOrder] = useState(false);

  const [selectedProduct, setSelectedProduct] = useState(null);
  const [detailQty, setDetailQty] = useState(1);
  const [cart, setCart] = useState({
    items: [],
    subtotal: 0,
    tax: 0,
    shipping: 0,
    total: 0,
    item_count: 0,
  });
  const [delivery, setDelivery] = useState(() => {
    try {
      return JSON.parse(sessionStorage.getItem('voicecart-delivery')) || {
        full_name: '',
        mobile: '',
        address: '',
        city: '',
        state: '',
        pin_code: '',
      };
    } catch {
      return { full_name: '', mobile: '', address: '', city: '', state: '', pin_code: '' };
    }
  });
  const [paymentMethod, setPaymentMethod] = useState(() => sessionStorage.getItem('voicecart-payment') || '');
  const [latestOrder, setLatestOrder] = useState(null);
  const [orders, setOrders] = useState([]);
  const [trackQuery, setTrackQuery] = useState('');
  const [trackedOrder, setTrackedOrder] = useState(null);
  const [banner, setBanner] = useState('');

  const fetchProducts = useCallback(
    async ({
      cat = category,
      q = searchQuery,
      brand = brandFilter,
      maxP = maxPrice,
      sort = sortBy,
      offset = 0,
      append = false,
      highlights = false,
    } = {}) => {
      const params = new URLSearchParams({
        limit: String(PAGE_SIZE),
        offset: String(offset),
        sort,
      });
      if (cat && cat !== 'All') params.set('category', cat);
      if (q.trim()) params.set('q', q.trim());
      if (brand && brand !== 'All') params.set('brand', brand);
      if (maxP && !Number.isNaN(Number(maxP))) params.set('max_price', String(Number(maxP)));
      if (highlights) params.set('include_highlights', 'true');

      try {
        const res = await fetch(`/api/products?${params.toString()}`);
        const data = await res.json();
        if (!res.ok) {
          setBanner(data.detail || 'Could not load products.');
          return;
        }
        setProducts((prev) => (append ? [...prev, ...(data.products || [])] : data.products || []));
        setTotalCount(data.total_count ?? (data.products || []).length);
        setHasMore(Boolean(data.has_more));
        setBrands(data.brands || []);
        if (highlights) {
          setFeatured(data.featured || []);
          setBestsellers(data.bestsellers || []);
        }
      } catch {
        setBanner('Could not load products. Please try again.');
      }
    },
    [brandFilter, category, maxPrice, searchQuery, sortBy]
  );

  const refreshCart = useCallback(async () => {
    try {
      const res = await fetch(`/api/cart/${SESSION_ID}`);
      const data = await res.json();
      if (!res.ok) {
        setBanner(data.detail || 'Could not load your cart.');
        return;
      }
      setCart(data);
    } catch {
      setBanner('Could not load your cart. Please try again.');
    }
  }, []);

  const refreshOrders = useCallback(async () => {
    try {
      const res = await fetch(`/api/orders/${SESSION_ID}`);
      const data = await res.json();
      if (!res.ok) {
        setBanner(data.detail || 'Could not load saved orders.');
        return;
      }
      setOrders(data.orders || []);
    } catch {
      setBanner('Could not load saved orders. Please try again.');
    }
  }, []);

  useEffect(() => {
    fetchProducts({ cat: 'All', highlights: true, offset: 0 });
    refreshCart();
    refreshOrders();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const refreshDashboard = () => {
      refreshCart();
      refreshOrders();
    };
    window.addEventListener('focus', refreshDashboard);
    return () => window.removeEventListener('focus', refreshDashboard);
  }, [refreshCart, refreshOrders]);

  useEffect(() => {
    const orderId = new URLSearchParams(window.location.search).get('order_id');
    if (!orderId) return undefined;

    let cancelled = false;
    const loadOrder = async () => {
      const res = await fetch(`/api/orders/track/${encodeURIComponent(orderId)}`);
      if (cancelled) return;
      if (!res.ok) {
        setBanner('The simulated order could not be found.');
        return;
      }
      setLatestOrder(await res.json());
      await refreshCart();
      await refreshOrders();
      if (!cancelled) setView('confirmation');
    };
    loadOrder();
    return () => {
      cancelled = true;
    };
  }, [refreshCart, refreshOrders]);

  const openProductDetail = async (productId) => {
    setBanner('');
    try {
      const res = await fetch(`/api/products/${productId}`);
      const data = await res.json();
      if (!res.ok) {
        setBanner(data.detail || 'Could not load product details.');
        return;
      }
      setSelectedProduct(data);
      setDetailQty(1);
      setView('detail');
    } catch {
      setBanner('Could not load product details. Please try again.');
    }
  };

  const handleProductCardKeyDown = (event, productId) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      openProductDetail(productId);
    }
  };

  const handleAddToCart = async (productId, qty = 1) => {
    if (cartActionLocks.current.has(productId)) return;
    cartActionLocks.current.add(productId);
    setPendingCartActions((current) => ({ ...current, [productId]: true }));
    setBanner('');
    try {
      const res = await fetch(`/api/cart/${SESSION_ID}/items`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ product_id: productId, quantity: Number(qty) || 1 }),
      });
      const data = await res.json();
      if (!res.ok) {
        setBanner(data.detail || 'Failed to add to cart');
        return;
      }
      setCart(data);
      setBanner('Added to cart!');
      setView('cart');
    } catch {
      setBanner('Could not add this product to your cart. Please try again.');
    } finally {
      cartActionLocks.current.delete(productId);
      setPendingCartActions((current) => ({ ...current, [productId]: false }));
    }
  };

  const handleUpdateCartQty = async (productId, qty) => {
    const quantity = Number(qty);
    const item = cart.items.find((cartItem) => cartItem.product.id === productId);
    if (!Number.isInteger(quantity) || quantity < 1 || (item && quantity > item.product.stock)) {
      setBanner('Enter a valid quantity that is available in stock.');
      setCartQtyDrafts((current) => ({ ...current, [productId]: undefined }));
      return;
    }
    if (item && quantity === item.quantity) {
      setCartQtyDrafts((current) => ({ ...current, [productId]: undefined }));
      return;
    }
    if (cartActionLocks.current.has(productId)) return;
    cartActionLocks.current.add(productId);
    setPendingCartActions((current) => ({ ...current, [productId]: true }));
    setBanner('');
    try {
      const res = await fetch(`/api/cart/${SESSION_ID}/items/${productId}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ quantity }),
      });
      const data = await res.json();
      if (!res.ok) {
        setBanner(data.detail || 'Could not update quantity');
        return;
      }
      setCart(data);
      setCartQtyDrafts((current) => ({ ...current, [productId]: undefined }));
    } catch {
      setBanner('Could not update quantity. Please try again.');
    } finally {
      cartActionLocks.current.delete(productId);
      setPendingCartActions((current) => ({ ...current, [productId]: false }));
    }
  };

  const handleRemoveCartItem = async (productId) => {
    if (cartActionLocks.current.has(productId)) return;
    cartActionLocks.current.add(productId);
    setPendingCartActions((current) => ({ ...current, [productId]: true }));
    setBanner('');
    try {
      const res = await fetch(`/api/cart/${SESSION_ID}/items/${productId}`, { method: 'DELETE' });
      const data = await res.json();
      if (!res.ok) {
        setBanner(data.detail || 'Could not remove this product from your cart.');
        return;
      }
      setCart(data);
    } catch {
      setBanner('Could not remove this product from your cart. Please try again.');
    } finally {
      cartActionLocks.current.delete(productId);
      setPendingCartActions((current) => ({ ...current, [productId]: false }));
    }
  };

  const updateDeliveryField = (field, value) => {
    setDelivery((current) => {
      const updated = { ...current, [field]: value };
      sessionStorage.setItem('voicecart-delivery', JSON.stringify(updated));
      return updated;
    });
  };

  const handleContinueToPayment = async (e) => {
    e.preventDefault();
    setBanner('');
    try {
      const res = await fetch(`/api/checkout/${SESSION_ID}/details`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ delivery_info: delivery }),
      });
      const data = await res.json();
      if (!res.ok) {
        setBanner(data.detail || 'Please check your customer details.');
        return;
      }
      sessionStorage.setItem('voicecart-delivery', JSON.stringify(delivery));
      setView('payment');
    } catch {
      setBanner('Could not save your customer details. Please try again.');
    }
  };

  const handlePaymentSelection = async (method) => {
    if (paymentSelectionLock.current) return;
    paymentSelectionLock.current = true;
    setIsSelectingPayment(true);
    setBanner('');
    try {
      const res = await fetch(`/api/checkout/${SESSION_ID}/payment`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ payment_method: method }),
      });
      const data = await res.json();
      if (!res.ok) {
        setBanner(data.detail || 'Could not select this simulated payment method.');
        return;
      }
      setPaymentMethod(method);
      sessionStorage.setItem('voicecart-payment', method);
    } catch {
      setBanner('Could not select this simulated payment method. Please try again.');
    } finally {
      paymentSelectionLock.current = false;
      setIsSelectingPayment(false);
    }
  };

  const handlePlaceOrder = async (e) => {
    e.preventDefault();
    if (placeOrderLock.current) return;
    placeOrderLock.current = true;
    setIsPlacingOrder(true);
    setBanner('');
    if (!paymentMethod) {
      setBanner('Choose a payment method before placing your simulated order.');
      placeOrderLock.current = false;
      setIsPlacingOrder(false);
      return;
    }
    try {
      const res = await fetch(`/api/checkout/${SESSION_ID}/place`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          delivery_info: delivery,
          payment_method: paymentMethod,
          confirmed: true,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        setBanner(data.detail || 'Could not place order');
        return;
      }
      setLatestOrder(data.order);
      setCart(data.cart);
      await refreshOrders();
      await fetchProducts({ highlights: true, offset: 0 });
      sessionStorage.removeItem('voicecart-delivery');
      sessionStorage.removeItem('voicecart-payment');
      setPaymentMethod('');
      setView('confirmation');
    } catch {
      setBanner('Could not place order. Please try again.');
    } finally {
      placeOrderLock.current = false;
      setIsPlacingOrder(false);
    }
  };

  const handleTrackSearch = async (e) => {
    e.preventDefault();
    if (!trackQuery.trim()) return;
    try {
      const res = await fetch(`/api/orders/track/${encodeURIComponent(trackQuery.trim())}`);
      if (res.ok) {
        setTrackedOrder(await res.json());
        setBanner('');
      } else {
        setTrackedOrder(null);
        setBanner('Order ID not found.');
      }
    } catch {
      setTrackedOrder(null);
      setBanner('Could not look up this order. Please try again.');
    }
  };

  return (
    <div className="em-shell">
      <header className="em-header">
        <div className="em-header-top">
          <button
            type="button"
            id="em-logo-btn"
            className="em-logo"
            onClick={() => {
              setCategory('All');
              setSearchQuery('');
              setBrandFilter('All');
              setMaxPrice('');
              setSortBy('popularity');
              setView('home');
              fetchProducts({
                cat: 'All',
                q: '',
                brand: 'All',
                maxP: '',
                sort: 'popularity',
                offset: 0,
              });
            }}
          >
            ElectroMart
          </button>

          <form
            className="em-search-form"
            onSubmit={(e) => {
              e.preventDefault();
              setView('home');
              fetchProducts({ q: searchQuery, offset: 0 });
            }}
          >
            <input
              id="electromart-search"
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search ElectroMart for mobiles, laptops, TVs..."
              aria-label="Search ElectroMart"
            />
            <button id="electromart-search-btn" type="submit" className="em-btn-amber">
              Search
            </button>
          </form>

          <nav className="em-nav">
            <button
              type="button"
              id="em-nav-orders"
              className="em-nav-btn"
              onClick={() => {
                refreshOrders();
                setView('orders');
              }}
            >
              Orders Dashboard ({orders.length})
            </button>
            <button
              type="button"
              id="em-nav-cart"
              className="em-nav-btn em-cart-btn"
              onClick={() => {
                refreshCart();
                setView('cart');
              }}
            >
              Cart ({cart.item_count || 0})
            </button>
          </nav>
        </div>

        <div className="em-cat-strip">
          {CATEGORIES.map((cat) => (
            <button
              key={cat}
              type="button"
              className={`em-cat-btn ${category === cat && view === 'home' ? 'active' : ''}`}
              onClick={() => {
                setCategory(cat);
                setBrandFilter('All');
                setView('home');
                if (cat === 'All') {
                  setSearchQuery('');
                  setMaxPrice('');
                  setSortBy('popularity');
                  fetchProducts({
                    cat,
                    q: '',
                    brand: 'All',
                    maxP: '',
                    sort: 'popularity',
                    offset: 0,
                  });
                } else {
                  fetchProducts({ cat, brand: 'All', offset: 0 });
                }
              }}
            >
              {cat}
            </button>
          ))}
        </div>
      </header>

      <main className="em-main">
        {banner && (
          <div className="em-banner" role="alert">
            {banner}
          </div>
        )}

        {view === 'home' && (
          <>
            <section className="em-filters">
              <span id="em-result-count">
                Showing {products.length} of {totalCount} products
              </span>
              <select
                id="em-brand-filter"
                value={brandFilter}
                onChange={(e) => {
                  setBrandFilter(e.target.value);
                  fetchProducts({ brand: e.target.value, offset: 0 });
                }}
                aria-label="Filter by brand"
              >
                <option value="All">All Brands</option>
                {brands.map((b) => (
                  <option key={b} value={b}>
                    {b}
                  </option>
                ))}
              </select>
              <input
                id="em-max-price"
                type="number"
                value={maxPrice}
                onChange={(e) => setMaxPrice(e.target.value)}
                placeholder="Max ₹"
                aria-label="Maximum price"
              />
              <select
                id="em-sort-select"
                value={sortBy}
                onChange={(e) => {
                  setSortBy(e.target.value);
                  fetchProducts({ sort: e.target.value, offset: 0 });
                }}
                aria-label="Sort products"
              >
                <option value="popularity">Popularity</option>
                <option value="price_asc">Price: Low to High</option>
                <option value="price_desc">Price: High to Low</option>
                <option value="rating">Customer Rating</option>
              </select>
              <button
                type="button"
                className="em-btn-dark"
                onClick={() => fetchProducts({ offset: 0 })}
              >
                Apply
              </button>
            </section>

            {featured.length > 0 && !searchQuery && category === 'All' && (
              <section className="em-section">
                <h2>Featured Electronics</h2>
                <div className="em-highlight-row">
                  {featured.map((p) => (
                    <div
                      key={`f-${p.id}`}
                      className="em-mini-card"
                      role="button"
                      tabIndex={0}
                      aria-label={`View ${p.name} details`}
                      onClick={() => openProductDetail(p.id)}
                      onKeyDown={(event) => handleProductCardKeyDown(event, p.id)}
                    >
                      <img src={p.image_url} alt={p.name} />
                      <div className="em-mini-title">{p.name}</div>
                      <div className="em-price">₹{p.price}</div>
                    </div>
                  ))}
                </div>
              </section>
            )}

            {bestsellers.length > 0 && !searchQuery && category === 'All' && (
              <section className="em-section">
                <h2>Best Sellers</h2>
                <div className="em-highlight-row">
                  {bestsellers.map((p) => (
                    <div
                      key={`b-${p.id}`}
                      className="em-mini-card"
                      role="button"
                      tabIndex={0}
                      aria-label={`View ${p.name} details`}
                      onClick={() => openProductDetail(p.id)}
                      onKeyDown={(event) => handleProductCardKeyDown(event, p.id)}
                    >
                      <img src={p.image_url} alt={p.name} />
                      <div className="em-mini-title">{p.name}</div>
                      <div className="em-price">₹{p.price} • ★ {p.rating}</div>
                    </div>
                  ))}
                </div>
              </section>
            )}

            <section className="em-grid">
              {products.map((p) => (
                <article key={p.id} className="em-product-card" data-product-id={p.id}>
                  <img src={p.image_url} alt={p.name} className="em-card-img" />
                  <h3 className="em-product-title">{p.name}</h3>
                  <div className="em-rating">
                    ★ {p.rating} ({p.review_count} reviews)
                  </div>
                  <div className="em-product-price">₹{p.price}</div>
                  <div className="em-stock">
                    {p.stock > 0 ? `In stock (${p.stock})` : 'Out of stock'} • {p.brand}
                  </div>
                  <p className="em-product-description">{p.description}</p>
                  <div className="em-card-actions">
                    <button
                      type="button"
                      className="em-btn-dark em-view-btn"
                      onClick={() => openProductDetail(p.id)}
                    >
                      View Details
                    </button>
                    <button
                      type="button"
                      className="em-btn-amber em-quick-add"
                      disabled={p.stock <= 0 || pendingCartActions[p.id]}
                      onClick={() => handleAddToCart(p.id, quickQuantities[p.id] || 1)}
                    >
                      {pendingCartActions[p.id] ? 'Adding...' : 'Add to Cart'}
                    </button>
                    <select
                      className="em-quick-qty"
                      value={quickQuantities[p.id] || 1}
                      onChange={(e) =>
                        setQuickQuantities((current) => ({ ...current, [p.id]: Number(e.target.value) }))
                      }
                      aria-label={`Quantity for ${p.name}`}
                    >
                      {Array.from({ length: Math.max(1, p.stock) }, (_, index) => index + 1).map((quantity) => (
                        <option key={quantity} value={quantity}>{quantity}</option>
                      ))}
                    </select>
                  </div>
                </article>
              ))}
            </section>

            {hasMore && (
              <div className="em-load-more">
                <button
                  type="button"
                  id="em-load-more-btn"
                  className="em-btn-dark"
                  onClick={() => fetchProducts({ offset: products.length, append: true })}
                >
                  Load More ({totalCount - products.length} left)
                </button>
              </div>
            )}
          </>
        )}

        {view === 'detail' && selectedProduct && (
          <section className="em-detail-page" data-product-id={selectedProduct.id}>
            <button type="button" className="em-btn-link" onClick={() => setView('home')}>
              ← Back to Results
            </button>
            <div className="em-detail-grid">
              <img src={selectedProduct.image_url} alt={selectedProduct.name} className="em-detail-img" />
              <div>
                <h1 id="em-detail-title">{selectedProduct.name}</h1>
                <p className="em-rating">
                  Brand: <strong>{selectedProduct.brand}</strong> | ★ {selectedProduct.rating} (
                  {selectedProduct.review_count} reviews)
                </p>
                <div id="em-detail-price" className="em-detail-price">
                  ₹{selectedProduct.price}
                </div>
                <p>{selectedProduct.description}</p>
                <p>
                  <strong>Availability:</strong>{' '}
                  {selectedProduct.stock > 0 ? `${selectedProduct.stock} units in stock` : 'Out of stock'}
                </p>

                {selectedProduct.specs && (
                  <table className="em-specs-table">
                    <tbody>
                      {Object.entries(selectedProduct.specs).map(([k, v]) => (
                        <tr key={k}>
                          <th>{k}</th>
                          <td>{v}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}

                <div className="em-detail-buy">
                  <label htmlFor="em-qty-select">Qty:</label>
                  <select
                    id="em-qty-select"
                    value={detailQty}
                    onChange={(e) => setDetailQty(Number(e.target.value))}
                  >
                    {Array.from(
                      { length: Math.max(1, selectedProduct.stock) },
                      (_, index) => index + 1
                    ).map((n) => (
                      <option key={n} value={n}>
                        {n}
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    id="em-add-to-cart"
                    className="em-btn-amber"
                    disabled={selectedProduct.stock <= 0 || pendingCartActions[selectedProduct.id]}
                    onClick={() => handleAddToCart(selectedProduct.id, detailQty)}
                  >
                    {pendingCartActions[selectedProduct.id] ? 'Adding...' : 'Add to Cart'}
                  </button>
                </div>
              </div>
            </div>
          </section>
        )}

        {view === 'cart' && (
          <section className="em-panel">
            <h1>Shopping Cart</h1>
            {cart.items.length === 0 ? (
              <p>Your ElectroMart cart is empty.</p>
            ) : (
              <>
                <ul className="em-cart-list">
                  {cart.items.map((item) => (
                    <li key={item.product.id} className="em-cart-item" data-product-id={item.product.id}>
                      <img src={item.product.image_url} alt={item.product.name} />
                      <div className="em-cart-info">
                        <h3>{item.product.name}</h3>
                        <p>₹{item.product.price} each</p>
                      </div>
                      <div className="em-cart-controls">
                        <button
                          type="button"
                          className="em-btn-dark em-qty-dec"
                          disabled={item.quantity <= 1 || pendingCartActions[item.product.id]}
                          onClick={() => handleUpdateCartQty(item.product.id, item.quantity - 1)}
                        >
                          -
                        </button>
                        <input
                          type="number"
                          className="em-qty-input"
                          min="1"
                          max={item.product.stock}
                          value={cartQtyDrafts[item.product.id] ?? item.quantity}
                          disabled={pendingCartActions[item.product.id]}
                          onChange={(e) =>
                            setCartQtyDrafts((current) => ({ ...current, [item.product.id]: e.target.value }))
                          }
                          onBlur={(e) => handleUpdateCartQty(item.product.id, e.target.value)}
                          onKeyDown={(e) => {
                            if (e.key === 'Enter') {
                              e.preventDefault();
                              e.currentTarget.blur();
                            }
                          }}
                          aria-label={`Quantity for ${item.product.name}`}
                        />
                        <button
                          type="button"
                          className="em-btn-dark em-qty-inc"
                          disabled={
                            item.quantity >= item.product.stock || pendingCartActions[item.product.id]
                          }
                          onClick={() => handleUpdateCartQty(item.product.id, item.quantity + 1)}
                        >
                          +
                        </button>
                        <button
                          type="button"
                          className="em-btn-link em-remove-btn"
                          disabled={pendingCartActions[item.product.id]}
                          onClick={() => handleRemoveCartItem(item.product.id)}
                        >
                          Remove
                        </button>
                      </div>
                      <div className="em-line-total">₹{item.line_total}</div>
                    </li>
                  ))}
                </ul>
                <div className="em-cart-summary">
                  <div id="em-cart-total">
                    Subtotal ({cart.item_count} items): <strong>₹{cart.total}</strong>
                  </div>
                  <button
                    type="button"
                    id="em-proceed-checkout"
                    className="em-btn-amber"
                    onClick={() => {
                      setPaymentMethod('');
                      sessionStorage.removeItem('voicecart-payment');
                      setView('customer');
                    }}
                  >
                    Proceed to Checkout
                  </button>
                </div>
              </>
            )}
          </section>
        )}

        {view === 'customer' && (
          <section className="em-panel">
            <h1>Customer Details</h1>
            <p>Enter delivery details manually or provide them by voice in VoiceCart AI.</p>
            <form className="em-customer-form" autoComplete="off" onSubmit={handleContinueToPayment}>
              <div className="em-form-grid">
                <label>
                  Full Name
                  <input
                    id="em-full_name"
                    required
                    autoComplete="off"
                    value={delivery.full_name}
                    onChange={(e) => updateDeliveryField('full_name', e.target.value)}
                  />
                </label>
                <label>
                  Mobile Number
                  <input
                    id="em-mobile"
                    required
                    autoComplete="off"
                    inputMode="numeric"
                    pattern="[6-9][0-9]{9}"
                    value={delivery.mobile}
                    onChange={(e) => updateDeliveryField('mobile', e.target.value)}
                  />
                </label>
                <label>
                  Delivery Address
                  <input
                    id="em-address"
                    required
                    autoComplete="off"
                    value={delivery.address}
                    onChange={(e) => updateDeliveryField('address', e.target.value)}
                  />
                </label>
                <label>
                  City
                  <input
                    id="em-city"
                    required
                    autoComplete="off"
                    value={delivery.city}
                    onChange={(e) => updateDeliveryField('city', e.target.value)}
                  />
                </label>
                <label>
                  State
                  <input
                    id="em-state"
                    required
                    autoComplete="off"
                    value={delivery.state}
                    onChange={(e) => updateDeliveryField('state', e.target.value)}
                  />
                </label>
                <label>
                  PIN Code
                  <input
                    id="em-pin_code"
                    required
                    autoComplete="off"
                    inputMode="numeric"
                    pattern="[0-9]{6}"
                    value={delivery.pin_code}
                    onChange={(e) => updateDeliveryField('pin_code', e.target.value)}
                  />
                </label>
              </div>

              <div className="em-order-box">
                <h3>Order Summary</h3>
                {cart.items.map((i) => (
                  <p key={i.product.id}>
                    {i.quantity}x {i.product.name} — ₹{i.line_total}
                  </p>
                ))}
                <p>
                  Product subtotal: ₹{cart.subtotal ?? cart.total}
                </p>
                <p>Tax: ₹{cart.tax ?? 0}</p>
                <p>Shipping: ₹{cart.shipping ?? 0}</p>
                <p>
                  <strong>
                    Final total: <span id="em-checkout-total">₹{cart.total}</span>
                  </strong>{' '}
                  (No additional tax or shipping is configured.)
                </p>
                <button type="submit" id="em-continue-payment" className="em-btn-amber">
                  Continue to Payment
                </button>
              </div>
            </form>
          </section>
        )}

        {view === 'payment' && (
          <section className="em-panel">
            <h1>Choose a Payment Method</h1>
            <p>Choose one option to continue. This demonstration does not process payments.</p>
            <button type="button" className="em-btn-link" onClick={() => setView('customer')}>
              ← Back to Customer Details
            </button>
            <form id="em-payment-form" onSubmit={handlePlaceOrder}>
              <fieldset className="em-payment-options">
                <legend>Available simulated payment methods</legend>
                {[
                  ['Cash on Delivery', 'Pay in cash when the demo delivery arrives.', 'em-payment-cod'],
                  ['UPI', 'Simulated UPI selection only; no payment is requested.', 'em-payment-upi'],
                  ['Google Pay', 'Simulated Google Pay selection only.', 'em-payment-google-pay'],
                  ['PhonePe', 'Simulated PhonePe selection only.', 'em-payment-phonepe'],
                  ['Credit/Debit Card', 'Simulated card selection only; do not enter card details.', 'em-payment-card'],
                ].map(([method, description, id]) => (
                  <label key={method} className={`em-payment-option ${paymentMethod === method ? 'selected' : ''}`}>
                    <input
                      id={id}
                      type="radio"
                      name="payment_method"
                      value={method}
                      checked={paymentMethod === method}
                      disabled={isSelectingPayment}
                      onChange={() => handlePaymentSelection(method)}
                    />
                    <span>
                      <strong>{method}</strong>
                      <small>{description}</small>
                    </span>
                  </label>
                ))}
              </fieldset>
              <div className="em-order-box">
                <h3>Order Summary</h3>
                {cart.items.map((item) => (
                  <p key={item.product.id}>
                    {item.quantity} × {item.product.name} — ₹{item.line_total}
                  </p>
                ))}
                <p><strong>Total: ₹{cart.total}</strong></p>
                <p>
                  Selected method:{' '}
                  <strong id="em-selected-payment">{paymentMethod || 'Please choose a method'}</strong>
                </p>
                <p>This is a simulated order only. No real payment or shipment will occur.</p>
                <button
                  type="submit"
                  id="em-place-order"
                  className="em-btn-amber"
                  disabled={!paymentMethod || isPlacingOrder}
                >
                  {isPlacingOrder ? 'Placing Order...' : 'Place Order'}
                </button>
              </div>
            </form>
          </section>
        )}

        {view === 'confirmation' && latestOrder && (
          <section className="em-panel em-confirm-box">
            <h1>Order Placed Successfully</h1>
            <p>
              Order ID: <strong id="em-order-id">{latestOrder.order_id}</strong>
            </p>
            <p>
              Status: <strong id="em-order-status">{latestOrder.status}</strong>
            </p>
            <p>
              Order date &amp; time: <strong>{formatOrderDateTime(latestOrder.created_at)}</strong>
            </p>
            <p>
              Payment method: <strong>{latestOrder.payment_method}</strong>
            </p>
            <div>
              <strong>Products:</strong>
              {latestOrder.items.map((item) => (
                <p key={item.product.id}>
                  {item.product.name} — Quantity: {item.quantity}
                </p>
              ))}
            </div>
            <p>
              Total amount: <strong id="em-order-total">₹{latestOrder.total}</strong>
            </p>
            <p>
              Delivering to: {latestOrder.customer_name} ({latestOrder.phone}),{' '}
              {latestOrder.delivery_address}
            </p>
            <p>This is a simulated order. No real payment or shipment will occur.</p>
            <button type="button" className="em-btn-dark" onClick={() => setView('orders')}>
              View Order Tracking
            </button>
          </section>
        )}

        {view === 'orders' && (
          <section className="em-panel">
            <div className="em-dashboard-heading">
              <div>
                <h1>Orders Dashboard</h1>
                <p>Saved simulated orders from the VoiceCart database.</p>
              </div>
              <button type="button" className="em-btn-dark" onClick={refreshOrders}>
                Refresh Orders
              </button>
            </div>
            <div className="em-order-metrics">
              <article>
                <span>Total Orders</span>
                <strong>{orders.length}</strong>
              </article>
              <article>
                <span>Total Simulated Order Value</span>
                <strong>₹{orders.reduce((sum, order) => sum + Number(order.total || 0), 0).toLocaleString('en-IN')}</strong>
              </article>
            </div>
            <form className="em-track-form" onSubmit={handleTrackSearch}>
              <input
                id="em-track-input"
                type="text"
                value={trackQuery}
                onChange={(e) => setTrackQuery(e.target.value)}
                placeholder="Enter Order ID (e.g. VC-1234ABCD)"
              />
              <button id="em-track-btn" type="submit" className="em-btn-amber">
                Track Order
              </button>
            </form>

            {trackedOrder && (
              <div className="em-order-card em-tracked-result">
                <strong>{trackedOrder.order_id}</strong> — Status:{' '}
                <span className="em-badge">{trackedOrder.status}</span> — ₹{trackedOrder.total}
              </div>
            )}

            <div className="em-orders-list">
              {orders.map((ord) => (
                <div key={ord.order_id} className="em-order-card">
                  <div>
                    <strong>{ord.order_id}</strong>
                    <div>Customer: {ord.customer_name} • Mobile: {ord.phone}</div>
                    <div>
                      Products:{' '}
                      {ord.items.map((item) => `${item.product.name} (×${item.quantity})`).join(', ')}
                    </div>
                    <div>Total: ₹{ord.total} • Payment: {ord.payment_method || 'Not recorded'}</div>
                    <div>Order date: {formatOrderDateTime(ord.created_at)}</div>
                    <details className="em-order-details">
                      <summary>View order details</summary>
                      <p>
                        <strong>Delivery address:</strong>{' '}
                        {ord.delivery_info?.address || ord.delivery_address}
                      </p>
                      {ord.delivery_info?.city && <p><strong>City:</strong> {ord.delivery_info.city}</p>}
                      {ord.delivery_info?.state && <p><strong>State:</strong> {ord.delivery_info.state}</p>}
                      {ord.delivery_info?.pin_code && <p><strong>PIN Code:</strong> {ord.delivery_info.pin_code}</p>}
                      <p><strong>Order status:</strong> {ord.status}</p>
                      <ul>
                        {ord.items.map((item) => (
                          <li key={item.product.id}>
                            {item.product.name} — quantity {item.quantity} — ₹{item.line_total}
                          </li>
                        ))}
                      </ul>
                    </details>
                  </div>
                  <span className="em-badge">{ord.status}</span>
                </div>
              ))}
            </div>
            {orders.length === 0 && <p>No saved simulated orders yet.</p>}
          </section>
        )}
      </main>
    </div>
  );
}
