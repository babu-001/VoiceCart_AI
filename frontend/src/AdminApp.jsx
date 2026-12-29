import React, { useCallback, useEffect, useRef, useState } from 'react';
import './AdminApp.css';

const CATEGORIES = [
  'Smartphones',
  'Laptops',
  'Headphones & Earbuds',
  'Smart TVs',
  'Smartwatches',
  'Tablets',
  'Accessories',
  'Cameras & Gaming',
];

const EMPTY_PRODUCT = {
  name: '',
  brand: '',
  category: CATEGORIES[0],
  description: '',
  price: '',
  stock: '0',
};

async function readResponse(response) {
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || 'The request could not be completed.');
  return data;
}

export default function AdminApp() {
  const [admin, setAdmin] = useState(null);
  const [checkingSession, setCheckingSession] = useState(true);
  const [products, setProducts] = useState([]);
  const [totalCount, setTotalCount] = useState(0);
  const [query, setQuery] = useState('');
  const [category, setCategory] = useState('All');
  const filtersRef = useRef({ query, category });
  filtersRef.current = { query, category };
  const [form, setForm] = useState(EMPTY_PRODUCT);
  const [image, setImage] = useState(null);
  const imageInputRef = useRef(null);
  const [editingId, setEditingId] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  const loadProducts = useCallback(async (search, selectedCategory) => {
    const filters = filtersRef.current;
    search = search === undefined ? filters.query : search;
    selectedCategory = selectedCategory === undefined ? filters.category : selectedCategory;
    const params = new URLSearchParams();
    if (search.trim()) params.set('q', search.trim());
    if (selectedCategory !== 'All') params.set('category', selectedCategory);
    const data = await readResponse(await fetch(`/api/admin/products?${params.toString()}`));
    setProducts(data.products || []);
    setTotalCount(data.total_count || 0);
  }, []);

  useEffect(() => {
    let active = true;
    fetch('/api/admin/session')
      .then(async (response) => {
        if (response.status === 401) return null;
        return readResponse(response);
      })
      .then((session) => {
        if (!active) return;
        setAdmin(session);
        if (session) {
          loadProducts().catch((err) => setError(err.message));
        } else {
          window.location.replace('/?mode=admin');
        }
      })
      .catch((err) => {
        if (active) {
          setError(err.message);
          window.location.replace('/?mode=admin');
        }
      })
      .finally(() => {
        if (active) setCheckingSession(false);
      });
    return () => {
      active = false;
    };
  }, [loadProducts]);

  const handleLogout = async () => {
    setBusy(true);
    try {
      await readResponse(await fetch('/api/admin/logout', { method: 'POST' }));
      setAdmin(null);
      setProducts([]);
      setMessage('');
      setError('');
      window.location.replace('/?mode=admin');
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const resetForm = () => {
    setForm(EMPTY_PRODUCT);
    setImage(null);
    if (imageInputRef.current) imageInputRef.current.value = '';
    setEditingId(null);
  };

  const beginEdit = (product) => {
    setForm({
      name: product.name,
      brand: product.brand,
      category: product.category,
      description: product.description,
      price: String(product.price),
      stock: String(product.stock),
    });
    setImage(null);
    if (imageInputRef.current) imageInputRef.current.value = '';
    setEditingId(product.id);
    setError('');
    setMessage('');
    document.getElementById('admin-product-form')?.scrollIntoView({ behavior: 'smooth' });
  };

  const saveProduct = async (event) => {
    if (event) event.preventDefault();
    setBusy(true);
    setError('');
    setMessage('');
    const body = new FormData();
    Object.entries(form).forEach(([key, value]) => body.append(key, value));
    if (image) body.append('image', image);
    try {
      const url = editingId
        ? `/api/admin/products/${encodeURIComponent(editingId)}`
        : '/api/admin/products';
      const response = await fetch(url, { method: editingId ? 'PUT' : 'POST', body });
      const saved = await readResponse(response);
      setMessage(editingId ? `${saved.name} updated.` : `${saved.name} added to the catalog.`);
      resetForm();
      await loadProducts();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const changeStock = async (product) => {
    setBusy(true);
    setError('');
    setMessage('');
    const body = new FormData();
    Object.entries({
      name: product.name,
      brand: product.brand,
      category: product.category,
      description: product.description,
      price: String(product.price),
      stock: product.stock > 0 ? '0' : '1',
    }).forEach(([key, value]) => body.append(key, value));
    try {
      await readResponse(await fetch(`/api/admin/products/${encodeURIComponent(product.id)}`, {
        method: 'PUT',
        body,
      }));
      setMessage(product.stock > 0 ? 'Product marked out of stock.' : 'Product restocked.');
      await loadProducts();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const deleteProduct = async (product) => {
    if (!window.confirm(`Delete “${product.name}” from the catalog?`)) return;
    setBusy(true);
    setError('');
    setMessage('');
    try {
      await readResponse(await fetch(`/api/admin/products/${encodeURIComponent(product.id)}`, {
        method: 'DELETE',
      }));
      setMessage(`${product.name} deleted.`);
      if (editingId === product.id) resetForm();
      await loadProducts();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const updateField = (event) => {
    setForm((current) => ({ ...current, [event.target.name]: event.target.value }));
  };

  if (checkingSession) {
    return <main className="admin-shell"><p className="admin-muted">Checking admin session…</p></main>;
  }

  if (!admin) return null;

  return (
    <main className="admin-shell">
      <header className="admin-header">
        <a className="admin-brand" href="/">VOICECART <span>ADMIN</span></a>
        <div className="admin-header-actions">
          <span className="admin-account">{admin.username}</span>
          <button className="admin-button admin-button-secondary" onClick={handleLogout} disabled={busy}>
            Log out
          </button>
        </div>
      </header>

      <section className="admin-page-heading">
        <div>
          <p className="admin-eyebrow">CATALOG MANAGEMENT</p>
          <h1>Products</h1>
          <p className="admin-muted">Changes publish directly to ElectroMart and VoiceCart search.</p>
        </div>
        <span className="admin-count">{totalCount} products</span>
      </section>

      {error && <p className="admin-alert admin-alert-error" role="alert">{error}</p>}
      {message && <p className="admin-alert admin-alert-success" role="status">{message}</p>}

      <section id="admin-product-form" className="admin-panel">
        <div className="admin-panel-heading">
          <div>
            <p className="admin-eyebrow">{editingId ? 'EDIT CATALOG ITEM' : 'NEW CATALOG ITEM'}</p>
            <h2>{editingId ? 'Update product' : 'Add a product'}</h2>
          </div>
          {editingId && (
            <button className="admin-button admin-button-secondary" type="button" onClick={resetForm}>
              Cancel edit
            </button>
          )}
        </div>
        <form className="admin-product-form" onSubmit={saveProduct}>
          <label>
            Product name
            <input name="name" required maxLength="160" value={form.name} onChange={updateField} />
          </label>
          <label>
            Brand
            <input name="brand" required maxLength="100" value={form.brand} onChange={updateField} />
          </label>
          <label>
            Category
            <select name="category" value={form.category} onChange={updateField}>
              {CATEGORIES.map((item) => <option key={item}>{item}</option>)}
            </select>
          </label>
          <label>
            Price (₹)
            <input name="price" type="number" min="0.01" max="100000000" step="0.01" required value={form.price} onChange={updateField} />
          </label>
          <label>
            Stock quantity
            <input name="stock" type="number" min="0" max="1000000" step="1" required value={form.stock} onChange={updateField} />
          </label>
          <label className="admin-image-field">
            Product image {editingId ? '(optional)' : '(required)'}
            <input
              ref={imageInputRef}
              type="file"
              accept="image/jpeg,image/png,image/webp"
              required={!editingId}
              onChange={(event) => setImage(event.target.files?.[0] || null)}
            />
            <small>JPEG, PNG or WebP · 5 MB maximum</small>
          </label>
          <label className="admin-description-field">
            Description
            <textarea name="description" rows="2" maxLength="5000" required value={form.description} onChange={updateField} />
          </label>
          <div className="admin-form-actions">
            <button className="admin-button admin-button-primary" type="submit" disabled={busy}>
              {busy ? 'Saving…' : editingId ? 'Save changes' : 'Add product'}
            </button>
          </div>
        </form>
      </section>

      <section className="admin-panel admin-catalog-panel" aria-labelledby="admin-catalog-title">
        <div className="admin-panel-heading">
          <div>
            <p className="admin-eyebrow">LIVE CATALOG</p>
            <h2 id="admin-catalog-title">Manage products</h2>
          </div>
        </div>
        <form
          className="admin-filters"
          onSubmit={(event) => {
            event.preventDefault();
            loadProducts().catch((err) => setError(err.message));
          }}
        >
          <label className="admin-search-field">
            Search products
            <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Name, brand or description" />
          </label>
          <label>
            Category
            <select
              value={category}
              onChange={(event) => {
                setCategory(event.target.value);
                loadProducts(query, event.target.value).catch((err) => setError(err.message));
              }}
            >
              <option>All</option>
              {CATEGORIES.map((item) => <option key={item}>{item}</option>)}
            </select>
          </label>
          <button className="admin-button admin-button-secondary" type="submit">Search</button>
        </form>

        <div className="admin-table-wrap">
          <table className="admin-products-table">
            <thead>
              <tr><th>Product</th><th>Category / Brand</th><th>Price</th><th>Stock</th><th>Actions</th></tr>
            </thead>
            <tbody>
              {products.map((product) => (
                <tr key={product.id}>
                  <td>
                    <div className="admin-product-cell">
                      <img src={product.image_url} alt="" />
                      <span>{product.name}</span>
                    </div>
                  </td>
                  <td>{product.category}<small>{product.brand}</small></td>
                  <td>₹{Number(product.price).toLocaleString('en-IN')}</td>
                  <td>
                    <span className={`admin-stock ${product.stock > 0 ? 'is-available' : 'is-empty'}`}>
                      {product.stock > 0 ? `${product.stock} in stock` : 'Out of stock'}
                    </span>
                  </td>
                  <td>
                    <div className="admin-row-actions">
                      <button className="admin-text-button" type="button" onClick={() => beginEdit(product)}>Edit</button>
                      <button className="admin-text-button" type="button" onClick={() => changeStock(product)} disabled={busy}>
                        {product.stock > 0 ? 'Set unavailable' : 'Restock'}
                      </button>
                      <button className="admin-text-button admin-delete-button" type="button" onClick={() => deleteProduct(product)} disabled={busy}>
                        Delete
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
              {products.length === 0 && (
                <tr><td className="admin-empty-row" colSpan="5">No products match these filters.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
    </main>
  );
}
